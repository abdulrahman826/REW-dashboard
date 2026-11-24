from datetime import date

from fastapi import APIRouter, Request

from rinaaz import orders
from rinaaz import services as svc
from rinaaz.api.deps import DB, Me, assistant_no_owner_fields, guarded
from rinaaz.api.idempotency import run_idempotent
from rinaaz.api.payments import Limit, Offset
from rinaaz.api.schemas import ConfirmIn, EstimateIn, VoidIn
from rinaaz.api.serializers import estimates_out, job_out, payments_out
from rinaaz.models import Estimate

router = APIRouter()


def _get(s, estimate_id: int) -> Estimate:
    e = s.get(Estimate, estimate_id)
    if e is None or e.deleted_at is not None:
        raise svc.NotFound(f"estimate {estimate_id}")
    return e


@router.post("/estimates", status_code=201)
def save_estimate(body: EstimateIn, user: Me, s: DB):
    assistant_no_owner_fields(user, body)
    e = guarded(lambda: svc.save_estimate(s, user, **body.model_dump()))
    return estimates_out(s, [e], user)[0]


@router.get("/estimates")
def list_estimates(user: Me, s: DB, q: str | None = None, limit: Limit = 50, offset: Offset = 0):
    rows, total = svc.list_estimates(s, q=q, limit=limit, offset=offset)
    return {"items": estimates_out(s, rows, user), "total": total}


@router.get("/estimates/{estimate_id}")
def get_estimate(estimate_id: int, user: Me, s: DB):
    return estimates_out(s, [guarded(lambda: _get(s, estimate_id))], user)[0]


@router.post("/estimates/{estimate_id}/delete")
def delete_estimate(estimate_id: int, body: VoidIn, user: Me, s: DB):
    """Remove a quotation made by mistake (owner or worker; no money is involved). A reason is required."""
    e = guarded(lambda: svc.delete_estimate(s, user, estimate_id, body.reason))
    return {"id": e.id, "deleted": True}


@router.get("/estimates/{estimate_id}/order-draft")
def order_draft(estimate_id: int, user: Me, s: DB):
    return guarded(lambda: svc.order_draft(s, estimate_id))


@router.post("/estimates/{estimate_id}/confirm", status_code=201)
def confirm(estimate_id: int, body: ConfirmIn, request: Request, user: Me, s: DB):
    """Estimate -> pending order (and an advance, when given), in one transaction. Needs an Idempotency-Key."""
    def run():
        job = guarded(lambda: orders.confirm_estimate(s, user, estimate_id, customer_name=body.customer_name,
                                                      order_date=body.order_date, notes=body.notes))
        a, made = body.advance, []
        if a is not None:
            made = guarded(lambda: svc.add_payment(s, user, customer_id=job.customer_id, job_id=job.id,
                                                   paid_on=a.paid_on or date.today(), amount_rupees=a.amount_rupees,
                                                   mode_id=a.mode_id, note=a.note or None, reference=a.reference))
        return {"order": job_out(s, job, user), "payments": payments_out(s, made)}
    return run_idempotent(request, s, user, body, run, required=True)
