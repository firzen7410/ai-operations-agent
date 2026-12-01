from hmac import compare_digest
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Request, Response, status
from pydantic import ValidationError
from sqlalchemy.orm import Session

from backend.app.config import Settings
from backend.app.db import DbSession
from backend.app.models import Account, AccountRole
from backend.app.schemas.account import AccountRead, DevLoginRequest, SessionRead
from backend.app.services import account_access as access

router = APIRouter(prefix="/auth", tags=["Authentication"])
SAFE_METHODS = {"GET", "HEAD", "OPTIONS"}
LOOPBACK_HOSTS = {"localhost", "127.0.0.1", "::1"}
MAX_LOGIN_BODY = 1024


def request_token(request: Request) -> str:
    return request.cookies.get(access.SESSION_COOKIE, "")


def require_csrf(request: Request, token: str) -> None:
    supplied = request.headers.get(access.CSRF_HEADER, "").encode()
    if not compare_digest(supplied, access.csrf_token(token).encode()):
        raise HTTPException(status.HTTP_403_FORBIDDEN, "Invalid CSRF token")


def authenticated_account(session: Session, token: str) -> Account:
    account = access.session_account(session, token)
    if account is None:
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Sign in required")
    return account


def require_admin(request: Request, session: DbSession) -> None:
    token = request_token(request)
    account = authenticated_account(session, token)
    if account.role != AccountRole.ADMIN:
        raise HTTPException(status.HTTP_403_FORBIDDEN, "Administrator access required")
    if request.method not in SAFE_METHODS:
        require_csrf(request, token)


def require_customer(request: Request, session: DbSession) -> int:
    account = authenticated_account(session, request_token(request))
    if account.role != AccountRole.CUSTOMER:
        raise HTTPException(status.HTTP_403_FORBIDDEN, "Customer access required")
    return account.id


def require_customer_checkout(request: Request, session: DbSession) -> int:
    account_id = require_customer(request, session)
    require_csrf(request, request_token(request))
    # End the authentication read so SQLite can start checkout with a write lock.
    session.rollback()
    return account_id


def dev_login_available(request: Request) -> bool:
    return (
        request.app.state.settings.dev_login_enabled
        and request.client is not None
        and request.client.host in LOOPBACK_HOSTS
        and request.url.hostname in LOOPBACK_HOSTS
    )


def session_read(request: Request, account: Account | None, token: str) -> SessionRead:
    return SessionRead(
        account=AccountRead.model_validate(account) if account is not None else None,
        csrf_token=access.csrf_token(token) if account is not None else None,
        dev_login_enabled=dev_login_available(request),
    )


@router.get("/session", response_model=SessionRead)
def read_session(request: Request, response: Response, session: DbSession) -> SessionRead:
    response.headers["Cache-Control"] = "no-store"
    token = request_token(request)
    return session_read(request, access.session_account(session, token), token)


async def read_dev_login_code(request: Request) -> str:
    if not dev_login_available(request):
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Development login unavailable")
    origin = request.headers.get("Origin")
    if origin is not None and origin != f"{request.url.scheme}://{request.url.netloc}":
        raise HTTPException(status.HTTP_403_FORBIDDEN, "Invalid login origin")
    if request.headers.get("Content-Type", "").split(";", 1)[0].strip().lower() != "application/json":
        raise HTTPException(status.HTTP_415_UNSUPPORTED_MEDIA_TYPE, "Expected JSON")

    body = bytearray()
    async for chunk in request.stream():
        if len(body) + len(chunk) > MAX_LOGIN_BODY:
            raise HTTPException(status.HTTP_413_CONTENT_TOO_LARGE, "Login request too large")
        body.extend(chunk)
    try:
        return DevLoginRequest.model_validate_json(body).code.get_secret_value()
    except ValidationError:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, "Invalid login request") from None


@router.post("/dev-login", response_model=SessionRead)
def dev_login(
    request: Request, response: Response, session: DbSession,
    code: Annotated[str, Depends(read_dev_login_code)],
) -> SessionRead:
    account = access.redeem_dev_code(session, code)
    if account is None:
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Invalid or expired login code")
    access.revoke_session(session, request_token(request))
    token = access.create_session(session, account)
    session.commit()

    settings: Settings = request.app.state.settings
    response.headers["Cache-Control"] = "no-store"
    response.set_cookie(
        access.SESSION_COOKIE, token, max_age=access.SESSION_MAX_AGE,
        httponly=True, secure=settings.session_cookie_secure, samesite="lax",
    )
    return session_read(request, account, token)


@router.post("/logout", status_code=status.HTTP_204_NO_CONTENT)
def logout(request: Request, session: DbSession) -> Response:
    token = request_token(request)
    if access.session_account(session, token) is not None:
        require_csrf(request, token)
        access.revoke_session(session, token)
        session.commit()
    response = Response(status_code=status.HTTP_204_NO_CONTENT, headers={"Cache-Control": "no-store"})
    response.delete_cookie(
        access.SESSION_COOKIE, httponly=True,
        secure=request.app.state.settings.session_cookie_secure, samesite="lax",
    )
    return response
