from fastapi import APIRouter, HTTPException

from rinaaz import services as svc
from rinaaz.api.deps import DB, Me, assistant_no_density, guarded
from rinaaz.api.schemas import EstimateIn
from rinaaz.api.serializers import mask_estimate
from rinaaz.models import Estimate

router = APIRouter()


@router.post("/estimates", status_code=201)
def save_estimate(body: EstimateIn, user: Me, s: DB):
    assistant_no_density(user, body)
    data = body.model_dump(exclude={"customer_name"})
    data["density"] = body.density or svc.default_density(s)
    e = guarded(lambda: svc.save_estimate(s, user, customer_name=body.customer_name, **data))
    inputs, results = mask_estimate(user, e.inputs, e.results)
    return {"id": e.id, "inputs": inputs, "results": results}


@router.get("/estimates/{estimate_id}")
def get_estimate(estimate_id: int, user: Me, s: DB):
    e = s.get(Estimate, estimate_id)
    if e is None:
        raise HTTPException(404, f"estimate {estimate_id}")
    inputs, results = mask_estimate(user, e.inputs, e.results)
    return {"id": e.id, "customer_id": e.customer_id, "inputs": inputs, "results": results}
