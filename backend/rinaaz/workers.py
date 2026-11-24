"""Workers and the salary ledger (spec C.8, D.6). Owner-only data.

The salary ledger is the ONLY source of salary expense: cost = base + bonuses/incentives - deductions of the period.
A salary payment settles the liability (cash out, no expense); a worker advance is cash out and a receivable; a recovery
reduces the advance and the amount still payable but never the salary cost. Nothing here links to `expenses` (S2).
A closed period accepts no change (S4); figures are derived, never stored twice."""
from datetime import date, datetime, timezone

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from rinaaz import ledger as lg
from rinaaz import services as svc
from rinaaz.models import (AdvanceRecovery, SalaryAdjustment, SalaryHistory, SalaryPayment, SalaryPeriod, User, Worker,
                           WorkerAdvance)

WORKER_FIELDS = ["name", "phone", "joined_on", "left_on", "active"]
PERIOD_FIELDS = ["worker_id", "period", "base_paise", "status"]
ADJ_FIELDS = ["period_id", "kind", "amount_paise", "reason"]
ADVANCE_FIELDS = ["worker_id", "given_on", "amount_paise", "mode_id", "reference", "note"]
RECOVERY_FIELDS = ["worker_id", "period_id", "amount_paise", "note"]
PAY_FIELDS = ["period_id", "paid_on", "amount_paise", "mode_id", "reference"]
LIVE_ADJ, LIVE_ADV, LIVE_REC, LIVE_PAY = (SalaryAdjustment.voided_at.is_(None), WorkerAdvance.voided_at.is_(None),
                                         AdvanceRecovery.voided_at.is_(None), SalaryPayment.voided_at.is_(None))


# ---------------------------------------------------------------- workers and their salary history
def _month_bounds(period: str) -> tuple[date, date]:
    try:
        year, month = int(period[:4]), int(period[5:7])
        if len(period) != 7 or period[4] != "-" or not 1 <= month <= 12 or not 2000 <= year <= 2100:
            raise ValueError
    except ValueError:
        raise ValueError("the period must look like 2026-11") from None
    first = date(year, month, 1)
    last = date(year + (month == 12), month % 12 + 1, 1)
    return first, last                         # [first, last): last is the first day of the next month


def add_worker(s: Session, user: User, *, name: str, joined_on: date, monthly_salary_rupees, phone=None) -> Worker:
    name = " ".join((name or "").split())
    if not name:
        raise ValueError("enter the worker's name")
    lg.check_date(joined_on, "joining date")
    monthly = _monthly(monthly_salary_rupees)
    lg._write_lock(s)
    w = Worker(name=name, phone=lg.clean(phone, 32), joined_on=joined_on, active=True, created_by=user.id)
    s.add(w)
    s.flush()
    s.add(SalaryHistory(worker_id=w.id, effective_from=joined_on, monthly_paise=monthly, set_by=user.id))
    s.flush()
    svc.audit(s, user, "worker", w.id, "create", after={**svc.snapshot(w, WORKER_FIELDS), "monthly_paise": monthly})
    return w


def _monthly(rupees) -> int:
    if rupees == 0:
        return 0
    return lg.paise(rupees)


def update_worker(s: Session, user: User, worker_id: int, **patch) -> Worker:
    w = lg.get_or_404(s, Worker, worker_id, "worker")
    before = svc.snapshot(w, WORKER_FIELDS)
    if patch.get("name") is not None:
        name = " ".join(patch["name"].split())
        if not name:
            raise ValueError("enter the worker's name")
        w.name = name
    if "phone" in patch:
        w.phone = lg.clean(patch["phone"], 32)
    if "left_on" in patch:
        w.left_on = lg.check_date(patch["left_on"], "leaving date")
        if w.left_on is not None and w.left_on < w.joined_on:
            raise ValueError("the leaving date is before the joining date")
    if patch.get("active") is not None:
        w.active = bool(patch["active"])
    s.flush()
    after = svc.snapshot(w, WORKER_FIELDS)
    if after != before:
        svc.audit(s, user, "worker", w.id, "update", before=before, after=after)
    return w


def set_salary(s: Session, user: User, worker_id: int, *, effective_from: date, monthly_salary_rupees) -> SalaryHistory:
    """Adds a history row; old rows are never edited. A raise applies from the next generated period (RD-5)."""
    w = lg.get_or_404(s, Worker, worker_id, "worker")
    lg.check_date(effective_from, "effective date")
    monthly = _monthly(monthly_salary_rupees)
    lg._write_lock(s)
    if s.scalar(select(SalaryHistory.id).where(SalaryHistory.worker_id == w.id,
                                               SalaryHistory.effective_from == effective_from)) is not None:
        raise svc.Conflict("this worker already has a salary from that date; choose a later date")
    row = SalaryHistory(worker_id=w.id, effective_from=effective_from, monthly_paise=monthly, set_by=user.id)
    s.add(row)
    s.flush()
    svc.audit(s, user, "worker", w.id, "salary", after={"effective_from": effective_from.isoformat(), "monthly_paise": monthly})
    return row


def salary_for(s: Session, worker: Worker, first: date, next_first: date) -> int | None:
    """The salary a period starts with: the newest history row effective on or before the first day of the month; for a
    worker who joined mid-month, the first row effective inside the month. None when there is no salary yet."""
    base = s.scalar(select(SalaryHistory.monthly_paise).where(SalaryHistory.worker_id == worker.id,
                                                              SalaryHistory.effective_from <= first)
                    .order_by(SalaryHistory.effective_from.desc()))
    if base is not None:
        return base
    return s.scalar(select(SalaryHistory.monthly_paise).where(SalaryHistory.worker_id == worker.id,
                                                              SalaryHistory.effective_from < next_first)
                    .order_by(SalaryHistory.effective_from))


# ---------------------------------------------------------------- periods
def generate_period(s: Session, user: User, period: str) -> dict:
    """Explicit owner action, idempotent per worker and month: creates the missing periods of the workers employed in it."""
    first, next_first = _month_bounds(period)
    lg._write_lock(s)
    created, existing, skipped = [], 0, []
    for w in s.scalars(select(Worker).where(Worker.joined_on < next_first).order_by(Worker.name)):
        if w.left_on is not None and w.left_on < first:
            continue                                   # left before the month began
        if not w.active and w.left_on is None:
            continue                                   # switched off with no leaving date: nothing to pay
        if s.scalar(select(SalaryPeriod.id).where(SalaryPeriod.worker_id == w.id, SalaryPeriod.period == period)) is not None:
            existing += 1
            continue
        base = salary_for(s, w, first, next_first)
        if base is None:
            skipped.append({"worker_id": w.id, "name": w.name, "reason": "no salary set for this month"})
            continue
        row = SalaryPeriod(worker_id=w.id, period=period, base_paise=base, status="open", created_by=user.id)
        s.add(row)
        s.flush()
        svc.audit(s, user, "salary_period", row.id, "create", after=svc.snapshot(row, PERIOD_FIELDS))
        created.append(row)
    return {"created": created, "existing": existing, "skipped": skipped}


def period_figures(s: Session, periods: list[SalaryPeriod]) -> dict[int, dict]:
    """Derived: cost = base + bonus + incentive - deduction; payable = cost - recoveries; outstanding = payable - paid."""
    ids = [p.id for p in periods]
    out = {p.id: {"base_paise": p.base_paise, "bonus_paise": 0, "incentive_paise": 0, "deduction_paise": 0,
                  "recovered_paise": 0, "paid_paise": 0} for p in periods}
    if not ids:
        return out
    for pid, kind, total in s.execute(select(SalaryAdjustment.period_id, SalaryAdjustment.kind,
                                             func.sum(SalaryAdjustment.amount_paise))
                                      .where(SalaryAdjustment.period_id.in_(ids), LIVE_ADJ)
                                      .group_by(SalaryAdjustment.period_id, SalaryAdjustment.kind)):
        out[pid][f"{kind}_paise"] = total
    for pid, total in s.execute(select(AdvanceRecovery.period_id, func.sum(AdvanceRecovery.amount_paise))
                                .where(AdvanceRecovery.period_id.in_(ids), LIVE_REC).group_by(AdvanceRecovery.period_id)):
        out[pid]["recovered_paise"] = total
    for pid, total in s.execute(select(SalaryPayment.period_id, func.sum(SalaryPayment.amount_paise))
                                .where(SalaryPayment.period_id.in_(ids), LIVE_PAY).group_by(SalaryPayment.period_id)):
        out[pid]["paid_paise"] = total
    for f in out.values():
        f["cost_paise"] = f["base_paise"] + f["bonus_paise"] + f["incentive_paise"] - f["deduction_paise"]
        f["payable_paise"] = f["cost_paise"] - f["recovered_paise"]
        f["outstanding_paise"] = f["payable_paise"] - f["paid_paise"]
    return out


def _figures(s: Session, period: SalaryPeriod) -> dict:
    return period_figures(s, [period])[period.id]


def _open_period(s: Session, period_id: int) -> SalaryPeriod:
    p = lg.get_or_404(s, SalaryPeriod, period_id, "salary period")
    if p.status != "open":
        raise ValueError("this period is closed: record corrections as an adjustment in the current open period")
    return p


def close_period(s: Session, user: User, period_id: int) -> SalaryPeriod:
    lg._write_lock(s)
    p = _open_period(s, period_id)
    owing = _figures(s, p)["outstanding_paise"]
    if owing != 0:
        raise ValueError(f"{owing / 100:,.2f} is still outstanding: pay it before closing the period")
    before = svc.snapshot(p, PERIOD_FIELDS)
    p.status, p.closed_at, p.closed_by = "closed", datetime.now(timezone.utc), user.id
    s.flush()
    svc.audit(s, user, "salary_period", p.id, "close", before=before, after=svc.snapshot(p, PERIOD_FIELDS))
    return p


# ---------------------------------------------------------------- adjustments (bonus, incentive, deduction)
def add_adjustment(s: Session, user: User, period_id: int, *, kind: str, amount_rupees, reason: str) -> SalaryAdjustment:
    if kind not in ("bonus", "incentive", "deduction"):
        raise ValueError("kind must be bonus, incentive or deduction")
    amount, reason = lg.paise(amount_rupees), lg.reason_text(reason)
    lg._write_lock(s)
    p = _open_period(s, period_id)
    f = _figures(s, p)
    if kind == "deduction" and amount > f["outstanding_paise"]:
        raise ValueError(f"a deduction cannot be more than the {f['outstanding_paise'] / 100:,.2f} still outstanding")
    row = SalaryAdjustment(period_id=p.id, kind=kind, amount_paise=amount, reason=reason, created_by=user.id)
    s.add(row)
    s.flush()
    svc.audit(s, user, "salary_adjustment", row.id, "create", after=svc.snapshot(row, ADJ_FIELDS))
    return row


def void_adjustment(s: Session, user: User, adjustment_id: int, reason: str) -> SalaryAdjustment:
    lg._write_lock(s)
    row = lg.get_or_404(s, SalaryAdjustment, adjustment_id, "adjustment")
    p = _open_period(s, row.period_id)
    if row.voided_at is None and row.kind != "deduction" and _figures(s, p)["outstanding_paise"] < row.amount_paise:
        raise ValueError("removing this would leave the period overpaid: void a salary payment first")
    lg.void_row(s, user, "salary_adjustment", row, reason, ADJ_FIELDS)
    return row


# ---------------------------------------------------------------- worker advances and their recovery
def advance_outstanding(s: Session, worker_id: int) -> int:
    given = lg.live_sum(s, WorkerAdvance.amount_paise, WorkerAdvance.worker_id == worker_id, LIVE_ADV)
    back = lg.live_sum(s, AdvanceRecovery.amount_paise, AdvanceRecovery.worker_id == worker_id, LIVE_REC)
    return given - back


def add_advance(s: Session, user: User, worker_id: int, *, given_on: date, amount_rupees, mode_id: int | None = None,
                reference=None, note=None) -> WorkerAdvance:
    amount = lg.paise(amount_rupees)
    lg.check_date(given_on, "date")
    lg.check_mode(s, mode_id)
    lg._write_lock(s)
    w = lg.get_or_404(s, Worker, worker_id, "worker")
    row = WorkerAdvance(worker_id=w.id, given_on=given_on, amount_paise=amount, mode_id=mode_id,
                        reference=lg.clean(reference, 80), note=lg.clean(note), created_by=user.id)
    s.add(row)
    s.flush()
    svc.audit(s, user, "worker_advance", row.id, "create", after=svc.snapshot(row, ADVANCE_FIELDS))
    return row


def void_advance(s: Session, user: User, advance_id: int, reason: str) -> WorkerAdvance:
    lg._write_lock(s)
    row = lg.get_or_404(s, WorkerAdvance, advance_id, "worker advance")
    if row.voided_at is None and advance_outstanding(s, row.worker_id) < row.amount_paise:
        raise ValueError("part of this advance has been recovered from salary: void those recoveries first")
    lg.void_row(s, user, "worker_advance", row, reason, ADVANCE_FIELDS)
    return row


def recover_advance(s: Session, user: User, period_id: int, *, amount_rupees, note=None) -> AdvanceRecovery:
    """Takes part of the worker's outstanding advance out of this period's salary. Never more than the advance still
    outstanding or the amount still payable in the period (S5)."""
    amount = lg.paise(amount_rupees)
    lg._write_lock(s)
    p = _open_period(s, period_id)
    owed = advance_outstanding(s, p.worker_id)
    if amount > owed:
        raise ValueError(f"the worker's outstanding advance is only {owed / 100:,.2f}")
    room = _figures(s, p)["outstanding_paise"]
    if amount > room:
        raise ValueError(f"only {room / 100:,.2f} of this period's salary is still payable")
    row = AdvanceRecovery(worker_id=p.worker_id, period_id=p.id, amount_paise=amount, note=lg.clean(note), created_by=user.id)
    s.add(row)
    s.flush()
    svc.audit(s, user, "advance_recovery", row.id, "create", after=svc.snapshot(row, RECOVERY_FIELDS))
    return row


def void_recovery(s: Session, user: User, recovery_id: int, reason: str) -> AdvanceRecovery:
    lg._write_lock(s)
    row = lg.get_or_404(s, AdvanceRecovery, recovery_id, "recovery")
    _open_period(s, row.period_id)
    lg.void_row(s, user, "advance_recovery", row, reason, RECOVERY_FIELDS)
    return row


# ---------------------------------------------------------------- salary payments
def pay_salary(s: Session, user: User, period_id: int, *, paid_on: date, amount_rupees, mode_id: int | None = None,
               reference=None) -> SalaryPayment:
    amount = lg.paise(amount_rupees)
    lg.check_date(paid_on, "payment date")
    lg.check_mode(s, mode_id)
    lg._write_lock(s)
    p = _open_period(s, period_id)
    owing = _figures(s, p)["outstanding_paise"]
    if amount > owing:
        raise ValueError(f"only {owing / 100:,.2f} is outstanding; give anything extra as an advance")
    row = SalaryPayment(period_id=p.id, paid_on=paid_on, amount_paise=amount, mode_id=mode_id,
                        reference=lg.clean(reference, 80), created_by=user.id)
    s.add(row)
    s.flush()
    svc.audit(s, user, "salary_payment", row.id, "create", after=svc.snapshot(row, PAY_FIELDS))
    return row


def void_payment(s: Session, user: User, payment_id: int, reason: str) -> SalaryPayment:
    lg._write_lock(s)
    row = lg.get_or_404(s, SalaryPayment, payment_id, "salary payment")
    _open_period(s, row.period_id)
    lg.void_row(s, user, "salary_payment", row, reason, PAY_FIELDS)
    return row


# ---------------------------------------------------------------- reading
def list_workers(s: Session, include_inactive: bool = False) -> list[dict]:
    q = select(Worker).order_by(Worker.name)
    if not include_inactive:
        q = q.where(Worker.active.is_(True))
    rows = list(s.scalars(q))
    ids = [w.id for w in rows]
    given = lg.sums_by(s, WorkerAdvance.worker_id, WorkerAdvance.amount_paise, WorkerAdvance.voided_at, ids)
    back = lg.sums_by(s, AdvanceRecovery.worker_id, AdvanceRecovery.amount_paise, AdvanceRecovery.voided_at, ids)
    cur = {i: s.scalar(select(SalaryHistory.monthly_paise).where(SalaryHistory.worker_id == i,
                                                                 SalaryHistory.effective_from <= date.today())
                       .order_by(SalaryHistory.effective_from.desc())) for i in ids}
    owing = {i: 0 for i in ids}
    periods = list(s.scalars(select(SalaryPeriod).where(SalaryPeriod.worker_id.in_(ids), SalaryPeriod.status == "open"))) if ids else []
    for p, f in zip(periods, period_figures(s, periods).values()):
        owing[p.worker_id] += f["outstanding_paise"]
    return [{"worker": w, "monthly_paise": cur[w.id], "advance_outstanding_paise": given.get(w.id, 0) - back.get(w.id, 0),
             "salary_outstanding_paise": owing[w.id]} for w in rows]


def detail(s: Session, worker_id: int) -> dict:
    w = lg.get_or_404(s, Worker, worker_id, "worker")
    history = list(s.scalars(select(SalaryHistory).where(SalaryHistory.worker_id == w.id)
                             .order_by(SalaryHistory.effective_from.desc())))
    periods = list(s.scalars(select(SalaryPeriod).where(SalaryPeriod.worker_id == w.id).order_by(SalaryPeriod.period.desc())))
    advances = list(s.scalars(select(WorkerAdvance).where(WorkerAdvance.worker_id == w.id).order_by(WorkerAdvance.id.desc())))
    return {"worker": w, "history": history, "periods": periods, "figures": period_figures(s, periods),
            "advances": advances, "advance_outstanding_paise": advance_outstanding(s, w.id)}


def period_detail(s: Session, period_id: int) -> dict:
    p = lg.get_or_404(s, SalaryPeriod, period_id, "salary period")
    by = lambda model, col: list(s.scalars(select(model).where(col == p.id).order_by(model.id)))   # noqa: E731
    return {"period": p, "worker": s.get(Worker, p.worker_id), "figures": _figures(s, p),
            "adjustments": by(SalaryAdjustment, SalaryAdjustment.period_id),
            "recoveries": by(AdvanceRecovery, AdvanceRecovery.period_id),
            "payments": by(SalaryPayment, SalaryPayment.period_id),
            "advance_outstanding_paise": advance_outstanding(s, p.worker_id)}


def list_periods(s: Session, period: str) -> list[dict]:
    _month_bounds(period)
    rows = list(s.scalars(select(SalaryPeriod).where(SalaryPeriod.period == period).order_by(SalaryPeriod.id)))
    figures = period_figures(s, rows)
    names = {w.id: w.name for w in s.scalars(select(Worker).where(Worker.id.in_([r.worker_id for r in rows])))} if rows else {}
    return [{"period": r, "worker_name": names.get(r.worker_id), "figures": figures[r.id]} for r in rows]


def remove_empty_period(s: Session, user: User, period_id: int, reason: str) -> None:
    """Removes a salary month that was generated by mistake (the wrong month, a worker who was not employed). Allowed only
    while nothing was ever recorded in it (no adjustment, recovery or payment, even voided); a month with entries is
    corrected by voiding those entries instead."""
    reason = lg.reason_text(reason)
    lg._write_lock(s)
    p = lg.get_or_404(s, SalaryPeriod, period_id, "salary period")
    if p.status != "open":
        raise ValueError("a closed month cannot be removed")
    entries = sum(s.scalar(select(func.count()).select_from(m).where(m.period_id == p.id))
                  for m in (SalaryAdjustment, AdvanceRecovery, SalaryPayment))
    if entries:
        raise ValueError(f"this month has {entries} entr{'y' if entries == 1 else 'ies'} recorded: void them first, or leave the month")
    snap = svc.snapshot(p, PERIOD_FIELDS)
    s.delete(p)
    s.flush()
    svc.audit(s, user, "salary_period", period_id, "delete", before=snap, after={"deleted": True, "reason": reason})
