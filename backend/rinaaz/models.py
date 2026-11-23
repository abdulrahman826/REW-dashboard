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
    # Order lifecycle (spec C.3). 'legacy' = recorded as a billed order before tracking; amount_paise stays 0 until billed.
    status: Mapped[str] = mapped_column(String, server_default="legacy")
    confirmed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    confirmed_by: Mapped[int | None] = mapped_column(ForeignKey("users.id"))
    started_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    completed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    completed_by: Mapped[int | None] = mapped_column(ForeignKey("users.id"))
    cancelled_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    cancelled_by: Mapped[int | None] = mapped_column(ForeignKey("users.id"))
    cancel_reason: Mapped[str | None] = mapped_column(Text)
    estimate_snapshot: Mapped[dict | None] = mapped_column(JSON)       # written once at confirmation
    est_amount_paise: Mapped[int | None] = mapped_column(Integer)
    final_weight_kg: Mapped[Decimal | None] = mapped_column(DecStr)
    final_price_per_kg: Mapped[Decimal | None] = mapped_column(DecStr)
    bill_adjustment_paise: Mapped[int | None] = mapped_column(Integer)
    bill_note: Mapped[str | None] = mapped_column(Text)
    bill_finalized_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    dim_v: Mapped[int] = mapped_column(Integer, server_default="1")    # 1 = legacy size meaning, 2 = Height/Width (D-23)
    __table_args__ = (
        CheckConstraint("status in ('legacy','pending','in_progress','completed','cancelled')", name="ck_job_status"),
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
    reference: Mapped[str | None] = mapped_column(String(80))           # UPI / UTR / cheque / transaction reference
    purpose: Mapped[str] = mapped_column(String(8), server_default="part")   # fixed at insert, informational
    orig_amount_paise: Mapped[int | None] = mapped_column(Integer)      # written once, never changed (C.4)
    orig_job_id: Mapped[int | None] = mapped_column(ForeignKey("jobs.id"))
    orig_source: Mapped[str | None] = mapped_column(String(20))
    __table_args__ = (
        CheckConstraint("amount_paise > 0", name="ck_payment_positive"),
        CheckConstraint("purpose in ('advance','part','final','credit')", name="ck_payment_purpose"),
        CheckConstraint("orig_source in ('insert','audit_backfill','migration_current')", name="ck_payment_orig_source"),
    )


class JobEvent(Base):
    """Append-only history of an order's life (triggers refuse update and delete)."""
    __tablename__ = "job_events"
    id: Mapped[int] = mapped_column(primary_key=True)
    job_id: Mapped[int] = mapped_column(ForeignKey("jobs.id"), index=True)
    at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    user_id: Mapped[int | None] = mapped_column(ForeignKey("users.id"))
    kind: Mapped[str] = mapped_column(String(16))
    from_status: Mapped[str | None] = mapped_column(String(16))
    to_status: Mapped[str | None] = mapped_column(String(16))
    details: Mapped[dict | None] = mapped_column(JSON)
    __table_args__ = (CheckConstraint(
        "kind in ('confirmed','status','bill_changed','spec_change','note','cancelled')", name="ck_job_event_kind"),)


class PaymentAdjustment(Base):
    """Append-only: why a payment's amount or order changed in place (spec C.4). A trigger on `payments` refuses a
    change that has no matching row here."""
    __tablename__ = "payment_adjustments"
    id: Mapped[int] = mapped_column(primary_key=True)
    payment_id: Mapped[int] = mapped_column(ForeignKey("payments.id"), index=True)
    seq: Mapped[int] = mapped_column(Integer)
    kind: Mapped[str] = mapped_column(String(32))
    before_amount_paise: Mapped[int] = mapped_column(Integer)
    before_job_id: Mapped[int | None] = mapped_column(ForeignKey("jobs.id"))
    after_amount_paise: Mapped[int] = mapped_column(Integer)
    after_job_id: Mapped[int | None] = mapped_column(ForeignKey("jobs.id"))
    counterpart_payment_id: Mapped[int | None] = mapped_column(ForeignKey("payments.id"))
    reason: Mapped[str] = mapped_column(Text)
    at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    user_id: Mapped[int | None] = mapped_column(ForeignKey("users.id"))
    audit_id: Mapped[int | None] = mapped_column(ForeignKey("audit_log.id"))
    __table_args__ = (
        UniqueConstraint("payment_id", "seq", name="uq_adjustment_seq"),
        CheckConstraint("kind in ('apply_credit','detach_order_deleted','detach_order_cancelled','trim_overpaid',"
                        "'split_reduce','legacy_from_audit')", name="ck_adjustment_kind"),
    )


class CustomerRefund(Base):
    """A real payout of customer credit: cash out, never revenue (D.2)."""
    __tablename__ = "customer_refunds"
    id: Mapped[int] = mapped_column(primary_key=True)
    customer_id: Mapped[int] = mapped_column(ForeignKey("customers.id"), index=True)
    origin_job_id: Mapped[int | None] = mapped_column(ForeignKey("jobs.id"))
    refunded_on: Mapped[date] = mapped_column(Date)
    amount_paise: Mapped[int] = mapped_column(Integer)
    mode_id: Mapped[int | None] = mapped_column(ForeignKey("payment_modes.id"))
    reference: Mapped[str | None] = mapped_column(String(80))
    reason: Mapped[str] = mapped_column(Text)
    created_by: Mapped[int] = mapped_column(ForeignKey("users.id"))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    voided_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    void_reason: Mapped[str | None] = mapped_column(Text)
    voided_by: Mapped[int | None] = mapped_column(ForeignKey("users.id"))
    __table_args__ = (CheckConstraint("amount_paise > 0", name="ck_refund_positive"),)


class CreditForfeiture(Base):
    """The only way customer money becomes income: an owner decision with a reason (D.2)."""
    __tablename__ = "credit_forfeitures"
    id: Mapped[int] = mapped_column(primary_key=True)
    customer_id: Mapped[int] = mapped_column(ForeignKey("customers.id"), index=True)
    origin_job_id: Mapped[int | None] = mapped_column(ForeignKey("jobs.id"))
    decided_on: Mapped[date] = mapped_column(Date)
    amount_paise: Mapped[int] = mapped_column(Integer)
    reason: Mapped[str] = mapped_column(Text)
    decided_by: Mapped[int] = mapped_column(ForeignKey("users.id"))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    voided_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    void_reason: Mapped[str | None] = mapped_column(Text)
    voided_by: Mapped[int | None] = mapped_column(ForeignKey("users.id"))
    __table_args__ = (CheckConstraint("amount_paise > 0", name="ck_forfeiture_positive"),)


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
