"""Order lifecycle (spec C.3, D.2): estimate -> confirmed (pending) -> in progress -> completed, or cancelled.

An order that is not completed has amount 0: no bill, no receivable, no revenue. The final bill is set once at
completion from the actual finished weight (`complete_order`). Money paid before that is an advance linked to the
order; it stays linked after the bill, and cash above a lower final bill becomes customer credit. Cancelling detaches
the advances to customer credit (nothing becomes income, nothing is refunded automatically). Every step writes a
`job_events` row (append-only) and an audit row. Callers own the transaction."""
from datetime import date, datetime, time, timezone
from decimal import Decimal

from sqlalchemy import select
from sqlalchemy.orm import Session

from rinaaz import calc
from rinaaz import payments as pay
from rinaaz import services as svc
from rinaaz.models import Estimate, Job, JobEvent, User

# What an order moves to from where it is. `legacy` orders have no lifecycle: only the owner can mark one completed.
TRANSITIONS = {"pending": ("in_progress", "cancelled"), "in_progress": ("completed", "cancelled")}
OPEN_EDITABLE = {"order_date", "width_in", "height_in", "thickness_mm", "pieces", "price_per_kg", "payment_mode_id",
                 "notes"}
SPEC_FIELDS = ("width_in", "height_in", "thickness_mm", "pieces", "price_per_kg")


def now() -> datetime:
    return datetime.now(timezone.utc)


def event(s: Session, user: User | None, job: Job, kind: str, *, from_status: str | None = None,
          to_status: str | None = None, details: dict | None = None) -> None:
    s.add(JobEvent(job_id=job.id, user_id=user.id if user else None, kind=kind, from_status=from_status,
                   to_status=to_status, details=details))


def events(s: Session, job_id: int) -> list[tuple[JobEvent, str | None]]:
    """[(event, username)] oldest first."""
    if s.get(Job, job_id) is None:
        raise svc.NotFound(f"job {job_id}")
    return s.execute(select(JobEvent, User.username).outerjoin(User, User.id == JobEvent.user_id)
                     .where(JobEvent.job_id == job_id).order_by(JobEvent.id)).all()


def can_move(frm: str, to: str) -> bool:
    return to in TRANSITIONS.get(frm, ())


def _move(job: Job, to: str) -> str:
    """The order's current status, after checking it may go to `to` (ValueError says why not)."""
    frm = job.status
    if not can_move(frm, to):
        hint = {"legacy": "an order recorded before tracking has no lifecycle", "completed": "the order is completed",
                "cancelled": "the order was cancelled"}.get(frm, f"it is {frm.replace('_', ' ')}")
        raise ValueError(f"cannot move this order from {frm} to {to}: {hint}")
    return frm


def _estimate_amount_paise(e: Estimate) -> int:
    return calc.round_rupees(calc.d(e.results["sell_value"])) * 100


def live_order_of(s: Session, estimate_id: int) -> Job | None:
    """The one live (not deleted, not cancelled) order made from this estimate, if any."""
    return s.scalars(select(Job).where(Job.estimate_id == estimate_id, Job.deleted_at.is_(None),
                                       Job.status != "cancelled").order_by(Job.id)).first()


def confirm_estimate(s: Session, user: User, estimate_id: int, *, customer_name: str | None = None,
                     order_date: date | None = None, notes: str | None = None) -> Job:
    """Turn a saved estimate into a pending order. The estimate stays as it was; its inputs and results are copied
    into the order once (`estimate_snapshot`). One live order per estimate."""
    pay._write_lock(s)
    e = s.get(Estimate, estimate_id)
    if e is None or e.deleted_at is not None:
        raise svc.NotFound(f"estimate {estimate_id}")
    existing = live_order_of(s, e.id)
    if existing is not None:
        raise svc.Conflict(f"this estimate is already order #{existing.order_no}")
    draft = svc.order_draft(s, e.id)
    if e.customer_id is not None:
        customer = svc.get_customer(s, e.customer_id)
    elif customer_name and customer_name.strip():
        customer = svc.get_or_create_customer(s, user, customer_name)
    else:
        raise ValueError("this estimate has no customer: enter the customer's name to confirm the order")
    i, moment = e.inputs, now()
    job = Job(kind="cut", status="pending", customer_id=customer.id, order_date=order_date or date.today(),
              width_in=draft["width_in"], height_in=draft["height_in"], thickness_mm=draft["thickness_mm"],
              pieces=draft["pieces"], price_per_kg=draft["price_per_kg"], density=calc.d(i["density"]),
              sheet_cost_per_kg=calc.d(i["sheet_cost_per_kg"]), scrap_per_kg=calc.d(i["scrap_per_kg"]),
              rates_source="entered" if user.role == "owner" else "default", amount_paise=0, profit=Decimal(0),
              estimate_id=e.id, est_amount_paise=_estimate_amount_paise(e), notes=notes or None,
              estimate_snapshot={"estimate_id": e.id, "inputs": dict(e.inputs), "results": dict(e.results),
                                 "created_at": e.created_at.isoformat() if e.created_at else None},
              confirmed_at=moment, confirmed_by=user.id, dim_v=1 if draft["legacy_sizes"] else svc.DIM_V,
              created_by=user.id)
    svc._insert_job(s, user, job, paid=False)
    event(s, user, job, "confirmed", to_status="pending",
          details={"estimate_id": e.id, "est_amount_paise": job.est_amount_paise})
    return job


def _audit_status(s: Session, user: User, job: Job, before: dict) -> None:
    svc.audit(s, user, "job", job.id, "status", before=before, after=svc.snapshot(job, svc.fields_for(job)))


def start_order(s: Session, user: User, job_id: int) -> Job:
    pay._write_lock(s)
    job = svc.get_job(s, job_id)
    frm = _move(job, "in_progress")
    before = svc.snapshot(job, svc.fields_for(job))
    job.status, job.started_at = "in_progress", now()
    event(s, user, job, "status", from_status=frm, to_status="in_progress")
    _audit_status(s, user, job, before)
    return job


def complete_order(s: Session, user: User, job_id: int, *, final_weight_kg, final_price_per_kg=None,
                   bill_adjustment_rupees: int = 0, bill_note: str | None = None,
                   completed_on: date | None = None) -> Job:
    """Set the final bill from the actual finished weight. `bill_adjustment_rupees` (negative = discount) needs a
    note. The order date becomes the completion date (the date it is billed); the confirmation date is kept."""
    pay._write_lock(s)
    job = svc.get_job(s, job_id)
    frm = _move(job, "completed")
    svc._require_int_amount(bill_adjustment_rupees)
    note = (bill_note or "").strip() or None
    if bill_adjustment_rupees and note is None:
        raise ValueError("a note is required when the bill is adjusted")
    weight = calc.d(final_weight_kg)
    price = calc.d(final_price_per_kg) if final_price_per_kg is not None else job.price_per_kg
    figures = svc._cut_figures({k: getattr(job, k) for k in svc.CUT_INPUTS} | {"weight_kg": weight, "price_per_kg": price})
    before = svc.snapshot(job, svc.fields_for(job))
    job.weight_kg, job.price_per_kg = weight, price
    job.final_weight_kg, job.final_price_per_kg = weight, price
    job.bill_adjustment_paise, job.bill_note = bill_adjustment_rupees * 100, note
    svc._apply_figures(job, figures)                       # amount (with the adjustment), cost, scrap, profit
    moment = now()
    job.status, job.completed_at, job.completed_by, job.bill_finalized_at = "completed", moment, user.id, moment
    job.order_date = completed_on or date.today()
    job.updated_at = moment
    credited = pay.trim_overpaid(s, user, job, tag=f"advance above the final bill of order #{job.order_no}")
    event(s, user, job, "status", from_status=frm, to_status="completed",
          details={"amount_paise": job.amount_paise, "est_amount_paise": job.est_amount_paise,
                   "final_weight_kg": str(weight), "final_price_per_kg": str(price),
                   "bill_adjustment_paise": job.bill_adjustment_paise, "advance_to_credit_paise": credited})
    _audit_status(s, user, job, before)
    return job


def adjust_bill(s: Session, user: User, job_id: int, *, adjustment_rupees: int, note: str | None) -> Job:
    """The owner's last step on a completed cut order: a whole-rupee discount (negative) or extra charge on top of the
    calculated bill. It REPLACES any earlier adjustment (0 removes it) and needs a reason. Cash above a lowered bill
    becomes customer credit; a raised bill simply leaves more due."""
    pay._write_lock(s)
    job = svc.get_job(s, job_id)
    if job.status != "completed" or job.kind != "cut":
        raise ValueError("the bill can be adjusted only on a completed cut order")
    svc._require_int_amount(adjustment_rupees)
    note = (note or "").strip() or None
    if adjustment_rupees and note is None:
        raise ValueError("a note is required when the bill is adjusted")
    if not adjustment_rupees:
        note = None
    figures = svc._cut_figures({k: getattr(job, k) for k in svc.CUT_INPUTS})
    if figures.amount_rupees * 100 + adjustment_rupees * 100 < 0:
        raise ValueError("the adjustment cannot make the bill negative")
    if adjustment_rupees * 100 == (job.bill_adjustment_paise or 0) and note == job.bill_note:
        return job                                                    # nothing changes
    before = svc.snapshot(job, svc.fields_for(job))
    job.bill_adjustment_paise, job.bill_note = adjustment_rupees * 100, note
    svc._apply_figures(job, figures)
    job.updated_at = now()
    credited = pay.trim_overpaid(s, user, job, tag=f"credit from the adjusted bill of order #{job.order_no}")
    event(s, user, job, "bill_changed", details={
        "before_amount_paise": before["amount_paise"], "after_amount_paise": job.amount_paise,
        "bill_adjustment_paise": job.bill_adjustment_paise, "note": note, "to_credit_paise": credited})
    svc.audit(s, user, "job", job.id, "update", before=before, after=svc.snapshot(job, svc.fields_for(job)))
    return job


def cancel_order(s: Session, user: User, job_id: int, reason: str) -> tuple[Job, int]:
    """Cancel a pending or in-progress order. Its advances become customer credit. Returns (order, credit paise)."""
    reason = (reason or "").strip()
    if not reason:
        raise ValueError("a reason is required")
    pay._write_lock(s)
    job = svc.get_job(s, job_id)
    frm = _move(job, "cancelled")
    before = svc.snapshot(job, svc.fields_for(job))
    held = pay.paid_paise(s, job.id)
    job.status, job.cancelled_at, job.cancelled_by, job.cancel_reason = "cancelled", now(), user.id, reason
    pay.detach_job_payments(s, user, job, cancelled=True)
    event(s, user, job, "cancelled", from_status=frm, to_status="cancelled",
          details={"reason": reason, "advance_to_credit_paise": held})
    _audit_status(s, user, job, before)
    return job, held


def mark_legacy_completed(s: Session, user: User, job_id: int, completed_on: date | None = None) -> Job:
    """Owner only (route): an order recorded before tracking is marked completed on the owner's date. Nothing about
    its bill or payments changes."""
    pay._write_lock(s)
    job = svc.get_job(s, job_id)
    if job.status != "legacy":
        raise ValueError("only an order recorded before tracking can be marked completed this way")
    before = svc.snapshot(job, svc.fields_for(job))
    day = completed_on or job.order_date
    job.status, job.completed_by = "completed", user.id
    job.completed_at = datetime.combine(day, time.min, tzinfo=timezone.utc)
    event(s, user, job, "status", from_status="legacy", to_status="completed", details={"completed_on": day.isoformat()})
    _audit_status(s, user, job, before)
    return job


def update_open(s: Session, user: User, job: Job, changes: dict) -> Job:
    """Edit an order that has no bill yet: size, thickness, pieces, price, date, mode, notes. The bill stays 0 and the
    estimate it was confirmed at is kept; every change of the job specification is recorded as a spec_change."""
    bad = sorted(set(changes) - OPEN_EDITABLE)
    if bad:
        raise ValueError(f"cannot edit {bad} before the order is completed (the final weight is entered when it is "
                         "completed)")
    coerced = {k: calc.d(v) if k in svc.DECIMAL_FIELDS else v for k, v in changes.items()}
    candidate = {k: getattr(job, k) for k in SPEC_FIELDS} | {k: v for k, v in coerced.items() if k in SPEC_FIELDS}
    calc.plate_weight_kg(candidate["width_in"], candidate["height_in"], candidate["thickness_mm"], candidate["pieces"],
                         job.density)                       # validates sizes, thickness and pieces
    if candidate["price_per_kg"] <= 0:
        raise ValueError("price per kg must be greater than 0")
    if coerced.get("payment_mode_id") != job.payment_mode_id:
        svc._check_refs(s, coerced.get("payment_mode_id"))
    before = svc.snapshot(job, svc.fields_for(job))
    spec_before = {k: str(getattr(job, k)) for k in SPEC_FIELDS}
    for k, v in coerced.items():
        setattr(job, k, v)
    job.updated_at = now()
    spec_after = {k: str(getattr(job, k)) for k in SPEC_FIELDS}
    if spec_after != spec_before:
        event(s, user, job, "spec_change", details={"before": spec_before, "after": spec_after})
    svc.audit(s, user, "job", job.id, "update", before=before, after=svc.snapshot(job, svc.fields_for(job)))
    return job
