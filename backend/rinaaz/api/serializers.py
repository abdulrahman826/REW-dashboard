"""Response shaping. Role-aware masking (assistants never see cost, margin, scrap or profit) lives only here."""
from datetime import datetime, timezone
from decimal import Decimal

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from rinaaz import services as svc
from rinaaz.models import (AuditLog, CreditForfeiture, Customer, CustomerRefund, Estimate, Job, JobEvent, PaymentMode,
                           Payment, ScrapSale, User)
from rinaaz.payments import BILLED, paid_by_job


def utc(moment: datetime | None) -> datetime | None:
    """SQLite hands back naive datetimes; they are UTC, so say so (fresh rows are already aware)."""
    return moment.replace(tzinfo=timezone.utc) if moment is not None and moment.tzinfo is None else moment


def job_out(s: Session, job: Job, user: User, paid: int | None = None, customer: str | None = None) -> dict:
    """`paid` (linked non-voided paise) and `customer` (name) let lists pass values from one grouped query each."""
    if paid is None:
        paid = svc.paid_paise(s, job.id)
    out = {
        "id": job.id, "order_no": job.order_no, "kind": job.kind, "customer_id": job.customer_id,
        "customer": customer if customer is not None else s.get(Customer, job.customer_id).name, "order_date": job.order_date,
        "width_in": job.width_in, "height_in": job.height_in, "thickness_mm": job.thickness_mm,
        "pieces": job.pieces, "weight_kg": job.weight_kg, "price_per_kg": job.price_per_kg,
        "density": job.density, "amount_rupees": job.amount_paise // 100,
        "payment_mode_id": job.payment_mode_id, "paid_paise": paid, "due_paise": max(job.amount_paise - paid, 0),
        "notes": job.notes,
        # PAID / DUE for a billed order, OPEN while it has no bill yet (pending, in progress) or was cancelled
        "status": ("PAID" if paid >= job.amount_paise else "DUE") if job.status in BILLED else "OPEN",
        "lifecycle": job.status, "expected_amount_rupees": None if job.est_amount_paise is None else job.est_amount_paise // 100,
        "advance_paise": 0 if job.status in BILLED else paid, "confirmed_at": utc(job.confirmed_at),
        "started_at": utc(job.started_at), "completed_at": utc(job.completed_at),
        "cancelled_at": utc(job.cancelled_at), "cancel_reason": job.cancel_reason,
        "final_weight_kg": job.final_weight_kg, "final_price_per_kg": job.final_price_per_kg, "dim_v": job.dim_v,
        "sheet_weight_kg": job.sheet_weight_kg, "waste_kg": job.waste_kg,
        "negative_waste": bool(job.waste_kg is not None and job.waste_kg < 0),
        "estimate_id": job.estimate_id, "created_at": utc(job.created_at),
    }
    if user.role == "owner":
        amount = Decimal(job.amount_paise // 100)
        if job.kind == "extra_cutting":      # no sheet, no scrap: the whole amount is margin
            margin, scrap, excel = amount, Decimal(0), amount
        elif job.sheet_cost is None:         # not weighed and billed yet (pending, in progress, cancelled): no figures
            margin = scrap = excel = None
        else:
            margin, scrap, excel = amount - job.sheet_cost, job.scrap_value, job.profit
        out.update(sheet_cost_per_kg=job.sheet_cost_per_kg, scrap_per_kg=job.scrap_per_kg, sheet_cost=job.sheet_cost,
                   margin=margin, est_scrap_value=scrap, excel_profit=excel, rates_source=job.rates_source,
                   bill_adjustment_rupees=None if job.bill_adjustment_paise is None else job.bill_adjustment_paise // 100,
                   bill_note=job.bill_note, estimate_snapshot=job.estimate_snapshot)
    return out


def jobs_out(s: Session, jobs: list[Job], user: User) -> list[dict]:
    """job_out for many orders: one grouped payments query and one customer-name query."""
    paid = paid_by_job(s, [j.id for j in jobs])
    cids = {j.customer_id for j in jobs}
    names = dict(s.execute(select(Customer.id, Customer.name).where(Customer.id.in_(cids))).all()) if cids else {}
    return [job_out(s, j, user, paid.get(j.id, 0), names[j.customer_id]) for j in jobs]


def scrap_sale_out(sale: ScrapSale) -> dict:
    return {"id": sale.id, "sold_on": sale.sold_on, "weight_kg": sale.weight_kg, "amount_paise": sale.amount_paise,
            "buyer": sale.buyer, "note": sale.note, "voided": sale.voided_at is not None,
            "void_reason": sale.void_reason}


def audit_out(row: AuditLog, username: str | None) -> dict:
    """Audit item per docs/API.md: before/after snapshots plus the list of fields that differ."""
    before, after = row.before or {}, row.after or {}
    created = row.before is None      # a first snapshot lists every field, even those that start out empty
    changes = [{"field": k, "before": before.get(k), "after": after.get(k)}
               for k in dict.fromkeys([*before, *after]) if created or before.get(k) != after.get(k)]
    return {"id": row.id, "at": utc(row.at), "user": username, "entity": row.entity, "entity_id": row.entity_id,
            "action": row.action, "before": row.before, "after": row.after, "changes": changes}


def payments_out(s: Session, rows: list[Payment]) -> list[dict]:
    """payment_out for many rows with one lookup query per related table (customer, order, mode, user)."""
    def names(model, ids, col):
        ids = {i for i in ids if i is not None}
        return dict(s.execute(select(model.id, col).where(model.id.in_(ids))).all()) if ids else {}
    customers = names(Customer, (p.customer_id for p in rows), Customer.name)
    orders = names(Job, (p.job_id for p in rows), Job.order_no)
    modes = names(PaymentMode, (p.mode_id for p in rows), PaymentMode.name)
    users = names(User, (p.created_by for p in rows), User.username)
    return [{"id": p.id, "customer_id": p.customer_id, "customer": customers.get(p.customer_id), "job_id": p.job_id,
             "order_no": orders.get(p.job_id), "paid_on": p.paid_on, "amount_paise": p.amount_paise,
             "mode_id": p.mode_id, "mode": modes.get(p.mode_id), "note": p.note, "reference": p.reference,
             "purpose": p.purpose, "voided": p.voided_at is not None,
             "void_reason": p.void_reason, "created_at": utc(p.created_at), "created_by": users.get(p.created_by)}
            for p in rows]


def payment_out(s: Session, p: Payment) -> dict:
    return payments_out(s, [p])[0]


def refund_out(s: Session, r: CustomerRefund) -> dict:
    mode = s.get(PaymentMode, r.mode_id).name if r.mode_id else None
    return {"id": r.id, "customer_id": r.customer_id, "origin_job_id": r.origin_job_id, "refunded_on": r.refunded_on,
            "amount_paise": r.amount_paise, "mode_id": r.mode_id, "mode": mode, "reference": r.reference,
            "reason": r.reason, "voided": r.voided_at is not None, "void_reason": r.void_reason,
            "created_at": utc(r.created_at)}


def forfeiture_out(f: CreditForfeiture) -> dict:
    return {"id": f.id, "customer_id": f.customer_id, "origin_job_id": f.origin_job_id, "decided_on": f.decided_on,
            "amount_paise": f.amount_paise, "reason": f.reason, "voided": f.voided_at is not None,
            "void_reason": f.void_reason, "created_at": utc(f.created_at)}


OWNER_EVENT_DETAILS = ("note", "bill_adjustment_paise")      # masked on the order too


def event_out(e: JobEvent, username: str | None, user: User) -> dict:
    details = e.details
    if user.role != "owner" and details:
        details = {k: v for k, v in details.items() if k not in OWNER_EVENT_DETAILS}
    return {"id": e.id, "at": utc(e.at), "user": username, "kind": e.kind, "from_status": e.from_status,
            "to_status": e.to_status, "details": details}


ASSISTANT_RESULTS = ("total_weight_kg", "usable_weight_kg", "loss_weight_kg", "sell_value")
OWNER_INPUTS = ("sheet_cost_per_kg", "scrap_per_kg", "density")


def mask_estimate(user: User, inputs: dict, results: dict) -> tuple[dict, dict]:
    """Assistants get weights and the sell value only: no cost, margin, scrap or density (D-9)."""
    if user.role == "owner":
        return inputs, results
    return ({k: v for k, v in inputs.items() if k not in OWNER_INPUTS},
            {k: results[k] for k in ASSISTANT_RESULTS if k in results})


def estimates_out(s: Session, rows: list[Estimate], user: User) -> list[dict]:
    """estimate_out for many rows: one lookup per related table. converted_order_no = lowest live order number."""
    cids = {e.customer_id for e in rows if e.customer_id is not None}
    names = dict(s.execute(select(Customer.id, Customer.name).where(Customer.id.in_(cids))).all()) if cids else {}
    ids = [e.id for e in rows]
    converted = dict(s.execute(select(Job.estimate_id, func.min(Job.order_no))
                               .where(Job.estimate_id.in_(ids), Job.deleted_at.is_(None), Job.status != "cancelled")
                               .group_by(Job.estimate_id)).all()) if ids else {}
    out = []
    for e in rows:
        inputs, results = mask_estimate(user, e.inputs, e.results)
        out.append({"id": e.id, "customer_id": e.customer_id, "customer": names.get(e.customer_id),
                    "created_at": utc(e.created_at), "inputs": inputs, "results": results, "note": e.note,
                    "converted_order_no": converted.get(e.id)})
    return out
