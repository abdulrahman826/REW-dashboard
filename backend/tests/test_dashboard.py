"""Dashboard: owner and assistant shapes (docs/API.md). Figures are hand-computed.

Geometry as in test_reports_v2: 10 kg order -> 1450, margin 627.99390208, est. scrap 57.517160448, waste 1.742944256;
11 kg order -> 1595, margin 772.99390208, est. scrap 24.517160448, waste 0.742944256; sheet weight 11.742944256.
"""
from datetime import date, timedelta
from decimal import Decimal as D

import pytest

from rinaaz import scrap, services as svc, settings_store as ss
from rinaaz.api import dashboard as dash
from rinaaz.models import User

TODAY = date(2026, 10, 21)          # a Wednesday; its Monday is 2026-10-19
CUT = dict(width_in=12, height_in=48, thickness_mm=2, pieces=2, price_per_kg=145, density="7.9")
RATES = dict(sheet_cost_per_kg=70, scrap_per_kg=33)
M10, M11 = D("627.99390208"), D("772.99390208")
# keys an assistant must never see, matched inside key names ("est_" only as a prefix: oldest_due_date is harmless)
FORBIDDEN_PARTS = ("profit", "margin", "sheet_cost", "scrap", "rates")


def forbidden_keys(node) -> set:
    if isinstance(node, dict):
        here = {k for k in node if any(p in k for p in FORBIDDEN_PARTS) or k.startswith("est_")}
        return here | set().union(*(forbidden_keys(v) for v in node.values()), set())
    if isinstance(node, list):
        return set().union(*(forbidden_keys(v) for v in node), set())
    return set()


def test_forbidden_scanner_is_recursive_and_ignores_oldest_due_date():
    assert forbidden_keys({"a": [{"b": {"est_unsold_scrap_value": 1}}], "c": {"rates_to_review": 1}}) == {
        "est_unsold_scrap_value", "rates_to_review"}
    assert forbidden_keys({"today": {"orders": 1}, "top_dues": [{"oldest_due_date": "x", "outstanding_paise": 1}]}) == set()
    assert forbidden_keys([{"excel_profit": 1}, {"x": {"sheet_cost_per_kg": 1}}]) == {"excel_profit", "sheet_cost_per_kg"}


@pytest.fixture()
def asst(session):
    u = User(username="asst", password_hash="x", role="assistant")
    session.add(u)
    session.flush()
    return u


@pytest.fixture()
def data(session, user):
    """Today is 2026-10-21. Orders (order_no):
    1 A  cut 10 kg   10-21 entered rates, 1450, paid in full 10-21       2 B  cut 11 kg 10-21 DEFAULT rates, 1595, unpaid
    3 C  extra 500   10-19 (Monday), paid 200 on 10-20                    4 D  cut 10 kg 10-02, 1450, paid 450 on 10-05
    5 E  cut 10 kg   09-30 DEFAULT rates, 1450, unpaid                    6 G  extra 100 10-03, unpaid
    7 F  extra 1000  10-25 (after today), unpaid
    scrap sale: 1 kg for Rs70 on 10-10."""
    ss.set(session, user, "default_sheet_cost_per_kg", 70)
    ss.set(session, user, "default_scrap_per_kg", 33)
    cut = lambda name, day, kg, **rates: svc.create_job(session, user, customer_name=name, order_date=day,   # noqa: E731
                                                         weight_kg=kg, **CUT, **rates)
    extra = lambda name, day, rupees: svc.create_extra_cutting(session, user, customer_name=name, order_date=day,   # noqa: E731
                                                               amount_rupees=rupees)
    pay = lambda job, day, rupees: svc.add_payment(session, user, customer_id=job.customer_id, job_id=job.id,   # noqa: E731
                                                   paid_on=day, amount_rupees=rupees)
    a = cut("Test Customer A", TODAY, 10, **RATES)
    pay(a, TODAY, 1450)
    cut("Test Customer B", TODAY, 11)
    c = extra("Test Customer C", date(2026, 10, 19), 500)
    pay(c, date(2026, 10, 20), 200)
    d = cut("Test Customer D", date(2026, 10, 2), 10, **RATES)
    pay(d, date(2026, 10, 5), 450)
    cut("Test Customer E", date(2026, 9, 30), 10)
    extra("Test Customer G", date(2026, 10, 3), 100)
    extra("Test Customer F", date(2026, 10, 25), 1000)
    scrap.record_sale(session, user, sold_on=date(2026, 10, 10), weight_kg=D(1), amount_rupees=70)


def test_owner_dashboard_figures(session, user, data):
    out = dash.build(session, user, TODAY)
    assert set(out) == {"today", "month", "outstanding_total_paise", "credit_total_paise", "rates_to_review",
                        "series_weekly", "recent_orders", "top_dues", "orders_in_work", "low_stock", "orders_by_status",
                        "finance_month", "needs_review"}
    # today 10-21: orders 1 + 2 = 1450 + 1595 = 3045 billed; collected = order 1's 1450
    assert out["today"] == {"orders": 2, "billed_paise": 304_500, "collected_paise": 145_000}
    m = out["month"]
    # month to date [10-01, 10-22): orders 1,2,3,4,6 (5) -> billed 1450 + 1595 + 500 + 1450 + 100 = 5095
    assert (m["orders"], m["billed_paise"]) == (5, 509_500)
    # collected: 1450 (10-21) + 200 (10-20) + 450 (10-05) = 2100
    assert m["collected_paise"] == 210_000
    # margin = 627.99390208 + 772.99390208 + 500 + 627.99390208 + 100 = 2628.98170624 ; sold Rs70 -> profit 2698.98170624
    assert m["margin"] == 2 * M10 + M11 + 600 == D("2628.98170624")
    assert m["scrap_sold"] == {"weight_kg": D(1), "amount_paise": 7_000} and m["profit"] == D("2698.98170624")
    assert m["est_unsold_scrap_value"] == D("57.517160448") * 2 + D("24.517160448") == D("139.551481344")
    assert m["est_scrap_weight_kg"] == D("1.742944256") * 2 + D("0.742944256") == D("4.228832768")
    assert m["sheet_weight_kg"] == 3 * D("11.742944256")
    # all time: outstanding = 1595 + 300 + 1000 + 1450 + 100 + 1000 = 5445 ; no credit
    assert (out["outstanding_total_paise"], out["credit_total_paise"]) == (544_500, 0)
    assert (m["outstanding_now_paise"], m["credit_now_paise"]) == (544_500, 0)
    # on hand: waste of orders 1,2,4,5 (1.742944256 x 3 + 0.742944256 = 5.971777024) - 1 kg sold
    assert m["scrap_on_hand_kg"] == D("4.971777024")
    assert out["rates_to_review"] == 2                                  # orders 2 and 5 use default rates


def test_owner_dashboard_weekly_series_is_eight_monday_weeks(session, user, data):
    rows = dash.build(session, user, TODAY)["series_weekly"]
    starts = [date(2026, 8, 31) + timedelta(days=7 * i) for i in range(8)]
    assert [r["period_start"] for r in rows] == starts and rows[0]["period_start"].weekday() == 0
    assert [r["period_end"] for r in rows] == [s + timedelta(days=7) for s in starts]
    assert rows[-1]["period_start"] == date(2026, 10, 19) and rows[-1]["period_end"] == date(2026, 10, 26)
    view = [(r["orders"], r["billed_paise"], r["collected_paise"], r["margin"], r["scrap_sold_paise"], r["profit"])
            for r in rows]
    zero = (0, 0, 0, D(0), 0, D(0))
    assert view[:4] == [zero] * 4                                        # 08-31 .. 09-27
    # 09-28..10-04: orders 5 (1450), 4 (1450), 6 (100); margin 627.99390208 x 2 + 100
    assert view[4] == (3, 300_000, 0, 2 * M10 + 100, 0, 2 * M10 + 100)
    # 10-05..11: only D's 450 payment; the 10-10 scrap sale (Rs70) is profit
    assert view[5] == (0, 0, 45_000, D(0), 7_000, D(70))
    assert view[6] == zero                                               # 10-12..18
    # 10-19..25 (full week): orders 1,2,3,7 -> 1450 + 1595 + 500 + 1000 = 4545 ; collected 200 + 1450 = 1650
    assert view[7] == (4, 454_500, 165_000, M10 + M11 + 500 + 1000, 0, M10 + M11 + 1500)


def test_owner_dashboard_lists(session, user, data):
    out = dash.build(session, user, TODAY)
    # newest order date first, ties newest id first: 7 (10-25), 2 and 1 (10-21), 3 (10-19), 6 (10-03), 4 (10-02), 5 (09-30)
    assert [o["order_no"] for o in out["recent_orders"]] == [7, 2, 1, 3, 6, 4, 5]
    assert {"margin", "excel_profit", "rates_source"} <= out["recent_orders"][0].keys()          # owner job_out
    # outstanding: B 1595, E 1450, D 1000, F 1000 (name order), C 300 ; G (100) is sixth
    assert [(d["name"], d["outstanding_paise"]) for d in out["top_dues"]] == [
        ("Test Customer B", 159_500), ("Test Customer E", 145_000), ("Test Customer D", 100_000),
        ("Test Customer F", 100_000), ("Test Customer C", 30_000)]


def test_assistant_dashboard_has_only_the_allowed_keys_and_no_owner_data(session, user, asst, data):
    out = dash.build(session, asst, TODAY)
    assert set(out) == {"today", "outstanding_total_paise", "recent_orders", "top_dues", "orders_in_work", "low_stock"}
    assert out["today"] == {"orders": 2, "billed_paise": 304_500, "collected_paise": 145_000}
    assert out["outstanding_total_paise"] == 544_500
    assert [o["order_no"] for o in out["recent_orders"]] == [7, 2, 1, 3, 6, 4, 5]
    assert len(out["top_dues"]) == 5
    assert forbidden_keys(out) == set()
    assert dash.build(session, user, TODAY)["month"] and forbidden_keys(dash.build(session, user, TODAY)) != set()


def test_empty_database_dashboard_is_all_zero(session, user, asst):
    owner = dash.build(session, user, TODAY)
    assert owner["today"] == {"orders": 0, "billed_paise": 0, "collected_paise": 0}
    assert owner["month"]["orders"] == owner["month"]["profit"] == owner["month"]["scrap_on_hand_kg"] == 0
    assert (owner["outstanding_total_paise"], owner["credit_total_paise"], owner["rates_to_review"]) == (0, 0, 0)
    assert len(owner["series_weekly"]) == 8 and owner["recent_orders"] == [] and owner["top_dues"] == []
    assert dash.build(session, asst, TODAY) == {"today": {"orders": 0, "billed_paise": 0, "collected_paise": 0},
                                               "outstanding_total_paise": 0, "recent_orders": [], "top_dues": [],
                                               "orders_in_work": {"pending": 0, "in_progress": 0}, "low_stock": []}


@pytest.mark.parametrize("today,first_week,month_start,month_end", [
    (date(2026, 10, 19), date(2026, 8, 31), date(2026, 10, 1), date(2026, 10, 20)),      # Monday
    (date(2026, 10, 25), date(2026, 8, 31), date(2026, 10, 1), date(2026, 10, 26)),      # Sunday: same week as the Monday
    (date(2026, 10, 26), date(2026, 9, 7), date(2026, 10, 1), date(2026, 10, 27)),       # next Monday starts a new week
    (date(2026, 11, 1), date(2026, 9, 7), date(2026, 11, 1), date(2026, 11, 2)),         # Sunday, 1st of month: month-to-date = 1 day
    (date(2026, 12, 31), date(2026, 11, 9), date(2026, 12, 1), date(2027, 1, 1)),        # year end
])
def test_window_boundaries(session, user, today, first_week, month_start, month_end):
    # one order on the first day of the month window and one on the day after its end must be told apart
    svc.create_extra_cutting(session, user, customer_name="Test Customer A", order_date=month_start, amount_rupees=100)
    svc.create_extra_cutting(session, user, customer_name="Test Customer B", order_date=month_end, amount_rupees=700)
    out = dash.build(session, user, today)
    assert out["series_weekly"][0]["period_start"] == first_week and len(out["series_weekly"]) == 8
    assert out["month"]["billed_paise"] == 10_000 and out["month"]["orders"] == 1       # end exclusive, start inclusive
    assert out["today"]["orders"] == (1 if month_start == today else 0)


# ---------------- API ----------------
def test_api_dashboard_owner_and_assistant(api_owner, api_asst):
    assert api_owner.put("/api/settings", json={"default_sheet_cost_per_kg": 70, "default_scrap_per_kg": 33}).status_code == 200
    day = date.today().isoformat()
    job = {"customer_name": "Test Customer A", "order_date": day, "width_in": 12, "height_in": 48, "thickness_mm": 2,
           "pieces": 2, "weight_kg": 10, "price_per_kg": 145}
    assert api_owner.post("/api/jobs", json={**job, "sheet_cost_per_kg": 70, "scrap_per_kg": 33, "paid": True}).status_code == 201
    assert api_asst.post("/api/jobs", json={**job, "customer_name": "Test Customer B"}).status_code == 201     # default rates
    owner = api_owner.get("/api/dashboard")
    assert owner.status_code == 200
    body = owner.json()
    assert body["today"] == {"orders": 2, "billed_paise": 290_000, "collected_paise": 145_000}
    assert body["outstanding_total_paise"] == 145_000 and body["rates_to_review"] == 1
    assert body["month"]["billed_paise"] == 290_000 and len(body["series_weekly"]) == 8
    # default density 8.2 for both: sheet 1.48644864 x 8.2 = 12.188878848 kg, cost x 70 = 853.22151936, margin 1450 - cost = 596.77848064
    assert abs(body["month"]["profit"] - 2 * 596.77848064) < 1e-9
    assert [t["name"] for t in body["top_dues"]] == ["Test Customer B"] and len(body["recent_orders"]) == 2
    asst = api_asst.get("/api/dashboard")
    assert asst.status_code == 200
    a = asst.json()
    assert set(a) == {"today", "outstanding_total_paise", "recent_orders", "top_dues", "orders_in_work", "low_stock"}
    assert a["today"] == body["today"] and a["outstanding_total_paise"] == 145_000
    assert forbidden_keys(a) == set()
    assert "627.99" not in asst.text and "default" not in asst.text


def test_api_dashboard_requires_login(api_app):
    from fastapi.testclient import TestClient

    assert TestClient(api_app).get("/api/dashboard").status_code == 401
