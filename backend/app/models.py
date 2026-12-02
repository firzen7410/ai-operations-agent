from datetime import UTC, date, datetime
from decimal import Decimal
from enum import StrEnum
from uuid import UUID, uuid4

from sqlalchemy import CheckConstraint, Enum, ForeignKey, Index, String, UniqueConstraint, case, text
from sqlalchemy.ext.hybrid import hybrid_property
from sqlalchemy.orm import Mapped, mapped_column, query_expression, relationship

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
    customer_profile: Mapped["CustomerProfile | None"] = relationship()


class CustomerProfile(Base):
    __tablename__ = "customer_profiles"
    __table_args__ = (UniqueConstraint("email", name="uq_customer_profiles_email"),)

    account_id: Mapped[int] = mapped_column(ForeignKey("accounts.id", ondelete="CASCADE"), primary_key=True)
    email: Mapped[str] = mapped_column(String(254))
    password_hash: Mapped[str] = mapped_column(String(128))
    name: Mapped[str] = mapped_column(String(100))
    national_id: Mapped[str] = mapped_column(String(10))
    birth_date: Mapped[date]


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


class ListingStatus(StrEnum):
    DRAFT = "draft"
    PUBLISHED = "published"
    UNPUBLISHED = "unpublished"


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
    has_been_published: Mapped[bool] = mapped_column(server_default=text("false"))
    cover_image_id: Mapped[UUID | None] = query_expression()
    created_at: Mapped[datetime] = mapped_column(default=utc_now)
    updated_at: Mapped[datetime] = mapped_column(default=utc_now, onupdate=utc_now)

    @property
    def price(self) -> Decimal:
        return Decimal(self.price_cents).scaleb(-2)

    @hybrid_property
    def listing_status(self) -> ListingStatus:
        if self.publication_status == PublicationStatus.PUBLISHED:
            return ListingStatus.PUBLISHED
        return ListingStatus.UNPUBLISHED if self.has_been_published else ListingStatus.DRAFT

    @listing_status.inplace.expression
    @classmethod
    def _listing_status_expression(cls):
        return case(
            (cls.publication_status == PublicationStatus.PUBLISHED, ListingStatus.PUBLISHED),
            (cls.has_been_published, ListingStatus.UNPUBLISHED),
            else_=ListingStatus.DRAFT,
        )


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
    PROCURED = "procured"
    SHIPPED = "shipped"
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
    customer: Mapped[Account | None] = relationship()
    items: Mapped[list["OrderItem"]] = relationship(
        order_by="OrderItem.id", cascade="all, delete-orphan", passive_deletes=True
    )

    @property
    def customer_name(self) -> str | None:
        if self.customer is None or self.customer.customer_profile is None:
            return None
        return self.customer.customer_profile.name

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
