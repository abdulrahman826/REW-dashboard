"""Business operations. Every write also writes an audit row. Callers own the transaction (commit/rollback)."""
from datetime import date, datetime, timezone
from decimal import Decimal

from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from rinaaz import calc
from rinaaz.models import AuditLog, Customer, Estimate, Job, Material, Payment, PaymentMode, User


class NotFound(Exception):
    pass


class Conflict(Exception):
    """A uniqueness clash (duplicate name, username, thickness): HTTP 409."""



def _json(value):
    if isinstance(value, Decimal):
        return str(value)
    if isinstance(value, (date, datetime)):
        return value.isoformat()
    return value


def snapshot(obj, fields) -> dict:
    return {f: _json(getattr(obj, f)) for f in fields}


JOB_FIELDS = ["order_no", "kind", "customer_id", "order_date", "width_in", "height_in", "thickness_mm", "pieces",
              "weight_kg", "price_per_kg", "density", "sheet_cost_per_kg", "scrap_per_kg", "amount_paise",
              "payment_mode_id", "estimate_id", "notes", "sheet_weight_kg", "waste_kg", "sheet_cost", "scrap_value",
              "profit", "deleted_at", "delete_reason"]


def audit(s: Session, user: User | None, entity: str, entity_id: int, action: str, before=None, after=None) -> None:
    s.add(AuditLog(user_id=user.id if user else None, entity=entity, entity_id=entity_id, action=action,
                   before=before, after=after))


def default_density(s: Session) -> Decimal:
    return s.scalars(select(Material).order_by(Material.id)).first().density


def customer_key(name: str) -> str:
    return " ".join(name.split()).lower()


def get_or_create_customer(s: Session, user: User, name: str) -> Customer:
    key = customer_key(name)
    if not key:
        raise ValueError("customer name is required")
    found = s.scalars(select(Customer).where(Customer.name_key == key)).first()
    if found:
        return found
    c = Customer(name=" ".join(name.split()), name_key=key)
    s.add(c)
    s.flush()
    audit(s, user, "customer", c.id, "create", after={"name": c.name})
    return c


def save_customer(s: Session, user: User, *, name: str, phone: str | None = None, place: str | None = None) -> Customer:
    """Create the customer if missing, else update phone/place when given; audited only if something changed."""
    c = get_or_create_customer(s, user, name)
    before = {"phone": c.phone, "place": c.place}
    after = {"phone": phone or c.phone, "place": place or c.place}
    if after != before:
        c.phone, c.place = after["phone"], after["place"]
        audit(s, user, "customer", c.id, "update", before=before, after=after)
    return c


def _next_order_no(s: Session) -> int:
    # Soft-deleted rows stay in the table, so numbers are never reused. Unique constraint guards races.
    return (s.scalar(select(func.max(Job.order_no))) or 0) + 1


def _cut_figures(v: dict) -> calc.OrderFigures:
    """Pure: raises ValueError on invalid input. `v` holds the nine cut inputs."""
    return calc.order_figures(v["width_in"], v["height_in"], v["thickness_mm"], v["pieces"], v["weight_kg"],
                              v["price_per_kg"], v["density"], v["sheet_cost_per_kg"], v["scrap_per_kg"])


def _apply_figures(job: Job, f: calc.OrderFigures) -> None:
    job.amount_paise = f.amount_rupees * 100
    job.sheet_weight_kg, job.waste_kg, job.sheet_cost = f.sheet_weight_kg, f.waste_kg, f.sheet_cost
    job.scrap_value, job.profit = f.scrap_value, f.profit


def _check_refs(s: Session, payment_mode_id: int | None, estimate_id: int | None = None) -> None:
    if payment_mode_id is not None and s.get(PaymentMode, payment_mode_id) is None:
        raise ValueError("unknown payment mode")
    if estimate_id is not None and s.get(Estimate, estimate_id) is None:
        raise ValueError("unknown estimate")


def _require_int_amount(amount_rupees) -> None:
    if isinstance(amount_rupees, bool) or not isinstance(amount_rupees, int):
        raise ValueError("amount must be a whole number of rupees")


def _insert_job(s: Session, user: User, job: Job, paid: bool) -> Job:
    for _ in range(3):
        job.order_no = _next_order_no(s)
        try:
            with s.begin_nested():
                s.add(job)
                s.flush()
            break
        except IntegrityError as exc:
            if "jobs.order_no" not in str(exc.orig):
                raise
            # SQLAlchemy already expunged the pending object when the savepoint rolled back.
    else:
        raise RuntimeError("could not allocate an order number")
    audit(s, user, "job", job.id, "create", after=snapshot(job, JOB_FIELDS))
    if paid:
        add_payment(s, user, customer_id=job.customer_id, job_id=job.id, paid_on=job.order_date,
                    amount_rupees=job.amount_paise // 100, mode_id=job.payment_mode_id)
    return job


def create_job(s: Session, user: User, *, customer_name: str, order_date: date, width_in, height_in, thickness_mm,
               pieces: int, weight_kg, price_per_kg, sheet_cost_per_kg, scrap_per_kg, density=None,
               payment_mode_id: int | None = None, paid: bool = False, estimate_id: int | None = None,
               notes: str | None = None) -> Job:
    inputs = dict(width_in=calc.d(width_in), height_in=calc.d(height_in), thickness_mm=calc.d(thickness_mm),
                  pieces=pieces, weight_kg=calc.d(weight_kg), price_per_kg=calc.d(price_per_kg),
                  density=calc.d(density) if density is not None else default_density(s),
                  sheet_cost_per_kg=calc.d(sheet_cost_per_kg), scrap_per_kg=calc.d(scrap_per_kg))
    figures = _cut_figures(inputs)   # validate everything before anything is written
    _check_refs(s, payment_mode_id, estimate_id)
    customer = get_or_create_customer(s, user, customer_name)
    job = Job(kind="cut", customer_id=customer.id, order_date=order_date, **inputs,
              payment_mode_id=payment_mode_id, estimate_id=estimate_id, notes=notes, created_by=user.id)
    _apply_figures(job, figures)
    return _insert_job(s, user, job, paid)


def create_extra_cutting(s: Session, user: User, *, customer_name: str, order_date: date, amount_rupees: int,
                         payment_mode_id: int | None = None, paid: bool = False, notes: str | None = None) -> Job:
    """Workbook Sheet6 'Extra Cutting': income counted wholly as profit (Record!AD21 adds Sheet6!F4)."""
    if amount_rupees <= 0:
        raise ValueError("amount must be greater than 0")
    _check_refs(s, payment_mode_id)
    customer = get_or_create_customer(s, user, customer_name)
    job = Job(kind="extra_cutting", customer_id=customer.id, order_date=order_date, amount_paise=amount_rupees * 100,
              profit=Decimal(amount_rupees), payment_mode_id=payment_mode_id, notes=notes, created_by=user.id)
    return _insert_job(s, user, job, paid)


EDITABLE = {"order_date", "width_in", "height_in", "thickness_mm", "pieces", "weight_kg", "price_per_kg",
            "density", "sheet_cost_per_kg", "scrap_per_kg", "payment_mode_id", "notes"}
DECIMAL_FIELDS = {"width_in", "height_in", "thickness_mm", "weight_kg", "price_per_kg", "density",
                  "sheet_cost_per_kg", "scrap_per_kg"}


CUT_INPUTS = ("width_in", "height_in", "thickness_mm", "pieces", "weight_kg", "price_per_kg", "density",
              "sheet_cost_per_kg", "scrap_per_kg")


def get_job(s: Session, job_id: int) -> Job:
    job = s.get(Job, job_id)
    if job is None or job.deleted_at is not None:
        raise NotFound(f"job {job_id}")
    return job


def update_job(s: Session, user: User, job_id: int, **changes) -> Job:
    """Only fields named in `changes` are touched, so editing a customer or weight never re-dates the order."""
    job = get_job(s, job_id)
    if job.kind != "cut":
        raise ValueError("only cut orders can be edited with update_job")
    unknown = set(changes) - EDITABLE
    if unknown:
        raise ValueError(f"cannot edit: {sorted(unknown)}")
    coerced = {k: calc.d(v) if k in DECIMAL_FIELDS else v for k, v in changes.items()}
    candidate = {k: getattr(job, k) for k in CUT_INPUTS} | coerced
    figures = _cut_figures(candidate)   # raises before the job is touched
    _check_refs(s, coerced.get("payment_mode_id"))
    before = snapshot(job, JOB_FIELDS)
    for k, v in coerced.items():
        setattr(job, k, v)
    _apply_figures(job, figures)
    job.updated_at = datetime.now(timezone.utc)
    audit(s, user, "job", job.id, "update", before=before, after=snapshot(job, JOB_FIELDS))
    return job


def soft_delete_job(s: Session, user: User, job_id: int, reason: str) -> None:
    if not reason.strip():
        raise ValueError("a reason is required")
    job = get_job(s, job_id)
    before = snapshot(job, JOB_FIELDS)
    job.deleted_at, job.delete_reason = datetime.now(timezone.utc), reason.strip()
    audit(s, user, "job", job.id, "delete", before=before, after=snapshot(job, JOB_FIELDS))


def add_payment(s: Session, user: User, *, customer_id: int, paid_on: date, amount_rupees: int,
                job_id: int | None = None, mode_id: int | None = None, note: str | None = None) -> Payment:
    _require_int_amount(amount_rupees)
    if amount_rupees <= 0:
        raise ValueError("payment must be greater than 0")
    if s.get(Customer, customer_id) is None:
        raise NotFound(f"customer {customer_id}")
    if mode_id is not None and s.get(PaymentMode, mode_id) is None:
        raise ValueError("unknown payment mode")
    if job_id is not None and get_job(s, job_id).customer_id != customer_id:
        raise ValueError("job belongs to a different customer")
    p = Payment(customer_id=customer_id, job_id=job_id, paid_on=paid_on, amount_paise=amount_rupees * 100,
                mode_id=mode_id, note=note, created_by=user.id)
    s.add(p)
    s.flush()
    audit(s, user, "payment", p.id, "create", after=snapshot(p, ["customer_id", "job_id", "paid_on", "amount_paise"]))
    return p


def paid_paise(s: Session, job_id: int) -> int:
    return s.scalar(select(func.coalesce(func.sum(Payment.amount_paise), 0)).where(Payment.job_id == job_id))


def job_status(s: Session, job: Job) -> str:
    """Derived, never typed: PAID when linked payments cover the amount (replaces the PAID/Paid/Due column)."""
    return "PAID" if paid_paise(s, job.id) >= job.amount_paise else "DUE"


def settle_oldest_first(s: Session, user: User, *, customer_id: int, paid_on: date, amount_rupees: int,
                        mode_id: int | None = None) -> list[Payment]:
    """Apply a customer payment to unpaid orders oldest-first; any remainder is kept as unallocated credit."""
    _require_int_amount(amount_rupees)
    if amount_rupees <= 0:
        raise ValueError("payment must be greater than 0")
    remaining = amount_rupees * 100
    made = []
    jobs = s.scalars(select(Job).where(Job.customer_id == customer_id, Job.deleted_at.is_(None))
                     .order_by(Job.order_date, Job.order_no)).all()
    for job in jobs:
        owed = job.amount_paise - paid_paise(s, job.id)
        if owed <= 0 or remaining <= 0:
            continue
        part = min(owed, remaining)
        made.append(add_payment(s, user, customer_id=customer_id, job_id=job.id, paid_on=paid_on,
                                amount_rupees=part // 100, mode_id=mode_id))
        remaining -= part
    if remaining > 0:
        made.append(add_payment(s, user, customer_id=customer_id, job_id=None, paid_on=paid_on,
                                amount_rupees=remaining // 100, mode_id=mode_id, note="unallocated credit"))
    return made


def customer_balance(s: Session, customer_id: int) -> dict:
    invoiced = s.scalar(select(func.coalesce(func.sum(Job.amount_paise), 0))
                        .where(Job.customer_id == customer_id, Job.deleted_at.is_(None)))
    paid = s.scalar(select(func.coalesce(func.sum(Payment.amount_paise), 0)).where(Payment.customer_id == customer_id))
    return {"invoiced_paise": invoiced, "paid_paise": paid, "outstanding_paise": invoiced - paid}


def dues(s: Session) -> list[dict]:
    rows = []
    for c in s.scalars(select(Customer).order_by(Customer.name)):
        b = customer_balance(s, c.id)
        if b["outstanding_paise"] > 0:
            rows.append({"customer_id": c.id, "name": c.name, **b})
    return sorted(rows, key=lambda r: -r["outstanding_paise"])


def save_estimate(s: Session, user: User, *, customer_name: str | None, **inputs) -> Estimate:
    """inputs: pieces, side_a_in, side_b_in, thickness_mm, density, sell_per_kg, sheet_cost_per_kg, scrap_per_kg, loss_share"""
    f = calc.estimate_figures(**inputs)
    customer = get_or_create_customer(s, user, customer_name) if customer_name else None
    e = Estimate(customer_id=customer.id if customer else None, created_by=user.id,
                 inputs={k: str(calc.d(v)) for k, v in inputs.items()},
                 results={k: str(v) for k, v in f.__dict__.items()})
    s.add(e)
    s.flush()
    audit(s, user, "estimate", e.id, "create", after={"inputs": e.inputs})
    return e
