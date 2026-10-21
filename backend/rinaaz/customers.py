"""Customer list, detail, edit and merge (D-3, D-12). Callers own the transaction; every write is audited.

Balances reuse the payments money model: outstanding = sum over live orders of max(amount - live linked payments, 0),
credit = sum of live unlinked payments, never netted. Merged-away customers (merged_into_id set) are hidden."""
from sqlalchemy import case, func, select, update
from sqlalchemy.orm import Session

from rinaaz import payments as pay
from rinaaz import services as svc
from rinaaz.models import Customer, Estimate, Job, Payment, User

LIVE_JOB = Job.deleted_at.is_(None)
EDIT_LIMITS = {"phone": 32, "place": 80}


def list_customers(s: Session, q: str, limit: int, offset: int) -> dict:
    """{items, total}, sorted by name. Balances for the page come from three grouped queries, not one per customer."""
    where = [Customer.merged_into_id.is_(None)]
    key = svc.customer_key(q or "")
    if key:
        where.append(Customer.name_key.contains(key, autoescape=True))
    total = s.scalar(select(func.count()).select_from(Customer).where(*where))
    page = s.scalars(select(Customer).where(*where).order_by(Customer.name, Customer.id).limit(limit).offset(offset)).all()
    ids = [c.id for c in page]
    paid = (select(Payment.job_id.label("job_id"), func.sum(Payment.amount_paise).label("paid"))
            .where(pay.LIVE, Payment.job_id.is_not(None)).group_by(Payment.job_id).subquery())
    owed = case((Job.amount_paise - func.coalesce(paid.c.paid, 0) > 0, Job.amount_paise - func.coalesce(paid.c.paid, 0)),
                else_=0)
    orders = {r.customer_id: r for r in s.execute(
        select(Job.customer_id, func.count().label("orders"), func.sum(owed).label("outstanding"),
               func.sum(case((owed > 0, 1), else_=0)).label("open"))
        .outerjoin(paid, paid.c.job_id == Job.id).where(LIVE_JOB, Job.customer_id.in_(ids)).group_by(Job.customer_id))}
    credit = dict(s.execute(select(Payment.customer_id, func.sum(Payment.amount_paise))
                            .where(pay.LIVE, Payment.job_id.is_(None), Payment.customer_id.in_(ids))
                            .group_by(Payment.customer_id)).all())
    return {"items": [{"id": c.id, "name": c.name, "phone": c.phone, "place": c.place,
                       "outstanding_paise": orders[c.id].outstanding if c.id in orders else 0,
                       "credit_paise": credit.get(c.id, 0),
                       "open_orders": orders[c.id].open if c.id in orders else 0,
                       "orders": orders[c.id].orders if c.id in orders else 0} for c in page],
            "total": total}


def get_customer(s: Session, customer_id: int, *, allow_merged: bool = False) -> Customer:
    c = s.get(Customer, customer_id)
    if c is None or (c.merged_into_id is not None and not allow_merged):
        raise svc.NotFound(f"customer {customer_id}")
    return c


def get_customer_detail(s: Session, user: User, customer_id: int) -> dict:
    """Raw rows for the API to shape. A merged-away customer is visible to the owner only (merged_into = target id)."""
    c = get_customer(s, customer_id, allow_merged=user.role == "owner")
    open_orders = [j for j, _ in pay._open_orders(s, c.id)]
    recent = s.scalars(select(Job).where(LIVE_JOB, Job.customer_id == c.id)
                       .order_by(Job.order_date.desc(), Job.order_no.desc()).limit(10)).all()
    payments, _ = pay.list_payments(s, customer_id=c.id, include_voided=True, limit=50)
    return {"customer": c, "balance": pay.customer_balance(s, c.id), "open_orders": open_orders,
            "recent_orders": list(recent), "payments": payments, "merged_into": c.merged_into_id}


def _clean(field: str, value: str) -> str | None:
    value = value.strip()
    if len(value) > EDIT_LIMITS.get(field, 10_000):
        raise ValueError(f"{field} is too long (max {EDIT_LIMITS[field]})")
    return value or None


def update_customer(s: Session, user: User, customer_id: int, *, name: str | None = None, phone: str | None = None,
                    place: str | None = None, notes: str | None = None) -> Customer:
    """Only fields that are given (not None) change; "" clears phone/place/notes. Audit holds changed fields only."""
    pay._write_lock(s)      # the name check below and the write must not interleave with another writer
    c = get_customer(s, customer_id)
    new = {}
    if name is not None:
        display = " ".join(name.split())
        if not display:
            raise ValueError("customer name is required")
        if len(display) > 120:
            raise ValueError("customer name is too long (max 120)")
        key = svc.customer_key(display)
        if s.scalar(select(Customer.id).where(Customer.name_key == key, Customer.id != c.id)) is not None:
            raise svc.Conflict("a customer with this name exists - merge instead")
        new["name"] = display
    for field, value in (("phone", phone), ("place", place), ("notes", notes)):
        if value is not None:
            new[field] = _clean(field, value)
    changed = {k: v for k, v in new.items() if getattr(c, k) != v}
    if changed:
        before = {k: getattr(c, k) for k in changed}
        for k, v in changed.items():
            setattr(c, k, v)
        if "name" in changed:
            c.name_key = svc.customer_key(c.name)
        s.flush()
        svc.audit(s, user, "customer", c.id, "update", before=before, after=changed)
    return c


def merge_customers(s: Session, user: User, source_id: int, into_id: int) -> dict:
    """Move orders (deleted ones too), payments (voided too) and estimates to `into_id`; the source stays hidden with
    merged_into_id set and its unique name_key renamed so the name is free again. Returns the moved row counts."""
    pay._write_lock(s)
    if source_id == into_id:
        raise ValueError("cannot merge a customer into itself")
    source = get_customer(s, source_id, allow_merged=True)
    if source.merged_into_id is not None:
        raise ValueError("this customer was already merged")
    target = s.get(Customer, into_id)
    if target is None:
        raise ValueError("unknown customer to merge into")
    if target.merged_into_id is not None:
        raise ValueError("cannot merge into a customer that was merged away")
    moved = {name: s.execute(update(model).where(model.customer_id == source.id).values(customer_id=target.id)).rowcount
             for name, model in (("orders", Job), ("payments", Payment), ("estimates", Estimate))}
    old_key, source.merged_into_id = source.name_key, target.id
    source.name_key = f"{old_key}#merged{source.id}"
    s.flush()
    svc.audit(s, user, "customer", target.id, "merge",
              after={"merged_from": source.id, "name": source.name, "moved": moved})
    svc.audit(s, user, "customer", source.id, "merge", before={"merged_into_id": None, "name_key": old_key},
              after={"merged_into": target.id, "name_key": source.name_key, "moved": moved})
    return moved
