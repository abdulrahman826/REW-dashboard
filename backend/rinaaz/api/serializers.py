"""Response shaping. Role-aware masking (assistants never see cost, margin, scrap or profit) lives only here."""
from sqlalchemy.orm import Session

from rinaaz import services as svc
from rinaaz.models import Customer, Job, User


def job_out(s: Session, job: Job, user: User) -> dict:
    out = {
        "id": job.id, "order_no": job.order_no, "kind": job.kind, "customer_id": job.customer_id,
        "customer": s.get(Customer, job.customer_id).name, "order_date": job.order_date,
        "width_in": job.width_in, "height_in": job.height_in, "thickness_mm": job.thickness_mm,
        "pieces": job.pieces, "weight_kg": job.weight_kg, "price_per_kg": job.price_per_kg,
        "density": job.density, "amount_rupees": job.amount_paise // 100,
        "payment_mode_id": job.payment_mode_id, "status": svc.job_status(s, job), "notes": job.notes,
        "sheet_weight_kg": job.sheet_weight_kg, "waste_kg": job.waste_kg,
        "negative_waste": bool(job.waste_kg is not None and job.waste_kg < 0),
    }
    if user.role == "owner":
        out.update(sheet_cost_per_kg=job.sheet_cost_per_kg, scrap_per_kg=job.scrap_per_kg,
                   sheet_cost=job.sheet_cost, scrap_value=job.scrap_value, profit=job.profit)
    return out


def mask_estimate(user: User, inputs: dict, results: dict) -> tuple[dict, dict]:
    """Assistants never see cost, margin or scrap figures (R5); the owner gets everything."""
    if user.role == "owner":
        return inputs, results
    return ({k: v for k, v in inputs.items() if k not in ("sheet_cost_per_kg", "scrap_per_kg")},
            {k: v for k, v in results.items()
             if k not in ("material_cost", "margin", "scrap_value", "margin_incl_scrap")})
