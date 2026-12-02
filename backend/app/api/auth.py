from hmac import compare_digest
from typing import Annotated, TypeVar

from fastapi import APIRouter, Depends, HTTPException, Request, Response, status
from pydantic import BaseModel, ValidationError
from sqlalchemy.exc import IntegrityError, SQLAlchemyError
from sqlalchemy.orm import Session

from backend.app.config import Settings
from backend.app.db import DbSession
from backend.app.models import Account, AccountRole
from backend.app.schemas.account import AccountRead, CustomerLoginRequest, CustomerRegistration, DevLoginRequest, SessionRead
from backend.app.services import account_access as access
from backend.app.services import customer_accounts
from backend.app.services.errors import is_constraint_error

router = APIRouter(prefix="/auth", tags=["Authentication"])
SAFE_METHODS = {"GET", "HEAD", "OPTIONS"}
LOOPBACK_HOSTS = {"localhost", "127.0.0.1", "::1"}
MAX_LOGIN_BODY = 1024
MAX_CUSTOMER_AUTH_BODY = 4096
AuthPayload = TypeVar("AuthPayload", bound=BaseModel)
REGISTRATION_FIELD_ERRORS = {
    "email": "請輸入有效的電子郵件。",
    "password": "密碼需為 15 到 128 個字元。",
    "name": "請輸入姓名（最多 100 個字元）。",
    "national_id": "請輸入正確格式的身分證字號。",
    "birth_date": "請輸入有效且早於今天的出生年月日。",
}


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
    if not customer_accounts.has_profile(session, account_id):
        raise HTTPException(status.HTTP_403_FORBIDDEN, "請先完成客戶註冊再下單。")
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


def session_read(request: Request, session: Session, account: Account | None, token: str) -> SessionRead:
    return SessionRead(
        account=AccountRead.model_validate(account) if account is not None else None,
        csrf_token=access.csrf_token(token) if account is not None else None,
        dev_login_enabled=dev_login_available(request),
        customer_registered=(
            account is not None and account.role == AccountRole.CUSTOMER
            and customer_accounts.has_profile(session, account.id)
        ),
    )


@router.get("/session", response_model=SessionRead)
def read_session(request: Request, response: Response, session: DbSession) -> SessionRead:
    response.headers["Cache-Control"] = "no-store"
    token = request_token(request)
    return session_read(request, session, access.session_account(session, token), token)


async def read_auth_payload(
    request: Request, schema: type[AuthPayload], limit: int, invalid_message: str,
    field_errors: dict[str, str] | None = None,
) -> AuthPayload:
    origin = request.headers.get("Origin")
    if origin is not None and origin != f"{request.url.scheme}://{request.url.netloc}":
        raise HTTPException(status.HTTP_403_FORBIDDEN, "Invalid login origin")
    if request.headers.get("Content-Type", "").split(";", 1)[0].strip().lower() != "application/json":
        raise HTTPException(status.HTTP_415_UNSUPPORTED_MEDIA_TYPE, "Expected JSON")

    body = bytearray()
    async for chunk in request.stream():
        if len(body) + len(chunk) > limit:
            raise HTTPException(status.HTTP_413_CONTENT_TOO_LARGE, "Login request too large")
        body.extend(chunk)
    try:
        return schema.model_validate_json(body)
    except ValidationError as error:
        if field_errors:
            messages = dict.fromkeys(
                field_errors[problem["loc"][0]]
                for problem in error.errors(include_input=False, include_context=False, include_url=False)
                if problem["loc"] and problem["loc"][0] in field_errors
            )
            invalid_message = " ".join(messages) or invalid_message
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, invalid_message) from None


async def read_dev_login_code(request: Request) -> str:
    if not dev_login_available(request):
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Development login unavailable")
    data = await read_auth_payload(request, DevLoginRequest, MAX_LOGIN_BODY, "Invalid login request")
    return data.code.get_secret_value()


async def read_customer_login(request: Request) -> CustomerLoginRequest:
    return await read_auth_payload(request, CustomerLoginRequest, MAX_CUSTOMER_AUTH_BODY, "請檢查電子郵件和密碼。")


async def read_customer_registration(request: Request) -> CustomerRegistration:
    return await read_auth_payload(
        request, CustomerRegistration, MAX_CUSTOMER_AUTH_BODY,
        "請檢查註冊欄位。", REGISTRATION_FIELD_ERRORS,
    )


def start_session(request: Request, response: Response, session: Session, account: Account) -> SessionRead:
    access.revoke_session(session, request_token(request))
    token = access.create_session(session, account)
    result = session_read(request, session, account, token)
    session.commit()

    settings: Settings = request.app.state.settings
    response.headers["Cache-Control"] = "no-store"
    response.set_cookie(
        access.SESSION_COOKIE, token, max_age=access.SESSION_MAX_AGE,
        httponly=True, secure=settings.session_cookie_secure, samesite="lax",
    )
    return result


@router.post("/dev-login", response_model=SessionRead)
def dev_login(
    request: Request, response: Response, session: DbSession,
    code: Annotated[str, Depends(read_dev_login_code)],
) -> SessionRead:
    account = access.redeem_dev_code(session, code)
    if account is None:
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Invalid or expired login code")
    return start_session(request, response, session, account)


@router.post("/customer/register", status_code=status.HTTP_201_CREATED, response_model=SessionRead)
def register_customer(
    request: Request, response: Response, session: DbSession,
    data: Annotated[CustomerRegistration, Depends(read_customer_registration)],
) -> SessionRead:
    token = request_token(request)
    account = access.session_account(session, token)
    if account is not None:
        if account.role != AccountRole.CUSTOMER:
            raise HTTPException(status.HTTP_403_FORBIDDEN, "請先登出賣家帳號。")
        require_csrf(request, token)
    try:
        account = customer_accounts.register(session, data, account)
        return start_session(request, response, session, account)
    except IntegrityError as failure:
        session.rollback()
        if is_constraint_error(failure, sqlite_code="SQLITE_CONSTRAINT_UNIQUE", constraint="uq_customer_profiles_email"):
            raise HTTPException(status.HTTP_409_CONFLICT, "此電子郵件已註冊，請登入。") from None
        if is_constraint_error(failure, sqlite_code="SQLITE_CONSTRAINT_PRIMARYKEY", constraint="customer_profiles_pkey"):
            raise HTTPException(status.HTTP_409_CONFLICT, "此帳號已完成註冊。") from None
        raise HTTPException(status.HTTP_503_SERVICE_UNAVAILABLE, "暫時無法完成註冊，請稍後再試。") from None
    except SQLAlchemyError:
        session.rollback()
        raise HTTPException(status.HTTP_503_SERVICE_UNAVAILABLE, "暫時無法完成註冊，請稍後再試。") from None


@router.post("/customer/login", response_model=SessionRead)
def customer_login(
    request: Request, response: Response, session: DbSession,
    data: Annotated[CustomerLoginRequest, Depends(read_customer_login)],
) -> SessionRead:
    account = customer_accounts.authenticate(session, data)
    if account is None:
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "電子郵件或密碼不正確。")
    return start_session(request, response, session, account)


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
