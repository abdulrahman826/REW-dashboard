"""Reports (owner only: they expose profit)."""
from datetime import date, timedelta
from typing import Annotated

from fastapi import APIRouter, Query

from rinaaz import reports as reports_svc
from rinaaz.api.deps import DB, Owner, guarded
from rinaaz.api.serializers import jobs_out, payments_out, scrap_sale_out

router = APIRouter()


@router.get("/reports/summary")
def report_summary(user: Owner, s: DB, start: date, end: date):
    guarded(lambda: reports_svc.check_range(start, end))
    return reports_svc.summary(s, start, end)


@router.get("/reports/series")
def report_series(user: Owner, s: DB, start: date, end: date, granularity: str):
    return guarded(lambda: reports_svc.series(s, start, end, granularity))


@router.get("/reports/daily")
def report_daily(user: Owner, s: DB, day: Annotated[date, Query(alias="date")]):
    def build():
        jobs, payments, sales = reports_svc.day_records(s, day)
        return {"date": day, "summary": reports_svc.summary(s, day, day + timedelta(days=1)),
                "orders": jobs_out(s, jobs, user), "payments": payments_out(s, payments),
                "scrap_sales": [scrap_sale_out(x) for x in sales]}
    return guarded(build)


@router.get("/reports/weekly")
def report_weekly(user: Owner, s: DB, start: date, weeks: Annotated[int, Query(ge=1, le=520)] = 12):
    return guarded(lambda: reports_svc.weekly_profit(s, start, weeks))


@router.get("/reports/monthly")
def report_monthly(user: Owner, s: DB, year: Annotated[int, Query(ge=2000, le=2100)]):
    return reports_svc.monthly_income(s, year)
