from datetime import date

from fastapi import APIRouter, Request

from rinaaz import customers as cust
from rinaaz import payments as pay
from rinaaz import services as svc
from rinaaz.api.deps import DB, Me, Owner, guarded
from rinaaz.api.payments import Limit, Offset
from rinaaz.api.idempotency import run_idempotent
from rinaaz.api.schemas import CustomerIn, CustomerPatch, ForfeitIn, MergeIn, RefundIn, VoidIn
from rinaaz.api.serializers import forfeiture_out, job_out, payments_out, refund_out

router = APIRouter()


@router.get("/customers")
def customers(user: Me, s: DB, q: str = "", limit: Limit = 50, offset: Offset = 0):
    return cust.list_customers(s, q, limit, offset)


@router.post("/customers")
def add_customer(body: CustomerIn, user: Me, s: DB):
    c = guarded(lambda: svc.save_customer(s, user, name=body.name, phone=body.phone, place=body.place))
    return {"id": c.id, "name": c.name}


@router.get("/customers/{customer_id}")
def customer_detail(customer_id: int, user: Me, s: DB):
    d = guarded(lambda: cust.get_customer_detail(s, user, customer_id))
    c = d["customer"]
    jobs = d["open_orders"] + d["recent_orders"]
    paid = pay.paid_by_job(s, [j.id for j in jobs])
    shape = lambda rows: [job_out(s, j, user, paid=paid.get(j.id, 0), customer=c.name) for j in rows]  # noqa: E731
    return {"id": c.id, "name": c.name, "phone": c.phone, "place": c.place, "notes": c.notes, **d["balance"],
            "open_orders": shape(d["open_orders"]), "recent_orders": shape(d["recent_orders"]),
            "payments": payments_out(s, d["payments"]), "merged_into": d["merged_into"]}


@router.patch("/customers/{customer_id}")
def edit_customer(customer_id: int, body: CustomerPatch, user: Me, s: DB):
    c = guarded(lambda: cust.update_customer(s, user, customer_id, **body.model_dump()))
    return {"id": c.id, "name": c.name, "phone": c.phone, "place": c.place, "notes": c.notes}


@router.post("/customers/{customer_id}/merge")
def merge(customer_id: int, body: MergeIn, user: Owner, s: DB):
    return {"moved": guarded(lambda: cust.merge_customers(s, user, customer_id, body.into_id))}


@router.post("/customers/{customer_id}/delete")
def delete_customer(customer_id: int, body: VoidIn, user: Owner, s: DB):
    """Remove a customer added by mistake: only when nothing refers to it. A reason is required."""
    guarded(lambda: cust.delete_customer(s, user, customer_id, body.reason))
    return {"id": customer_id, "deleted": True}


@router.post("/customers/{customer_id}/apply-credit")
def apply_credit(customer_id: int, user: Me, s: DB):
    made = guarded(lambda: svc.apply_credit(s, user, customer_id))
    return {"applied_paise": sum(p.amount_paise for p in made), "payments": payments_out(s, made)}


# ---------- customer credit that leaves or is kept: owner decisions (spec D.2) ----------
@router.get("/customers/{customer_id}/credit-moves")
def credit_moves(customer_id: int, user: Owner, s: DB):
    guarded(lambda: svc.get_customer(s, customer_id, allow_merged=True))
    refunds, forfeits = svc.list_credit_moves(s, customer_id)
    return {"refunds": [refund_out(s, r) for r in refunds], "forfeitures": [forfeiture_out(f) for f in forfeits]}


@router.post("/customers/{customer_id}/refunds", status_code=201)
def refund(customer_id: int, body: RefundIn, request: Request, user: Owner, s: DB):
    """A real payout of customer credit (cash out). Needs an Idempotency-Key."""
    return run_idempotent(request, s, user, body, lambda: refund_out(s, guarded(lambda: svc.refund_credit(
        s, user, customer_id=customer_id, amount_rupees=body.amount_rupees, refunded_on=body.refunded_on or date.today(),
        reason=body.reason, mode_id=body.mode_id, reference=body.reference, origin_job_id=body.origin_job_id))),
        required=True)


@router.post("/customers/{customer_id}/forfeitures", status_code=201)
def forfeit(customer_id: int, body: ForfeitIn, request: Request, user: Owner, s: DB):
    """The owner keeps the customer's credit as income. Needs a reason and an Idempotency-Key."""
    return run_idempotent(request, s, user, body, lambda: forfeiture_out(guarded(lambda: svc.forfeit_credit(
        s, user, customer_id=customer_id, amount_rupees=body.amount_rupees, decided_on=body.decided_on or date.today(),
        reason=body.reason, origin_job_id=body.origin_job_id))), required=True)


@router.post("/refunds/{refund_id}/void")
def void_refund(refund_id: int, body: VoidIn, user: Owner, s: DB):
    return refund_out(s, guarded(lambda: svc.void_refund(s, user, refund_id, body.reason)))


@router.post("/forfeitures/{forfeiture_id}/void")
def void_forfeiture(forfeiture_id: int, body: VoidIn, user: Owner, s: DB):
    return forfeiture_out(guarded(lambda: svc.void_forfeiture(s, user, forfeiture_id, body.reason)))
