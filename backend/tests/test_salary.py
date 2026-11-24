"""Workers, the salary ledger and owner drawings (spec C.8, C.9, D.6, anti-double-counting S1-S8)."""
import itertools
import sqlite3

import pytest

_n = itertools.count(1)


def post(c, path, body=None):
    return c.post(path, json=body or {}, headers={"Idempotency-Key": f"sal-{next(_n)}"})


def db(app):
    return sqlite3.connect(str(app.state.engine.url.database))


def count(app, table):
    con = db(app)
    try:
        return con.execute(f"SELECT count(*) FROM {table}").fetchone()[0]
    finally:
        con.close()


@pytest.fixture()
def worker(api_owner):
    r = api_owner.post("/api/workers", json={"name": "Test Worker A", "joined_on": "2026-01-01", "monthly_salary_rupees": 20000})
    assert r.status_code == 201, r.text
    return r.json()


def generate(c, period="2026-11"):
    r = c.post("/api/salary-periods/generate", json={"period": period})
    assert r.status_code == 200, r.text
    return r.json()


def period_of(c, worker_id, period="2026-11"):
    return next(p for p in c.get("/api/salary-periods", params={"period": period}).json()["items"] if p["worker_id"] == worker_id)


# ---------------------------------------------------------------- generating periods
def test_generate_creates_one_period_per_worker_and_month_and_is_idempotent(api_owner, worker):
    first = generate(api_owner)
    assert len(first["created"]) == 1 and first["created"][0]["base_paise"] == 2_000_000 and first["existing"] == 0
    again = generate(api_owner)
    assert again["created"] == [] and again["existing"] == 1
    assert api_owner.get("/api/salary-periods", params={"period": "2026-11"}).json()["total"] == 1


def test_a_period_is_unique_per_worker_and_month_even_for_raw_sql(api_owner, api_app, worker):
    generate(api_owner)
    con = db(api_app)
    with pytest.raises(sqlite3.IntegrityError):
        con.execute("INSERT INTO salary_periods (worker_id, period, base_paise, status, created_by, created_at) "
                    "VALUES (?, '2026-11', 1, 'open', 1, '2026-11-01 00:00:00')", (worker["id"],))
    con.close()


def test_generate_skips_workers_who_left_or_have_not_joined(api_owner, worker):
    api_owner.post("/api/workers", json={"name": "Test Worker Late", "joined_on": "2026-12-01", "monthly_salary_rupees": 100})
    left = api_owner.post("/api/workers", json={"name": "Test Worker Gone", "joined_on": "2026-01-01", "monthly_salary_rupees": 100}).json()
    api_owner.patch(f"/api/workers/{left['id']}", json={"left_on": "2026-10-31"})
    assert [p["worker"] for p in generate(api_owner)["created"]] == ["Test Worker A"]
    assert {p["worker"] for p in generate(api_owner, "2026-10")["created"]} == {"Test Worker A", "Test Worker Gone"}


def test_marking_a_worker_as_left_hides_them_keeps_their_history_and_can_be_undone(api_owner, worker):
    api_owner.post(f"/api/workers/{worker['id']}/advances", json={"amount_rupees": 500, "paid_on": "2026-10-05"},
                   headers={"Idempotency-Key": "left-adv"})
    assert api_owner.patch(f"/api/workers/{worker['id']}", json={"left_on": "2026-10-31", "active": False}).status_code == 200
    assert [w["name"] for w in api_owner.get("/api/workers").json()["items"]] == []                       # not a current worker
    shown = api_owner.get("/api/workers", params={"include_inactive": True}).json()["items"]
    assert [(w["name"], w["active"], w["left_on"]) for w in shown] == [("Test Worker A", False, "2026-10-31")]
    detail = api_owner.get(f"/api/workers/{worker['id']}").json()
    assert detail["advance_outstanding_paise"] == 50_000 and len(detail["salary_history"]) == 1          # the money history stays
    assert generate(api_owner, "2026-11")["created"] == [] and len(generate(api_owner, "2026-10")["created"]) == 1
    assert api_owner.patch(f"/api/workers/{worker['id']}", json={"left_on": None, "active": True}).json()["active"] is True
    assert [p["worker"] for p in generate(api_owner, "2026-12")["created"]] == ["Test Worker A"]
    audit = api_owner.get("/api/audit", params={"entity": "worker"}).json()["items"]
    assert sum(1 for a in audit if a["action"] == "update") == 2                                          # who and when, both ways


def test_a_worker_who_joins_mid_month_is_paid_the_salary_set_inside_the_month(api_owner):
    api_owner.post("/api/workers", json={"name": "Test Worker Mid", "joined_on": "2026-11-15", "monthly_salary_rupees": 9000})
    assert generate(api_owner)["created"][0]["base_paise"] == 900_000


def test_a_bad_period_is_422(api_owner):
    for bad in ("2026-13", "2026-00", "1999-05"):
        assert api_owner.post("/api/salary-periods/generate", json={"period": bad}).status_code == 422
    assert api_owner.get("/api/salary-periods", params={"period": "nonsense"}).status_code == 422


# ---------------------------------------------------------------- RD-5: a raise applies from the next generated period
def test_a_raise_applies_from_the_next_period_and_history_is_append_only(api_owner, api_app, worker):
    assert api_owner.post(f"/api/workers/{worker['id']}/salary", json={"effective_from": "2026-11-15",
                                                                      "monthly_salary_rupees": 25000}).status_code == 201
    assert generate(api_owner, "2026-11")["created"][0]["base_paise"] == 2_000_000       # the mid-month raise waits
    assert generate(api_owner, "2026-12")["created"][0]["base_paise"] == 2_500_000
    detail = api_owner.get(f"/api/workers/{worker['id']}").json()
    assert [h["monthly_paise"] for h in detail["salary_history"]] == [2_500_000, 2_000_000]
    assert api_owner.post(f"/api/workers/{worker['id']}/salary", json={"effective_from": "2026-11-15",
                                                                      "monthly_salary_rupees": 1}).status_code == 409
    con = db(api_app)
    with pytest.raises(sqlite3.DatabaseError, match="append-only"):
        con.execute("UPDATE salary_history SET monthly_paise=1")
    with pytest.raises(sqlite3.DatabaseError, match="append-only"):
        con.execute("DELETE FROM salary_history")
    con.close()


def test_a_generated_period_keeps_its_base_when_the_salary_changes_later(api_owner, worker):
    generate(api_owner)
    api_owner.post(f"/api/workers/{worker['id']}/salary", json={"effective_from": "2026-11-01", "monthly_salary_rupees": 99999})
    assert period_of(api_owner, worker["id"])["base_paise"] == 2_000_000


# ---------------------------------------------------------------- the period arithmetic
def test_cost_payable_and_outstanding(api_owner, worker):
    generate(api_owner)
    p = period_of(api_owner, worker["id"])["id"]
    for kind, amt in (("bonus", 1000), ("incentive", 500), ("deduction", 300)):
        assert api_owner.post(f"/api/salary-periods/{p}/adjustments", json={"kind": kind, "amount_rupees": amt, "reason": "Test"}).status_code == 201
    post(api_owner, f"/api/workers/{worker['id']}/advances", {"amount_rupees": 5000})
    assert api_owner.post(f"/api/salary-periods/{p}/recoveries", json={"amount_rupees": 2000}).status_code == 201
    assert post(api_owner, f"/api/salary-periods/{p}/payments", {"amount_rupees": 10000}).status_code == 201
    f = period_of(api_owner, worker["id"])
    assert (f["cost_paise"], f["payable_paise"], f["paid_paise"], f["outstanding_paise"]) == (2_120_000, 1_920_000, 1_000_000, 920_000)
    assert (f["bonus_paise"], f["incentive_paise"], f["deduction_paise"], f["recovered_paise"]) == (100_000, 50_000, 30_000, 200_000)


def test_adjustments_need_a_reason_and_a_valid_kind(api_owner, worker):
    generate(api_owner)
    p = period_of(api_owner, worker["id"])["id"]
    assert api_owner.post(f"/api/salary-periods/{p}/adjustments", json={"kind": "bonus", "amount_rupees": 10, "reason": " "}).status_code == 422
    assert api_owner.post(f"/api/salary-periods/{p}/adjustments", json={"kind": "gift", "amount_rupees": 10, "reason": "x"}).status_code == 422
    assert api_owner.post(f"/api/salary-periods/{p}/adjustments", json={"kind": "deduction", "amount_rupees": 20001, "reason": "x"}).status_code == 422


# ---------------------------------------------------------------- S1-S3, S6: salary is never an expense
def test_salary_payments_advances_and_recoveries_create_no_expense(api_owner, api_app, worker):
    generate(api_owner)
    p = period_of(api_owner, worker["id"])["id"]
    post(api_owner, f"/api/workers/{worker['id']}/advances", {"amount_rupees": 3000})
    api_owner.post(f"/api/salary-periods/{p}/recoveries", json={"amount_rupees": 1000})
    api_owner.post(f"/api/salary-periods/{p}/adjustments", json={"kind": "bonus", "amount_rupees": 500, "reason": "Test"})
    post(api_owner, f"/api/salary-periods/{p}/payments", {"amount_rupees": 5000})
    assert count(api_app, "expenses") == 0 and count(api_app, "expense_payments") == 0


def test_a_recovery_never_changes_the_salary_cost(api_owner, worker):
    generate(api_owner)
    p = period_of(api_owner, worker["id"])["id"]
    before = period_of(api_owner, worker["id"])["cost_paise"]
    post(api_owner, f"/api/workers/{worker['id']}/advances", {"amount_rupees": 4000})
    api_owner.post(f"/api/salary-periods/{p}/recoveries", json={"amount_rupees": 4000})
    after = period_of(api_owner, worker["id"])
    assert after["cost_paise"] == before and after["payable_paise"] == before - 400_000


def test_a_rogue_payroll_row_smuggled_in_by_raw_sql_does_not_move_the_ledger(api_owner, api_app, worker):
    """S3: salary cost is read only from the salary tables. The guard trigger is dropped here to simulate a bypass."""
    generate(api_owner)
    before = period_of(api_owner, worker["id"])
    con = db(api_app)
    con.execute("DROP TRIGGER trg_expenses_ordinary_ins")
    sal = con.execute("SELECT id FROM expense_categories WHERE name='Salaries'").fetchone()[0]
    con.execute("INSERT INTO expenses (expense_date, category_id, description, amount_paise, version, created_by, created_at) "
                "VALUES ('2026-11-02', ?, 'rogue', 999999, 1, 1, '2026-11-02 00:00:00')", (sal,))
    con.commit(); con.close()
    assert period_of(api_owner, worker["id"]) == before


# ---------------------------------------------------------------- S5: limits
def test_recovery_and_payment_limits(api_owner, worker):
    generate(api_owner)
    p = period_of(api_owner, worker["id"])["id"]
    assert api_owner.post(f"/api/salary-periods/{p}/recoveries", json={"amount_rupees": 1}).status_code == 422      # no advance
    post(api_owner, f"/api/workers/{worker['id']}/advances", {"amount_rupees": 3000})
    assert api_owner.post(f"/api/salary-periods/{p}/recoveries", json={"amount_rupees": 3000.01}).status_code == 422
    post(api_owner, f"/api/salary-periods/{p}/payments", {"amount_rupees": 19000})
    assert api_owner.post(f"/api/salary-periods/{p}/recoveries", json={"amount_rupees": 1500}).status_code == 422   # only 1000 payable
    assert api_owner.post(f"/api/salary-periods/{p}/recoveries", json={"amount_rupees": 1000}).status_code == 201
    over = post(api_owner, f"/api/salary-periods/{p}/payments", {"amount_rupees": 1})
    assert over.status_code == 422 and "advance" in over.json()["detail"]


def test_an_unrecovered_advance_carries_forward_to_the_next_period(api_owner, worker):
    generate(api_owner, "2026-11")
    nov = period_of(api_owner, worker["id"], "2026-11")["id"]
    post(api_owner, f"/api/workers/{worker['id']}/advances", {"amount_rupees": 5000})
    api_owner.post(f"/api/salary-periods/{nov}/recoveries", json={"amount_rupees": 2000})
    assert api_owner.get(f"/api/workers/{worker['id']}").json()["advance_outstanding_paise"] == 300_000
    generate(api_owner, "2026-12")
    dec = period_of(api_owner, worker["id"], "2026-12")["id"]
    assert api_owner.post(f"/api/salary-periods/{dec}/recoveries", json={"amount_rupees": 3000}).status_code == 201
    assert api_owner.get(f"/api/workers/{worker['id']}").json()["advance_outstanding_paise"] == 0
    assert api_owner.get(f"/api/salary-periods/{dec}").json()["advance_outstanding_paise"] == 0


# ---------------------------------------------------------------- S4: a closed period is immutable
def test_closing_needs_a_settled_period_and_then_freezes_it(api_owner, worker):
    generate(api_owner)
    p = period_of(api_owner, worker["id"])["id"]
    assert api_owner.post(f"/api/salary-periods/{p}/close").status_code == 422                       # 20,000 outstanding
    pay = post(api_owner, f"/api/salary-periods/{p}/payments", {"amount_rupees": 20000}).json()
    assert api_owner.post(f"/api/salary-periods/{p}/close").json()["status"] == "closed"
    for r in (api_owner.post(f"/api/salary-periods/{p}/adjustments", json={"kind": "bonus", "amount_rupees": 1, "reason": "late"}),
              api_owner.post(f"/api/salary-periods/{p}/recoveries", json={"amount_rupees": 1}),
              post(api_owner, f"/api/salary-periods/{p}/payments", {"amount_rupees": 1}),
              api_owner.post(f"/api/salary-payments/{pay['id']}/void", json={"reason": "x"}),
              api_owner.post(f"/api/salary-periods/{p}/close")):
        assert r.status_code == 422 and "closed" in r.json()["detail"]


# ---------------------------------------------------------------- S8: voiding
def test_voids_are_soft_reasoned_and_keep_the_figures_consistent(api_owner, worker):
    generate(api_owner)
    p = period_of(api_owner, worker["id"])["id"]
    bonus = api_owner.post(f"/api/salary-periods/{p}/adjustments", json={"kind": "bonus", "amount_rupees": 1000, "reason": "Test"}).json()
    pay = post(api_owner, f"/api/salary-periods/{p}/payments", {"amount_rupees": 21000}).json()
    assert api_owner.post(f"/api/salary-adjustments/{bonus['id']}/void", json={"reason": "x"}).status_code == 422   # would overpay
    assert api_owner.post(f"/api/salary-payments/{pay['id']}/void", json={"reason": ""}).status_code == 422
    assert api_owner.post(f"/api/salary-payments/{pay['id']}/void", json={"reason": "wrong amount"}).status_code == 200
    assert api_owner.post(f"/api/salary-adjustments/{bonus['id']}/void", json={"reason": "not earned"}).status_code == 200
    f = period_of(api_owner, worker["id"])
    assert (f["cost_paise"], f["paid_paise"], f["outstanding_paise"]) == (2_000_000, 0, 2_000_000)
    detail = api_owner.get(f"/api/salary-periods/{p}").json()
    assert detail["adjustments"][0]["voided"] is True and detail["payments"][0]["voided"] is True


def test_an_advance_with_recoveries_cannot_be_voided_first(api_owner, worker):
    generate(api_owner)
    p = period_of(api_owner, worker["id"])["id"]
    adv = post(api_owner, f"/api/workers/{worker['id']}/advances", {"amount_rupees": 2000}).json()
    rec = api_owner.post(f"/api/salary-periods/{p}/recoveries", json={"amount_rupees": 500}).json()
    assert api_owner.post(f"/api/worker-advances/{adv['id']}/void", json={"reason": "x"}).status_code == 422
    assert api_owner.post(f"/api/advance-recoveries/{rec['id']}/void", json={"reason": "mistake"}).status_code == 200
    assert api_owner.post(f"/api/worker-advances/{adv['id']}/void", json={"reason": "never given"}).status_code == 200
    assert api_owner.get(f"/api/workers/{worker['id']}").json()["advance_outstanding_paise"] == 0


# ---------------------------------------------------------------- access
def test_workers_ledger_is_owner_only_and_money_needs_a_key(api_asst, api_owner, worker):
    for method, path in (("GET", "/api/workers"), ("GET", f"/api/workers/{worker['id']}"), ("POST", "/api/workers"),
                         ("POST", "/api/salary-periods/generate"), ("GET", "/api/salary-periods?period=2026-11"),
                         ("GET", "/api/drawings"), ("POST", "/api/drawings"), ("POST", f"/api/workers/{worker['id']}/advances")):
        assert api_asst.request(method, path, json={}, headers={"Idempotency-Key": "w"}).status_code == 403, path
    assert api_owner.post(f"/api/workers/{worker['id']}/advances", json={"amount_rupees": 10}).status_code == 422   # no key


def test_the_worker_list_shows_balances(api_owner, worker):
    generate(api_owner)
    post(api_owner, f"/api/workers/{worker['id']}/advances", {"amount_rupees": 700})
    row = api_owner.get("/api/workers").json()["items"][0]
    assert row["monthly_paise"] == 2_000_000 and row["advance_outstanding_paise"] == 70_000 and row["salary_outstanding_paise"] == 2_000_000


# ---------------------------------------------------------------- owner drawings
def test_drawings_are_recorded_listed_and_voided_and_are_never_expenses(api_owner, api_app):
    a = post(api_owner, "/api/drawings", {"amount_rupees": 5000, "drawn_on": "2026-11-03", "note": "household"}).json()
    post(api_owner, "/api/drawings", {"amount_rupees": 1500.5, "drawn_on": "2026-11-20"})
    lst = api_owner.get("/api/drawings", params={"start": "2026-11-01", "end": "2026-12-01"}).json()
    assert lst["total"] == 2 and lst["total_paise"] == 650_050
    assert api_owner.post(f"/api/drawings/{a['id']}/void", json={"reason": "entered twice"}).json()["voided"] is True
    assert api_owner.get("/api/drawings").json()["total_paise"] == 150_050
    assert api_owner.get("/api/drawings", params={"include_voided": True}).json()["total"] == 2
    assert count(api_app, "expenses") == 0
    assert post(api_owner, "/api/drawings", {"amount_rupees": 0}).status_code == 422


def test_every_payroll_write_is_audited(api_owner, worker):
    generate(api_owner)
    p = period_of(api_owner, worker["id"])["id"]
    post(api_owner, f"/api/salary-periods/{p}/payments", {"amount_rupees": 100})
    entities = {r["entity"] for r in api_owner.get("/api/audit", params={"limit": 100}).json()["items"]}
    assert {"worker", "salary_period", "salary_payment"} <= entities
