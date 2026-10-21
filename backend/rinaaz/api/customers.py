from fastapi import APIRouter
from sqlalchemy import select

from rinaaz import services as svc
from rinaaz.api.deps import DB, Me, guarded
from rinaaz.api.schemas import CustomerIn
from rinaaz.models import Customer

router = APIRouter()


@router.get("/customers")
def customers(user: Me, s: DB, q: str = ""):
    stmt = select(Customer).order_by(Customer.name)
    if q:
        stmt = stmt.where(Customer.name_key.contains(svc.customer_key(q)))
    return [{"id": c.id, "name": c.name, "phone": c.phone, "place": c.place} for c in s.scalars(stmt.limit(50))]


@router.post("/customers")
def add_customer(body: CustomerIn, user: Me, s: DB):
    c = guarded(lambda: svc.save_customer(s, user, name=body.name, phone=body.phone, place=body.place))
    return {"id": c.id, "name": c.name}
