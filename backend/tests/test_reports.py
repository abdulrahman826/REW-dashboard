from datetime import date
from decimal import Decimal

from rinaaz import reports, services as svc
from tests.test_services import T1


def test_summary_covers_rows_the_excel_totals_missed(session, user):
    """Excel's Total Scrap weight summed rows 15-166 only; here every order counts."""
    for i in range(200):
        svc.create_job(session, user, **{**T1, "customer_name": f"C{i}"}, paid=(i % 2 == 0))
    s = reports.summary(session, date(2026, 10, 1), date(2026, 11, 1))
    assert s["orders"] == 200 and s["income_paise"] == 200 * 145000
    assert s["paid_paise"] == 100 * 145000 and s["due_paise"] == 100 * 145000
    assert s["est_scrap_weight_kg"] == 200 * Decimal("1.742944256")
    # D-1: profit = margin only (Excel-style 685.511062528 incl. est. scrap, minus est. scrap 57.517160448)
    assert s["margin"] == s["profit"] == 200 * Decimal("627.99390208")
    assert s["est_unsold_scrap_value"] == 200 * Decimal("57.517160448")


def test_summary_excludes_deleted_and_out_of_range(session, user):
    a = svc.create_job(session, user, **T1)
    svc.create_job(session, user, **{**T1, "order_date": date(2026, 9, 30)})
    svc.soft_delete_job(session, user, a.id, "dup")
    assert reports.summary(session, date(2026, 10, 1), date(2026, 11, 1))["orders"] == 0


def test_extra_cutting_adds_to_profit_and_income(session, user):
    svc.create_job(session, user, **T1)
    svc.create_extra_cutting(session, user, customer_name="Test Customer B", order_date=date(2026, 10, 21), amount_rupees=500)
    s = reports.summary(session, date(2026, 10, 1), date(2026, 11, 1))
    assert s["income_paise"] == 145000 + 50000
    assert s["profit"] == Decimal("627.99390208") + 500      # D-1: cut margin + extra amount, no estimated scrap


def test_weekly_buckets_include_start_and_exclude_next_start(session, user):
    svc.create_job(session, user, **{**T1, "order_date": date(2025, 8, 1)})
    svc.create_job(session, user, **{**T1, "order_date": date(2025, 8, 8)})   # belongs to week 2
    w = reports.weekly_profit(session, date(2025, 8, 1), 2)
    assert [x["profit"] for x in w] == [Decimal("627.99390208")] * 2     # D-1 profit (no estimated scrap)


def test_monthly_income_buckets(session, user):
    svc.create_job(session, user, **{**T1, "order_date": date(2026, 12, 31)})
    svc.create_job(session, user, **{**T1, "order_date": date(2026, 1, 1)})
    m = reports.monthly_income(session, 2026)
    assert m[0]["income_paise"] == 145000 and m[11]["income_paise"] == 145000 and m[5]["income_paise"] == 0
