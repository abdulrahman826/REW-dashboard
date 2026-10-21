"""Scrap sales (D-1): the only way scrap becomes revenue. Callers own the transaction; every write is audited.
A sale is whole rupees (stored as paise, a multiple of 100) for a positive weight. Voiding is soft and needs a reason."""
from datetime import date, datetime, timezone
from decimal import Decimal

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from rinaaz import calc
from rinaaz.models import ScrapSale, User
from rinaaz.payments import _write_lock
from rinaaz import services as svc

SCRAP_FIELDS = ["sold_on", "weight_kg", "amount_paise", "buyer", "note", "voided_at", "void_reason"]
LIVE = ScrapSale.voided_at.is_(None)


def record_sale(s: Session, user: User, *, sold_on: date, weight_kg, amount_rupees: int, buyer: str | None = None,
                note: str | None = None) -> ScrapSale:
    weight = calc.d(weight_kg)
    if not weight.is_finite() or weight <= 0:
        raise ValueError("weight must be greater than 0")
    svc._require_int_amount(amount_rupees)
    if amount_rupees < 1:
        raise ValueError("amount must be at least 1 rupee")
    _write_lock(s)
    sale = ScrapSale(sold_on=sold_on, weight_kg=weight, amount_paise=amount_rupees * 100,
                     buyer=(buyer or "").strip() or None, note=(note or "").strip() or None, created_by=user.id)
    s.add(sale)
    s.flush()
    svc.audit(s, user, "scrap_sale", sale.id, "create", after=svc.snapshot(sale, SCRAP_FIELDS))
    return sale


def void_sale(s: Session, user: User, sale_id: int, reason: str) -> ScrapSale:
    reason = (reason or "").strip()
    if not reason:
        raise ValueError("a reason is required")
    _write_lock(s)
    sale = s.get(ScrapSale, sale_id)
    if sale is None:
        raise svc.NotFound(f"scrap sale {sale_id}")
    if sale.voided_at is not None:
        raise ValueError("scrap sale is already voided")
    before = svc.snapshot(sale, SCRAP_FIELDS)
    sale.voided_at, sale.void_reason, sale.voided_by = datetime.now(timezone.utc), reason, user.id
    svc.audit(s, user, "scrap_sale", sale.id, "void", before=before, after=svc.snapshot(sale, SCRAP_FIELDS))
    return sale


def list_sales(s: Session, *, start: date | None = None, end: date | None = None, include_voided: bool = False,
               limit: int = 50, offset: int = 0) -> tuple[list[ScrapSale], int, Decimal, int]:
    """Newest first (sold_on, then id); start <= sold_on < end. Returns (page, total rows, kg, paise). The two sums
    cover every listed row of the range, not just the page, and never include voided sales."""
    where = []
    if start is not None:
        where.append(ScrapSale.sold_on >= start)
    if end is not None:
        where.append(ScrapSale.sold_on < end)
    if not include_voided:
        where.append(LIVE)
    total = s.scalar(select(func.count()).select_from(ScrapSale).where(*where))
    page = s.scalars(select(ScrapSale).where(*where).order_by(ScrapSale.sold_on.desc(), ScrapSale.id.desc())
                     .limit(limit).offset(offset)).all()
    kg, paise = sold_totals(s, start, end)
    return list(page), total, kg, paise


def sold_totals(s: Session, start: date | None = None, end: date | None = None) -> tuple[Decimal, int]:
    """(kg, paise) of non-voided sales with start <= sold_on < end (all time when a bound is None)."""
    where = [LIVE]
    if start is not None:
        where.append(ScrapSale.sold_on >= start)
    if end is not None:
        where.append(ScrapSale.sold_on < end)
    rows = s.execute(select(ScrapSale.weight_kg, ScrapSale.amount_paise).where(*where)).all()   # kg is text: sum here
    return sum((w for w, _ in rows), Decimal(0)), sum(a for _, a in rows)
