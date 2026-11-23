"""Reporting v2 (D-1, D-2): every figure below is hand-computed in the comments, then asserted exactly.

Cut orders use the golden geometry (12 x 48 in, 2 mm, 2 pieces, density 7.9, sheet cost 70, scrap 33):
  sheet weight = 11.742944256 kg, sheet cost = 11.742944256 x 70 = 822.00609792
  price 145/kg:  weight 10 kg -> amount 1450, waste 1.742944256, scrap value 57.517160448, margin 1450 - 822.00609792 = 627.99390208
                 weight 11 kg -> amount 1595, waste 0.742944256, scrap value 24.517160448, margin 1595 - 822.00609792 = 772.99390208
"""
from datetime import date, timedelta
from decimal import Decimal as D

import pytest
from sqlalchemy import event

from rinaaz import reports, scrap, services as svc
from rinaaz.models import Payment

OCT = (date(2026, 10, 1), date(2026, 11, 1))
CUT = dict(width_in=12, height_in=48, thickness_mm=2, pieces=2, price_per_kg=145, sheet_cost_per_kg=70,
           scrap_per_kg=33, density="7.9")
M10, M11 = D("627.99390208"), D("772.99390208")       # margins of the 10 kg and 11 kg orders
SV10, SV11 = D("57.517160448"), D("24.517160448")      # their estimated scrap values
W10, W11 = D("1.742944256"), D("0.742944256")          # their waste
SHEET = D("11.742944256")


def cut(session, user, name, day, kg=10):
    return svc.create_job(session, user, customer_name=name, order_date=day, weight_kg=kg, **CUT)


def extra(session, user, name, day, rupees):
    return svc.create_extra_cutting(session, user, customer_name=name, order_date=day, amount_rupees=rupees)


def pay(session, user, job, day, rupees):
    return svc.add_payment(session, user, customer_id=job.customer_id, job_id=job.id, paid_on=day, amount_rupees=rupees)[0]


def sell(session, user, day, kg, rupees):
    return scrap.record_sale(session, user, sold_on=day, weight_kg=D(kg), amount_rupees=rupees)


@pytest.fixture()
def mixed(session, user):
    """October 2026 (period = [10-01, 11-01)).
    O1 A cut 1450 on 10-05, paid in full 10-05          O2 B cut 1595 on 10-10, paid 600 on 10-12
    O3 C cut 1450 on 10-15, 300 paid 10-16 then VOIDED  E1 D extra 500 on 10-20, paid in full 10-20
    E2 E extra 250 on 10-31, unpaid                     O5 F cut 1450 on 10-30, paid in full on 11-02 (next month)
    O4 G cut 1450 on 09-28 (before), paid in full on 10-03 (billed Sept, collected Oct)
    O6 H cut 1450 on 10-08, 700 paid 10-08, then DELETED (payments detach to credit)
    credit: I pays 200 on 10-25 with no order.
    scrap sales: S1 1.5 kg Rs90 10-18 | S2 0.5 kg Rs40 10-31 | S3 2 kg Rs150 11-01 (outside) | S4 0.25 kg Rs20 09-30 (outside)
                 S5 3 kg Rs300 10-20 VOIDED"""
    o = {}
    o[1] = cut(session, user, "Test Customer A", date(2026, 10, 5))
    pay(session, user, o[1], date(2026, 10, 5), 1450)
    o[2] = cut(session, user, "Test Customer B", date(2026, 10, 10), kg=11)
    pay(session, user, o[2], date(2026, 10, 12), 600)
    o[3] = cut(session, user, "Test Customer C", date(2026, 10, 15))
    svc.void_payment(session, user, pay(session, user, o[3], date(2026, 10, 16), 300).id, "wrong order")
    o["E1"] = extra(session, user, "Test Customer D", date(2026, 10, 20), 500)
    pay(session, user, o["E1"], date(2026, 10, 20), 500)
    o["E2"] = extra(session, user, "Test Customer E", date(2026, 10, 31), 250)
    o[5] = cut(session, user, "Test Customer F", date(2026, 10, 30))
    pay(session, user, o[5], date(2026, 11, 2), 1450)
    o[4] = cut(session, user, "Test Customer G", date(2026, 9, 28))
    pay(session, user, o[4], date(2026, 10, 3), 1450)
    o[6] = cut(session, user, "Test Customer H", date(2026, 10, 8))
    pay(session, user, o[6], date(2026, 10, 8), 700)
    svc.soft_delete_job(session, user, o[6].id, "entered twice")
    credit_cust = svc.get_or_create_customer(session, user, "Test Customer I")
    svc.settle_oldest_first(session, user, customer_id=credit_cust.id, paid_on=date(2026, 10, 25), amount_rupees=200)
    sell(session, user, date(2026, 10, 18), "1.5", 90)
    sell(session, user, date(2026, 10, 31), "0.5", 40)
    sell(session, user, date(2026, 11, 1), "2", 150)
    sell(session, user, date(2026, 9, 30), "0.25", 20)
    scrap.void_sale(session, user, sell(session, user, date(2026, 10, 20), "3", 300).id, "typo")
    return o


# ---------------- summary: every figure ----------------
def test_summary_every_figure_matches_hand_computation(session, mixed):
    s = reports.summary(session, *OCT)
    # live orders in period: O1 O2 O3 E1 E2 O5 (O4 is September, O6 is deleted)  -> 6
    assert s["orders"] == 6
    # billed = 1450 + 1595 + 1450 + 500 + 250 + 1450 = 6695 rupees
    assert s["billed_paise"] == 669_500
    # collected = O1 1450 + O2 600 + E1 500 + O4 1450 (paid 10-03) + O6 detached 700 + credit 200 = 4900 rupees.
    # Not collected: O3's voided 300, O5's 1450 (paid 11-02), the unpaid E2.
    assert s["collected_paise"] == 490_000
    # outstanding now (all time) = O2 995 + O3 1450 + E2 250 = 2695; credit now = detached 700 + 200 = 900 (void excluded)
    assert s["outstanding_now_paise"] == 269_500
    assert s["credit_now_paise"] == 90_000
    # linked payments on the period's orders = O1 1450 + O2 600 + E1 500 + O5 1450 (paid next month) = 4000 rupees
    assert s["paid_on_period_orders_paise"] == 400_000
    assert s["due_on_period_orders_paise"] == 669_500 - 400_000 == 269_500
    # margin = 3 x 627.99390208 (O1, O3, O5) + 772.99390208 (O2) + 500 + 250 = 3406.97560832; scrap never included
    assert s["margin"] == 3 * M10 + M11 + 750 == D("3406.97560832")
    # unsold estimate = 3 x 57.517160448 + 24.517160448 = 197.068641792, waste = 3 x 1.742944256 + 0.742944256
    assert s["est_unsold_scrap_value"] == 3 * SV10 + SV11 == D("197.068641792")
    assert s["est_scrap_weight_kg"] == 3 * W10 + W11 == D("5.971777024")
    # sold in period: S1 + S2 = 1.5 + 0.5 kg for 9000 + 4000 paise (S3 is 11-01, S4 09-30, S5 voided)
    assert s["scrap_sold"] == {"weight_kg": D("2.0"), "amount_paise": 13_000}
    # profit = margin + 130 sold rupees
    assert s["profit"] == D("3406.97560832") + 130 == D("3536.97560832")
    # sheet weight: four cut orders in period x 11.742944256
    assert s["sheet_weight_kg"] == 4 * SHEET == D("46.971777024")
    # on hand (all time) = waste of live cut orders O1 O2 O3 O4 O5 (6.971777024 + 0.742944256 = 7.71472128)
    #                      - sold 1.5 + 0.5 + 2 + 0.25 = 4.25 (voided S5 ignored) = 3.46472128
    assert s["scrap_on_hand_kg"] == D("3.46472128")
    # legacy keys: billed, paid_on_period_orders, due_on_period_orders
    assert (s["income_paise"], s["paid_paise"], s["due_paise"]) == (669_500, 400_000, 269_500)


def test_summary_key_set_is_exactly_the_contract(session, mixed):
    assert set(reports.summary(session, *OCT)) == {
        "orders", "billed_paise", "collected_paise", "outstanding_now_paise", "credit_now_paise",
        "paid_on_period_orders_paise", "due_on_period_orders_paise", "margin", "scrap_sold", "est_unsold_scrap_value",
        "est_scrap_weight_kg", "scrap_on_hand_kg", "profit", "sheet_weight_kg", "income_paise", "paid_paise", "due_paise",
        "refunded_paise", "forfeited_paise"}


def test_outstanding_and_credit_are_all_time_not_period(session, mixed):
    quiet = reports.summary(session, date(2027, 1, 1), date(2027, 2, 1))       # a month with no activity at all
    assert (quiet["outstanding_now_paise"], quiet["credit_now_paise"]) == (269_500, 90_000)
    assert quiet["scrap_on_hand_kg"] == D("3.46472128")


def test_september_and_november_bring_the_cross_month_money_to_the_right_month(session, mixed):
    sep = reports.summary(session, date(2026, 9, 1), date(2026, 10, 1))
    # Sept: only O4 billed (1450); its payment arrived 10-03 so Sept collected is 0 although the order is fully paid
    assert (sep["orders"], sep["billed_paise"], sep["collected_paise"]) == (1, 145_000, 0)
    assert (sep["paid_on_period_orders_paise"], sep["due_on_period_orders_paise"]) == (145_000, 0)
    assert sep["margin"] == M10 and sep["scrap_sold"] == {"weight_kg": D("0.25"), "amount_paise": 2_000}
    assert sep["profit"] == M10 + 20
    nov = reports.summary(session, date(2026, 11, 1), date(2026, 12, 1))
    # Nov: nothing billed, but O5's 1450 payment (11-02) is collected; scrap S3 2 kg Rs150 is sold
    assert (nov["orders"], nov["billed_paise"], nov["collected_paise"]) == (0, 0, 145_000)
    assert nov["margin"] == 0 and nov["scrap_sold"] == {"weight_kg": D("2"), "amount_paise": 15_000}
    assert nov["profit"] == D("150")


def test_unpaid_bills_never_raise_collected(session, user):
    cut(session, user, "Test Customer A", date(2026, 10, 5))
    extra(session, user, "Test Customer B", date(2026, 10, 6), 500)
    s = reports.summary(session, *OCT)
    assert (s["billed_paise"], s["collected_paise"], s["paid_on_period_orders_paise"]) == (195_000, 0, 0)
    assert (s["outstanding_now_paise"], s["due_on_period_orders_paise"]) == (195_000, 195_000)


def test_unsold_scrap_never_raises_profit_only_the_estimate(session, user):
    cut(session, user, "Test Customer A", date(2026, 10, 5))
    s = reports.summary(session, *OCT)
    assert s["profit"] == s["margin"] == M10                      # not 685.511062528
    assert s["est_unsold_scrap_value"] == SV10 and s["scrap_sold"] == {"weight_kg": D(0), "amount_paise": 0}
    sell(session, user, date(2026, 10, 9), "1.7", 80)                # selling it is what realises scrap (D-1)
    s = reports.summary(session, *OCT)
    assert s["profit"] == M10 + 80 and s["margin"] == M10
    assert s["est_unsold_scrap_value"] == SV10                       # the estimate is untouched by a sale
    assert s["scrap_on_hand_kg"] == W10 - D("1.7") == D("0.042944256")


def test_voiding_a_scrap_sale_removes_its_profit_and_returns_the_kilos(session, user):
    cut(session, user, "Test Customer A", date(2026, 10, 5))
    sale = sell(session, user, date(2026, 10, 9), "1", 60)
    assert reports.summary(session, *OCT)["profit"] == M10 + 60
    scrap.void_sale(session, user, sale.id, "mistake")
    s = reports.summary(session, *OCT)
    assert s["profit"] == M10 and s["scrap_sold"]["amount_paise"] == 0 and s["scrap_on_hand_kg"] == W10


def test_scrap_on_hand_is_floored_at_zero_and_ignores_negative_waste(session, user):
    cut(session, user, "Test Customer A", date(2026, 10, 5))                         # waste +1.742944256
    cut(session, user, "Test Customer B", date(2026, 10, 6), kg=12)                  # waste -0.257055744 (ignored)
    sell(session, user, date(2026, 10, 9), "5", 100)
    s = reports.summary(session, *OCT)
    assert s["scrap_on_hand_kg"] == 0                                                # 1.742944256 - 5 < 0 -> floor
    assert s["est_scrap_weight_kg"] == W10                                           # positive waste only
    # each order's contribution is clamped at 0 (negative waste = no unsold scrap), like the weight above:
    # 57.517160448 + max(-0.257055744 x 33 = -8.482839552, 0) = 57.517160448
    assert s["est_unsold_scrap_value"] == D("57.517160448")
    # margin still takes profit - scrap_value on both: 627.99390208 + (1740 - 822.00609792 = 917.99390208)
    assert s["margin"] == D("1545.98780416")


def test_deleted_orders_leave_billed_and_margin_but_their_cash_stays_collected(session, user):
    j = cut(session, user, "Test Customer A", date(2026, 10, 5))
    pay(session, user, j, date(2026, 10, 5), 1450)
    before = reports.summary(session, *OCT)
    svc.soft_delete_job(session, user, j.id, "dup")
    after = reports.summary(session, *OCT)
    assert (after["orders"], after["billed_paise"], after["margin"], after["est_scrap_weight_kg"]) == (0, 0, 0, 0)
    assert after["collected_paise"] == before["collected_paise"] == 145_000      # D-4: cash never changes
    assert (after["credit_now_paise"], after["outstanding_now_paise"], after["scrap_on_hand_kg"]) == (145_000, 0, 0)


def test_overpaid_rows_never_make_an_order_more_than_paid(session, user):
    """The services cap payments, but a hand-edited row must not inflate paid/due: min(linked, amount) per order."""
    j = cut(session, user, "Test Customer A", date(2026, 10, 5))
    session.add(Payment(customer_id=j.customer_id, job_id=j.id, paid_on=date(2026, 10, 6), amount_paise=200_000,
                        created_by=user.id))
    session.flush()
    s = reports.summary(session, *OCT)
    assert (s["paid_on_period_orders_paise"], s["due_on_period_orders_paise"]) == (145_000, 0)
    assert s["collected_paise"] == 200_000                  # the cash itself is still all collected
    assert s["outstanding_now_paise"] == 0


def test_empty_period_returns_zeros(session):
    s = reports.summary(session, *OCT)
    zero = D(0)
    assert s == {"orders": 0, "billed_paise": 0, "collected_paise": 0, "outstanding_now_paise": 0,
                 "credit_now_paise": 0, "paid_on_period_orders_paise": 0, "due_on_period_orders_paise": 0,
                 "margin": zero, "scrap_sold": {"weight_kg": zero, "amount_paise": 0}, "est_unsold_scrap_value": zero,
                 "est_scrap_weight_kg": zero, "scrap_on_hand_kg": zero, "profit": zero, "sheet_weight_kg": zero,
                 "income_paise": 0, "paid_paise": 0, "due_paise": 0, "refunded_paise": 0, "forfeited_paise": 0}


def test_range_includes_start_and_excludes_end(session, user):
    j1 = cut(session, user, "Test Customer A", date(2026, 10, 1))                    # first day: in
    j2 = cut(session, user, "Test Customer B", date(2026, 11, 1))                    # end day: out
    pay(session, user, j1, date(2026, 10, 1), 1450)
    pay(session, user, j2, date(2026, 11, 1), 1450)
    sell(session, user, date(2026, 10, 1), "1", 10)
    sell(session, user, date(2026, 11, 1), "1", 10)
    s = reports.summary(session, *OCT)
    assert (s["orders"], s["billed_paise"], s["collected_paise"]) == (1, 145_000, 145_000)
    assert s["scrap_sold"] == {"weight_kg": D(1), "amount_paise": 1_000}
    assert reports.summary(session, date(2026, 10, 1), date(2026, 10, 1))["orders"] == 0     # start == end: empty
    assert reports.summary(session, date(2026, 11, 1), date(2026, 10, 1))["billed_paise"] == 0   # reversed: empty


# ---------------- series ----------------
def test_week_series_matches_hand_computed_rows_and_clips_the_last_week(session, mixed):
    rows = reports.series(session, OCT[0], OCT[1], "week")
    assert [(r["period_start"], r["period_end"]) for r in rows] == [
        (date(2026, 10, 1), date(2026, 10, 8)), (date(2026, 10, 8), date(2026, 10, 15)),
        (date(2026, 10, 15), date(2026, 10, 22)), (date(2026, 10, 22), date(2026, 10, 29)),
        (date(2026, 10, 29), date(2026, 11, 1))]
    view = [(r["orders"], r["billed_paise"], r["collected_paise"], r["margin"], r["scrap_sold_paise"], r["profit"])
            for r in rows]
    assert view == [
        # 10-01..07: O1 (1450); collected O4 1450 (10-03) + O1 1450 (10-05)
        (1, 145_000, 290_000, M10, 0, M10),
        # 10-08..14: O2 (1595); collected O6 detached 700 (10-08) + O2 600 (10-12)
        (1, 159_500, 130_000, M11, 0, M11),
        # 10-15..21: O3 1450 + E1 500; collected E1 500 (O3's 300 is void); scrap S1 9000 (S5 void); margin 627.99390208 + 500
        (2, 195_000, 50_000, M10 + 500, 9_000, M10 + 500 + 90),
        # 10-22..28: nothing billed; only I's credit 200 (10-25)
        (0, 0, 20_000, D(0), 0, D(0)),
        # 10-29..31: O5 1450 + E2 250; nothing collected (O5 pays 11-02); scrap S2 4000; margin 627.99390208 + 250
        (2, 170_000, 0, M10 + 250, 4_000, M10 + 250 + 40),
    ]


def test_series_totals_equal_summary_for_every_granularity(session, mixed):
    s = reports.summary(session, *OCT)
    for granularity in ("day", "week", "month"):
        rows = reports.series(session, OCT[0], OCT[1], granularity)
        assert sum(r["orders"] for r in rows) == s["orders"] == 6, granularity
        assert sum(r["billed_paise"] for r in rows) == s["billed_paise"] == 669_500, granularity
        assert sum(r["collected_paise"] for r in rows) == s["collected_paise"] == 490_000, granularity
        assert sum(r["scrap_sold_paise"] for r in rows) == s["scrap_sold"]["amount_paise"] == 13_000, granularity
        assert sum(r["margin"] for r in rows) == s["margin"], granularity
        assert sum(r["profit"] for r in rows) == s["profit"] == D("3536.97560832"), granularity


def test_series_totals_equal_summary_even_when_the_range_is_not_aligned(session, mixed):
    for start, end in ((date(2026, 9, 29), date(2026, 11, 3)), (date(2026, 10, 4), date(2026, 10, 27))):
        s = reports.summary(session, start, end)
        for granularity in ("day", "week", "month"):
            rows = reports.series(session, start, end, granularity)
            assert rows[0]["period_start"] == start and rows[-1]["period_end"] == end      # clipped, never wider
            assert [r["period_end"] for r in rows[:-1]] == [r["period_start"] for r in rows[1:]]   # no gaps or overlap
            assert sum(r["billed_paise"] for r in rows) == s["billed_paise"], (start, end, granularity)
            assert sum(r["collected_paise"] for r in rows) == s["collected_paise"], (start, end, granularity)
            assert sum(r["profit"] for r in rows) == s["profit"], (start, end, granularity)


def test_day_series_is_zero_filled_with_one_row_per_day(session, mixed):
    rows = reports.series(session, OCT[0], OCT[1], "day")
    assert len(rows) == 31 and rows[0]["period_start"] == date(2026, 10, 1) and rows[-1]["period_end"] == date(2026, 11, 1)
    assert all(r["period_end"] - r["period_start"] == timedelta(days=1) for r in rows)
    by_day = {r["period_start"].day: r for r in rows}
    assert by_day[5]["billed_paise"] == 145_000 and by_day[5]["collected_paise"] == 145_000
    assert by_day[2] == {"period_start": date(2026, 10, 2), "period_end": date(2026, 10, 3), "orders": 0, "billed_paise": 0,
                         "collected_paise": 0, "margin": D(0), "scrap_sold_paise": 0, "profit": D(0)}
    assert by_day[31]["billed_paise"] == 25_000 and by_day[31]["scrap_sold_paise"] == 4_000
    assert by_day[31]["profit"] == D(250) + 40


def test_month_series_spans_calendar_months_and_clips_the_first_bucket_to_start(session, mixed):
    rows = reports.series(session, date(2026, 9, 15), date(2026, 12, 1), "month")
    assert [(r["period_start"], r["period_end"]) for r in rows] == [
        (date(2026, 9, 15), date(2026, 10, 1)), (date(2026, 10, 1), date(2026, 11, 1)), (date(2026, 11, 1), date(2026, 12, 1))]
    sep, octo, nov = rows
    assert (sep["billed_paise"], sep["collected_paise"], sep["scrap_sold_paise"], sep["profit"]) == (145_000, 0, 2_000, M10 + 20)
    assert (octo["billed_paise"], octo["collected_paise"], octo["profit"]) == (669_500, 490_000, D("3536.97560832"))
    assert (nov["billed_paise"], nov["collected_paise"], nov["scrap_sold_paise"], nov["profit"]) == (0, 145_000, 15_000, D(150))
    year_end = reports.series(session, date(2026, 11, 1), date(2027, 2, 1), "month")
    assert [r["period_start"] for r in year_end] == [date(2026, 11, 1), date(2026, 12, 1), date(2027, 1, 1)]


def test_series_empty_range_is_all_zero_rows(session):
    rows = reports.series(session, OCT[0], OCT[1], "week")
    assert len(rows) == 5 and all(r["orders"] == r["billed_paise"] == r["collected_paise"] == r["scrap_sold_paise"] == 0
                                  and r["margin"] == r["profit"] == 0 for r in rows)


def test_series_rejects_bad_input(session):
    with pytest.raises(ValueError):
        reports.series(session, OCT[0], OCT[1], "year")
    with pytest.raises(ValueError):
        reports.series(session, OCT[1], OCT[0], "day")
    with pytest.raises(ValueError):
        reports.series(session, OCT[0], OCT[0], "day")
    with pytest.raises(ValueError, match="too many"):
        reports.series(session, date(2000, 1, 1), date(2030, 1, 1), "day")


def test_weekly_and_monthly_legacy_shapes_follow_the_new_definitions(session, mixed):
    weekly = reports.weekly_profit(session, OCT[0], 5)
    assert [set(w) for w in weekly] == [{"week_start", "profit"}] * 5
    # the 5th bucket is a full 7 days (10-29..11-04): O5 + E2 margin, scrap S2 Rs40 (10-31) and S3 Rs150 (11-01)
    assert [w["profit"] for w in weekly] == [M10, M11, M10 + 500 + 90, D(0), M10 + 250 + 40 + 150]
    assert [w["week_start"] for w in weekly] == [date(2026, 10, 1) + timedelta(days=7 * i) for i in range(5)]
    monthly = reports.monthly_income(session, 2026)
    assert [m["month"] for m in monthly] == list(range(1, 13))
    assert monthly[8]["income_paise"] == 145_000 and monthly[9]["income_paise"] == 669_500 and monthly[10]["income_paise"] == 0


# ---------------- daily ----------------
def test_day_records_are_exactly_that_days(session, mixed):
    jobs, payments, sales = reports.day_records(session, date(2026, 10, 20))
    assert [j.kind for j in jobs] == ["extra_cutting"] and jobs[0].amount_paise == 50_000
    assert [(p.paid_on, p.amount_paise) for p in payments] == [(date(2026, 10, 20), 50_000)]
    assert sales == []                                           # S5 (voided) is on 10-20 and must not appear
    jobs, payments, sales = reports.day_records(session, date(2026, 10, 18))
    assert (jobs, payments) == ([], []) and [(x.weight_kg, x.amount_paise) for x in sales] == [(D("1.5"), 9_000)]
    jobs, payments, sales = reports.day_records(session, date(2026, 10, 8))     # O6 (deleted) is not listed, its detached 700 is
    assert jobs == [] and [p.amount_paise for p in payments] == [70_000] and payments[0].job_id is None
    jobs, payments, _ = reports.day_records(session, date(2026, 10, 16))
    assert payments == []                                        # O3's 300 on 10-16 is voided


# ---------------- efficiency ----------------
def count_statements(engine, fn) -> int:
    seen = []
    handler = lambda conn, cur, stmt, *a: seen.append(stmt)    # noqa: E731
    event.listen(engine, "before_cursor_execute", handler)
    try:
        fn()
    finally:
        event.remove(engine, "before_cursor_execute", handler)
    return len(seen)


def test_query_count_does_not_grow_with_the_number_of_orders(session, engine, user):
    def run():
        reports.summary(session, *OCT)
        reports.series(session, OCT[0], OCT[1], "day")

    def add(n, tag):
        for i in range(n):
            j = cut(session, user, f"Test Customer {tag}{i}", date(2026, 10, 1 + i % 28))
            pay(session, user, j, date(2026, 10, 1 + i % 28), 100)
            sell(session, user, date(2026, 10, 1 + i % 28), "0.1", 5)
        session.flush()

    add(3, "a")
    few = count_statements(engine, run)
    add(60, "b")
    assert count_statements(engine, run) == few < 30


# ---------------- API ----------------
RATES_API = dict(sheet_cost_per_kg=70, scrap_per_kg=33, density=7.9)
JOB_API = dict(width_in=12, height_in=48, thickness_mm=2, pieces=2, weight_kg=10, price_per_kg=145, **RATES_API)


@pytest.fixture()
def api_data(api_owner):
    """A cut 1450 on 10-05 paid in full that day | B extra 300 on 10-05, Rs100 paid 10-06 | scrap 1.5 kg Rs90 on 10-05."""
    api_owner.post("/api/jobs", json={**JOB_API, "customer_name": "Test Customer A", "order_date": "2026-10-05", "paid": True})
    b = api_owner.post("/api/jobs/extra", json={"customer_name": "Test Customer B", "order_date": "2026-10-05",
                                                "amount_rupees": 300}).json()
    api_owner.post("/api/payments", json={"customer_id": b["customer_id"], "amount_rupees": 100, "paid_on": "2026-10-06"})
    api_owner.post("/api/scrap-sales", json={"sold_on": "2026-10-05", "weight_kg": 1.5, "amount_rupees": 90})


def test_api_summary_has_new_and_legacy_keys_with_exact_numbers(api_owner, api_data):
    s = api_owner.get("/api/reports/summary", params={"start": "2026-10-01", "end": "2026-11-01"}).json()
    # billed 1450 + 300 = 1750 ; collected 1450 + 100 = 1550 ; owed 200 ; margin 627.99390208 + 300 ; sold Rs90 on top
    assert (s["orders"], s["billed_paise"], s["collected_paise"]) == (2, 175_000, 155_000)
    assert (s["outstanding_now_paise"], s["credit_now_paise"]) == (20_000, 0)
    assert (s["paid_on_period_orders_paise"], s["due_on_period_orders_paise"]) == (155_000, 20_000)
    assert (s["income_paise"], s["paid_paise"], s["due_paise"]) == (175_000, 155_000, 20_000)
    assert abs(s["margin"] - 927.99390208) < 1e-9 and abs(s["profit"] - 1017.99390208) < 1e-9
    assert s["scrap_sold"] == {"weight_kg": 1.5, "amount_paise": 9_000}
    assert abs(s["est_unsold_scrap_value"] - 57.517160448) < 1e-9 and abs(s["est_scrap_weight_kg"] - 1.742944256) < 1e-9
    assert abs(s["scrap_on_hand_kg"] - 0.242944256) < 1e-9 and abs(s["sheet_weight_kg"] - 11.742944256) < 1e-9
    assert "scrap_value" not in s and "scrap_weight_kg" not in s       # replaced by the est_* names (D-1)


def test_api_series_rows_and_validation(api_owner, api_data):
    r = api_owner.get("/api/reports/series", params={"start": "2026-10-04", "end": "2026-10-08", "granularity": "day"})
    assert r.status_code == 200
    rows = r.json()
    assert [x["period_start"] for x in rows] == ["2026-10-04", "2026-10-05", "2026-10-06", "2026-10-07"]
    assert set(rows[0]) == {"period_start", "period_end", "orders", "billed_paise", "collected_paise", "margin",
                            "scrap_sold_paise", "profit"}
    assert [(x["orders"], x["billed_paise"], x["collected_paise"], x["scrap_sold_paise"]) for x in rows] == [
        (0, 0, 0, 0), (2, 175_000, 145_000, 9_000), (0, 0, 10_000, 0), (0, 0, 0, 0)]
    assert abs(rows[1]["profit"] - 1017.99390208) < 1e-9 and rows[2]["profit"] == 0
    ok = {"start": "2026-10-01", "end": "2026-11-01"}
    for bad in ({**ok, "granularity": "year"}, {**ok}, {"start": "2026-10-01", "granularity": "day"},
                {"start": "2026-11-01", "end": "2026-10-01", "granularity": "day"},
                {"start": "2026-10-01", "end": "2026-10-01", "granularity": "day"},
                {"start": "2000-01-01", "end": "2030-01-01", "granularity": "day"}, {**ok, "granularity": "week", "start": "x"}):
        assert api_owner.get("/api/reports/series", params=bad).status_code == 422, bad


def test_api_series_invariants_against_summary(api_owner, api_data):
    rng = {"start": "2026-09-27", "end": "2026-10-25"}
    s = api_owner.get("/api/reports/summary", params=rng).json()
    for g in ("day", "week", "month"):
        rows = api_owner.get("/api/reports/series", params={**rng, "granularity": g}).json()
        assert sum(r["billed_paise"] for r in rows) == s["billed_paise"] == 175_000
        assert sum(r["collected_paise"] for r in rows) == s["collected_paise"] == 155_000
        assert abs(sum(r["profit"] for r in rows) - s["profit"]) < 1e-9


def test_api_daily_lists_exactly_that_day(api_owner, api_data):
    d = api_owner.get("/api/reports/daily", params={"date": "2026-10-05"})
    assert d.status_code == 200
    body = d.json()
    assert set(body) == {"date", "summary", "orders", "payments", "scrap_sales"} and body["date"] == "2026-10-05"
    assert [(o["order_no"], o["kind"], o["amount_rupees"]) for o in body["orders"]] == [(1, "cut", 1450), (2, "extra_cutting", 300)]
    assert "margin" in body["orders"][0] and "payment_mode_id" in body["orders"][0]      # job_out, owner shape
    assert [(p["amount_paise"], p["paid_on"], p["order_no"]) for p in body["payments"]] == [(145_000, "2026-10-05", 1)]
    assert [(x["sold_on"], x["weight_kg"], x["amount_paise"], x["voided"]) for x in body["scrap_sales"]] == [
        ("2026-10-05", 1.5, 9_000, False)]
    sm = body["summary"]
    assert (sm["orders"], sm["billed_paise"], sm["collected_paise"]) == (2, 175_000, 145_000)
    assert sm["scrap_sold"] == {"weight_kg": 1.5, "amount_paise": 9_000}
    nxt = api_owner.get("/api/reports/daily", params={"date": "2026-10-06"}).json()
    assert nxt["orders"] == [] and nxt["scrap_sales"] == []
    assert [(p["amount_paise"], p["customer"]) for p in nxt["payments"]] == [(10_000, "Test Customer B")]
    assert nxt["summary"]["collected_paise"] == 10_000 and nxt["summary"]["billed_paise"] == 0
    empty = api_owner.get("/api/reports/daily", params={"date": "2026-12-25"}).json()
    assert empty["orders"] == empty["payments"] == empty["scrap_sales"] == [] and empty["summary"]["orders"] == 0
    assert api_owner.get("/api/reports/daily", params={"date": "bad"}).status_code == 422
    assert api_owner.get("/api/reports/daily").status_code == 422


def test_api_daily_hides_voided_and_deleted_records(api_owner, api_data):
    sid = api_owner.post("/api/scrap-sales", json={"sold_on": "2026-10-05", "weight_kg": 9, "amount_rupees": 500}).json()["id"]
    api_owner.post(f"/api/scrap-sales/{sid}/void", json={"reason": "typo"})
    pid = api_owner.get("/api/payments", params={"start": "2026-10-06", "end": "2026-10-07"}).json()["items"][0]["id"]
    api_owner.post(f"/api/payments/{pid}/void", json={"reason": "typo"})
    api_owner.post("/api/jobs/2/delete", json={"reason": "dup"})
    body = api_owner.get("/api/reports/daily", params={"date": "2026-10-05"}).json()
    assert [o["order_no"] for o in body["orders"]] == [1] and len(body["scrap_sales"]) == 1
    assert api_owner.get("/api/reports/daily", params={"date": "2026-10-06"}).json()["payments"] == []
    assert body["summary"]["scrap_sold"]["amount_paise"] == 9_000


def test_api_weekly_monthly_keep_their_v1_shape(api_owner, api_data):
    w = api_owner.get("/api/reports/weekly", params={"start": "2026-10-01", "weeks": 2}).json()
    assert [set(x) for x in w] == [{"week_start", "profit"}] * 2 and w[0]["week_start"] == "2026-10-01"
    assert abs(w[0]["profit"] - 1017.99390208) < 1e-9 and w[1]["profit"] == 0
    m = api_owner.get("/api/reports/monthly", params={"year": 2026}).json()
    assert set(m[0]) == {"month", "income_paise"} and m[9]["income_paise"] == 175_000
