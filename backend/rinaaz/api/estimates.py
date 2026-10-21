from fastapi import APIRouter

from rinaaz import services as svc
from rinaaz.api.deps import DB, Me, assistant_no_owner_fields, guarded
from rinaaz.api.payments import Limit, Offset
from rinaaz.api.schemas import EstimateIn
from rinaaz.api.serializers import estimates_out
from rinaaz.models import Estimate

router = APIRouter()


def _get(s, estimate_id: int) -> Estimate:
    e = s.get(Estimate, estimate_id)
    if e is None:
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


@router.get("/estimates/{estimate_id}/order-draft")
def order_draft(estimate_id: int, user: Me, s: DB):
    return guarded(lambda: svc.order_draft(s, estimate_id))
