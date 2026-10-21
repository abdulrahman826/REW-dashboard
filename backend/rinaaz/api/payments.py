"""Payments and dues."""
from datetime import date

from fastapi import APIRouter

from rinaaz import services as svc
from rinaaz.api.deps import DB, Me, guarded
from rinaaz.api.schemas import PaymentIn

router = APIRouter()


@router.post("/payments", status_code=201)
def pay(body: PaymentIn, user: Me, s: DB):
    when = body.paid_on or date.today()
    if body.job_id:
        made = [guarded(lambda: svc.add_payment(s, user, customer_id=body.customer_id, job_id=body.job_id,
                                                paid_on=when, amount_rupees=body.amount_rupees,
                                                mode_id=body.mode_id))]
    else:
        made = guarded(lambda: svc.settle_oldest_first(s, user, customer_id=body.customer_id, paid_on=when,
                                                       amount_rupees=body.amount_rupees, mode_id=body.mode_id))
    return {"payments": [{"id": p.id, "job_id": p.job_id, "amount_rupees": p.amount_paise // 100} for p in made]}


@router.get("/dues")
def dues(user: Me, s: DB):
    return svc.dues(s)
