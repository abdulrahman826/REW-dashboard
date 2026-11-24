"""Helpers shared by the phase 4 ledgers (suppliers, expenses, workers, drawings). Callers own the transaction; every
write is audited. Money enters as rupees with at most two decimals and is stored as integer paise."""
from datetime import date, datetime, timezone
from decimal import Decimal

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from rinaaz import services as svc
from rinaaz.models import PaymentMode, User
from rinaaz.payments import _write_lock          # noqa: F401  (re-exported: one lock for every money write)

VOID_FIELDS = ["voided_at", "void_reason"]
MAX_PAISE = 100_000_000 * 100


def paise(amount_rupees) -> int:
    """Rupees (int, Decimal or numeric string, at most two decimals) -> paise, exactly. Must be positive and sane."""
    if isinstance(amount_rupees, bool) or amount_rupees is None:
        raise ValueError("amount is required")
    value = Decimal(str(amount_rupees)) * 100
    if not value.is_finite() or value != value.to_integral_value():
        raise ValueError("amount can have at most two decimal places")
    out = int(value)
    if out <= 0:
        raise ValueError("amount must be greater than 0")
    if out > MAX_PAISE:
        raise ValueError("amount is too large")
    return out


def reason_text(reason) -> str:
    reason = (reason or "").strip()
    if not reason:
        raise ValueError("a reason is required")
    return reason


def clean(text, limit: int | None = None) -> str | None:
    """Trimmed text or None when blank."""
    out = (text or "").strip() or None
    if out and limit and len(out) > limit:
        raise ValueError(f"text is longer than {limit} characters")
    return out


def check_mode(s: Session, mode_id: int | None) -> None:
    if mode_id is None:
        return
    mode = s.get(PaymentMode, mode_id)
    if mode is None or not mode.active:
        raise ValueError("choose an active payment mode")


def void_row(s: Session, user: User, entity: str, row, reason, fields: list[str]) -> None:
    """Soft void with a reason (the caller has already checked the owner and any dependants)."""
    reason = reason_text(reason)
    if row.voided_at is not None:
        raise ValueError("already voided")
    before = svc.snapshot(row, [*fields, *VOID_FIELDS])
    row.voided_at, row.void_reason, row.voided_by = datetime.now(timezone.utc), reason, user.id
    s.flush()
    svc.audit(s, user, entity, row.id, "void", before=before, after=svc.snapshot(row, [*fields, *VOID_FIELDS]))


def live_sum(s: Session, column, *where) -> int:
    """Sum of a paise column over rows that are not voided (pass the model's voided_at filter in `where`)."""
    return s.scalar(select(func.coalesce(func.sum(column), 0)).where(*where)) or 0


def sums_by(s: Session, key_col, amount_col, voided_col, keys) -> dict[int, int]:
    """{key: live sum} for many keys in one query."""
    if not keys:
        return {}
    rows = s.execute(select(key_col, func.sum(amount_col)).where(key_col.in_(list(keys)), voided_col.is_(None))
                     .group_by(key_col)).all()
    return {k: v for k, v in rows}


def get_or_404(s: Session, model, row_id: int, label: str):
    row = s.get(model, row_id)
    if row is None:
        raise svc.NotFound(f"{label} {row_id}")
    return row


def check_date(value: date | None, label: str) -> date | None:
    if value is not None and not date(2000, 1, 1) <= value <= date(2100, 12, 31):
        raise ValueError(f"{label} is out of range")
    return value
