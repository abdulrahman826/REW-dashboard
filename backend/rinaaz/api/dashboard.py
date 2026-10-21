"""Dashboard. The owner gets the D-1 month summary and weekly series; the assistant gets counts, billed/collected
money and dues only (D-8): no margin, profit, scrap or rates keys exist in its response at all."""
from datetime import date, timedelta

from fastapi import APIRouter
from sqlalchemy import func, select

from rinaaz import reports, services as svc
from rinaaz.api.deps import DB, Me
from rinaaz.api.serializers import job_out
from rinaaz.models import Job, User

router = APIRouter()
RECENT, TOP_DUES, WEEKS = 10, 5, 8


def build(s, user: User, today: date) -> dict:
    tomorrow = today + timedelta(days=1)
    day = reports.summary(s, today, tomorrow)
    rows, _ = svc.list_jobs(s, limit=RECENT)                                   # newest order date first
    out = {"today": {k: day[k] for k in ("orders", "billed_paise", "collected_paise")},
           "outstanding_total_paise": day["outstanding_now_paise"],
           "recent_orders": [job_out(s, j, user, paid, name) for j, name, paid in rows],
           "top_dues": svc.dues(s, limit=TOP_DUES)["items"]}
    if user.role != "owner":
        return out
    monday = today - timedelta(days=today.weekday())
    first_week = monday - timedelta(days=7 * (WEEKS - 1))
    return {**out, "month": reports.summary(s, today.replace(day=1), tomorrow),   # month to date
            "credit_total_paise": day["credit_now_paise"],
            "rates_to_review": s.scalar(select(func.count()).select_from(Job).where(
                Job.deleted_at.is_(None), Job.kind == "cut", Job.rates_source == "default")),
            "series_weekly": reports.series(s, first_week, monday + timedelta(days=7), "week")}


@router.get("/dashboard")
def dashboard(user: Me, s: DB):
    return build(s, user, date.today())
