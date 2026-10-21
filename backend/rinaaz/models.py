"""Tables from audit/08_DATABASE_AND_ARCHITECTURE.md (no import tables: owner chose to start fresh)."""
from datetime import date, datetime, timezone
from decimal import Decimal

from sqlalchemy import JSON, CheckConstraint, Date, DateTime, ForeignKey, Integer, String, Text, UniqueConstraint
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column

from rinaaz.db import DecStr


def utcnow() -> datetime:
    return datetime.now(timezone.utc)


class Base(DeclarativeBase):
    pass


class User(Base):
    __tablename__ = "users"
    id: Mapped[int] = mapped_column(primary_key=True)
    username: Mapped[str] = mapped_column(String(64), unique=True)
    password_hash: Mapped[str] = mapped_column(String(200))
    role: Mapped[str] = mapped_column(String(16))  # 'owner' | 'assistant'
    active: Mapped[bool] = mapped_column(default=True)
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


class Estimate(Base):
    __tablename__ = "estimates"
    id: Mapped[int] = mapped_column(primary_key=True)
    customer_id: Mapped[int | None] = mapped_column(ForeignKey("customers.id"))
    created_by: Mapped[int] = mapped_column(ForeignKey("users.id"))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    inputs: Mapped[dict] = mapped_column(JSON)   # decimals stored as strings
    results: Mapped[dict] = mapped_column(JSON)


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
    __table_args__ = (CheckConstraint("amount_paise > 0", name="ck_payment_positive"),)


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
