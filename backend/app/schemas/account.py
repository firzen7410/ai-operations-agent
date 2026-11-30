from pydantic import BaseModel, ConfigDict, Field, SecretStr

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


class DevLoginRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    code: SecretStr = Field(min_length=TOKEN_LENGTH, max_length=TOKEN_LENGTH)
