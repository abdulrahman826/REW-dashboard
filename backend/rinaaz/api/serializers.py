"""Response shaping. Role-aware masking (assistants never see cost, margin, scrap or profit) lives only here."""
from sqlalchemy import select
from sqlalchemy.orm import Session

from rinaaz import services as svc
from rinaaz.models import Customer, Job, PaymentMode, Payment, User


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
        "payment_mode_id": job.payment_mode_id, "status": "PAID" if paid >= job.amount_paise else "DUE",
        "paid_paise": paid, "due_paise": max(job.amount_paise - paid, 0), "notes": job.notes,
        "sheet_weight_kg": job.sheet_weight_kg, "waste_kg": job.waste_kg,
        "negative_waste": bool(job.waste_kg is not None and job.waste_kg < 0),
    }
    if user.role == "owner":
        out.update(sheet_cost_per_kg=job.sheet_cost_per_kg, scrap_per_kg=job.scrap_per_kg,
                   sheet_cost=job.sheet_cost, scrap_value=job.scrap_value, profit=job.profit)
    return out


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
             "mode_id": p.mode_id, "mode": modes.get(p.mode_id), "note": p.note, "voided": p.voided_at is not None,
             "void_reason": p.void_reason, "created_at": p.created_at, "created_by": users.get(p.created_by)}
            for p in rows]


def payment_out(s: Session, p: Payment) -> dict:
    return payments_out(s, [p])[0]


def mask_estimate(user: User, inputs: dict, results: dict) -> tuple[dict, dict]:
    """Assistants never see cost, margin or scrap figures (R5); the owner gets everything."""
    if user.role == "owner":
        return inputs, results
    return ({k: v for k, v in inputs.items() if k not in ("sheet_cost_per_kg", "scrap_per_kg")},
            {k: v for k, v in results.items()
             if k not in ("material_cost", "margin", "scrap_value", "margin_incl_scrap")})
