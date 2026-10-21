from fastapi import APIRouter

from rinaaz import customers as cust
from rinaaz import payments as pay
from rinaaz import services as svc
from rinaaz.api.deps import DB, Me, Owner, guarded
from rinaaz.api.payments import Limit, Offset
from rinaaz.api.schemas import CustomerIn, CustomerPatch, MergeIn
from rinaaz.api.serializers import job_out, payments_out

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


@router.post("/customers/{customer_id}/apply-credit")
def apply_credit(customer_id: int, user: Me, s: DB):
    made = guarded(lambda: svc.apply_credit(s, user, customer_id))
    return {"applied_paise": sum(p.amount_paise for p in made), "payments": payments_out(s, made)}
