"""Payments and dues."""
from datetime import date
from typing import Annotated

from fastapi import APIRouter, Query, Request

from rinaaz import services as svc
from rinaaz.api.deps import DB, Me, Owner, guarded
from rinaaz.api.idempotency import run_idempotent
from rinaaz.api.schemas import PaymentIn, VoidIn
from rinaaz.api.serializers import payment_out, payments_out

router = APIRouter()
Limit = Annotated[int, Query(ge=1, le=1000)]
Offset = Annotated[int, Query(ge=0)]


@router.post("/payments", status_code=201)
def pay(body: PaymentIn, request: Request, user: Me, s: DB):
    return run_idempotent(request, s, user, body, lambda: _pay(body, user, s))


def _pay(body: PaymentIn, user, s):
    when = body.paid_on or date.today()
    note = body.note or None
    if body.job_id is not None:
        made = guarded(lambda: svc.add_payment(s, user, customer_id=body.customer_id, job_id=body.job_id,
                                               paid_on=when, amount_rupees=body.amount_rupees,
                                               mode_id=body.mode_id, note=note,
                                               reference=body.reference))
    else:
        made = guarded(lambda: svc.settle_oldest_first(s, user, customer_id=body.customer_id, paid_on=when,
                                                       amount_rupees=body.amount_rupees, mode_id=body.mode_id,
                                                       note=note, reference=body.reference))
    return {"payments": payments_out(s, made),
            "credit_created_paise": sum(p.amount_paise for p in made if p.job_id is None)}


@router.get("/payments")
def list_payments(user: Me, s: DB, customer_id: int | None = None, job_id: int | None = None,
                  start: date | None = None, end: date | None = None, include_voided: bool = False,
                  limit: Limit = 50, offset: Offset = 0):
    rows, total = svc.list_payments(s, customer_id=customer_id, job_id=job_id, start=start, end=end,
                                    include_voided=include_voided, limit=limit, offset=offset)
    return {"items": payments_out(s, rows), "total": total}


@router.post("/payments/{payment_id}/void")
def void(payment_id: int, body: VoidIn, user: Owner, s: DB):
    return payment_out(s, guarded(lambda: svc.void_payment(s, user, payment_id, body.reason)))


@router.get("/dues")
def dues(user: Me, s: DB, limit: Limit = 50, offset: Offset = 0):
    return svc.dues(s, limit, offset)
