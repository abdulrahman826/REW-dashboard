"""Reports v2 (D-1, D-2). Range is start <= date < end everywhere. All money is integer paise except `margin`/`profit`
(Decimal rupees).

  billed     = live order amounts by order_date          collected = non-voided payments by paid_on (linked or credit)
  margin     = cut: profit - scrap_value, extra cutting: its amount; NEVER includes scrap
  profit     = margin + scrap actually SOLD in the period (non-voided scrap sales by sold_on)  (D-1)
  est_unsold = sum of the period's scrap_value: an unrealised estimate, never added to profit
  outstanding_now / credit_now / scrap_on_hand are all-time, not limited to the period.

One pass over the period's rows serves summary, series, weekly and monthly, so their totals cannot disagree.
ponytail: aggregates in Python because Decimals are stored as text; fine for thousands of rows, move to SQL if it slows."""
from bisect import bisect_right
from datetime import date, timedelta
from decimal import Decimal

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from rinaaz import scrap
from rinaaz.models import Job, Payment, ScrapSale, ScrapMovement
from rinaaz.payments import BILLED, LIVE, dues, list_payments, paid_by_job, period_credit_moves

ZERO = Decimal(0)
MAX_PERIODS = 2000


def _rupees(paise: int) -> Decimal:
    return Decimal(paise).scaleb(-2)


def check_range(start: date, end: date) -> None:
    if end <= start:
        raise ValueError("end must be after start")


def _periods(start: date, end: date, granularity: str) -> list[tuple[date, date]]:
    """Partition of [start, end) into day / 7-day (from start) / calendar-month buckets. The first and last bucket are
    clipped to start and end, so a series always adds up to the summary of the same range."""
    if granularity not in ("day", "week", "month"):
        raise ValueError("granularity must be day, week or month")
    check_range(start, end)
    out, a = [], start
    while a < end:
        if len(out) >= MAX_PERIODS:
            raise ValueError(f"too many periods (more than {MAX_PERIODS}); use a coarser granularity or a shorter range")
        if granularity == "day":
            b = a + timedelta(days=1)
        elif granularity == "week":
            b = a + timedelta(days=7)
        else:
            b = date(a.year + (a.month == 12), a.month % 12 + 1, 1)
        out.append((a, min(b, end)))
        a = b
    return out


def _fold(s: Session, periods: list[tuple[date, date]]) -> list[dict]:
    """Per-period accumulators from three queries (orders, payments grouped by day, scrap sales)."""
    first, last = periods[0][0], periods[-1][1]
    starts = [a for a, _ in periods]
    acc = [dict(orders=0, billed=0, collected=0, paid_on_orders=0, margin=ZERO, est_value=ZERO, est_kg=ZERO,
                sheet_kg=ZERO, sold_kg=ZERO, sold_paise=0) for _ in periods]
    bucket = lambda day: acc[bisect_right(starts, day) - 1]                       # noqa: E731
    jobs = s.execute(select(Job.id, Job.order_date, Job.kind, Job.amount_paise, Job.profit, Job.scrap_value,
                            Job.waste_kg, Job.sheet_weight_kg)
                     .where(Job.deleted_at.is_(None), Job.status.in_(BILLED), Job.order_date >= first,
                            Job.order_date < last)).all()
    paid = paid_by_job(s, [j.id for j in jobs])
    for j in jobs:
        a = bucket(j.order_date)
        a["orders"] += 1
        a["billed"] += j.amount_paise
        a["paid_on_orders"] += min(paid.get(j.id, 0), j.amount_paise)      # partial payments count, overpay does not
        a["sheet_kg"] += j.sheet_weight_kg or ZERO
        if j.kind == "extra_cutting":
            a["margin"] += _rupees(j.amount_paise)
        else:
            value = j.scrap_value or ZERO
            a["margin"] += j.profit - value                                  # the stored profit includes est. scrap
            a["est_value"] += max(value, ZERO)                               # measured over sheet weight: no unsold scrap
            a["est_kg"] += max(j.waste_kg or ZERO, ZERO)
    for day, paise in s.execute(select(Payment.paid_on, func.sum(Payment.amount_paise))
                                .where(LIVE, Payment.paid_on >= first, Payment.paid_on < last)
                                .group_by(Payment.paid_on)):
        bucket(day)["collected"] += paise
    for day, kg, paise in s.execute(select(ScrapSale.sold_on, ScrapSale.weight_kg, ScrapSale.amount_paise)
                                    .where(scrap.LIVE, ScrapSale.sold_on >= first, ScrapSale.sold_on < last)):
        a = bucket(day)
        a["sold_kg"] += kg
        a["sold_paise"] += paise
    return acc


def summary(s: Session, start: date, end: date) -> dict:
    a = _fold(s, [(start, max(start, end))])[0]
    totals = dues(s, limit=1)                                                # all-time outstanding and credit
    made = sum((w for w in s.scalars(select(Job.waste_kg).where(Job.deleted_at.is_(None), Job.kind == "cut",
                                                                  Job.waste_kg.is_not(None))) if w > 0), ZERO)
    made += sum(s.scalars(select(ScrapMovement.kg)), ZERO)                  # scrap recorded by job closeouts (net of reclassification)
    on_hand = max(made - scrap.sold_totals(s)[0], ZERO)
    due = a["billed"] - a["paid_on_orders"]
    moves = period_credit_moves(s, start, max(start, end))
    return {
        "orders": a["orders"], "billed_paise": a["billed"], "collected_paise": a["collected"],
        "outstanding_now_paise": totals["total_outstanding_paise"], "credit_now_paise": totals["total_credit_paise"],
        "paid_on_period_orders_paise": a["paid_on_orders"], "due_on_period_orders_paise": due,
        "margin": a["margin"], "scrap_sold": {"weight_kg": a["sold_kg"], "amount_paise": a["sold_paise"]},
        "est_unsold_scrap_value": a["est_value"], "est_scrap_weight_kg": a["est_kg"], "scrap_on_hand_kg": on_hand,
        "profit": a["margin"] + _rupees(a["sold_paise"]), "sheet_weight_kg": a["sheet_kg"],
        "income_paise": a["billed"], "paid_paise": a["paid_on_orders"], "due_paise": due,      # legacy keys
        **moves,                       # refunded_paise (cash out), forfeited_paise (other income)
    }


def series(s: Session, start: date, end: date, granularity: str) -> list[dict]:
    """Zero-filled rows, one per period (see _periods). Week buckets run 7 days from `start`; month buckets are
    calendar months, the first one being the month containing `start` (clipped to start)."""
    periods = _periods(start, end, granularity)
    return [{"period_start": a, "period_end": b, "orders": x["orders"], "billed_paise": x["billed"],
             "collected_paise": x["collected"], "margin": x["margin"], "scrap_sold_paise": x["sold_paise"],
             "profit": x["margin"] + _rupees(x["sold_paise"])}
            for (a, b), x in zip(periods, _fold(s, periods))]


def weekly_profit(s: Session, start: date, weeks: int) -> list[dict]:
    """v1 shape. Seven-day buckets [start+7i, start+7(i+1)); `profit` follows D-1 like every other report."""
    rows = series(s, start, start + timedelta(days=7 * weeks), "week")
    return [{"week_start": r["period_start"], "profit": r["profit"]} for r in rows]


def monthly_income(s: Session, year: int) -> list[dict]:
    """v1 shape: twelve calendar months of billed income."""
    rows = series(s, date(year, 1, 1), date(year + 1, 1, 1), "month")
    return [{"month": r["period_start"].month, "income_paise": r["billed_paise"]} for r in rows]


def day_records(s: Session, day: date) -> tuple[list[Job], list[Payment], list[ScrapSale]]:
    """Exactly that day's live orders (by order_date), non-voided payments (paid_on) and scrap sales (sold_on)."""
    nxt = day + timedelta(days=1)
    jobs = s.scalars(select(Job).where(Job.deleted_at.is_(None), Job.order_date >= day, Job.order_date < nxt)
                     .order_by(Job.order_no)).all()
    payments, _ = list_payments(s, start=day, end=nxt, limit=100_000)         # ponytail: far above one day's volume
    sales = scrap.list_sales(s, start=day, end=nxt, limit=100_000)[0]
    return list(jobs), payments, sales
