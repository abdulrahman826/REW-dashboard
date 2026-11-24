"""Expenses (spec C.7, D.6, CR-1): worker entry/edit, edit history, payroll separation (S1, S2, S7), voiding."""
import itertools
import sqlite3

import pytest

from tests.test_authorization import FORBIDDEN, leaked_keys

_n = itertools.count(1)
NEW_FORBIDDEN = {"operating_profit", "unit_cost", "landed_cost", "valuation", "inventory_value", "salary", "base_paise",
                 "worker_advance", "supplier_advance", "drawing", "supplier", "bill_total", "purchase_rate",
                 "material_cost_paise", "cash_flow"}


def post(c, path, body=None):
    return c.post(path, json=body or {}, headers={"Idempotency-Key": f"exp-{next(_n)}"})


def db(app):
    return sqlite3.connect(str(app.state.engine.url.database))


@pytest.fixture()
def cats(api_owner):
    return {c["name"]: c["id"] for c in api_owner.get("/api/expense-categories").json()["items"]}


def entry(c, cats, **over):
    body = {"expense_date": "2026-11-10", "category_id": cats["Electricity"], "description": "Test power bill",
            "amount_rupees": 1200, **over}
    r = post(c, "/api/expenses", body)
    assert r.status_code == 201, r.text
    return r.json()


# ---------------------------------------------------------------- categories
def test_seeded_categories_17_ordinary_and_2_reserved(api_owner, api_asst):
    items = api_owner.get("/api/expense-categories").json()["items"]
    assert len(items) == 19 and sum(c["kind"] == "ordinary" for c in items) == 17
    assert {c["name"] for c in items if c["kind"] == "payroll"} == {"Salaries", "Bonuses"}
    worker = api_asst.get("/api/expense-categories").json()["items"]
    assert len(worker) == 17 and all(set(c) == {"id", "name"} for c in worker)


def test_owner_adds_renames_and_switches_off_categories(api_owner, api_asst, cats):
    r = api_owner.post("/api/expense-categories", json={"name": "Packing"})
    assert r.status_code == 201
    assert api_owner.post("/api/expense-categories", json={"name": "packing"}).status_code == 409
    assert api_owner.patch(f"/api/expense-categories/{r.json()['id']}", json={"name": "Packing material"}).status_code == 200
    assert api_owner.patch(f"/api/expense-categories/{cats['Water']}", json={"active": False}).status_code == 200
    assert "Water" not in {c["name"] for c in api_asst.get("/api/expense-categories").json()["items"]}
    assert post(api_asst, "/api/expenses", {"category_id": cats["Water"], "description": "x", "amount_rupees": 5}).status_code == 422
    assert api_asst.post("/api/expense-categories", json={"name": "Mine"}).status_code == 403


def test_payroll_headings_cannot_be_chosen_changed_or_deleted(api_owner, api_app):
    items = {c["name"]: c for c in api_owner.get("/api/expense-categories").json()["items"]}
    salaries = items["Salaries"]["id"]
    r = post(api_owner, "/api/expenses", {"category_id": salaries, "description": "x", "amount_rupees": 5})
    assert r.status_code == 422 and "Salary" in r.json()["detail"]
    assert api_owner.patch(f"/api/expense-categories/{salaries}", json={"active": False}).status_code == 422
    con = db(api_app)
    with pytest.raises(sqlite3.DatabaseError, match="never deleted"):
        con.execute("DELETE FROM expense_categories WHERE name='Salaries'")
    with pytest.raises(sqlite3.DatabaseError, match="never changes kind"):
        con.execute("UPDATE expense_categories SET kind='ordinary' WHERE name='Salaries'")
    con.close()


# ---------------------------------------------------------------- S1, S2: salary can never be an expense
def test_a_trigger_refuses_a_payroll_category_even_from_raw_sql(api_owner, api_app, cats):
    e = entry(api_owner, cats)
    con = db(api_app)
    salaries = con.execute("SELECT id FROM expense_categories WHERE name='Salaries'").fetchone()[0]
    with pytest.raises(sqlite3.DatabaseError, match="ordinary category"):
        con.execute("INSERT INTO expenses (expense_date, category_id, description, amount_paise, version, created_by, created_at) "
                    "VALUES ('2026-11-01', ?, 'x', 100, 1, 1, '2026-11-01 00:00:00')", (salaries,))
    with pytest.raises(sqlite3.DatabaseError, match="ordinary category"):
        con.execute("UPDATE expenses SET category_id=? WHERE id=?", (salaries, e["id"]))
    con.close()


def test_no_table_links_expenses_to_workers_or_salary(api_app):
    con = db(api_app)
    cols = lambda t: {r[1] for r in con.execute(f"PRAGMA table_info({t})")}      # noqa: E731
    assert not any("worker" in c or "salary" in c or "period" in c for t in ("expenses", "expense_payments", "expense_revisions")
                   for c in cols(t))
    for t in ("salary_payments", "worker_advances", "advance_recoveries", "salary_adjustments", "salary_periods"):
        assert not any("expense" in c for c in cols(t)), t
    con.close()


def test_payroll_looking_descriptions_warn_but_are_not_blocked_and_are_reported(api_owner, api_asst, cats):
    r = entry(api_owner, cats, description="Salary advance for Test Worker")
    assert r["description"] == "Salary advance for Test Worker"
    assert "Workers > Salary" in post(api_owner, "/api/expenses", {"category_id": cats["Miscellaneous"], "description": "bonus tea",
                                                                  "amount_rupees": 5}).json()["warnings"][0]
    entry(api_owner, cats, description="Diesel for van")
    report = api_owner.get("/api/expenses/payroll-lookalikes").json()
    assert report["total"] == 2 and {i["description"] for i in report["items"]} == {"Salary advance for Test Worker", "bonus tea"}
    assert api_asst.get("/api/expenses/payroll-lookalikes").status_code == 403


# ---------------------------------------------------------------- CR-1: a worker enters and edits; sees no totals
def test_a_worker_creates_and_edits_expenses_and_sees_entries_only(api_asst, api_owner, cats):
    made = entry(api_asst, cats, description="Test oil", amount_rupees=300)
    assert made["created_by"] == "asst" and "supplier_id" not in made and "warnings" in made
    got = api_asst.patch(f"/api/expenses/{made['id']}", json={"amount_rupees": 350, "reason": "typo"})
    assert got.status_code == 200 and got.json()["amount_paise"] == 35000 and got.json()["version"] == 2
    lst = api_asst.get("/api/expenses").json()
    assert set(lst) == {"items", "total"} and lst["items"][0]["updated_by"] == "asst"
    detail = api_asst.get(f"/api/expenses/{made['id']}").json()
    assert "revisions" not in detail and "supplier_id" not in detail
    for body in (made, got.json(), lst, detail):
        assert leaked_keys(body) == set()
    owner_list = api_owner.get("/api/expenses").json()
    assert owner_list["totals"] == {"amount_paise": 35000, "paid_paise": 0, "unpaid_paise": 35000}


def test_worker_responses_never_contain_a_sensitive_key(api_asst, cats):
    made = entry(api_asst, cats)
    pay = post(api_asst, f"/api/expenses/{made['id']}/payments", {"amount_rupees": 100})
    for r in (api_asst.get("/api/expenses"), api_asst.get(f"/api/expenses/{made['id']}"), api_asst.get("/api/expense-categories"), pay):
        assert r.status_code < 300

        def keys(node):
            if isinstance(node, dict):
                return set(node) | set().union(*(keys(v) for v in node.values()), set())
            if isinstance(node, list):
                return set().union(*(keys(v) for v in node), set())
            return set()
        assert not ((FORBIDDEN | NEW_FORBIDDEN) & keys(r.json())), r.request.url


def test_a_worker_cannot_void_set_a_supplier_or_open_history(api_asst, api_owner, cats):
    made = entry(api_owner, cats)
    assert api_asst.post(f"/api/expenses/{made['id']}/void", json={"reason": "x"}).status_code == 403
    assert api_asst.patch(f"/api/expenses/{made['id']}", json={"supplier_id": 1}).status_code == 403
    assert post(api_asst, "/api/expenses", {"category_id": cats["Water"], "description": "x", "amount_rupees": 5,
                                            "supplier_id": 1}).status_code == 403
    pay = post(api_owner, f"/api/expenses/{made['id']}/payments", {"amount_rupees": 10}).json()
    assert api_asst.post(f"/api/expense-payments/{pay['id']}/void", json={"reason": "x"}).status_code == 403


# ---------------------------------------------------------------- edit history
def test_every_edit_keeps_before_and_after_and_the_original(api_owner, api_asst, cats):
    made = entry(api_owner, cats, amount_rupees=1000)
    api_asst.patch(f"/api/expenses/{made['id']}", json={"amount_rupees": 1100, "reason": "bill was 1100"})
    api_owner.patch(f"/api/expenses/{made['id']}", json={"description": "Power bill Nov"})
    detail = api_owner.get(f"/api/expenses/{made['id']}").json()
    revs = detail["revisions"]
    assert [r["revision_no"] for r in revs] == [0, 1, 2] and detail["version"] == 3 and detail["edited"] is True
    assert revs[0]["before"] is None and revs[0]["after"]["amount_paise"] == 100000
    assert revs[1]["before"]["amount_paise"] == 100000 and revs[1]["after"]["amount_paise"] == 110000
    assert revs[1]["edited_by"] == "asst" and revs[1]["reason"] == "bill was 1100"
    assert revs[2]["before"]["description"] == "Test power bill" and revs[2]["after"]["description"] == "Power bill Nov"


def test_an_edit_that_changes_nothing_stores_no_revision(api_owner, cats):
    made = entry(api_owner, cats)
    r = api_owner.patch(f"/api/expenses/{made['id']}", json={"description": "Test power bill", "amount_rupees": 1200})
    assert r.json()["version"] == 1
    assert len(api_owner.get(f"/api/expenses/{made['id']}").json()["revisions"]) == 1


def test_revisions_cannot_be_rewritten_or_deleted(api_owner, api_app, cats):
    made = entry(api_owner, cats)
    con = db(api_app)
    with pytest.raises(sqlite3.DatabaseError, match="append-only"):
        con.execute("UPDATE expense_revisions SET reason='x' WHERE expense_id=?", (made["id"],))
    with pytest.raises(sqlite3.DatabaseError, match="append-only"):
        con.execute("DELETE FROM expense_revisions WHERE expense_id=?", (made["id"],))
    con.close()


# ---------------------------------------------------------------- void
def test_void_is_owner_only_needs_a_reason_and_blocks_edits(api_owner, cats):
    made = entry(api_owner, cats)
    assert api_owner.post(f"/api/expenses/{made['id']}/void", json={"reason": " "}).status_code == 422
    assert api_owner.post(f"/api/expenses/{made['id']}/void", json={"reason": "duplicate"}).json()["voided"] is True
    assert api_owner.patch(f"/api/expenses/{made['id']}", json={"description": "x"}).status_code == 422
    assert api_owner.get("/api/expenses").json()["total"] == 0 and api_owner.get("/api/expenses").json()["totals"]["amount_paise"] == 0
    assert api_owner.get("/api/expenses", params={"include_voided": True}).json()["total"] == 1
    assert api_owner.get(f"/api/expenses/{made['id']}").json()["void_reason"] == "duplicate"


# ---------------------------------------------------------------- payments (cash events only)
def test_paid_at_entry_and_later_part_payments(api_owner, cats):
    paid = entry(api_owner, cats, paid={"mode_id": 3, "reference": "CASH1"})
    assert paid["status"] == "paid" and paid["paid_paise"] == 120000
    due = entry(api_owner, cats, due_date="2026-11-03")
    assert due["status"] == "overdue"
    assert post(api_owner, f"/api/expenses/{due['id']}/payments", {"amount_rupees": 200}).status_code == 201
    assert api_owner.get(f"/api/expenses/{due['id']}").json()["status"] == "overdue"      # part paid, still past due
    assert post(api_owner, f"/api/expenses/{due['id']}/payments", {"amount_rupees": 1000.01}).status_code == 422
    assert post(api_owner, f"/api/expenses/{due['id']}/payments", {"amount_rupees": 1000}).status_code == 201
    assert api_owner.get(f"/api/expenses/{due['id']}").json()["status"] == "paid"
    totals = api_owner.get("/api/expenses").json()["totals"]
    assert totals == {"amount_paise": 240000, "paid_paise": 240000, "unpaid_paise": 0}


def test_the_amount_cannot_drop_below_what_was_paid(api_owner, cats):
    made = entry(api_owner, cats)
    post(api_owner, f"/api/expenses/{made['id']}/payments", {"amount_rupees": 1000})
    assert api_owner.patch(f"/api/expenses/{made['id']}", json={"amount_rupees": 900}).status_code == 422
    assert api_owner.patch(f"/api/expenses/{made['id']}", json={"amount_rupees": 1000}).status_code == 200


def test_a_paid_expense_is_recognised_once_on_its_own_date(api_owner, cats):
    """A late payment is a cash event only: the expense stays in the month it was incurred."""
    made = entry(api_owner, cats, expense_date="2026-10-20")
    post(api_owner, f"/api/expenses/{made['id']}/payments", {"amount_rupees": 1200, "paid_on": "2026-11-15"})
    assert api_owner.get("/api/expenses", params={"start": "2026-10-01", "end": "2026-11-01"}).json()["totals"]["amount_paise"] == 120000
    assert api_owner.get("/api/expenses", params={"start": "2026-11-01", "end": "2026-12-01"}).json()["totals"]["amount_paise"] == 0


# ---------------------------------------------------------------- validation and filters
@pytest.mark.parametrize("patch", [{"amount_rupees": 0}, {"amount_rupees": "1.234"}, {"description": "  "},
                                   {"description": "x" * 201}, {"category_id": 9999}, {"job_id": 9999}, {"supplier_id": 9999}])
def test_invalid_entries_are_422_and_create_nothing(api_owner, cats, patch):
    body = {"category_id": cats["Water"], "description": "Test", "amount_rupees": 10, **patch}
    assert post(api_owner, "/api/expenses", body).status_code == 422
    assert api_owner.get("/api/expenses").json()["total"] == 0


def test_a_direct_job_cost_links_an_order(api_owner, cats):
    job = api_owner.post("/api/jobs", json={"width_in": 12, "height_in": 48, "thickness_mm": 2, "pieces": 2, "weight_kg": 10,
                                            "price_per_kg": 145, "sheet_cost_per_kg": 70, "scrap_per_kg": 33, "density": 7.9,
                                            "customer_name": "Test Customer A", "order_date": "2026-11-01"}).json()
    made = entry(api_owner, cats, job_id=job["id"])
    assert made["job_id"] == job["id"] and made["order_no"] == job["order_no"]
    assert api_owner.get("/api/expenses", params={"job_id": job["id"]}).json()["total"] == 1


def test_filters_by_period_category_unpaid_due_soon_and_text(api_owner, cats):
    entry(api_owner, cats, expense_date="2026-10-05", description="Test October rent", category_id=cats["Rent"], amount_rupees=5000)
    entry(api_owner, cats, expense_date="2026-11-05", description="Test nozzle", category_id=cats["Nozzles"], vendor="Test Vendor",
          due_date="2099-01-01")
    entry(api_owner, cats, expense_date="2026-11-06", description="Test water", category_id=cats["Water"], paid={})
    total = lambda **p: api_owner.get("/api/expenses", params=p).json()["total"]     # noqa: E731
    assert total() == 3
    assert total(start="2026-11-01", end="2026-12-01") == 2
    assert total(category_id=cats["Rent"]) == 1
    assert total(unpaid=True) == 2
    assert total(due_within_days=36500) == 1 and total(due_within_days=1) == 0
    assert total(q="vendor") == 1 and total(q="TEST") == 3


def test_a_renamed_or_switched_off_builtin_category_never_comes_back_at_restart(api_owner, api_app, cats):
    from rinaaz.db import init_db
    api_owner.patch(f"/api/expense-categories/{cats['Water']}", json={"name": "Water and sewage"})
    api_owner.patch(f"/api/expense-categories/{cats['Rent']}", json={"active": False})
    init_db(api_app.state.engine)                                    # what every startup does
    names = [c["name"] for c in api_owner.get("/api/expense-categories").json()["items"]]
    assert len(names) == 19 and "Water" not in names and "Water and sewage" in names
