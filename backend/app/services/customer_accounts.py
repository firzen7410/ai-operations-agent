from hashlib import scrypt
from hmac import compare_digest
from secrets import token_bytes

from sqlalchemy import select
from sqlalchemy.orm import Session

from backend.app.models import Account, AccountRole, CustomerProfile
from backend.app.schemas.account import CustomerLoginRequest, CustomerRegistration
from backend.app.services.errors import ConflictError


def password_digest(password: str, salt: bytes) -> bytes:
    return scrypt(password.encode(), salt=salt, n=2**14, r=8, p=5, dklen=32)


def has_profile(session: Session, account_id: int) -> bool:
    return session.scalar(select(CustomerProfile.account_id).where(CustomerProfile.account_id == account_id)) is not None


def register(session: Session, data: CustomerRegistration, account: Account | None) -> Account:
    if account is not None and has_profile(session, account.id):
        raise ConflictError("此帳號已完成註冊。")
    if session.scalar(select(CustomerProfile.account_id).where(CustomerProfile.email == data.email)) is not None:
        raise ConflictError("此電子郵件已註冊，請登入。")

    salt = token_bytes(16)
    digest = password_digest(data.password.get_secret_value(), salt)
    if account is None:
        account = Account(role=AccountRole.CUSTOMER)
        session.add(account)
        session.flush()
    session.add(CustomerProfile(
        account_id=account.id, email=data.email, name=data.name, national_id=data.national_id,
        birth_date=data.birth_date, password_hash=f"scrypt-v1${salt.hex()}${digest.hex()}",
    ))
    return account


def authenticate(session: Session, data: CustomerLoginRequest) -> Account | None:
    found = session.execute(
        select(Account, CustomerProfile.password_hash)
        .join(CustomerProfile, CustomerProfile.account_id == Account.id)
        .where(CustomerProfile.email == data.email, Account.role == AccountRole.CUSTOMER)
    ).one_or_none()
    if found is None:
        password_digest(data.password.get_secret_value(), bytes(16))
        return None

    account, stored = found
    version, salt, expected = stored.split("$")
    if version != "scrypt-v1":
        return None
    digest = password_digest(data.password.get_secret_value(), bytes.fromhex(salt))
    return account if compare_digest(digest, bytes.fromhex(expected)) else None
