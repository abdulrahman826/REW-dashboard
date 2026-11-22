"""Tables from audit/08_DATABASE_AND_ARCHITECTURE.md (no import tables: owner chose to start fresh)."""
from datetime import date, datetime, timezone
from decimal import Decimal

from sqlalchemy import JSON, CheckConstraint, Date, DateTime, Float, ForeignKey, Integer, String, Text, UniqueConstraint
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column

from rinaaz.db import DecStr


def utcnow() -> datetime:
    return datetime.now(timezone.utc)


class Base(DeclarativeBase):
    pass


class Meta(Base):
    """Key/value facts about the database itself (schema_version)."""
    __tablename__ = "meta"
    key: Mapped[str] = mapped_column(String(64), primary_key=True)
    value: Mapped[str] = mapped_column(Text)


class SchemaMigration(Base):
    """One row per schema version this database has reached (written by rinaaz.migrations; `pre_backup` names the
    verified backup taken before the step)."""
    __tablename__ = "schema_migrations"
    version: Mapped[int] = mapped_column(Integer, primary_key=True)
    name: Mapped[str] = mapped_column(String(120))
    applied_at: Mapped[str] = mapped_column(String(32))
    pre_backup: Mapped[str | None] = mapped_column(String(200))


class IdempotencyKey(Base):
    """A finished money-creating POST, keyed by the client's Idempotency-Key, so a retry after a lost reply replays
    the stored (role-masked) response instead of writing again. Expires after 24 h (purged on the next keyed write)."""
    __tablename__ = "idempotency_keys"
    key: Mapped[str] = mapped_column(String(200), primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id"))
    method_path: Mapped[str] = mapped_column(String(200))
    request_hash: Mapped[str] = mapped_column(String(64))
    response_status: Mapped[int] = mapped_column(Integer)
    response_json: Mapped[str] = mapped_column(Text)
    created_at: Mapped[float] = mapped_column(Float)    # epoch seconds from the app clock


class Setting(Base):
    """Owner-editable business settings (see settings_store for the known keys)."""
    __tablename__ = "settings"
    key: Mapped[str] = mapped_column(String(64), primary_key=True)
    value: Mapped[str] = mapped_column(Text)


class User(Base):
    __tablename__ = "users"
    id: Mapped[int] = mapped_column(primary_key=True)
    username: Mapped[str] = mapped_column(String(64), unique=True)
    password_hash: Mapped[str] = mapped_column(String(200))
    role: Mapped[str] = mapped_column(String(16))  # 'owner' | 'assistant'
    active: Mapped[bool] = mapped_column(default=True)
    credential_version: Mapped[int] = mapped_column(Integer, default=0, server_default="0")  # bumped to end old sessions
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    __table_args__ = (CheckConstraint("role in ('owner','assistant')", name="ck_user_role"),)


class Customer(Base):
    __tablename__ = "customers"
    id: Mapped[int] = mapped_column(primary_key=True)
    name: Mapped[str] = mapped_column(String(120))
    name_key: Mapped[str] = mapped_column(String(120), unique=True)  # lower-case, single-spaced
    phone: Mapped[str | None] = mapped_column(String(32))
    place: Mapped[str | None] = mapped_column(String(80))
    notes: Mapped[str | None] = mapped_column(Text)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    merged_into_id: Mapped[int | None] = mapped_column(ForeignKey("customers.id"))  # set when merged away (D-12)


class Material(Base):
    __tablename__ = "materials"
    id: Mapped[int] = mapped_column(primary_key=True)
    name: Mapped[str] = mapped_column(String(64), unique=True)
    density: Mapped[Decimal] = mapped_column(DecStr)


class ThicknessOption(Base):
    __tablename__ = "thickness_options"
    id: Mapped[int] = mapped_column(primary_key=True)
    mm: Mapped[Decimal] = mapped_column(DecStr, unique=True)


class PaymentMode(Base):
    __tablename__ = "payment_modes"
    id: Mapped[int] = mapped_column(primary_key=True)
    name: Mapped[str] = mapped_column(String(32), unique=True)
    active: Mapped[bool] = mapped_column(default=True)  # never deleted: history keeps the name


class Estimate(Base):
    __tablename__ = "estimates"
    id: Mapped[int] = mapped_column(primary_key=True)
    customer_id: Mapped[int | None] = mapped_column(ForeignKey("customers.id"))
    created_by: Mapped[int] = mapped_column(ForeignKey("users.id"))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    inputs: Mapped[dict] = mapped_column(JSON)   # decimals stored as strings
    results: Mapped[dict] = mapped_column(JSON)
    note: Mapped[str | None] = mapped_column(String(500))


class Job(Base):
    """One ledger row (Record). kind 'extra_cutting' carries only an amount (Sheet6)."""
    __tablename__ = "jobs"
    id: Mapped[int] = mapped_column(primary_key=True)
    order_no: Mapped[int] = mapped_column(Integer, unique=True)
    kind: Mapped[str] = mapped_column(String(16), default="cut")
    customer_id: Mapped[int] = mapped_column(ForeignKey("customers.id"))
    order_date: Mapped[date] = mapped_column(Date)
    width_in: Mapped[Decimal | None] = mapped_column(DecStr)
    height_in: Mapped[Decimal | None] = mapped_column(DecStr)
    thickness_mm: Mapped[Decimal | None] = mapped_column(DecStr)
    pieces: Mapped[int | None] = mapped_column(Integer)
    weight_kg: Mapped[Decimal | None] = mapped_column(DecStr)
    price_per_kg: Mapped[Decimal | None] = mapped_column(DecStr)
    density: Mapped[Decimal | None] = mapped_column(DecStr)
    sheet_cost_per_kg: Mapped[Decimal | None] = mapped_column(DecStr)
    scrap_per_kg: Mapped[Decimal | None] = mapped_column(DecStr)
    amount_paise: Mapped[int] = mapped_column(Integer)
    payment_mode_id: Mapped[int | None] = mapped_column(ForeignKey("payment_modes.id"))
    estimate_id: Mapped[int | None] = mapped_column(ForeignKey("estimates.id"))
    notes: Mapped[str | None] = mapped_column(Text)
    rates_source: Mapped[str] = mapped_column(String(8), default="entered")  # 'default' = assistant order (D-6)
    sheet_weight_kg: Mapped[Decimal | None] = mapped_column(DecStr)   # calculated snapshot
    waste_kg: Mapped[Decimal | None] = mapped_column(DecStr)
    sheet_cost: Mapped[Decimal | None] = mapped_column(DecStr)
    scrap_value: Mapped[Decimal | None] = mapped_column(DecStr)
    profit: Mapped[Decimal] = mapped_column(DecStr)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    created_by: Mapped[int] = mapped_column(ForeignKey("users.id"))
    updated_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    deleted_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    delete_reason: Mapped[str | None] = mapped_column(Text)
    __table_args__ = (
        CheckConstraint("kind in ('cut','extra_cutting')", name="ck_job_kind"),
        CheckConstraint("amount_paise >= 0 and amount_paise % 100 = 0", name="ck_job_whole_rupees"),
        CheckConstraint("rates_source in ('entered','default')", name="ck_job_rates_source"),
    )


class Payment(Base):
    __tablename__ = "payments"
    id: Mapped[int] = mapped_column(primary_key=True)
    customer_id: Mapped[int] = mapped_column(ForeignKey("customers.id"))
    job_id: Mapped[int | None] = mapped_column(ForeignKey("jobs.id"))
    paid_on: Mapped[date] = mapped_column(Date)
    amount_paise: Mapped[int] = mapped_column(Integer)
    mode_id: Mapped[int | None] = mapped_column(ForeignKey("payment_modes.id"))
    note: Mapped[str | None] = mapped_column(Text)
    created_by: Mapped[int] = mapped_column(ForeignKey("users.id"))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    voided_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    void_reason: Mapped[str | None] = mapped_column(Text)
    voided_by: Mapped[int | None] = mapped_column(ForeignKey("users.id"))
    __table_args__ = (CheckConstraint("amount_paise > 0", name="ck_payment_positive"),)


class ScrapSale(Base):
    """Realized scrap revenue (D-1). Voided rows are kept but excluded from totals."""
    __tablename__ = "scrap_sales"
    id: Mapped[int] = mapped_column(primary_key=True)
    sold_on: Mapped[date] = mapped_column(Date)
    weight_kg: Mapped[Decimal] = mapped_column(DecStr)
    amount_paise: Mapped[int] = mapped_column(Integer)
    buyer: Mapped[str | None] = mapped_column(String(120))
    note: Mapped[str | None] = mapped_column(Text)
    created_by: Mapped[int] = mapped_column(ForeignKey("users.id"))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    voided_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    void_reason: Mapped[str | None] = mapped_column(Text)
    voided_by: Mapped[int | None] = mapped_column(ForeignKey("users.id"))
    __table_args__ = (CheckConstraint("amount_paise > 0 and amount_paise % 100 = 0", name="ck_scrap_whole_rupees"),)


class AuditLog(Base):
    __tablename__ = "audit_log"
    id: Mapped[int] = mapped_column(primary_key=True)
    at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    user_id: Mapped[int | None] = mapped_column(ForeignKey("users.id"))
    entity: Mapped[str] = mapped_column(String(32))
    entity_id: Mapped[int] = mapped_column(Integer)
    action: Mapped[str] = mapped_column(String(32))
    before: Mapped[dict | None] = mapped_column(JSON)
    after: Mapped[dict | None] = mapped_column(JSON)
