"""Reports (owner only: they expose profit)."""
from datetime import date
from typing import Annotated

from fastapi import APIRouter, Query

from rinaaz import reports as reports_svc
from rinaaz.api.deps import DB, Owner

router = APIRouter()


@router.get("/reports/summary")
def report_summary(user: Owner, s: DB, start: date, end: date):
    return reports_svc.summary(s, start, end)


@router.get("/reports/weekly")
def report_weekly(user: Owner, s: DB, start: date, weeks: Annotated[int, Query(ge=1, le=520)] = 12):
    return reports_svc.weekly_profit(s, start, weeks)


@router.get("/reports/monthly")
def report_monthly(user: Owner, s: DB, year: Annotated[int, Query(ge=2000, le=2100)]):
    return reports_svc.monthly_income(s, year)
