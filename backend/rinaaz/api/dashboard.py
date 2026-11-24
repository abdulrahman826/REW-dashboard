"""Dashboard. The owner gets the D-1 month summary and weekly series; the assistant gets counts, billed/collected
money and dues only (D-8): no margin, profit, scrap or rates keys exist in its response at all."""
from datetime import date, timedelta

from fastapi import APIRouter, Request
from sqlalchemy import func, select

from rinaaz import finance, health, inventory as inv, jobcost, reports, services as svc
from rinaaz.api.deps import DB, Me
from rinaaz.api.serializers import job_out
from rinaaz.models import Job, OffcutRecord, StockShortage, User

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
    out["orders_in_work"] = {k: s.scalar(select(func.count()).select_from(Job).where(Job.deleted_at.is_(None), Job.status == k))
                             for k in ("pending", "in_progress")}
    out["low_stock"] = [{"label": r["item"].label, "on_hand": r["stock"].qty, "min_stock_qty": r["item"].min_stock_qty}
                        for r in inv.list_items(s, low_only=True)][:10]                  # item and quantity only, never a cost
    if user.role != "owner":
        return out
    monday = today - timedelta(days=today.weekday())
    first_week = monday - timedelta(days=7 * (WEEKS - 1))
    first = today.replace(day=1)
    statement, cash = finance.statement(s, first, tomorrow), finance.cash_flow(s, first, tomorrow)
    bal = finance.balances(s)
    shorts = sum(1 for sh in s.scalars(select(StockShortage)) if jobcost.open_qty(s, sh) > 0)
    unweighed = sum(1 for o in s.scalars(select(OffcutRecord)) if jobcost.is_provisional(s, o))
    return {**out, "month": reports.summary(s, first, tomorrow),   # month to date
            "orders_by_status": {k: s.scalar(select(func.count()).select_from(Job).where(Job.deleted_at.is_(None), Job.status == k))
                                 for k in ("pending", "in_progress", "completed", "cancelled", "legacy")},
            "finance_month": {"operating_profit_paise": statement["operating_profit_paise"], "provisional": statement["provisional"],
                              "net_cash_paise": cash["net_paise"], "supplier_payable_paise": bal["supplier_payable_paise"],
                              "supplier_overdue_paise": bal["supplier_overdue_paise"], "salary_payable_paise": bal["salary_payable_paise"],
                              "stock_value_paise": bal["stock_value_paise"]},
            "needs_review": {"open_shortages": shorts, "unweighed_offcuts": unweighed},
            "credit_total_paise": day["credit_now_paise"],
            "rates_to_review": s.scalar(select(func.count()).select_from(Job).where(
                Job.deleted_at.is_(None), Job.kind == "cut", Job.rates_source == "default")),
            "series_weekly": reports.series(s, first_week, monday + timedelta(days=7), "week")}


@router.get("/dashboard")
def dashboard(request: Request, user: Me, s: DB):
    out = build(s, user, date.today())
    if user.role == "owner":                                   # the owner is told when the safety net has a hole
        auto = request.app.state.auto_backup
        out["system_health"] = {k: v for k, v in health.check(request.app.state.options, auto.status if auto else None).items()
                                if k in ("ok", "problems")}
    return out
