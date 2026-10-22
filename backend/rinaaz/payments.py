"""Payments, credit, void, detach and dues (D-2..D-5). Callers own the transaction; every write is audited.

Money model: an order owes max(amount - non-voided payments linked to it, 0). A payment with job_id NULL is customer
credit. Outstanding (sum of owed) and credit (sum of unlinked) are never netted. Voided rows count nowhere.
`services` re-exports the public names; it is imported at the bottom to break the import cycle."""
from datetime import date, datetime, timezone

from sqlalchemy import func, select, text
from sqlalchemy.orm import Session

from rinaaz.models import Customer, Job, Payment, User

PAYMENT_FIELDS = ["customer_id", "job_id", "paid_on", "amount_paise", "mode_id", "note", "voided_at", "void_reason"]
CREDIT_NOTE = "credit from overpayment"
LIVE = Payment.voided_at.is_(None)


def _write_lock(s: Session) -> None:
    """Take SQLite's write lock BEFORE reading the figures that decide how much money moves.
    ponytail: serialises money writes on the single SQLite writer (a double-clicked "Apply credit" would otherwise
    read the same credit twice); concurrent callers wait on the busy timeout. Per-customer locks if throughput matters."""
    s.execute(text("UPDATE meta SET value=value WHERE key='schema_version'"))


def _snap(p: Payment) -> dict:
    return svc.snapshot(p, PAYMENT_FIELDS)


def _positive_rupees(amount_rupees) -> int:
    svc._require_int_amount(amount_rupees)
    if amount_rupees <= 0:
        raise ValueError("payment must be greater than 0")
    return amount_rupees * 100


def _new(s: Session, user: User, *, customer_id, job_id, paid_on, amount_paise, mode_id, note) -> Payment:
    p = Payment(customer_id=customer_id, job_id=job_id, paid_on=paid_on, amount_paise=amount_paise, mode_id=mode_id,
                note=note, created_by=user.id)
    s.add(p)
    s.flush()
    svc.audit(s, user, "payment", p.id, "create", after=_snap(p))
    return p


# ---------- sums (voided excluded) ----------
def paid_by_job(s: Session, job_ids=None) -> dict[int, int]:
    """{job_id: non-voided linked paise}, one grouped query (chunked for long id lists). All jobs when None."""
    stmt = (select(Payment.job_id, func.sum(Payment.amount_paise))
            .where(LIVE, Payment.job_id.is_not(None)).group_by(Payment.job_id))
    if job_ids is None:
        return dict(s.execute(stmt).all())
    ids = list(job_ids)
    out: dict[int, int] = {}
    for i in range(0, len(ids), 500):
        out.update(s.execute(stmt.where(Payment.job_id.in_(ids[i:i + 500]))).all())
    return out


def paid_paise(s: Session, job_id: int) -> int:
    return s.scalar(select(func.coalesce(func.sum(Payment.amount_paise), 0)).where(LIVE, Payment.job_id == job_id))


def job_status(s: Session, job: Job) -> str:
    """Derived, never typed: PAID when linked payments cover the amount."""
    return "PAID" if paid_paise(s, job.id) >= job.amount_paise else "DUE"


def _open_orders(s: Session, customer_id: int) -> list[list]:
    """[[job, owed_paise]] for the customer's live orders that still owe something, oldest first."""
    jobs = s.scalars(select(Job).where(Job.customer_id == customer_id, Job.deleted_at.is_(None))
                     .order_by(Job.order_date, Job.order_no)).all()
    paid = paid_by_job(s, [j.id for j in jobs])
    return [[j, owed] for j in jobs if (owed := j.amount_paise - paid.get(j.id, 0)) > 0]


def customer_balance(s: Session, customer_id: int) -> dict:
    jobs = s.execute(select(Job.id, Job.amount_paise).where(Job.customer_id == customer_id,
                                                           Job.deleted_at.is_(None))).all()
    paid = paid_by_job(s, [j.id for j in jobs])
    total = lambda *where: s.scalar(select(func.coalesce(func.sum(Payment.amount_paise), 0))   # noqa: E731
                                    .where(LIVE, Payment.customer_id == customer_id, *where))
    return {"invoiced_paise": sum(a for _, a in jobs),
            "collected_paise": total(),
            "outstanding_paise": sum(max(a - paid.get(i, 0), 0) for i, a in jobs),
            "credit_paise": total(Payment.job_id.is_(None))}


def dues(s: Session, limit: int | None = 50, offset: int = 0) -> dict:
    """Customers with outstanding > 0, biggest first. total/total_outstanding cover every such customer, not just
    the page; total_credit is the credit held for ALL customers (money held on their behalf). limit=None = all."""
    paid = (select(Payment.job_id.label("job_id"), func.sum(Payment.amount_paise).label("paid"))
            .where(LIVE, Payment.job_id.is_not(None)).group_by(Payment.job_id).subquery())
    owed = Job.amount_paise - func.coalesce(paid.c.paid, 0)
    open_jobs = (select(Job.customer_id, Job.order_date, owed.label("owed"))
                 .outerjoin(paid, paid.c.job_id == Job.id).where(Job.deleted_at.is_(None), owed > 0).subquery())
    per_customer = (select(open_jobs.c.customer_id, func.sum(open_jobs.c.owed).label("outstanding"),
                           func.min(open_jobs.c.order_date).label("oldest"), func.count().label("open_orders"))
                    .group_by(open_jobs.c.customer_id).subquery())
    credit = (select(Payment.customer_id, func.sum(Payment.amount_paise).label("credit"))
              .where(LIVE, Payment.job_id.is_(None)).group_by(Payment.customer_id).subquery())
    base = (select(per_customer.c.customer_id, Customer.name, Customer.phone, per_customer.c.outstanding,
                   func.coalesce(credit.c.credit, 0).label("credit"), per_customer.c.oldest, per_customer.c.open_orders)
            .join(Customer, Customer.id == per_customer.c.customer_id)
            .outerjoin(credit, credit.c.customer_id == per_customer.c.customer_id))
    page = s.execute(base.order_by(per_customer.c.outstanding.desc(), Customer.name).limit(limit).offset(offset)).all()
    sub = base.subquery()
    total, out = s.execute(select(func.count(), func.coalesce(func.sum(sub.c.outstanding), 0))).one()
    cred = s.scalar(select(func.coalesce(func.sum(Payment.amount_paise), 0)).where(LIVE, Payment.job_id.is_(None)))
    return {"items": [{"customer_id": r.customer_id, "name": r.name, "phone": r.phone,
                       "outstanding_paise": r.outstanding, "credit_paise": r.credit,
                       "oldest_due_date": r.oldest, "open_orders": r.open_orders} for r in page],
            "total": total, "total_outstanding_paise": out, "total_credit_paise": cred}


# ---------- writes ----------
def add_payment(s: Session, user: User, *, customer_id: int, paid_on: date, amount_rupees: int,
                job_id: int | None = None, mode_id: int | None = None, note: str | None = None) -> list[Payment]:
    """With job_id the linked part is min(amount, owed); the excess (or all of it) becomes a credit row."""
    amount = _positive_rupees(amount_rupees)
    _write_lock(s)
    svc.get_customer(s, customer_id)        # a merged-away customer is hidden, as in the customer routes
    svc.check_mode(s, mode_id)
    linked = 0
    if job_id is not None:
        job = svc.get_job(s, job_id)
        if job.customer_id != customer_id:
            raise ValueError("job belongs to a different customer")
        linked = min(amount, max(job.amount_paise - paid_paise(s, job_id), 0))
    common = dict(customer_id=customer_id, paid_on=paid_on, mode_id=mode_id)
    made = []
    if linked:
        made.append(_new(s, user, job_id=job_id, amount_paise=linked, note=note, **common))
    if amount > linked:
        credit_note = note if job_id is None else (CREDIT_NOTE if linked or not note else f"{CREDIT_NOTE} | {note}")
        made.append(_new(s, user, job_id=None, amount_paise=amount - linked, note=credit_note, **common))
    return made


def settle_oldest_first(s: Session, user: User, *, customer_id: int, paid_on: date, amount_rupees: int,
                        mode_id: int | None = None, note: str | None = None) -> list[Payment]:
    """Apply a customer payment to the oldest open orders; any remainder is kept as unallocated credit."""
    remaining = _positive_rupees(amount_rupees)
    _write_lock(s)
    svc.get_customer(s, customer_id)        # a merged-away customer is hidden, as in the customer routes
    svc.check_mode(s, mode_id)
    common = dict(customer_id=customer_id, paid_on=paid_on, mode_id=mode_id, note=note)
    made = []
    for job, owed in _open_orders(s, customer_id):
        if remaining <= 0:
            break
        part = min(owed, remaining)
        made.append(_new(s, user, job_id=job.id, amount_paise=part, **common))
        remaining -= part
    if remaining > 0:
        made.append(_new(s, user, job_id=None, amount_paise=remaining, **{**common, "note": note or "unallocated credit"}))
    return made


def void_payment(s: Session, user: User, payment_id: int, reason: str) -> Payment:
    reason = (reason or "").strip()
    if not reason:
        raise ValueError("a reason is required")
    _write_lock(s)
    p = s.get(Payment, payment_id)
    if p is None:
        raise svc.NotFound(f"payment {payment_id}")
    if p.voided_at is not None:
        raise ValueError("payment is already voided")
    before = _snap(p)
    p.voided_at, p.void_reason, p.voided_by = datetime.now(timezone.utc), reason, user.id
    svc.audit(s, user, "payment", p.id, "void", before=before, after=_snap(p))
    return p


def apply_credit(s: Session, user: User, customer_id: int) -> list[Payment]:
    """Move the customer's credit (oldest first) onto their oldest open orders. A credit row that fits moves whole
    (job_id set); one that is too big is split (reduced, plus a new linked row). Total collected never changes."""
    _write_lock(s)
    svc.get_customer(s, customer_id)        # a merged-away customer is hidden, as in the customer routes
    credits = list(s.scalars(select(Payment).where(LIVE, Payment.customer_id == customer_id, Payment.job_id.is_(None))
                             .order_by(Payment.paid_on, Payment.id)))
    made = []
    for job, owed in _open_orders(s, customer_id):
        while owed > 0 and credits:
            c = credits[0]
            before = _snap(c)
            tag = f"applied to order #{job.order_no}"
            if c.amount_paise <= owed:
                c.job_id, c.note = job.id, f"{c.note} | {tag}" if c.note else tag
                svc.audit(s, user, "payment", c.id, "update", before=before, after=_snap(c))
                made.append(credits.pop(0))
                owed -= c.amount_paise
            else:
                c.amount_paise -= owed
                svc.audit(s, user, "payment", c.id, "update", before=before, after=_snap(c))
                new = Payment(customer_id=customer_id, job_id=job.id, paid_on=c.paid_on, amount_paise=owed,
                              mode_id=c.mode_id, note=f"{c.note} | {tag}" if c.note else tag, created_by=c.created_by)
                s.add(new)
                s.flush()
                svc.audit(s, user, "payment", new.id, "create", after=_snap(new))
                made.append(new)
                owed = 0
    return made


def detach_job_payments(s: Session, user: User, job: Job) -> None:
    """Deleting an order keeps its cash: non-voided payments become customer credit (D-4)."""
    _write_lock(s)
    tag = f"order #{job.order_no} deleted"
    for p in s.scalars(select(Payment).where(LIVE, Payment.job_id == job.id).order_by(Payment.id)):
        before = _snap(p)
        p.job_id, p.note = None, f"{p.note}; {tag}" if p.note else tag
        svc.audit(s, user, "payment", p.id, "detach", before=before, after=_snap(p))


def trim_overpaid(s: Session, user: User, job: Job) -> None:
    """After an order's amount is lowered, cash above the new amount becomes credit (collected total unchanged).
    Walks the order's live payments newest first: a row that fits in the excess is detached whole, a bigger row is
    reduced and a new credit row holds the excess."""
    _write_lock(s)
    excess = paid_paise(s, job.id) - job.amount_paise
    if excess <= 0:
        return
    tag = f"credit from lowered order #{job.order_no}"
    for p in s.scalars(select(Payment).where(LIVE, Payment.job_id == job.id)
                       .order_by(Payment.paid_on.desc(), Payment.id.desc())).all():
        if excess <= 0:
            break
        before = _snap(p)
        if p.amount_paise <= excess:
            excess -= p.amount_paise
            p.job_id, p.note = None, f"{p.note} | {tag}" if p.note else tag
            svc.audit(s, user, "payment", p.id, "detach", before=before, after=_snap(p))
        else:
            p.amount_paise -= excess
            svc.audit(s, user, "payment", p.id, "update", before=before, after=_snap(p))
            _new(s, user, customer_id=p.customer_id, job_id=None, paid_on=p.paid_on, amount_paise=excess,
                 mode_id=p.mode_id, note=tag)
            excess = 0


def list_payments(s: Session, *, customer_id: int | None = None, job_id: int | None = None, start: date | None = None,
                  end: date | None = None, include_voided: bool = False, limit: int | None = 50,
                  offset: int = 0) -> tuple[list[Payment], int]:
    """Newest first (paid_on, then id). start <= paid_on < end. Returns (page, total). limit=None = all (exports)."""
    where = []
    if customer_id is not None:
        where.append(Payment.customer_id == customer_id)
    if job_id is not None:
        where.append(Payment.job_id == job_id)
    if start is not None:
        where.append(Payment.paid_on >= start)
    if end is not None:
        where.append(Payment.paid_on < end)
    if not include_voided:
        where.append(LIVE)
    total = s.scalar(select(func.count()).select_from(Payment).where(*where))
    page = s.scalars(select(Payment).where(*where).order_by(Payment.paid_on.desc(), Payment.id.desc())
                     .limit(limit).offset(offset)).all()
    return list(page), total


from rinaaz import services as svc  # noqa: E402  (bottom import: services re-exports this module)
