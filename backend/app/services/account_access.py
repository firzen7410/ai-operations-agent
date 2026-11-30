from datetime import timedelta
from hashlib import sha256
from hmac import digest
from secrets import token_urlsafe
from typing import Literal

from sqlalchemy import delete, select, update
from sqlalchemy.orm import Session

from backend.app.models import Account, AccountRole, AccountSession, AdminGrantAudit, DevLoginCode, utc_now

TOKEN_LENGTH = 43
SESSION_MAX_AGE = 8 * 60 * 60
DEV_CODE_MAX_AGE = 5 * 60
SESSION_COOKIE = "ops_session"
CSRF_HEADER = "X-CSRF-Token"

GrantResult = Literal["granted", "already_admin", "account_not_found"]


def token_hash(token: str) -> str:
    return sha256(token.encode()).hexdigest()


def csrf_token(session_token: str) -> str:
    return digest(session_token.encode(), b"account-session-csrf", "sha256").hex()


def session_account(session: Session, token: str) -> Account | None:
    if len(token) != TOKEN_LENGTH:
        return None
    return session.scalar(
        select(Account)
        .join(AccountSession, AccountSession.account_id == Account.id)
        .where(
            AccountSession.token_hash == token_hash(token),
            AccountSession.role == Account.role,
            AccountSession.expires_at > utc_now(),
        )
    )


def create_session(session: Session, account: Account) -> str:
    token = token_urlsafe(32)
    now = utc_now()
    session.execute(delete(AccountSession).where(AccountSession.expires_at <= now))
    session.add(AccountSession(
        token_hash=token_hash(token),
        account_id=account.id,
        role=account.role,
        expires_at=now + timedelta(seconds=SESSION_MAX_AGE),
    ))
    return token


def revoke_session(session: Session, token: str) -> None:
    if len(token) == TOKEN_LENGTH:
        session.execute(delete(AccountSession).where(AccountSession.token_hash == token_hash(token)))


def issue_dev_code(session: Session, account: Account) -> str:
    code = token_urlsafe(32)
    now = utc_now()
    session.execute(delete(DevLoginCode).where(DevLoginCode.expires_at <= now))
    session.add(DevLoginCode(
        code_hash=token_hash(code),
        account_id=account.id,
        role=account.role,
        expires_at=now + timedelta(seconds=DEV_CODE_MAX_AGE),
    ))
    return code


def redeem_dev_code(session: Session, code: str) -> Account | None:
    # A single DELETE makes the code consumable at most once across requests.
    claimed = session.execute(
        delete(DevLoginCode)
        .where(DevLoginCode.code_hash == token_hash(code), DevLoginCode.expires_at > utc_now())
        .returning(DevLoginCode.account_id, DevLoginCode.role)
    ).one_or_none()
    if claimed is None:
        return None
    return session.scalar(select(Account).where(Account.id == claimed.account_id, Account.role == claimed.role))


def grant_admin(session: Session, account_id: int, operator: str) -> GrantResult:
    updated = session.execute(
        update(Account)
        .where(Account.id == account_id, Account.role == AccountRole.CUSTOMER)
        .values(role=AccountRole.ADMIN)
        .returning(Account.id)
    ).scalar_one_or_none()
    if updated is not None:
        result: GrantResult = "granted"
    elif session.get(Account, account_id) is None:
        result = "account_not_found"
    else:
        result = "already_admin"
    session.add(AdminGrantAudit(account_id=account_id, operator=operator, result=result))
    return result
