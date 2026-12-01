from datetime import UTC, date, datetime
from decimal import Decimal
from enum import StrEnum
from uuid import UUID, uuid4

from sqlalchemy import JSON, CheckConstraint, Enum, ForeignKey, Index, String, Text, UniqueConstraint, text
from sqlalchemy.orm import Mapped, mapped_column, relationship

from backend.app.db import Base


def utc_now() -> datetime:
    return datetime.now(UTC).replace(tzinfo=None)


class AccountRole(StrEnum):
    CUSTOMER = "customer"
    ADMIN = "admin"


class Account(Base):
    __tablename__ = "accounts"
    __table_args__ = (
        CheckConstraint("role IN ('customer', 'admin')", name="ck_accounts_role"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    role: Mapped[str] = mapped_column(String(8), server_default=AccountRole.CUSTOMER)


class AccountSession(Base):
    __tablename__ = "account_sessions"

    token_hash: Mapped[str] = mapped_column(String(64), primary_key=True)
    account_id: Mapped[int] = mapped_column(ForeignKey("accounts.id", ondelete="CASCADE"))
    role: Mapped[str] = mapped_column(String(8))
    expires_at: Mapped[datetime] = mapped_column(index=True)


class DevLoginCode(Base):
    __tablename__ = "dev_login_codes"

    code_hash: Mapped[str] = mapped_column(String(64), primary_key=True)
    account_id: Mapped[int] = mapped_column(ForeignKey("accounts.id", ondelete="CASCADE"))
    role: Mapped[str] = mapped_column(String(8))
    expires_at: Mapped[datetime] = mapped_column(index=True)


class AdminGrantAudit(Base):
    __tablename__ = "admin_grant_audit"
    __table_args__ = (
        CheckConstraint(
            "result IN ('granted', 'already_admin', 'account_not_found')",
            name="ck_admin_grant_audit_result",
        ),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    operator: Mapped[str] = mapped_column(String(200))
    # Keep the requested ID even when the account does not exist.
    account_id: Mapped[int]
    result: Mapped[str] = mapped_column(String(20))
    created_at: Mapped[datetime] = mapped_column(default=utc_now)


class FulfillmentType(StrEnum):
    PROCUREMENT = "procurement"
    IN_STOCK = "in_stock"


class PublicationStatus(StrEnum):
    DRAFT = "draft"
    PUBLISHED = "published"


class ProductCategory(Base):
    __tablename__ = "product_categories"
    __table_args__ = (UniqueConstraint("name", name="uq_product_categories_name"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    name: Mapped[str] = mapped_column(String(200))


class Product(Base):
    __tablename__ = "products"
    __table_args__ = (
        UniqueConstraint("sku", name="uq_products_sku"),
        CheckConstraint("price_cents >= 0", name="ck_products_price_nonnegative"),
        CheckConstraint("stock >= 0", name="ck_products_stock_nonnegative"),
        CheckConstraint(
            "fulfillment_type IN ('procurement', 'in_stock')",
            name="ck_products_fulfillment_type",
        ),
        CheckConstraint(
            "publication_status IN ('draft', 'published')",
            name="ck_products_publication_status",
        ),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    sku: Mapped[str] = mapped_column(String(64))
    name: Mapped[str] = mapped_column(String(200))
    price_cents: Mapped[int]
    stock: Mapped[int] = mapped_column(index=True)
    category_id: Mapped[int | None] = mapped_column(
        ForeignKey("product_categories.id", name="fk_products_category_id"), index=True
    )
    fulfillment_type: Mapped[str] = mapped_column(String(16), server_default=FulfillmentType.PROCUREMENT)
    accepts_orders: Mapped[bool] = mapped_column(server_default=text("false"))
    publication_status: Mapped[str] = mapped_column(String(9), server_default=PublicationStatus.DRAFT)
    created_at: Mapped[datetime] = mapped_column(default=utc_now)
    updated_at: Mapped[datetime] = mapped_column(default=utc_now, onupdate=utc_now)

    @property
    def price(self) -> Decimal:
        return Decimal(self.price_cents).scaleb(-2)


class ProductImage(Base):
    __tablename__ = "product_images"
    __table_args__ = (
        UniqueConstraint("product_id", "sort_order", name="uq_product_images_sort_order"),
    )

    id: Mapped[UUID] = mapped_column(primary_key=True, default=uuid4)
    product_id: Mapped[int] = mapped_column(ForeignKey("products.id", ondelete="CASCADE"))
    sort_order: Mapped[int]
    created_at: Mapped[datetime] = mapped_column(default=utc_now)


class OrderStatus(StrEnum):
    PENDING = "pending"
    COMPLETED = "completed"
    CANCELLED = "cancelled"


class Order(Base):
    __tablename__ = "orders"
    __table_args__ = (
        Index("ix_orders_status_ordered_at", "status", "ordered_at"),
        Index("uq_orders_customer_checkout_key", "customer_id", "checkout_key", unique=True),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    customer_id: Mapped[int | None] = mapped_column(ForeignKey("accounts.id", name="fk_orders_customer_id"))
    checkout_key: Mapped[UUID | None]
    ordered_at: Mapped[datetime] = mapped_column(index=True)
    status: Mapped[OrderStatus] = mapped_column(
        Enum(
            OrderStatus,
            name="ck_orders_status",
            native_enum=False,
            create_constraint=True,
            values_callable=lambda enum: [member.value for member in enum],
        )
    )
    created_at: Mapped[datetime] = mapped_column(default=utc_now)
    items: Mapped[list["OrderItem"]] = relationship(
        order_by="OrderItem.id", cascade="all, delete-orphan", passive_deletes=True
    )

    @property
    def total(self) -> Decimal:
        return Decimal(sum(item.unit_price_cents * item.quantity for item in self.items)).scaleb(-2)


class OrderItem(Base):
    __tablename__ = "order_items"
    __table_args__ = (
        UniqueConstraint("order_id", "product_id", name="uq_order_items_order_product"),
        CheckConstraint("quantity > 0", name="ck_order_items_quantity_positive"),
        CheckConstraint("unit_price_cents >= 0", name="ck_order_items_price_nonnegative"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    order_id: Mapped[int] = mapped_column(ForeignKey("orders.id", ondelete="CASCADE"))
    product_id: Mapped[int] = mapped_column(
        ForeignKey("products.id", name="fk_order_items_product_id"), index=True
    )
    quantity: Mapped[int]
    unit_price_cents: Mapped[int]
    product: Mapped[Product] = relationship()

    @property
    def unit_price(self) -> Decimal:
        return Decimal(self.unit_price_cents).scaleb(-2)


class AgentRunStatus(StrEnum):
    RUNNING = "running"
    COMPLETED = "completed"
    FAILED = "failed"


class ToolExecutionStatus(StrEnum):
    SUCCESS = "success"
    FAILED = "failed"


class AgentRun(Base):
    __tablename__ = "agent_runs"
    __table_args__ = (
        CheckConstraint("status IN ('running', 'completed', 'failed')", name="ck_agent_runs_status"),
        Index("ix_agent_runs_created_at", "created_at"),
        Index("ix_agent_runs_provider_created_at", "provider", "created_at"),
    )

    id: Mapped[UUID] = mapped_column(primary_key=True, default=uuid4)
    user_message: Mapped[str] = mapped_column(Text)
    status: Mapped[str] = mapped_column(String(16), default=AgentRunStatus.RUNNING)
    response: Mapped[str | None] = mapped_column(Text)
    error_message: Mapped[str | None] = mapped_column(Text)
    created_at: Mapped[datetime] = mapped_column(default=utc_now)
    completed_at: Mapped[datetime | None]
    provider: Mapped[str | None] = mapped_column(String(32))
    model: Mapped[str | None] = mapped_column(String(128))
    token_usage: Mapped[dict | None] = mapped_column(JSON(none_as_null=True))
    tool_executions: Mapped[list["ToolExecution"]] = relationship(
        order_by="ToolExecution.id", cascade="all, delete-orphan", passive_deletes=True
    )


class ToolExecution(Base):
    __tablename__ = "tool_executions"
    __table_args__ = (
        CheckConstraint("status IN ('success', 'failed')", name="ck_tool_executions_status"),
        Index("ix_tool_executions_tool_name_run_id", "tool_name", "run_id"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    run_id: Mapped[UUID] = mapped_column(
        ForeignKey("agent_runs.id", ondelete="CASCADE"), index=True
    )
    tool_name: Mapped[str] = mapped_column(String(64))
    arguments: Mapped[dict | None] = mapped_column(JSON(none_as_null=True))
    result: Mapped[dict | None] = mapped_column(JSON(none_as_null=True))
    status: Mapped[str] = mapped_column(String(16))
    error_message: Mapped[str | None] = mapped_column(Text)
    created_at: Mapped[datetime] = mapped_column(default=utc_now)
    duration_ms: Mapped[int | None]


class StockAdjustmentProposal(Base):
    """Historical review data retained in the Alembic schema."""

    __tablename__ = "stock_adjustment_proposals"
    __table_args__ = (
        CheckConstraint(
            "status IN ('pending', 'applied', 'rejected', 'conflict')",
            name="ck_stock_proposals_status",
        ),
        CheckConstraint(
            "(status = 'pending' AND reviewed_at IS NULL) OR "
            "(status <> 'pending' AND reviewed_at IS NOT NULL)",
            name="ck_stock_proposals_reviewed_at",
        ),
        CheckConstraint("current_stock >= 0", name="ck_stock_proposals_current_nonnegative"),
        CheckConstraint("target_stock >= 0", name="ck_stock_proposals_target_nonnegative"),
        CheckConstraint("target_stock <> current_stock", name="ck_stock_proposals_changes_stock"),
    )

    id: Mapped[UUID] = mapped_column(primary_key=True, default=uuid4)
    run_id: Mapped[UUID] = mapped_column(
        ForeignKey("agent_runs.id", ondelete="CASCADE"), index=True
    )
    product_id: Mapped[int | None] = mapped_column(
        ForeignKey("products.id", name="fk_stock_proposals_product_id", ondelete="SET NULL"),
        index=True,
    )
    sku: Mapped[str] = mapped_column(String(64))
    product_name: Mapped[str] = mapped_column(String(200))
    current_stock: Mapped[int]
    target_stock: Mapped[int]
    status: Mapped[str] = mapped_column(String(16))
    created_at: Mapped[datetime] = mapped_column(default=utc_now)
    reviewed_at: Mapped[datetime | None]


class BackgroundJob(Base):
    __tablename__ = "background_jobs"
    __table_args__ = (UniqueConstraint("kind", "period", name="uq_background_job_period"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    kind: Mapped[str] = mapped_column(String(16))
    period: Mapped[date]
    status: Mapped[str] = mapped_column(String(16))
    attempts: Mapped[int]
    claim_token: Mapped[UUID | None]
    lease_until: Mapped[datetime | None]
    next_attempt_at: Mapped[datetime | None]
    error_message: Mapped[str | None] = mapped_column(Text)
    updated_at: Mapped[datetime]


class AnomalyEvent(Base):
    __tablename__ = "anomaly_events"
    __table_args__ = (
        Index(
            "uq_anomaly_active_product_kind", "product_id", "kind", unique=True,
            sqlite_where=text("resolved_at IS NULL"), postgresql_where=text("resolved_at IS NULL"),
        ),
        Index("ix_anomaly_events_status_detected_at", "status", "detected_at"),
        Index("ix_anomaly_events_detected_at", "detected_at"),
        CheckConstraint(
            "status IN ('open', 'acknowledged', 'resolved')", name="ck_anomaly_events_status",
        ),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    product_id: Mapped[int | None] = mapped_column(
        ForeignKey("products.id", ondelete="SET NULL", name="fk_anomaly_events_product_id"),
    )
    sku: Mapped[str] = mapped_column(String(64))
    product_name: Mapped[str] = mapped_column(String(200))
    kind: Mapped[str] = mapped_column(String(24))
    severity: Mapped[str] = mapped_column(String(12))
    status: Mapped[str] = mapped_column(String(16))
    evidence: Mapped[dict] = mapped_column(JSON)
    evidence_key: Mapped[str] = mapped_column(String(64))
    rule: Mapped[str] = mapped_column(Text)
    ai_summary: Mapped[str | None] = mapped_column(Text)
    ai_status: Mapped[str] = mapped_column(String(16))
    ai_attempts: Mapped[int]
    detected_at: Mapped[datetime]
    last_seen_on: Mapped[date]
    resolved_at: Mapped[datetime | None]


class ForecastRun(Base):
    __tablename__ = "forecast_runs"
    __table_args__ = (
        Index("ix_forecast_runs_product_created_at", "product_id", "created_at"),
        Index("ix_forecast_runs_created_at", "created_at"),
    )

    id: Mapped[UUID] = mapped_column(primary_key=True, default=uuid4)
    product_id: Mapped[int | None] = mapped_column(
        ForeignKey("products.id", ondelete="SET NULL", name="fk_forecast_runs_product_id"),
    )
    sku: Mapped[str] = mapped_column(String(64))
    product_name: Mapped[str] = mapped_column(String(200))
    horizon: Mapped[int]
    forecast_start: Mapped[date]
    created_at: Mapped[datetime] = mapped_column(default=utc_now)
    result: Mapped[dict] = mapped_column(JSON)


class WeeklyReport(Base):
    __tablename__ = "weekly_reports"
    __table_args__ = (
        UniqueConstraint("report_type", "period_start", "period_end", name="uq_weekly_reports_period"),
        Index("ix_weekly_reports_period_start", "period_start"),
        CheckConstraint("period_start < period_end", name="ck_weekly_reports_period"),
        CheckConstraint(
            "status IN ('pending', 'completed', 'summary_failed')", name="ck_weekly_reports_status",
        ),
    )

    id: Mapped[UUID] = mapped_column(primary_key=True, default=uuid4)
    report_type: Mapped[str] = mapped_column(String(16), default="weekly")
    period_start: Mapped[date]
    period_end: Mapped[date]
    status: Mapped[str] = mapped_column(String(16), default="pending")
    metrics: Mapped[dict] = mapped_column(JSON)
    ai_summary: Mapped[str | None] = mapped_column(Text)
    provider: Mapped[str | None] = mapped_column(String(32))
    model: Mapped[str | None] = mapped_column(String(128))
    created_at: Mapped[datetime] = mapped_column(default=utc_now)
    generated_at: Mapped[datetime | None]
    error_message: Mapped[str | None] = mapped_column(Text)
