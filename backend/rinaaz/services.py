"""Business operations. Every write also writes an audit row. Callers own the transaction (commit/rollback)."""
from datetime import date, datetime, timezone
from decimal import Decimal

from sqlalchemy import func, or_, select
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
              "profit", "rates_source", "deleted_at", "delete_reason"]
# Lifecycle facts (spec C.3): in the audit snapshots of orders that have a lifecycle only, so legacy audit rows keep their shape.
LIFE_FIELDS = ["status", "confirmed_at", "confirmed_by", "started_at", "completed_at", "completed_by", "cancelled_at",
               "cancelled_by", "cancel_reason", "est_amount_paise", "final_weight_kg", "final_price_per_kg",
               "bill_adjustment_paise", "bill_note", "bill_finalized_at", "dim_v"]


def fields_for(job) -> list[str]:
    return JOB_FIELDS + LIFE_FIELDS if job.confirmed_at is not None or job.status in ("pending", "in_progress", "cancelled") else JOB_FIELDS


def audit(s: Session, user: User | None, entity: str, entity_id: int, action: str, before=None, after=None) -> None:
    s.add(AuditLog(user_id=user.id if user else None, entity=entity, entity_id=entity_id, action=action,
                   before=before, after=after))


def default_density(s: Session) -> Decimal:
    return s.scalars(select(Material).order_by(Material.id)).first().density


def customer_key(name: str) -> str:
    return " ".join(name.split()).lower()


def get_customer(s: Session, customer_id: int, *, allow_merged: bool = False) -> Customer:
    """The one customer lookup: a merged-away customer is hidden (NotFound) unless `allow_merged`."""
    c = s.get(Customer, customer_id)
    if c is None or (c.merged_into_id is not None and not allow_merged):
        raise NotFound(f"customer {customer_id}")
    return c


def get_or_create_customer(s: Session, user: User, name: str) -> Customer:
    key = customer_key(name)
    if not key:
        raise ValueError("customer name is required")
    _write_lock(s)         # a concurrent first order for the same new name waits here, then finds the row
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
    """The bill is the calculated amount plus the order's bill adjustment (whole rupees, set at completion)."""
    adjustment = job.bill_adjustment_paise or 0
    if f.amount_rupees * 100 + adjustment < 0:
        raise ValueError("the bill adjustment cannot make the bill negative")
    job.amount_paise = f.amount_rupees * 100 + adjustment
    job.sheet_weight_kg, job.waste_kg, job.sheet_cost = f.sheet_weight_kg, f.waste_kg, f.sheet_cost
    job.scrap_value, job.profit = f.scrap_value, f.profit + Decimal(adjustment // 100)


def check_mode(s: Session, mode_id: int | None) -> None:
    """New records may only use a payment mode that exists and is active (old records keep resolving the name)."""
    if mode_id is None:
        return
    mode = s.get(PaymentMode, mode_id)
    if mode is None:
        raise ValueError("unknown payment mode")
    if not mode.active:
        raise ValueError("payment mode is inactive")


def _check_refs(s: Session, payment_mode_id: int | None, estimate_id: int | None = None) -> None:
    check_mode(s, payment_mode_id)
    if estimate_id is not None:
        estimate = s.get(Estimate, estimate_id)
        if estimate is None or estimate.deleted_at is not None:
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
    audit(s, user, "job", job.id, "create", after=snapshot(job, fields_for(job)))
    if paid:
        add_payment(s, user, customer_id=job.customer_id, job_id=job.id, paid_on=job.order_date,
                    amount_rupees=job.amount_paise // 100, mode_id=job.payment_mode_id)
    return job


def resolve_rates(s: Session, sheet_cost_per_kg=None, scrap_per_kg=None) -> tuple:
    """(sheet, scrap, rates_source). Both given -> 'entered'; neither -> the owner's defaults, 'default' (D-6)."""
    if (sheet_cost_per_kg is None) != (scrap_per_kg is None):
        raise ValueError("enter both sheet_cost_per_kg and scrap_per_kg, or neither")
    if sheet_cost_per_kg is not None:
        return calc.d(sheet_cost_per_kg), calc.d(scrap_per_kg), "entered"
    from rinaaz import settings_store as ss   # local: settings_store imports this module
    sheet, scrap = (ss.get(s, k) for k in ss.NUMERIC_KEYS)
    if sheet is None or scrap is None:
        raise ValueError("default rates have not been set by the owner")
    return sheet, scrap, "default"


def create_job(s: Session, user: User, *, customer_name: str, order_date: date, width_in, height_in, thickness_mm,
               pieces: int, weight_kg, price_per_kg, sheet_cost_per_kg=None, scrap_per_kg=None, density=None,
               payment_mode_id: int | None = None, paid: bool = False, estimate_id: int | None = None,
               notes: str | None = None) -> Job:
    sheet_rate, scrap_rate, rates_source = resolve_rates(s, sheet_cost_per_kg, scrap_per_kg)
    inputs = dict(width_in=calc.d(width_in), height_in=calc.d(height_in), thickness_mm=calc.d(thickness_mm),
                  pieces=pieces, weight_kg=calc.d(weight_kg), price_per_kg=calc.d(price_per_kg),
                  density=calc.d(density) if density is not None else default_density(s),
                  sheet_cost_per_kg=sheet_rate, scrap_per_kg=scrap_rate)
    figures = _cut_figures(inputs)   # validate everything before anything is written
    _check_refs(s, payment_mode_id, estimate_id)
    if estimate_id is not None:
        from rinaaz import orders
        existing = orders.live_order_of(s, estimate_id)
        if existing is not None:
            raise Conflict(f"this estimate is already order #{existing.order_no}")
    customer = get_or_create_customer(s, user, customer_name)
    job = Job(kind="cut", customer_id=customer.id, order_date=order_date, **inputs, rates_source=rates_source,
              payment_mode_id=payment_mode_id, estimate_id=estimate_id, notes=notes, created_by=user.id,
              status="completed", completed_at=datetime.now(timezone.utc), completed_by=user.id, dim_v=DIM_V)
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
              profit=Decimal(amount_rupees), payment_mode_id=payment_mode_id, notes=notes, created_by=user.id,
              status="completed", completed_at=datetime.now(timezone.utc), completed_by=user.id, dim_v=DIM_V)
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


def job_for_update(s: Session, job_id: int) -> Job:
    """The order as it is now, with the write lock held: nobody else can change it between this read and our write."""
    from rinaaz import payments as pay
    pay._write_lock(s)
    s.get(Job, job_id, populate_existing=True)      # the request may have read it before the lock
    return get_job(s, job_id)


def update_job(s: Session, user: User, job_id: int, **changes) -> Job:
    """Only fields named in `changes` are touched, so editing a customer or weight never re-dates the order."""
    job = job_for_update(s, job_id)
    if job.status == "cancelled":
        raise ValueError("a cancelled order cannot be edited")
    if job.status in ("pending", "in_progress"):
        from rinaaz import orders
        return orders.update_open(s, user, job, changes)
    if job.kind != "cut":
        raise ValueError("only cut orders can be edited with update_job")
    unknown = set(changes) - EDITABLE
    if unknown:
        raise ValueError(f"cannot edit: {sorted(unknown)}")
    coerced = {k: calc.d(v) if k in DECIMAL_FIELDS else v for k, v in changes.items()}
    candidate = {k: getattr(job, k) for k in CUT_INPUTS} | coerced
    figures = _cut_figures(candidate)   # raises before the job is touched
    if coerced.get("payment_mode_id") != job.payment_mode_id:   # an unchanged (possibly deactivated) mode is fine
        _check_refs(s, coerced.get("payment_mode_id"))
    before = snapshot(job, fields_for(job))
    for k, v in coerced.items():
        setattr(job, k, v)
    if {"sheet_cost_per_kg", "scrap_per_kg"} & coerced.keys():
        job.rates_source = "entered"     # the owner has now seen/typed the real rates (D-6)
    _apply_figures(job, figures)
    job.updated_at = datetime.now(timezone.utc)
    audit(s, user, "job", job.id, "update", before=before, after=snapshot(job, fields_for(job)))
    trim_overpaid(s, user, job)
    if job.status == "completed" and job.bill_finalized_at is not None:      # an order completed through the lifecycle
        job.final_weight_kg, job.final_price_per_kg = job.weight_kg, job.price_per_kg
        if job.amount_paise != before["amount_paise"]:
            from rinaaz import orders
            orders.event(s, user, job, "bill_changed", details={"before_amount_paise": before["amount_paise"],
                                                                "after_amount_paise": job.amount_paise})
    return job


EXTRA_EDITABLE = ("order_date", "amount_rupees", "payment_mode_id", "notes")
UNSET = object()        # payment_mode_id / notes: omitted = untouched, None = cleared


def update_extra_cutting(s: Session, user: User, job_id: int, *, order_date: date | None = None,
                         amount_rupees: int | None = None, payment_mode_id=UNSET, notes=UNSET) -> Job:
    """Edit an extra-cutting order. Only the fields given are touched; profit stays equal to the amount; cash above a
    lowered amount becomes customer credit."""
    job = job_for_update(s, job_id)
    if job.kind != "extra_cutting":
        raise ValueError("only extra cutting orders can be edited with update_extra_cutting")
    if amount_rupees is not None:
        _require_int_amount(amount_rupees)
        if amount_rupees <= 0:
            raise ValueError("amount must be greater than 0")
    if payment_mode_id not in (UNSET, None) and payment_mode_id != job.payment_mode_id:   # an unchanged old mode is fine
        check_mode(s, payment_mode_id)
    before = snapshot(job, fields_for(job))
    if order_date is not None:
        job.order_date = order_date
    for k, v in (("payment_mode_id", payment_mode_id), ("notes", notes)):
        if v is not UNSET:
            setattr(job, k, v)
    if amount_rupees is not None:
        job.amount_paise, job.profit = amount_rupees * 100, Decimal(amount_rupees)
    job.updated_at = datetime.now(timezone.utc)
    audit(s, user, "job", job.id, "update", before=before, after=snapshot(job, fields_for(job)))
    trim_overpaid(s, user, job)
    return job


JOB_SORTS = {"order_date": Job.order_date, "order_no": Job.order_no, "amount": Job.amount_paise}


def list_jobs(s: Session, *, q: str | None = None, status: str | None = None, start: date | None = None,
              end: date | None = None, customer_id: int | None = None, kind: str | None = None,
              rates_source: str | None = None, lifecycle: str | None = None, sort: str = "order_date",
              order: str = "desc", limit: int | None = 50, offset: int = 0) -> tuple[list[tuple[Job, str, int]], int]:
    """Live orders -> ([(job, customer_name, paid_paise)], total). Everything is SQL: one grouped payments subquery
    decides PAID/DUE, so `total` is right with any filter. `q` = customer name contains OR order number equals digits.
    Ties break on id, in the sort direction, so pages never overlap or skip. limit=None returns every match (exports)."""
    if sort not in JOB_SORTS or order not in ("asc", "desc"):
        raise ValueError("sort must be order_date, order_no or amount; order asc or desc")
    status = status.upper() if status else None
    if status not in (None, "PAID", "DUE", "OPEN") or kind not in (None, "cut", "extra_cutting") \
            or rates_source not in (None, "entered", "default") \
            or lifecycle not in (None, "legacy", "pending", "in_progress", "completed", "cancelled"):
        raise ValueError("invalid status, kind, rates_source or lifecycle")
    paid = (select(Payment.job_id.label("job_id"), func.sum(Payment.amount_paise).label("paid"))
            .where(LIVE, Payment.job_id.is_not(None)).group_by(Payment.job_id).subquery())
    paid_col = func.coalesce(paid.c.paid, 0)
    names = Job.__table__.join(Customer, Customer.id == Job.customer_id)
    where = [Job.deleted_at.is_(None)]
    if q and q.strip():
        digits = q.strip()
        like = Customer.name_key.contains(customer_key(q), autoescape=True)
        is_number = digits.isascii() and digits.isdigit() and len(digits) <= 15     # keeps the bind inside SQLite's int
        where.append(or_(like, Job.order_no == int(digits)) if is_number else like)
    if status == "OPEN":                     # no bill yet (pending, in progress) or cancelled
        where.append(Job.status.not_in(BILLED))
    elif status:                             # PAID / DUE are about billed orders only
        where.append(Job.status.in_(BILLED))
        where.append(paid_col >= Job.amount_paise if status == "PAID" else paid_col < Job.amount_paise)
    if lifecycle is not None:
        where.append(Job.status == lifecycle)
    if start is not None:
        where.append(Job.order_date >= start)
    if end is not None:
        where.append(Job.order_date < end)
    if customer_id is not None:
        where.append(Job.customer_id == customer_id)
    if kind is not None:
        where.append(Job.kind == kind)
    if rates_source is not None:
        where.append(Job.rates_source == rates_source)
    joined = names.outerjoin(paid, paid.c.job_id == Job.id)
    total = s.scalar(select(func.count()).select_from(joined if status else names).where(*where))
    direction = (lambda c: c.desc()) if order == "desc" else (lambda c: c.asc())
    rows = s.execute(select(Job, Customer.name, paid_col).select_from(joined).where(*where)
                     .order_by(direction(JOB_SORTS[sort]), direction(Job.id)).limit(limit).offset(offset)).all()
    return [(j, name, p) for j, name, p in rows], total


def prefill_rates(s: Session) -> dict:
    """Rates to prefill an owner's new order (D-7): the newest live owner-entered order, else the settings defaults
    (only when both are set), else nulls."""
    last = s.scalars(select(Job).where(Job.deleted_at.is_(None), Job.rates_source == "entered",
                                       Job.sheet_cost_per_kg.is_not(None), Job.scrap_per_kg.is_not(None))
                     .order_by(Job.id.desc()).limit(1)).first()
    if last is not None:
        return {"sheet_cost_per_kg": last.sheet_cost_per_kg, "scrap_per_kg": last.scrap_per_kg,
                "source": "last_order", "from_order_no": last.order_no}
    try:
        sheet, scrap, _ = resolve_rates(s)
    except ValueError:
        return {"sheet_cost_per_kg": None, "scrap_per_kg": None, "source": None, "from_order_no": None}
    return {"sheet_cost_per_kg": sheet, "scrap_per_kg": scrap, "source": "settings", "from_order_no": None}


def job_history(s: Session, job_id: int) -> list:
    """[(AuditLog, username)] of one order (also after it was deleted), newest first."""
    if s.get(Job, job_id) is None:
        raise NotFound(f"job {job_id}")
    return s.execute(select(AuditLog, User.username).outerjoin(User, User.id == AuditLog.user_id)
                     .where(AuditLog.entity == "job", AuditLog.entity_id == job_id)
                     .order_by(AuditLog.id.desc())).all()


def soft_delete_job(s: Session, user: User, job_id: int, reason: str) -> None:
    if not reason.strip():
        raise ValueError("a reason is required")
    job = job_for_update(s, job_id)
    before = snapshot(job, fields_for(job))
    job.deleted_at, job.delete_reason = datetime.now(timezone.utc), reason.strip()
    audit(s, user, "job", job.id, "delete", before=before, after=snapshot(job, fields_for(job)))
    detach_job_payments(s, user, job)


ESTIMATE_RENAMES = {"scrap_value": "est_scrap_value", "margin_incl_scrap": "margin_incl_est_scrap"}   # unrealized (D-1)


DIM_V = 2        # estimates saved with `height_in` / `width_in`; older ones hold `side_a_in` / `side_b_in` (D-23)


def estimate_calc(s: Session, *, height_in, width_in, density=None, sheet_cost_per_kg=None, scrap_per_kg=None,
                  **inputs) -> tuple[dict, dict]:
    """(resolved inputs, results). Omitted rates -> the owner's defaults, omitted density -> Material (D-6, D-9).
    The plate weight is symmetric in the two sizes, so height/width only matter for what is stored and shown."""
    sheet, scrap, _ = resolve_rates(s, sheet_cost_per_kg, scrap_per_kg)
    inputs |= dict(density=calc.d(density) if density is not None else default_density(s),
                   sheet_cost_per_kg=sheet, scrap_per_kg=scrap)
    f = calc.estimate_figures(side_a_in=height_in, side_b_in=width_in, **inputs)
    stored = dict(height_in=height_in, width_in=width_in, dim_v=DIM_V, **inputs)
    return stored, {ESTIMATE_RENAMES.get(k, k): v for k, v in f.__dict__.items()}


def save_estimate(s: Session, user: User, *, customer_name: str | None, note: str | None = None, **given) -> Estimate:
    """given: pieces, height_in, width_in, thickness_mm, sell_per_kg, loss_share; optional density and both rates."""
    inputs, results = estimate_calc(s, **given)
    customer = get_or_create_customer(s, user, customer_name) if customer_name else None
    e = Estimate(customer_id=customer.id if customer else None, created_by=user.id, note=note or None,
                 inputs={k: str(calc.d(v)) for k, v in inputs.items()},
                 results={k: str(v) for k, v in results.items()})
    s.add(e)
    s.flush()
    audit(s, user, "estimate", e.id, "create", after={"inputs": e.inputs, "note": e.note})
    return e


def delete_estimate(s: Session, user: User, estimate_id: int, reason: str) -> Estimate:
    """Removes a quotation made by mistake (soft: it stays in the history with who and why). Refused while a live order
    was made from it: cancel or delete that order first."""
    from rinaaz import orders
    from rinaaz import payments as pay
    reason = (reason or "").strip()
    if not reason:
        raise ValueError("a reason is required")
    pay._write_lock(s)      # an order may be being made from it at this moment
    e = s.get(Estimate, estimate_id)
    if e is None or e.deleted_at is not None:
        raise NotFound(f"estimate {estimate_id}")
    live = orders.live_order_of(s, e.id)
    if live is not None:
        raise Conflict(f"order #{live.order_no} was made from this estimate: delete or cancel that order first")
    e.deleted_at, e.deleted_by, e.delete_reason = datetime.now(timezone.utc), user.id, reason
    s.flush()
    audit(s, user, "estimate", e.id, "delete", before={"deleted": False}, after={"deleted": True, "reason": reason})
    return e


def list_estimates(s: Session, *, q: str | None = None, limit: int = 50, offset: int = 0) -> tuple[list[Estimate], int]:
    """Newest first. `q` = case-insensitive substring of the customer name or the note."""
    where = [Estimate.deleted_at.is_(None)]
    if q and q.strip():
        where.append(or_(Customer.name_key.contains(customer_key(q), autoescape=True),
                         func.lower(Estimate.note).contains(q.strip().lower(), autoescape=True)))
    src = Estimate.__table__.outerjoin(Customer, Customer.id == Estimate.customer_id)
    total = s.scalar(select(func.count()).select_from(src).where(*where))
    rows = s.scalars(select(Estimate).select_from(src).where(*where).order_by(Estimate.id.desc())
                     .limit(limit).offset(offset)).all()
    return rows, total


def order_draft(s: Session, estimate_id: int) -> dict:
    """Prefill for a new order (D-11): sizes, thickness, pieces, price and the forecast (usable) weight as a hint only."""
    e = s.get(Estimate, estimate_id)
    if e is None or e.deleted_at is not None:
        raise NotFound(f"estimate {estimate_id}")
    i = e.inputs
    legacy = "dim_v" not in i               # saved when the sizes were "Side A" / "Side B": keep the mapping it always had
    width, height = (i["side_a_in"], i["side_b_in"]) if legacy else (i["width_in"], i["height_in"])
    return {"customer_name": s.get(Customer, e.customer_id).name if e.customer_id else None,
            "width_in": calc.d(width), "height_in": calc.d(height), "legacy_sizes": legacy,
            "thickness_mm": calc.d(i["thickness_mm"]), "pieces": int(i["pieces"]),
            "price_per_kg": calc.d(i["sell_per_kg"]), "estimate_id": e.id,
            "forecast_weight_kg": calc.d(e.results["usable_weight_kg"])}


# Payment logic lives in rinaaz.payments; re-exported so existing callers keep working (bottom import: cycle).
from rinaaz.payments import (BILLED, LIVE, add_payment, apply_credit, customer_balance, customer_credit,  # noqa: E402,F401
                             detach_job_payments, dues, forfeit_credit, job_status, list_credit_moves, list_payments,
                             paid_paise, refund_credit, settle_oldest_first, trim_overpaid, void_forfeiture,
                             void_refund, void_payment, _write_lock)
