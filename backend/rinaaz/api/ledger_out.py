"""Response shaping for the phase 4 ledgers. A worker's expense responses carry entry fields only: no totals, no supplier."""
from datetime import date

from sqlalchemy import select
from sqlalchemy.orm import Session

from rinaaz import expenses as ex
from rinaaz.api.serializers import utc
from rinaaz.models import ExpenseCategory, Job, PaymentMode, User


def mode_map(s: Session) -> dict[int, str]:
    return {m.id: m.name for m in s.scalars(select(PaymentMode))}


def user_map(s: Session, ids) -> dict[int, str]:
    ids = {i for i in ids if i}
    return {u.id: u.username for u in s.scalars(select(User).where(User.id.in_(ids)))} if ids else {}


def row_out(row, modes: dict[int, str], date_field: str, **extra) -> dict:
    """A cash-event row (payment, advance, drawing, recovery ...): the same keys everywhere."""
    mode_id = getattr(row, "mode_id", None)
    out = {"id": row.id, "date": getattr(row, date_field, None), "amount_paise": row.amount_paise, "mode_id": mode_id,
           "mode": modes.get(mode_id), "reference": getattr(row, "reference", None), "note": getattr(row, "note", None),
           "voided": row.voided_at is not None, "void_reason": row.void_reason, "created_at": utc(row.created_at)}
    out.update(extra)
    return out


def supplier_out(sup, bal: dict | None = None) -> dict:
    return {"id": sup.id, "name": sup.name, "phone": sup.phone, "place": sup.place, "notes": sup.notes,
            "active": sup.active, **(bal or {})}


def bill_out(b, fig: dict, supplier: str | None = None) -> dict:
    return {"id": b.id, "supplier_id": b.supplier_id, "supplier": supplier, "invoice_no": b.invoice_no,
            "purchase_date": b.purchase_date, "received_on": b.received_on, "due_date": b.due_date,
            "additional_charges_paise": b.additional_charges_paise, "charges_note": b.charges_note,
            "bill_total_paise": b.bill_total_paise, "notes": b.notes, "voided": b.voided_at is not None,
            "void_reason": b.void_reason, "created_at": utc(b.created_at), **fig}


def category_out(c: ExpenseCategory, used: int | None = None) -> dict:
    out = {"id": c.id, "name": c.name}
    if used is not None:                                            # owner view
        out.update(kind=c.kind, active=c.active, is_system=c.is_system, entries=used)
    return out


def expense_out(s: Session, e, *, owner: bool, paid: int = 0, today=None, categories=None, users=None) -> dict:
    today = today or date.today()
    categories = categories if categories is not None else {c.id: c.name for c in s.scalars(select(ExpenseCategory))}
    users = users if users is not None else user_map(s, [e.created_by, e.updated_by])
    out = {"id": e.id, "expense_date": e.expense_date, "category_id": e.category_id, "category": categories.get(e.category_id),
           "description": e.description, "amount_paise": e.amount_paise, "vendor": e.vendor, "due_date": e.due_date,
           "job_id": e.job_id, "paid_paise": paid, "status": ex.status_of(e, paid, today), "version": e.version,
           "created_by": users.get(e.created_by), "created_at": utc(e.created_at), "updated_by": users.get(e.updated_by),
           "updated_at": utc(e.updated_at), "voided": e.voided_at is not None}
    if e.job_id is not None:
        job = s.get(Job, e.job_id)
        out["order_no"] = job.order_no if job else None
    if owner:
        out.update(supplier_id=e.supplier_id, void_reason=e.void_reason, edited=e.version > 1)
    return out


def worker_out(w, **extra) -> dict:
    return {"id": w.id, "name": w.name, "phone": w.phone, "joined_on": w.joined_on, "left_on": w.left_on,
            "active": w.active, **extra}


def period_out(p, fig: dict, worker_name: str | None = None) -> dict:
    return {"id": p.id, "worker_id": p.worker_id, "worker": worker_name, "period": p.period, "status": p.status,
            "closed_at": utc(p.closed_at), **fig}
