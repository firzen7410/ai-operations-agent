from datetime import date
from typing import Literal

from pydantic import BaseModel, ConfigDict, JsonValue, model_validator

from backend.app.schemas.common import InputTimestamp, Pagination, UtcTimestamp, validate_date_range

AnomalyStatus = Literal["open", "acknowledged", "resolved"]
AnomalyKind = Literal["sales_spike", "sales_drop", "low_stock", "stockout_risk"]


class AnomalyFilters(Pagination):
    model_config = ConfigDict(extra="forbid")
    status: AnomalyStatus | None = None
    kind: AnomalyKind | None = None
    start: InputTimestamp | None = None
    end: InputTimestamp | None = None

    @model_validator(mode="after")
    def check_range(self):
        validate_date_range(self.start, self.end)
        return self


class AnomalyReview(BaseModel):
    model_config = ConfigDict(extra="forbid")
    status: Literal["open", "acknowledged"]


class AnomalyRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: int
    product_id: int | None
    sku: str
    product_name: str
    kind: AnomalyKind
    severity: Literal["medium", "high"]
    status: AnomalyStatus
    evidence: dict[str, JsonValue]
    rule: str
    ai_summary: str | None
    ai_status: Literal["pending", "completed", "failed"]
    detected_at: UtcTimestamp
    last_seen_on: date
    resolved_at: UtcTimestamp | None
