"""Dashboard totals computed over ALL rows in the period (the Excel totals stopped at fixed row limits).
ponytail: aggregates in Python because Decimals are stored as text; fine for thousands of rows, move to SQL if it slows."""
from datetime import date, timedelta
from decimal import Decimal

from sqlalchemy import select
from sqlalchemy.orm import Session

from rinaaz.models import Job
from rinaaz.payments import paid_by_job


def _jobs(s: Session, start: date, end: date) -> list[Job]:
    """Jobs with start <= order_date < end, not deleted."""
    return list(s.scalars(select(Job).where(Job.deleted_at.is_(None), Job.order_date >= start, Job.order_date < end)))


def summary(s: Session, start: date, end: date) -> dict:
    jobs = _jobs(s, start, end)
    paid = paid_by_job(s, [j.id for j in jobs])
    paid_each = [min(paid.get(j.id, 0), j.amount_paise) for j in jobs]   # partial payments count; overpay does not
    paid_amount = sum(paid_each)
    income = sum(j.amount_paise for j in jobs)
    zero = Decimal(0)
    return {
        "income_paise": income,
        "paid_paise": paid_amount,
        "due_paise": income - paid_amount,
        "profit": sum((j.profit for j in jobs), zero),
        "scrap_value": sum((j.scrap_value or zero for j in jobs), zero),
        "scrap_weight_kg": sum((j.waste_kg or zero for j in jobs), zero),
        "sheet_weight_kg": sum((j.sheet_weight_kg or zero for j in jobs), zero),
        "orders": len(jobs),
    }


def weekly_profit(s: Session, start: date, weeks: int) -> list[dict]:
    """Seven-day buckets [start+7i, start+7(i+1)), like Record!AH30:AI46 SUMIFS(>= start, < next)."""
    out = []
    for i in range(weeks):
        a = start + timedelta(days=7 * i)
        out.append({"week_start": a, "profit": sum((j.profit for j in _jobs(s, a, a + timedelta(days=7))), Decimal(0))})
    return out


def monthly_income(s: Session, year: int) -> list[dict]:
    """Twelve calendar months of billed income (replaces the broken Record!AE50:AE61)."""
    out = []
    for m in range(1, 13):
        a = date(year, m, 1)
        b = date(year + (m == 12), m % 12 + 1, 1)
        out.append({"month": m, "income_paise": sum(j.amount_paise for j in _jobs(s, a, b))})
    return out
