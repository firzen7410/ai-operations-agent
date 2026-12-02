from datetime import date
from typing import Annotated

from pydantic import BaseModel, ConfigDict, Field, PastDate, SecretStr, StringConstraints, field_validator

from backend.app.models import AccountRole
from backend.app.services.account_access import TOKEN_LENGTH


class AccountRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    role: AccountRole


class SessionRead(BaseModel):
    account: AccountRead | None = None
    csrf_token: str | None = None
    dev_login_enabled: bool
    customer_registered: bool = False


class DevLoginRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    code: SecretStr = Field(min_length=TOKEN_LENGTH, max_length=TOKEN_LENGTH)


class CustomerLoginRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    email: Annotated[str, StringConstraints(strip_whitespace=True, to_lower=True, max_length=254,
                                            pattern=r"^[^@\s]+@[^@\s]+\.[^@\s]+$")]
    password: SecretStr = Field(min_length=1, max_length=128)


class CustomerRegistration(CustomerLoginRequest):
    password: SecretStr = Field(min_length=15, max_length=128)
    name: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=100)]
    national_id: Annotated[str, StringConstraints(pattern=r"^[A-Z][12][0-9]{8}$")]
    birth_date: Annotated[PastDate, Field(strict=True)]

    @field_validator("national_id", mode="before")
    @classmethod
    def normalize_national_id(cls, value):
        return value.strip().upper() if isinstance(value, str) else value


class CustomerIdentity(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    name: str
    national_id: str
    birth_date: date
