"""Payments, credit, void, detach, refunds and dues (D-2..D-5, spec C.4/D.2). Callers own the transaction; every write
is audited.

Money model: a billed order (legacy or completed) owes max(amount - non-voided payments linked to it, 0). A payment with
job_id NULL is customer credit. Credit = unlinked payments - refunds - forfeitures (all non-voided). Outstanding (sum
of owed) and credit are never netted. Voided rows count nowhere. An order that is not billed yet (pending or in progress)
has amount 0, so it owes nothing; money paid against it is an advance and stays linked after the final bill.

A payment is never edited silently: every change of its amount or order goes through `_adjust`, which writes the audit
row and an immutable `payment_adjustments` row (a database trigger refuses a change without one).
`services` re-exports the public names; it is imported at the bottom to break the import cycle."""
from datetime import date, datetime, timezone

from sqlalchemy import func, select, text
from sqlalchemy.orm import Session

from rinaaz.models import (AuditLog, CreditForfeiture, Customer, CustomerRefund, Job, Payment, PaymentAdjustment, User)

PAYMENT_FIELDS = ["customer_id", "job_id", "paid_on", "amount_paise", "mode_id", "note", "voided_at", "void_reason",
                  "reference", "purpose"]
CREDIT_NOTE = "credit from overpayment"
LIVE = Payment.voided_at.is_(None)
BILLED = ("legacy", "completed")                 # orders that carry a bill; the others owe nothing yet
REFERENCE_MAX = 80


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


def _reference(reference: str | None) -> str | None:
    reference = (reference or "").strip() or None
    if reference is not None and len(reference) > REFERENCE_MAX:
        raise ValueError(f"reference is too long (max {REFERENCE_MAX})")
    return reference


def _new(s: Session, user: User, *, customer_id, job_id, paid_on, amount_paise, mode_id, note, reference=None,
         purpose="part", created_by=None, audited=True) -> Payment:
    p = Payment(customer_id=customer_id, job_id=job_id, paid_on=paid_on, amount_paise=amount_paise, mode_id=mode_id,
                note=note, reference=reference, purpose=purpose, created_by=created_by or user.id,
                orig_amount_paise=amount_paise, orig_job_id=job_id, orig_source="insert")
    s.add(p)
    s.flush()
    if audited:
        svc.audit(s, user, "payment", p.id, "create", after=_snap(p))
    return p


def _adjust(s: Session, user: User, p: Payment, *, kind: str, amount_paise: int, job_id: int | None, reason: str,
            note: str | None, action: str = "update", counterpart: Payment | None = None) -> None:
    """Change a payment's amount and/or order in place and leave the immutable record that explains it."""
    before = _snap(p)
    audit_row = AuditLog(user_id=user.id, entity="payment", entity_id=p.id, action=action, before=before,
                         after={**before, "amount_paise": amount_paise, "job_id": job_id, "note": note})
    s.add(audit_row)
    s.flush()
    seq = (s.scalar(select(func.max(PaymentAdjustment.seq)).where(PaymentAdjustment.payment_id == p.id)) or 0) + 1
    s.add(PaymentAdjustment(payment_id=p.id, seq=seq, kind=kind, before_amount_paise=p.amount_paise,
                            before_job_id=p.job_id, after_amount_paise=amount_paise, after_job_id=job_id,
                            counterpart_payment_id=counterpart.id if counterpart is not None else None,
                            reason=reason, user_id=user.id, audit_id=audit_row.id))
    s.flush()
    p.amount_paise, p.job_id, p.note = amount_paise, job_id, note


def _tagged(note: str | None, tag: str, sep: str = " | ") -> str:
    return f"{note}{sep}{tag}" if note else tag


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
    """Derived, never typed: PAID when linked payments cover the bill, DUE when they do not, OPEN while there is no
    bill yet (pending, in progress) or the order was cancelled."""
    if job.status not in BILLED:
        return "OPEN"
    return "PAID" if paid_paise(s, job.id) >= job.amount_paise else "DUE"


def _open_orders(s: Session, customer_id: int) -> list[list]:
    """[[job, owed_paise]] for the customer's live orders that still owe something, oldest first."""
    jobs = s.scalars(select(Job).where(Job.customer_id == customer_id, Job.deleted_at.is_(None))
                     .order_by(Job.order_date, Job.order_no)).all()
    paid = paid_by_job(s, [j.id for j in jobs])
    return [[j, owed] for j in jobs if (owed := j.amount_paise - paid.get(j.id, 0)) > 0]


# ---------- customer credit (unlinked payments - refunds - forfeitures) ----------
def credit_by_customer(s: Session, customer_ids=None) -> dict[int, int]:
    """{customer_id: credit paise} for customers that have any record (all when `customer_ids` is None): one query."""
    ids = None if customer_ids is None else list(customer_ids)
    leg = lambda model, sign, *where: select(                                             # noqa: E731
        model.customer_id.label("cid"), (sign * model.amount_paise).label("amt")).where(
        model.voided_at.is_(None), *where, *([] if ids is None else [model.customer_id.in_(ids)]))
    rows = leg(Payment, 1, Payment.job_id.is_(None)).union_all(leg(CustomerRefund, -1), leg(CreditForfeiture, -1)).subquery()
    return dict(s.execute(select(rows.c.cid, func.sum(rows.c.amt)).group_by(rows.c.cid)).all())


def customer_credit(s: Session, customer_id: int) -> int:
    return credit_by_customer(s, [customer_id]).get(customer_id, 0)


def total_credit(s: Session) -> int:
    total = lambda model, *where: s.scalar(select(func.coalesce(func.sum(model.amount_paise), 0))   # noqa: E731
                                           .where(model.voided_at.is_(None), *where))
    return total(Payment, Payment.job_id.is_(None)) - total(CustomerRefund) - total(CreditForfeiture)


def customer_balance(s: Session, customer_id: int) -> dict:
    jobs = s.execute(select(Job.id, Job.amount_paise).where(Job.customer_id == customer_id,
                                                           Job.deleted_at.is_(None))).all()
    paid = paid_by_job(s, [j.id for j in jobs])
    total = lambda *where: s.scalar(select(func.coalesce(func.sum(Payment.amount_paise), 0))   # noqa: E731
                                    .where(LIVE, Payment.customer_id == customer_id, *where))
    out = lambda model: s.scalar(select(func.coalesce(func.sum(model.amount_paise), 0)).where(   # noqa: E731
        model.voided_at.is_(None), model.customer_id == customer_id))
    return {"invoiced_paise": sum(a for _, a in jobs),
            "collected_paise": total(),
            "outstanding_paise": sum(max(a - paid.get(i, 0), 0) for i, a in jobs),
            "credit_paise": customer_credit(s, customer_id),
            "refunded_paise": out(CustomerRefund), "forfeited_paise": out(CreditForfeiture)}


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
    base = (select(per_customer.c.customer_id, Customer.name, Customer.phone, per_customer.c.outstanding,
                   per_customer.c.oldest, per_customer.c.open_orders)
            .join(Customer, Customer.id == per_customer.c.customer_id))
    page = s.execute(base.order_by(per_customer.c.outstanding.desc(), Customer.name).limit(limit).offset(offset)).all()
    sub = base.subquery()
    total, out = s.execute(select(func.count(), func.coalesce(func.sum(sub.c.outstanding), 0))).one()
    credit = credit_by_customer(s, [r.customer_id for r in page])
    return {"items": [{"customer_id": r.customer_id, "name": r.name, "phone": r.phone,
                       "outstanding_paise": r.outstanding, "credit_paise": credit.get(r.customer_id, 0),
                       "oldest_due_date": r.oldest, "open_orders": r.open_orders} for r in page],
            "total": total, "total_outstanding_paise": out, "total_credit_paise": total_credit(s)}


# ---------- writes ----------
def _job_cap(s: Session, job: Job) -> tuple[int, str]:
    """(room for linked money in paise, purpose of a payment aimed at this order). A billed order takes what it still
    owes; one without a bill yet takes an advance up to its estimate; a cancelled order takes nothing."""
    paid = paid_paise(s, job.id)
    if job.status == "cancelled":
        raise ValueError("this order was cancelled; record the payment as customer credit instead")
    if job.status not in BILLED:
        return max((job.est_amount_paise or 0) - paid, 0), "advance"
    return max(job.amount_paise - paid, 0), "part"


def add_payment(s: Session, user: User, *, customer_id: int, paid_on: date, amount_rupees: int,
                job_id: int | None = None, mode_id: int | None = None, note: str | None = None,
                reference: str | None = None) -> list[Payment]:
    """With job_id the linked part is min(amount, room); the excess (or all of it) becomes a credit row."""
    amount = _positive_rupees(amount_rupees)
    reference = _reference(reference)
    _write_lock(s)
    svc.get_customer(s, customer_id)        # a merged-away customer is hidden, as in the customer routes
    svc.check_mode(s, mode_id)
    linked, purpose = 0, "part"
    if job_id is not None:
        job = svc.get_job(s, job_id)
        if job.customer_id != customer_id:
            raise ValueError("job belongs to a different customer")
        room, purpose = _job_cap(s, job)
        linked = min(amount, room)
        if purpose == "part" and linked == room and linked > 0:
            purpose = "final"               # this payment settles the bill
    common = dict(customer_id=customer_id, paid_on=paid_on, mode_id=mode_id, reference=reference)
    made = []
    if linked:
        made.append(_new(s, user, job_id=job_id, amount_paise=linked, note=note, purpose=purpose, **common))
    if amount > linked:
        credit_note = note if job_id is None else (CREDIT_NOTE if linked or not note else f"{CREDIT_NOTE} | {note}")
        made.append(_new(s, user, job_id=None, amount_paise=amount - linked, note=credit_note, purpose="credit",
                         **common))
    return made


def settle_oldest_first(s: Session, user: User, *, customer_id: int, paid_on: date, amount_rupees: int,
                        mode_id: int | None = None, note: str | None = None,
                        reference: str | None = None) -> list[Payment]:
    """Apply a customer payment to the oldest open orders; any remainder is kept as unallocated credit."""
    remaining = _positive_rupees(amount_rupees)
    reference = _reference(reference)
    _write_lock(s)
    svc.get_customer(s, customer_id)        # a merged-away customer is hidden, as in the customer routes
    svc.check_mode(s, mode_id)
    common = dict(customer_id=customer_id, paid_on=paid_on, mode_id=mode_id, note=note, reference=reference)
    made = []
    for job, owed in _open_orders(s, customer_id):
        if remaining <= 0:
            break
        part = min(owed, remaining)
        made.append(_new(s, user, job_id=job.id, amount_paise=part, purpose="final" if part == owed else "part",
                         **common))
        remaining -= part
    if remaining > 0:
        made.append(_new(s, user, job_id=None, amount_paise=remaining, purpose="credit",
                         **{**common, "note": note or "unallocated credit"}))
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
    if p.job_id is None and customer_credit(s, p.customer_id) < p.amount_paise:
        raise ValueError("this credit has already been refunded or forfeited; void that record first")
    before = _snap(p)
    p.voided_at, p.void_reason, p.voided_by = datetime.now(timezone.utc), reason, user.id
    svc.audit(s, user, "payment", p.id, "void", before=before, after=_snap(p))
    return p


def apply_credit(s: Session, user: User, customer_id: int) -> list[Payment]:
    """Move the customer's credit (oldest first) onto their oldest open orders. A credit row that fits moves whole
    (job_id set); one that is too big is split (reduced, plus a new linked row). Credit already refunded or forfeited
    is not available. Total collected never changes."""
    _write_lock(s)
    svc.get_customer(s, customer_id)        # a merged-away customer is hidden, as in the customer routes
    credits = list(s.scalars(select(Payment).where(LIVE, Payment.customer_id == customer_id, Payment.job_id.is_(None))
                             .order_by(Payment.paid_on, Payment.id)))
    budget = customer_credit(s, customer_id)
    made = []
    for job, owed in _open_orders(s, customer_id):
        while owed > 0 and credits and budget > 0:
            c = credits[0]
            take = min(c.amount_paise, owed, budget)
            tag = f"applied to order #{job.order_no}"
            if take == c.amount_paise:
                _adjust(s, user, c, kind="apply_credit", amount_paise=c.amount_paise, job_id=job.id, reason=tag,
                        note=_tagged(c.note, tag))
                made.append(credits.pop(0))
            else:
                new = _new(s, user, customer_id=customer_id, job_id=job.id, paid_on=c.paid_on, amount_paise=take,
                           mode_id=c.mode_id, note=_tagged(c.note, tag), reference=c.reference, purpose="part",
                           created_by=c.created_by, audited=False)
                _adjust(s, user, c, kind="split_reduce", amount_paise=c.amount_paise - take, job_id=None,
                        reason=f"{tag} (part of the credit)", note=c.note, counterpart=new)
                svc.audit(s, user, "payment", new.id, "create", after=_snap(new))
                made.append(new)
            owed -= take
            budget -= take
    return made


def detach_job_payments(s: Session, user: User, job: Job, *, cancelled: bool = False) -> None:
    """Deleting or cancelling an order keeps its cash: non-voided payments become customer credit (D-4, CR-7)."""
    _write_lock(s)
    tag = f"order #{job.order_no} {'cancelled' if cancelled else 'deleted'}"
    kind = "detach_order_cancelled" if cancelled else "detach_order_deleted"
    for p in s.scalars(select(Payment).where(LIVE, Payment.job_id == job.id).order_by(Payment.id)):
        _adjust(s, user, p, kind=kind, amount_paise=p.amount_paise, job_id=None, reason=tag,
                note=_tagged(p.note, tag, "; "), action="detach")


def trim_overpaid(s: Session, user: User, job: Job, *, tag: str | None = None) -> int:
    """After an order's amount is lowered, cash above the new amount becomes credit (collected total unchanged).
    Walks the order's live payments newest first: a row that fits in the excess is detached whole, a bigger row is
    reduced and a new credit row holds the excess. Returns the paise moved to credit."""
    _write_lock(s)
    excess = start = paid_paise(s, job.id) - job.amount_paise
    if excess <= 0:
        return 0
    tag = tag or f"credit from lowered order #{job.order_no}"
    for p in s.scalars(select(Payment).where(LIVE, Payment.job_id == job.id)
                       .order_by(Payment.paid_on.desc(), Payment.id.desc())).all():
        if excess <= 0:
            break
        if p.amount_paise <= excess:
            excess -= p.amount_paise
            _adjust(s, user, p, kind="trim_overpaid", amount_paise=p.amount_paise, job_id=None, reason=tag,
                    note=_tagged(p.note, tag), action="detach")
        else:
            new = _new(s, user, customer_id=p.customer_id, job_id=None, paid_on=p.paid_on, amount_paise=excess,
                       mode_id=p.mode_id, note=tag, reference=p.reference, purpose="credit", audited=False)
            _adjust(s, user, p, kind="split_reduce", amount_paise=p.amount_paise - excess, job_id=p.job_id,
                    reason=tag, note=p.note, counterpart=new)
            svc.audit(s, user, "payment", new.id, "create", after=_snap(new))
            excess = 0
    return start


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


# ---------- refunds and forfeitures (owner decisions; D.2) ----------
REFUND_FIELDS = ["customer_id", "origin_job_id", "refunded_on", "amount_paise", "mode_id", "reference", "reason",
                 "voided_at", "void_reason"]
FORFEIT_FIELDS = ["customer_id", "origin_job_id", "decided_on", "amount_paise", "reason", "voided_at", "void_reason"]


def _credit_move(s: Session, customer_id: int, amount_rupees, reason, origin_job_id) -> tuple[int, str]:
    """Shared checks of a refund or forfeiture: whole positive rupees, a reason, enough credit, a matching order."""
    amount = _positive_rupees(amount_rupees)
    reason = (reason or "").strip()
    if not reason:
        raise ValueError("a reason is required")
    _write_lock(s)
    svc.get_customer(s, customer_id)
    if origin_job_id is not None:
        origin = s.get(Job, origin_job_id)
        if origin is None or origin.customer_id != customer_id:
            raise ValueError("the order does not belong to this customer")
    held = customer_credit(s, customer_id)
    if amount > held:
        raise ValueError(f"the customer holds only Rs {held // 100} of credit")
    return amount, reason


def refund_credit(s: Session, user: User, *, customer_id: int, amount_rupees: int, refunded_on: date, reason: str,
                  mode_id: int | None = None, reference: str | None = None,
                  origin_job_id: int | None = None) -> CustomerRefund:
    """Money actually leaves: cash out, credit down, revenue untouched."""
    reference = _reference(reference)
    svc.check_mode(s, mode_id)
    amount, reason = _credit_move(s, customer_id, amount_rupees, reason, origin_job_id)
    r = CustomerRefund(customer_id=customer_id, origin_job_id=origin_job_id, refunded_on=refunded_on,
                       amount_paise=amount, mode_id=mode_id, reference=reference, reason=reason, created_by=user.id)
    s.add(r)
    s.flush()
    svc.audit(s, user, "refund", r.id, "create", after=svc.snapshot(r, REFUND_FIELDS))
    return r


def forfeit_credit(s: Session, user: User, *, customer_id: int, amount_rupees: int, decided_on: date, reason: str,
                   origin_job_id: int | None = None) -> CreditForfeiture:
    """The owner decides the customer's money is the shop's: the only way credit becomes income (D.2)."""
    amount, reason = _credit_move(s, customer_id, amount_rupees, reason, origin_job_id)
    f = CreditForfeiture(customer_id=customer_id, origin_job_id=origin_job_id, decided_on=decided_on,
                         amount_paise=amount, reason=reason, decided_by=user.id)
    s.add(f)
    s.flush()
    svc.audit(s, user, "forfeiture", f.id, "create", after=svc.snapshot(f, FORFEIT_FIELDS))
    return f


def _void_credit_move(s: Session, user: User, model, entity: str, fields: list[str], row_id: int, reason: str):
    reason = (reason or "").strip()
    if not reason:
        raise ValueError("a reason is required")
    _write_lock(s)
    row = s.get(model, row_id)
    if row is None:
        raise svc.NotFound(f"{entity} {row_id}")
    if row.voided_at is not None:
        raise ValueError(f"{entity} is already voided")
    before = svc.snapshot(row, fields)
    row.voided_at, row.void_reason, row.voided_by = datetime.now(timezone.utc), reason, user.id
    svc.audit(s, user, entity, row.id, "void", before=before, after=svc.snapshot(row, fields))
    return row


def void_refund(s: Session, user: User, refund_id: int, reason: str) -> CustomerRefund:
    return _void_credit_move(s, user, CustomerRefund, "refund", REFUND_FIELDS, refund_id, reason)


def void_forfeiture(s: Session, user: User, forfeiture_id: int, reason: str) -> CreditForfeiture:
    return _void_credit_move(s, user, CreditForfeiture, "forfeiture", FORFEIT_FIELDS, forfeiture_id, reason)


def list_credit_moves(s: Session, customer_id: int) -> tuple[list[CustomerRefund], list[CreditForfeiture]]:
    """A customer's refunds and forfeitures, newest first, voided ones included (marked)."""
    refunds = s.scalars(select(CustomerRefund).where(CustomerRefund.customer_id == customer_id)
                        .order_by(CustomerRefund.refunded_on.desc(), CustomerRefund.id.desc())).all()
    forfeits = s.scalars(select(CreditForfeiture).where(CreditForfeiture.customer_id == customer_id)
                         .order_by(CreditForfeiture.decided_on.desc(), CreditForfeiture.id.desc())).all()
    return list(refunds), list(forfeits)


def period_credit_moves(s: Session, start: date, end: date) -> dict:
    """Refunds (cash out) and forfeitures (other income) dated in [start, end), non-voided, in paise."""
    total = lambda model, col: s.scalar(select(func.coalesce(func.sum(model.amount_paise), 0)).where(   # noqa: E731
        model.voided_at.is_(None), col >= start, col < end))
    return {"refunded_paise": total(CustomerRefund, CustomerRefund.refunded_on),
            "forfeited_paise": total(CreditForfeiture, CreditForfeiture.decided_on)}


from rinaaz import services as svc  # noqa: E402  (bottom import: services re-exports this module)
