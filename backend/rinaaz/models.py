"""Tables from audit/08_DATABASE_AND_ARCHITECTURE.md (no import tables: owner chose to start fresh)."""
from datetime import date, datetime, timezone
from decimal import Decimal

from sqlalchemy import (JSON, CheckConstraint, Date, DateTime, Float, ForeignKey, Integer, LargeBinary, String, Text,
                        UniqueConstraint)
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
    kind: Mapped[str] = mapped_column(String(20), server_default="sheet metal")
    active: Mapped[bool] = mapped_column(server_default="1")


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
    deleted_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))      # removed by mistake (soft)
    deleted_by: Mapped[int | None] = mapped_column(ForeignKey("users.id"))
    delete_reason: Mapped[str | None] = mapped_column(Text)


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


# ---------------------------------------------------------------- phase 4: suppliers, expenses, workers, drawings
class Voidable:
    """Soft void (owner only, with a reason): the row stays, derived figures ignore it."""
    voided_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    void_reason: Mapped[str | None] = mapped_column(Text)
    voided_by: Mapped[int | None] = mapped_column(ForeignKey("users.id"))


class Supplier(Base):
    __tablename__ = "suppliers"
    id: Mapped[int] = mapped_column(primary_key=True)
    name: Mapped[str] = mapped_column(String(120))
    name_key: Mapped[str] = mapped_column(String(120), unique=True)      # lower-case, single-spaced
    phone: Mapped[str | None] = mapped_column(String(32))
    place: Mapped[str | None] = mapped_column(String(80))
    notes: Mapped[str | None] = mapped_column(Text)
    active: Mapped[bool] = mapped_column(default=True)
    created_by: Mapped[int | None] = mapped_column(ForeignKey("users.id"))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)


class Purchase(Voidable, Base):
    """A supplier's bill (header only until the inventory phase adds lines and stock)."""
    __tablename__ = "purchases"
    id: Mapped[int] = mapped_column(primary_key=True)
    supplier_id: Mapped[int] = mapped_column(ForeignKey("suppliers.id"), index=True)
    invoice_no: Mapped[str] = mapped_column(String(60))
    purchase_date: Mapped[date] = mapped_column(Date)
    received_on: Mapped[date | None] = mapped_column(Date)
    due_date: Mapped[date | None] = mapped_column(Date)
    additional_charges_paise: Mapped[int] = mapped_column(Integer, default=0)
    charges_note: Mapped[str | None] = mapped_column(Text)
    bill_total_paise: Mapped[int] = mapped_column(Integer)
    notes: Mapped[str | None] = mapped_column(Text)
    created_by: Mapped[int] = mapped_column(ForeignKey("users.id"))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    __table_args__ = (CheckConstraint("additional_charges_paise >= 0", name="ck_purchase_charges"),
                      CheckConstraint("bill_total_paise > 0", name="ck_purchase_total"))


class SupplierPayment(Voidable, Base):
    __tablename__ = "supplier_payments"
    id: Mapped[int] = mapped_column(primary_key=True)
    purchase_id: Mapped[int] = mapped_column(ForeignKey("purchases.id"), index=True)
    paid_on: Mapped[date] = mapped_column(Date)
    amount_paise: Mapped[int] = mapped_column(Integer)
    mode_id: Mapped[int | None] = mapped_column(ForeignKey("payment_modes.id"))
    reference: Mapped[str | None] = mapped_column(String(80))
    note: Mapped[str | None] = mapped_column(Text)
    created_by: Mapped[int] = mapped_column(ForeignKey("users.id"))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    __table_args__ = (CheckConstraint("amount_paise > 0", name="ck_supplier_payment_positive"),)


class SupplierAdvance(Voidable, Base):
    """Money paid to a supplier before or without a bill: an asset, never an expense, no stock."""
    __tablename__ = "supplier_advances"
    id: Mapped[int] = mapped_column(primary_key=True)
    supplier_id: Mapped[int] = mapped_column(ForeignKey("suppliers.id"), index=True)
    paid_on: Mapped[date] = mapped_column(Date)
    amount_paise: Mapped[int] = mapped_column(Integer)
    mode_id: Mapped[int | None] = mapped_column(ForeignKey("payment_modes.id"))
    reference: Mapped[str | None] = mapped_column(String(80))
    note: Mapped[str | None] = mapped_column(Text)
    created_by: Mapped[int] = mapped_column(ForeignKey("users.id"))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    __table_args__ = (CheckConstraint("amount_paise > 0", name="ck_supplier_advance_positive"),)


class SupplierAdvanceAllocation(Voidable, Base):
    """Applies part of an advance to a bill. No cash moves."""
    __tablename__ = "supplier_advance_allocations"
    id: Mapped[int] = mapped_column(primary_key=True)
    advance_id: Mapped[int] = mapped_column(ForeignKey("supplier_advances.id"), index=True)
    purchase_id: Mapped[int] = mapped_column(ForeignKey("purchases.id"), index=True)
    amount_paise: Mapped[int] = mapped_column(Integer)
    allocated_on: Mapped[date] = mapped_column(Date)
    note: Mapped[str | None] = mapped_column(Text)
    created_by: Mapped[int] = mapped_column(ForeignKey("users.id"))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    __table_args__ = (CheckConstraint("amount_paise > 0", name="ck_allocation_positive"),)


class ExpenseCategory(Base):
    __tablename__ = "expense_categories"
    id: Mapped[int] = mapped_column(primary_key=True)
    name: Mapped[str] = mapped_column(String(60), unique=True)
    kind: Mapped[str] = mapped_column(String(8))            # 'ordinary' | 'payroll' (reserved headings, never selectable)
    active: Mapped[bool] = mapped_column(default=True)
    sort: Mapped[int] = mapped_column(Integer)
    is_system: Mapped[bool] = mapped_column(default=False)
    __table_args__ = (CheckConstraint("kind in ('ordinary','payroll')", name="ck_category_kind"),)


class Expense(Voidable, Base):
    """An ordinary expense. No worker column and no payroll category (triggers): salary comes from the salary ledger."""
    __tablename__ = "expenses"
    id: Mapped[int] = mapped_column(primary_key=True)
    expense_date: Mapped[date] = mapped_column(Date, index=True)
    category_id: Mapped[int] = mapped_column(ForeignKey("expense_categories.id"), index=True)
    description: Mapped[str] = mapped_column(String(200))
    amount_paise: Mapped[int] = mapped_column(Integer)
    vendor: Mapped[str | None] = mapped_column(String(120))
    supplier_id: Mapped[int | None] = mapped_column(ForeignKey("suppliers.id"))
    due_date: Mapped[date | None] = mapped_column(Date)
    job_id: Mapped[int | None] = mapped_column(ForeignKey("jobs.id"), index=True)   # set = a direct job cost
    recurring_id: Mapped[int | None] = mapped_column(Integer)                        # filled by the recurring phase
    version: Mapped[int] = mapped_column(Integer, default=1)
    created_by: Mapped[int] = mapped_column(ForeignKey("users.id"))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    updated_by: Mapped[int | None] = mapped_column(ForeignKey("users.id"))
    updated_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    __table_args__ = (CheckConstraint("amount_paise > 0", name="ck_expense_positive"),)


class ExpenseRevision(Base):
    """Append-only edit history of an expense (revision 0 is the original entry)."""
    __tablename__ = "expense_revisions"
    id: Mapped[int] = mapped_column(primary_key=True)
    expense_id: Mapped[int] = mapped_column(ForeignKey("expenses.id"), index=True)
    revision_no: Mapped[int] = mapped_column(Integer)
    before: Mapped[dict | None] = mapped_column(JSON)
    after: Mapped[dict] = mapped_column(JSON)
    edited_by: Mapped[int] = mapped_column(ForeignKey("users.id"))
    edited_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    reason: Mapped[str | None] = mapped_column(Text)
    __table_args__ = (UniqueConstraint("expense_id", "revision_no", name="uq_expense_revision"),)


class ExpensePayment(Voidable, Base):
    __tablename__ = "expense_payments"
    id: Mapped[int] = mapped_column(primary_key=True)
    expense_id: Mapped[int] = mapped_column(ForeignKey("expenses.id"), index=True)
    paid_on: Mapped[date] = mapped_column(Date)
    amount_paise: Mapped[int] = mapped_column(Integer)
    mode_id: Mapped[int | None] = mapped_column(ForeignKey("payment_modes.id"))
    reference: Mapped[str | None] = mapped_column(String(80))
    created_by: Mapped[int] = mapped_column(ForeignKey("users.id"))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    __table_args__ = (CheckConstraint("amount_paise > 0", name="ck_expense_payment_positive"),)


class Worker(Base):
    """An employee on the payroll (not a login)."""
    __tablename__ = "workers"
    id: Mapped[int] = mapped_column(primary_key=True)
    name: Mapped[str] = mapped_column(String(120))
    phone: Mapped[str | None] = mapped_column(String(32))
    joined_on: Mapped[date] = mapped_column(Date)
    left_on: Mapped[date | None] = mapped_column(Date)
    active: Mapped[bool] = mapped_column(default=True)
    user_id: Mapped[int | None] = mapped_column(ForeignKey("users.id"))
    created_by: Mapped[int] = mapped_column(ForeignKey("users.id"))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)


class SalaryHistory(Base):
    """Append-only: a raise adds a row; old rows are never edited."""
    __tablename__ = "salary_history"
    id: Mapped[int] = mapped_column(primary_key=True)
    worker_id: Mapped[int] = mapped_column(ForeignKey("workers.id"), index=True)
    effective_from: Mapped[date] = mapped_column(Date)
    monthly_paise: Mapped[int] = mapped_column(Integer)
    set_by: Mapped[int] = mapped_column(ForeignKey("users.id"))
    set_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    __table_args__ = (UniqueConstraint("worker_id", "effective_from", name="uq_salary_history"),
                      CheckConstraint("monthly_paise >= 0", name="ck_salary_history_amount"))


class SalaryPeriod(Base):
    __tablename__ = "salary_periods"
    id: Mapped[int] = mapped_column(primary_key=True)
    worker_id: Mapped[int] = mapped_column(ForeignKey("workers.id"), index=True)
    period: Mapped[str] = mapped_column(String(7))          # 'YYYY-MM'
    base_paise: Mapped[int] = mapped_column(Integer)        # the salary when this period was generated, frozen
    status: Mapped[str] = mapped_column(String(8), default="open")
    created_by: Mapped[int] = mapped_column(ForeignKey("users.id"))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    closed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    closed_by: Mapped[int | None] = mapped_column(ForeignKey("users.id"))
    __table_args__ = (UniqueConstraint("worker_id", "period", name="uq_salary_period"),
                      CheckConstraint("base_paise >= 0", name="ck_salary_period_base"),
                      CheckConstraint("status in ('open','closed')", name="ck_salary_period_status"))


class SalaryAdjustment(Voidable, Base):
    """Bonuses and incentives are adjustments of a period, never ordinary expenses."""
    __tablename__ = "salary_adjustments"
    id: Mapped[int] = mapped_column(primary_key=True)
    period_id: Mapped[int] = mapped_column(ForeignKey("salary_periods.id"), index=True)
    kind: Mapped[str] = mapped_column(String(10))
    amount_paise: Mapped[int] = mapped_column(Integer)
    reason: Mapped[str] = mapped_column(Text)
    created_by: Mapped[int] = mapped_column(ForeignKey("users.id"))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    __table_args__ = (CheckConstraint("kind in ('bonus','incentive','deduction')", name="ck_salary_adjustment_kind"),
                      CheckConstraint("amount_paise > 0", name="ck_salary_adjustment_positive"))


class WorkerAdvance(Voidable, Base):
    """Cash given to a worker ahead of salary: a receivable until recovered, never an expense."""
    __tablename__ = "worker_advances"
    id: Mapped[int] = mapped_column(primary_key=True)
    worker_id: Mapped[int] = mapped_column(ForeignKey("workers.id"), index=True)
    given_on: Mapped[date] = mapped_column(Date)
    amount_paise: Mapped[int] = mapped_column(Integer)
    mode_id: Mapped[int | None] = mapped_column(ForeignKey("payment_modes.id"))
    reference: Mapped[str | None] = mapped_column(String(80))
    note: Mapped[str | None] = mapped_column(Text)
    created_by: Mapped[int] = mapped_column(ForeignKey("users.id"))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    __table_args__ = (CheckConstraint("amount_paise > 0", name="ck_worker_advance_positive"),)


class AdvanceRecovery(Voidable, Base):
    """Worker-level, so an advance that is not fully recovered carries forward to the next period by itself."""
    __tablename__ = "advance_recoveries"
    id: Mapped[int] = mapped_column(primary_key=True)
    worker_id: Mapped[int] = mapped_column(ForeignKey("workers.id"), index=True)
    period_id: Mapped[int] = mapped_column(ForeignKey("salary_periods.id"), index=True)
    amount_paise: Mapped[int] = mapped_column(Integer)
    note: Mapped[str | None] = mapped_column(Text)
    created_by: Mapped[int] = mapped_column(ForeignKey("users.id"))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    __table_args__ = (CheckConstraint("amount_paise > 0", name="ck_recovery_positive"),)


class SalaryPayment(Voidable, Base):
    """Settles a period's liability: cash out, never an expense."""
    __tablename__ = "salary_payments"
    id: Mapped[int] = mapped_column(primary_key=True)
    period_id: Mapped[int] = mapped_column(ForeignKey("salary_periods.id"), index=True)
    paid_on: Mapped[date] = mapped_column(Date)
    amount_paise: Mapped[int] = mapped_column(Integer)
    mode_id: Mapped[int | None] = mapped_column(ForeignKey("payment_modes.id"))
    reference: Mapped[str | None] = mapped_column(String(80))
    created_by: Mapped[int] = mapped_column(ForeignKey("users.id"))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    __table_args__ = (CheckConstraint("amount_paise > 0", name="ck_salary_payment_positive"),)


class OwnerDrawing(Voidable, Base):
    """What the owner takes out. Never an expense; shown below operating profit."""
    __tablename__ = "owner_drawings"
    id: Mapped[int] = mapped_column(primary_key=True)
    drawn_on: Mapped[date] = mapped_column(Date)
    amount_paise: Mapped[int] = mapped_column(Integer)
    mode_id: Mapped[int | None] = mapped_column(ForeignKey("payment_modes.id"))
    note: Mapped[str | None] = mapped_column(Text)
    created_by: Mapped[int] = mapped_column(ForeignKey("users.id"))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    __table_args__ = (CheckConstraint("amount_paise > 0", name="ck_drawing_positive"),)


# ---------------------------------------------------------------- phase 5: inventory
class MaterialDensityHistory(Base):
    """A trail only (append-only): every calculation stores its own density copy."""
    __tablename__ = "material_density_history"
    id: Mapped[int] = mapped_column(primary_key=True)
    material_id: Mapped[int] = mapped_column(ForeignKey("materials.id"), index=True)
    density: Mapped[Decimal] = mapped_column(DecStr)
    effective_from: Mapped[date] = mapped_column(Date)
    changed_by: Mapped[int | None] = mapped_column(ForeignKey("users.id"))
    changed_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)


class InventoryItem(Base):
    """One kind of stock: material + thickness + size + sheet/offcut. Identical regular items share a row; every irregular
    offcut is its own item (a partial unique index), so unrelated shapes are never averaged together."""
    __tablename__ = "inventory_items"
    id: Mapped[int] = mapped_column(primary_key=True)
    material_id: Mapped[int] = mapped_column(ForeignKey("materials.id"), index=True)
    thickness_mm: Mapped[Decimal] = mapped_column(DecStr)
    length_in: Mapped[Decimal] = mapped_column(DecStr)
    width_in: Mapped[Decimal] = mapped_column(DecStr)
    kind: Mapped[str] = mapped_column(String(8), default="sheet")
    label: Mapped[str] = mapped_column(String(160))
    min_stock_qty: Mapped[int | None] = mapped_column(Integer)
    irregular: Mapped[bool] = mapped_column(default=False)
    active: Mapped[bool] = mapped_column(default=True)
    created_by: Mapped[int | None] = mapped_column(ForeignKey("users.id"))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    __table_args__ = (CheckConstraint("kind in ('sheet','offcut')", name="ck_item_kind"),
                      CheckConstraint("min_stock_qty IS NULL OR min_stock_qty >= 0", name="ck_item_min"))


class PurchaseLine(Base):
    """A line of a supplier bill: the supplier's own billing method stays visible; landed cost includes shared charges."""
    __tablename__ = "purchase_lines"
    id: Mapped[int] = mapped_column(primary_key=True)
    purchase_id: Mapped[int] = mapped_column(ForeignKey("purchases.id"), index=True)
    item_id: Mapped[int] = mapped_column(ForeignKey("inventory_items.id"), index=True)
    billing_unit: Mapped[str] = mapped_column(String(5))
    billed_qty: Mapped[Decimal] = mapped_column(DecStr)
    unit_price: Mapped[Decimal] = mapped_column(DecStr)
    line_amount_paise: Mapped[int] = mapped_column(Integer)
    received_sheets: Mapped[int] = mapped_column(Integer)
    weight_calc_kg: Mapped[Decimal] = mapped_column(DecStr)
    density_used: Mapped[Decimal] = mapped_column(DecStr)
    weight_measured_kg: Mapped[Decimal | None] = mapped_column(DecStr)
    weight_basis: Mapped[str] = mapped_column(String(10))
    allocated_charges_paise: Mapped[int] = mapped_column(Integer)
    landed_cost_paise: Mapped[int] = mapped_column(Integer)
    cost_per_sheet_paise: Mapped[int] = mapped_column(Integer)
    created_by: Mapped[int] = mapped_column(ForeignKey("users.id"))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    __table_args__ = (CheckConstraint("billing_unit in ('kg','sheet')", name="ck_line_unit"),
                      CheckConstraint("line_amount_paise > 0", name="ck_line_amount"),
                      CheckConstraint("received_sheets > 0", name="ck_line_received"),
                      CheckConstraint("weight_basis in ('calculated','measured')", name="ck_line_basis"),
                      CheckConstraint("allocated_charges_paise >= 0", name="ck_line_charges"),
                      CheckConstraint("landed_cost_paise > 0", name="ck_line_landed"))


class OpeningStockSession(Base):
    __tablename__ = "opening_stock_sessions"
    id: Mapped[int] = mapped_column(primary_key=True)
    count_date: Mapped[date] = mapped_column(Date)
    status: Mapped[str] = mapped_column(String(9), default="draft")
    note: Mapped[str | None] = mapped_column(Text)
    counted_by: Mapped[int] = mapped_column(ForeignKey("users.id"))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    finalized_by: Mapped[int | None] = mapped_column(ForeignKey("users.id"))
    finalized_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    __table_args__ = (CheckConstraint("status in ('draft','finalized')", name="ck_opening_status"),)


class OpeningStockLine(Base):
    __tablename__ = "opening_stock_lines"
    id: Mapped[int] = mapped_column(primary_key=True)
    session_id: Mapped[int] = mapped_column(ForeignKey("opening_stock_sessions.id"), index=True)
    item_id: Mapped[int] = mapped_column(ForeignKey("inventory_items.id"), index=True)
    qty: Mapped[int] = mapped_column(Integer)
    unit_cost_paise: Mapped[int | None] = mapped_column(Integer)     # None = unpriced (a cost the owner has not supplied yet)
    weight_kg: Mapped[Decimal | None] = mapped_column(DecStr)
    note: Mapped[str | None] = mapped_column(Text)
    __table_args__ = (UniqueConstraint("session_id", "item_id", name="uq_opening_line"),
                      CheckConstraint("qty > 0", name="ck_opening_qty"),
                      CheckConstraint("unit_cost_paise IS NULL OR unit_cost_paise >= 0", name="ck_opening_cost"))


class StockCount(Base):
    __tablename__ = "stock_counts"
    id: Mapped[int] = mapped_column(primary_key=True)
    count_date: Mapped[date] = mapped_column(Date)
    note: Mapped[str | None] = mapped_column(Text)
    created_by: Mapped[int] = mapped_column(ForeignKey("users.id"))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)


class StockCountLine(Base):
    __tablename__ = "stock_count_lines"
    id: Mapped[int] = mapped_column(primary_key=True)
    count_id: Mapped[int] = mapped_column(ForeignKey("stock_counts.id"), index=True)
    item_id: Mapped[int] = mapped_column(ForeignKey("inventory_items.id"), index=True)
    expected_qty: Mapped[int] = mapped_column(Integer)
    counted_qty: Mapped[int] = mapped_column(Integer)
    variance_qty: Mapped[int] = mapped_column(Integer)
    reason: Mapped[str | None] = mapped_column(Text)
    __table_args__ = (UniqueConstraint("count_id", "item_id", name="uq_count_line"),
                      CheckConstraint("counted_qty >= 0", name="ck_count_qty"))


class StockMovement(Base):
    """The append-only stock ledger. Stock on hand and its value are sums of this table, never stored."""
    __tablename__ = "stock_movements"
    id: Mapped[int] = mapped_column(primary_key=True)
    item_id: Mapped[int] = mapped_column(ForeignKey("inventory_items.id"), index=True)
    moved_on: Mapped[date] = mapped_column(Date, index=True)
    type: Mapped[str] = mapped_column(String(20))
    qty: Mapped[int] = mapped_column(Integer)                    # signed: + in, - out
    unit_cost_paise: Mapped[int | None] = mapped_column(Integer)
    total_cost_paise: Mapped[int | None] = mapped_column(Integer)   # signed like qty; None when unpriced
    cost_status: Mapped[str] = mapped_column(String(8))
    ref_purchase_line_id: Mapped[int | None] = mapped_column(ForeignKey("purchase_lines.id"))
    ref_job_id: Mapped[int | None] = mapped_column(ForeignKey("jobs.id"), index=True)
    ref_session_id: Mapped[int | None] = mapped_column(ForeignKey("opening_stock_sessions.id"))
    ref_count_id: Mapped[int | None] = mapped_column(ForeignKey("stock_counts.id"))
    ref_shortage_id: Mapped[int | None] = mapped_column(Integer)
    unit_cost_basis: Mapped[str | None] = mapped_column(String(15))
    reason: Mapped[str | None] = mapped_column(Text)
    created_by: Mapped[int] = mapped_column(ForeignKey("users.id"))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    __table_args__ = (
        CheckConstraint("qty <> 0", name="ck_movement_qty"),
        CheckConstraint("type in ('opening','purchase','purchase_reversal','issue','offcut_in','adjust_plus',"
                        "'adjust_minus','damage_job','damage_general','count_correction','return_unused',"
                        "'reclass_out','reclass_in')", name="ck_movement_type"),
        CheckConstraint("cost_status in ('priced','unpriced')", name="ck_movement_status"),
        CheckConstraint("(cost_status = 'priced') = (total_cost_paise IS NOT NULL)", name="ck_movement_priced"),
        CheckConstraint("total_cost_paise IS NULL OR (qty > 0) = (total_cost_paise >= 0) OR total_cost_paise = 0",
                        name="ck_movement_sign"),
    )


# ---------------------------------------------------------------- phase 6: job material, shortages, offcuts, scrap
class StockShortage(Base):
    """Immutable: a worker issued more than the recorded stock. The shortage never touches the ledger and has no cost."""
    __tablename__ = "stock_shortages"
    id: Mapped[int] = mapped_column(primary_key=True)
    item_id: Mapped[int] = mapped_column(ForeignKey("inventory_items.id"), index=True)
    job_id: Mapped[int] = mapped_column(ForeignKey("jobs.id"), index=True)
    issued_on: Mapped[date] = mapped_column(Date)
    attempted_qty: Mapped[int] = mapped_column(Integer)
    covered_qty: Mapped[int] = mapped_column(Integer)
    shortage_qty: Mapped[int] = mapped_column(Integer)
    note: Mapped[str | None] = mapped_column(Text)
    recorded_by: Mapped[int] = mapped_column(ForeignKey("users.id"))
    recorded_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    __table_args__ = (CheckConstraint("attempted_qty > 0", name="ck_shortage_attempted"),
                      CheckConstraint("covered_qty >= 0", name="ck_shortage_covered"),
                      CheckConstraint("shortage_qty > 0", name="ck_shortage_qty"),
                      CheckConstraint("attempted_qty = covered_qty + shortage_qty", name="ck_shortage_sum"))


class StockShortageResolution(Base):
    """Append-only, owner only. A mistaken resolution is undone by a `reversal` row, never edited."""
    __tablename__ = "stock_shortage_resolutions"
    id: Mapped[int] = mapped_column(primary_key=True)
    shortage_id: Mapped[int] = mapped_column(ForeignKey("stock_shortages.id"), index=True)
    action: Mapped[str] = mapped_column(String(16))
    qty: Mapped[int] = mapped_column(Integer)
    unit_cost_paise: Mapped[int | None] = mapped_column(Integer)
    valuation_basis: Mapped[str | None] = mapped_column(Text)
    reason: Mapped[str] = mapped_column(Text)
    resulting_movement_ids: Mapped[list | None] = mapped_column(JSON)
    reverses_resolution_id: Mapped[int | None] = mapped_column(ForeignKey("stock_shortage_resolutions.id"))
    resolved_by: Mapped[int] = mapped_column(ForeignKey("users.id"))
    resolved_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    __table_args__ = (CheckConstraint("action in ('stock_found','owner_valuation','no_cost_material','entry_error','reversal')",
                                      name="ck_resolution_action"),
                      CheckConstraint("qty > 0", name="ck_resolution_qty"),
                      CheckConstraint("unit_cost_paise IS NULL OR unit_cost_paise >= 0", name="ck_resolution_cost"))


class JobMaterialCloseout(Base):
    """One per job. Recalculated while provisional; frozen once final (trigger)."""
    __tablename__ = "job_material_closeouts"
    id: Mapped[int] = mapped_column(primary_key=True)
    job_id: Mapped[int] = mapped_column(ForeignKey("jobs.id"), unique=True)
    issued_weight_kg: Mapped[Decimal] = mapped_column(DecStr)
    finished_weight_kg: Mapped[Decimal] = mapped_column(DecStr)
    offcut_weight_kg: Mapped[Decimal] = mapped_column(DecStr)
    scrap_weight_kg: Mapped[Decimal] = mapped_column(DecStr)
    unaccounted_kg: Mapped[Decimal] = mapped_column(DecStr)
    issued_cost_paise: Mapped[int] = mapped_column(Integer)
    offcut_value_paise: Mapped[int] = mapped_column(Integer)
    material_cost_paise: Mapped[int] = mapped_column(Integer)
    unvalued_qty: Mapped[int] = mapped_column(Integer)
    status: Mapped[str] = mapped_column(String(11))
    provisional_reasons: Mapped[list | None] = mapped_column(JSON)
    needs_review: Mapped[bool] = mapped_column(default=False)
    closed_by: Mapped[int] = mapped_column(ForeignKey("users.id"))
    closed_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    __table_args__ = (CheckConstraint("status in ('provisional','final')", name="ck_closeout_status"),)


class OffcutRecord(Base):
    """A reusable leftover recorded at closeout. Never edited: later weighing is an OffcutValuationEvent."""
    __tablename__ = "offcut_records"
    id: Mapped[int] = mapped_column(primary_key=True)
    item_id: Mapped[int] = mapped_column(ForeignKey("inventory_items.id"), index=True)
    offcut_movement_id: Mapped[int] = mapped_column(ForeignKey("stock_movements.id"))
    origin_job_id: Mapped[int] = mapped_column(ForeignKey("jobs.id"), index=True)
    origin_closeout_id: Mapped[int | None] = mapped_column(ForeignKey("job_material_closeouts.id"))
    origin_item_id: Mapped[int] = mapped_column(ForeignKey("inventory_items.id"))
    length_in: Mapped[Decimal] = mapped_column(DecStr)
    width_in: Mapped[Decimal] = mapped_column(DecStr)
    irregular: Mapped[bool] = mapped_column(default=False)
    weight_calc_kg: Mapped[Decimal | None] = mapped_column(DecStr)
    density_used: Mapped[Decimal] = mapped_column(DecStr)
    weight_measured_kg: Mapped[Decimal | None] = mapped_column(DecStr)
    weight_basis: Mapped[str] = mapped_column(String(10))
    measurement_note: Mapped[str | None] = mapped_column(Text)
    issued_cost_paise: Mapped[int] = mapped_column(Integer)
    issued_weight_kg: Mapped[Decimal] = mapped_column(DecStr)
    allocation_basis: Mapped[str] = mapped_column(String(12), default="weight_share")
    allocated_cost_paise: Mapped[int] = mapped_column(Integer)
    valuation_status: Mapped[str] = mapped_column(String(11))
    provisional_reason: Mapped[str | None] = mapped_column(Text)
    recorded_by: Mapped[int] = mapped_column(ForeignKey("users.id"))
    recorded_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    __table_args__ = (CheckConstraint("weight_basis in ('calculated','measured')", name="ck_offcut_basis"),
                      CheckConstraint("allocation_basis in ('weight_share')", name="ck_offcut_allocation"),
                      CheckConstraint("allocated_cost_paise >= 0", name="ck_offcut_cost"),
                      CheckConstraint("valuation_status in ('final','provisional')", name="ck_offcut_status"))


class OffcutValuationEvent(Base):
    """Append-only: the owner's weighing of a provisional offcut. Item value = movements + these deltas."""
    __tablename__ = "offcut_valuation_events"
    id: Mapped[int] = mapped_column(primary_key=True)
    offcut_id: Mapped[int] = mapped_column(ForeignKey("offcut_records.id"), index=True)
    item_id: Mapped[int] = mapped_column(ForeignKey("inventory_items.id"), index=True)
    old_weight_kg: Mapped[Decimal | None] = mapped_column(DecStr)
    new_weight_kg: Mapped[Decimal] = mapped_column(DecStr)
    old_value_paise: Mapped[int] = mapped_column(Integer)
    new_value_paise: Mapped[int] = mapped_column(Integer)
    delta_paise: Mapped[int] = mapped_column(Integer)
    reason: Mapped[str] = mapped_column(Text)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id"))
    at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)


class ScrapMovement(Base):
    """Scrap has no book value; selling it (scrap_sales) is the only income."""
    __tablename__ = "scrap_movements"
    id: Mapped[int] = mapped_column(primary_key=True)
    moved_on: Mapped[date] = mapped_column(Date)
    kg: Mapped[Decimal] = mapped_column(DecStr)
    source: Mapped[str] = mapped_column(String(11))
    job_id: Mapped[int | None] = mapped_column(ForeignKey("jobs.id"), index=True)
    created_by: Mapped[int] = mapped_column(ForeignKey("users.id"))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    __table_args__ = (CheckConstraint("source in ('job_closeout','general','reclass')", name="ck_scrap_source"),)


class LeftoverClassification(Base):
    """Append-only: who decided a leftover is an offcut or scrap, and every later correction (owner only)."""
    __tablename__ = "leftover_classifications"
    id: Mapped[int] = mapped_column(primary_key=True)
    closeout_id: Mapped[int] = mapped_column(ForeignKey("job_material_closeouts.id"), index=True)
    job_id: Mapped[int] = mapped_column(ForeignKey("jobs.id"))
    offcut_record_id: Mapped[int | None] = mapped_column(ForeignKey("offcut_records.id"))
    scrap_movement_id: Mapped[int | None] = mapped_column(ForeignKey("scrap_movements.id"))
    kind_before: Mapped[str | None] = mapped_column(String(6))
    kind_after: Mapped[str] = mapped_column(String(6))
    weight_kg: Mapped[Decimal] = mapped_column(DecStr)
    initial: Mapped[bool] = mapped_column(default=True)
    reason: Mapped[str | None] = mapped_column(Text)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id"))
    role_at_time: Mapped[str] = mapped_column(String(16))
    at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    __table_args__ = (CheckConstraint("kind_after in ('offcut','scrap')", name="ck_classification_kind"),)


# ---------------------------------------------------------------- phase 8: attachments and recurring expenses
class Attachment(Base):
    """A receipt or bill scan (pdf / jpg / png, at most 3 MB), stored inside the database so the backup covers it."""
    __tablename__ = "attachments"
    id: Mapped[int] = mapped_column(primary_key=True)
    entity: Mapped[str] = mapped_column(String(8))                       # 'expense' | 'purchase'
    entity_id: Mapped[int] = mapped_column(Integer, index=True)
    filename: Mapped[str] = mapped_column(String(120))
    mime: Mapped[str] = mapped_column(String(20))
    sha256: Mapped[str] = mapped_column(String(64))
    size_bytes: Mapped[int] = mapped_column(Integer)
    data: Mapped[bytes] = mapped_column(LargeBinary)
    created_by: Mapped[int] = mapped_column(ForeignKey("users.id"))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    voided_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    void_reason: Mapped[str | None] = mapped_column(Text)
    voided_by: Mapped[int | None] = mapped_column(ForeignKey("users.id"))
    __table_args__ = (CheckConstraint("entity in ('expense','purchase')", name="ck_attachment_entity"),
                      CheckConstraint("mime in ('application/pdf','image/jpeg','image/png')", name="ck_attachment_mime"),
                      CheckConstraint("size_bytes > 0 AND size_bytes <= 3145728", name="ck_attachment_size"))


class RecurringExpense(Base):
    """A template: an ordinary expense that repeats monthly. Entries exist only after the owner presses the button."""
    __tablename__ = "recurring_expenses"
    id: Mapped[int] = mapped_column(primary_key=True)
    category_id: Mapped[int] = mapped_column(ForeignKey("expense_categories.id"))
    description: Mapped[str] = mapped_column(String(200))
    amount_paise: Mapped[int] = mapped_column(Integer)
    day_of_month: Mapped[int] = mapped_column(Integer)
    active: Mapped[bool] = mapped_column(default=True)
    created_by: Mapped[int] = mapped_column(ForeignKey("users.id"))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    __table_args__ = (CheckConstraint("amount_paise > 0", name="ck_recurring_amount"),
                      CheckConstraint("day_of_month BETWEEN 1 AND 28", name="ck_recurring_day"))
