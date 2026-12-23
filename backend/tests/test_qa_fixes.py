"""One regression test per defect found in the full QA campaign of 2026-12."""
import io
import itertools
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from datetime import date
from decimal import Decimal

import pytest
from openpyxl import load_workbook

from rinaaz import customers as cust
from rinaaz import orders, users
from rinaaz import payments as pay
from rinaaz import services as svc
from rinaaz.db import make_session_factory
from rinaaz.models import Estimate, Job, User
from tests.conftest import api_login
from tests.test_authorization import JOB
from tests.test_expenses_ledger import cats, entry  # noqa: F401  (cats is a fixture)
from tests.test_inventory import bill, buy, item, line, mat, stock, sup  # noqa: F401  (fixtures)

_n = itertools.count(1)
D1 = date(2026, 10, 20)
CUT = dict(order_date=D1, width_in=12, height_in=9, thickness_mm=2, pieces=2, weight_kg=10, price_per_kg=100,
           sheet_cost_per_kg=70, scrap_per_kg=33, density=Decimal("7.9"))
EST = dict(pieces=2, height_in=9, width_in=88, thickness_mm=3, density=8.2, sell_per_kg=200, sheet_cost_per_kg=86,
           scrap_per_kg=33, loss_share=0.3)


def post(c, path, body=None, key=None):
    return c.post(path, json=body or {}, headers={"Idempotency-Key": key or f"qa-{next(_n)}"})


def at_once(n, call):
    gate = threading.Barrier(n)

    def run(i):
        gate.wait()
        return call(i)
    with ThreadPoolExecutor(n) as pool:
        return list(pool.map(run, range(n)))


# ---------------------------------------------------------------- customers
def test_merge_moves_refunds_and_kept_credit_so_no_credit_reappears(api_owner):
    a = post(api_owner, "/api/jobs/extra", {"customer_name": "Test A", "amount_rupees": 10}).json()["customer_id"]
    b = post(api_owner, "/api/jobs/extra", {"customer_name": "Test B", "amount_rupees": 10}).json()["customer_id"]
    assert post(api_owner, "/api/payments", {"customer_id": a, "amount_rupees": 1000}).status_code == 201
    r = post(api_owner, f"/api/customers/{a}/refunds", {"amount_rupees": 400, "reason": "test"})
    assert r.status_code == 201, r.text
    r = post(api_owner, f"/api/customers/{a}/forfeitures", {"amount_rupees": 100, "reason": "test"})
    assert r.status_code == 201, r.text
    before = {i: api_owner.get(f"/api/customers/{i}").json() for i in (a, b)}
    assert (before[a]["refunded_paise"], before[a]["forfeited_paise"]) == (40_000, 10_000)
    r = api_owner.post(f"/api/customers/{a}/merge", json={"into_id": b})
    assert r.status_code == 200, r.text
    after = api_owner.get(f"/api/customers/{b}").json()
    for k in ("credit_paise", "refunded_paise", "forfeited_paise", "outstanding_paise"):
        assert after[k] == before[a][k] + before[b][k], k
    left = api_owner.get(f"/api/customers/{a}").json()
    assert (left["credit_paise"], left["refunded_paise"], left["forfeited_paise"]) == (0, 0, 0)


def test_a_customer_others_were_merged_into_cannot_be_removed(session, user):
    a, b = (svc.get_or_create_customer(session, user, n) for n in ("Test A", "Test B"))
    session.flush()
    cust.merge_customers(session, user, a.id, b.id)
    with pytest.raises(svc.Conflict, match="merged"):
        cust.delete_customer(session, user, b.id, "mistake")


def test_statement_file_shows_money_refunded_or_kept(api_owner):
    a = post(api_owner, "/api/jobs/extra", {"customer_name": "Test A", "amount_rupees": 10}).json()["customer_id"]
    post(api_owner, "/api/payments", {"customer_id": a, "amount_rupees": 1000})
    post(api_owner, f"/api/customers/{a}/refunds", {"amount_rupees": 400, "reason": "test"})
    ws = load_workbook(io.BytesIO(api_owner.get(f"/api/export/customer/{a}.xlsx").content))["Statement"]
    figures = {r[0].value: r[1].value for r in ws.iter_rows(min_row=9)}
    assert figures["Refunded"] == 400 and "Credit kept" not in figures


# ---------------------------------------------------------------- stock, material, expenses
def test_a_bill_whose_value_was_partly_used_cannot_be_voided(api_owner, sup, item):  # noqa: F811
    buy(api_owner, sup, item, "CHEAP", 10, 1000)
    dear, _ = buy(api_owner, sup, item, "DEAR", 10, 20000)
    r = post(api_owner, "/api/inventory/adjustments", {"item_id": item["id"], "kind": "minus", "qty": 10, "reason": "used"})
    assert r.status_code == 201, r.text                     # ten sheets went at the average of 1,050
    before = stock(api_owner, item)
    r = api_owner.post(f"/api/purchases/{dear['id']}/void", json={"reason": "typed twice"})
    assert r.status_code == 422 and "cannot be voided" in r.json()["detail"]
    assert stock(api_owner, item) == before


def test_a_paid_expense_is_voided_only_after_its_payment(api_owner, cats):  # noqa: F811
    made = entry(api_owner, cats, paid={})
    r = api_owner.post(f"/api/expenses/{made['id']}/void", json={"reason": "duplicate"})
    assert r.status_code == 422 and "void" in r.json()["detail"] and "payment" in r.json()["detail"]
    paid = api_owner.get(f"/api/expenses/{made['id']}").json()["payments"][0]
    assert api_owner.post(f"/api/expense-payments/{paid['id']}/void", json={"reason": "duplicate"}).status_code == 200
    assert api_owner.post(f"/api/expenses/{made['id']}/void", json={"reason": "duplicate"}).json()["voided"] is True


def test_a_shortage_of_a_deleted_order_does_not_stay_in_needs_review(api_owner, item):  # noqa: F811
    e = post(api_owner, "/api/estimates", {"customer_name": "Test A", **EST})
    assert e.status_code == 201, e.text
    e = e.json()
    r = post(api_owner, f"/api/estimates/{e['id']}/confirm")
    assert r.status_code == 201, r.text
    job = r.json()["order"]
    r = post(api_owner, f"/api/jobs/{job['id']}/issue", {"item_id": item["id"], "qty": 2})
    assert r.status_code == 201, r.text
    assert api_owner.get("/api/inventory/shortages").json()["total"] == 1
    assert api_owner.post(f"/api/jobs/{job['id']}/delete", json={"reason": "mistake"}).status_code == 200
    assert api_owner.get("/api/inventory/shortages").json()["total"] == 0
    assert api_owner.get("/api/inventory/shortages", params={"open_only": False}).json()["total"] == 1   # still on record


# ---------------------------------------------------------------- the same save sent twice
def test_salary_and_advance_entries_are_replayed_not_repeated(api_owner):
    w = post(api_owner, "/api/workers", {"name": "Test W", "joined_on": "2026-01-01", "monthly_salary_rupees": 20000}).json()
    api_owner.post("/api/salary-periods/generate", json={"period": "2026-11"})
    pid = api_owner.get("/api/salary-periods", params={"period": "2026-11"}).json()["items"][0]["id"]
    assert post(api_owner, f"/api/workers/{w['id']}/advances", {"amount_rupees": 1000}).status_code == 201
    supplier = post(api_owner, "/api/suppliers", {"name": "Test S"}).json()
    owed = bill(api_owner, supplier, "I-1", 5000)
    adv = post(api_owner, f"/api/suppliers/{supplier['id']}/advances", {"amount_rupees": 1000}).json()
    for path, body in ((f"/api/salary-periods/{pid}/adjustments", {"kind": "bonus", "amount_rupees": 100, "reason": "x"}),
                       (f"/api/salary-periods/{pid}/recoveries", {"amount_rupees": 100}),
                       (f"/api/supplier-advances/{adv['id']}/allocations", {"purchase_id": owed["id"], "amount_rupees": 100})):
        first, again = post(api_owner, path, body, "same"+path), post(api_owner, path, body, "same"+path)
        assert first.status_code == again.status_code == 201, first.text
        assert first.json() == again.json() and again.headers["idempotency-replayed"] == "true"


def test_the_same_save_arriving_at_the_same_moment_is_answered_once_and_replayed(api_app):
    clients = [api_login(api_app, "owner", "ownerpass1") for _ in range(4)]
    replies = at_once(4, lambda i: post(clients[i], "/api/jobs", JOB, "together"))
    assert [r.status_code for r in replies] == [201] * 4
    assert len({r.json()["id"] for r in replies}) == 1


# ---------------------------------------------------------------- two people at once
def test_an_edit_works_from_the_order_as_it_is_now(engine, session, user):
    job = svc.create_job(session, user, customer_name="Test A", **CUT)
    extra = svc.create_extra_cutting(session, user, customer_name="Test A", order_date=D1, amount_rupees=50, paid=True)
    session.commit()
    make = make_session_factory(engine)
    with make() as one, make() as two:
        u1, u2 = one.get(User, user.id), two.get(User, user.id)
        already_read = one.get(Job, job.id), one.get(Job, extra.id)      # what a request holds before it writes
        assert already_read[0].weight_kg == 10
        svc.update_job(two, u2, job.id, weight_kg=Decimal(200))
        svc.soft_delete_job(two, u2, extra.id, "mistake")
        two.commit()
        fresh = svc.update_job(one, u1, job.id, price_per_kg=Decimal(7))
        assert (fresh.weight_kg, fresh.price_per_kg, fresh.amount_paise) == (200, 7, 140_000)
        for again in (lambda: svc.soft_delete_job(one, u1, extra.id, "mistake"),
                      lambda: svc.update_extra_cutting(one, u1, extra.id, amount_rupees=60)):
            with pytest.raises(svc.NotFound):
                again()


def test_two_owners_cannot_lock_each_other_out(engine, session, user):
    session.add(User(username="owner2", password_hash="x", role="owner"))
    session.commit()
    make = make_session_factory(engine)
    failed = []

    def other():
        with make() as s:
            first, second = (s.query(User).filter_by(username=n).one() for n in ("owner", "owner2"))
            try:
                users.set_active(s, second, first.id, False)
                s.commit()
            except ValueError as e:
                failed.append(str(e))
    with make() as s:
        first, second = (s.query(User).filter_by(username=n).one() for n in ("owner", "owner2"))
        users.set_active(s, first, second.id, False)
        t = threading.Thread(target=other)
        t.start()
        time.sleep(0.4)
        s.commit()
        t.join()
    assert failed == ["cannot deactivate the last active owner"]


def test_an_estimate_being_confirmed_cannot_be_removed(engine, session, user):
    e = svc.save_estimate(session, user, customer_name="Test A", **EST)
    session.commit()
    make = make_session_factory(engine)
    refused = []

    def remove():
        with make() as s:
            try:
                svc.delete_estimate(s, s.get(User, user.id), e.id, "mistake")
                s.commit()
            except svc.Conflict as err:
                refused.append(str(err))
    with make() as s:
        orders.confirm_estimate(s, s.get(User, user.id), e.id)
        t = threading.Thread(target=remove)
        t.start()
        time.sleep(0.4)
        s.commit()
        t.join()
    assert len(refused) == 1


def test_an_order_cannot_use_a_removed_estimate(session, user):
    e = svc.save_estimate(session, user, customer_name="Test A", **EST)
    svc.delete_estimate(session, user, e.id, "mistake")
    with pytest.raises(ValueError, match="unknown estimate"):
        svc.create_job(session, user, customer_name="Test A", estimate_id=e.id, **CUT)
    assert session.query(Estimate).count() == 1


def test_wrong_passwords_sent_together_stop_at_the_limit(api_app):
    from fastapi.testclient import TestClient
    clients = [TestClient(api_app) for _ in range(12)]
    codes = at_once(12, lambda i: clients[i].post("/api/login", json={"username": "owner", "password": "wrong"}).status_code)
    assert sorted(codes) == [401] * 5 + [429] * 7


# ---------------------------------------------------------------- what a worker may see
def test_a_worker_does_not_see_the_owners_bill_note_in_the_order_history(api_owner, api_asst):
    job = post(api_owner, "/api/jobs/extra", {"customer_name": "Test A", "amount_rupees": 10}).json()
    r = api_owner.post(f"/api/jobs/{job['id']}/adjust-bill", json={"adjustment_rupees": -1, "note": "private words"})
    if r.status_code != 200:                                 # only a finished cut order can be adjusted
        job = post(api_owner, "/api/jobs", JOB).json()
        r = api_owner.post(f"/api/jobs/{job['id']}/adjust-bill", json={"adjustment_rupees": -1, "note": "private words"})
    assert r.status_code == 200, r.text
    assert "private words" in api_owner.get(f"/api/jobs/{job['id']}/events").text
    seen = api_asst.get(f"/api/jobs/{job['id']}/events")
    assert seen.status_code == 200 and "private words" not in seen.text and "bill_adjustment" not in seen.text


# ---------------------------------------------------------------- odd input
@pytest.mark.parametrize("path", [
    "/api/customers?offset=99999999999999999999", "/api/payments?customer_id=99999999999999999999",
    "/api/audit?start=0001-01-01", "/api/attachments/99999999999999999999/download"])
def test_a_number_or_date_out_of_range_is_refused_not_a_crash(api_owner, path):
    assert api_owner.get(path).status_code == 422


def test_text_that_cannot_be_stored_is_refused_in_plain_words(api_app, api_owner):
    from fastapi.testclient import TestClient
    head = {"Content-Type": "application/json"}
    r = TestClient(api_app).post("/api/login", content='{"username": "\\ud800", "password": "x"}', headers=head)
    assert r.status_code == 422
    r = api_owner.post("/api/suppliers", content='{"name": "\\ud800"}', headers=head)
    assert r.status_code == 422 and "codec" not in r.text


def test_a_search_for_a_percent_sign_finds_only_that(api_owner, cats, item):  # noqa: F811
    post(api_owner, "/api/suppliers", {"name": "Test Supplier"})
    entry(api_owner, cats)
    for path in ("/api/suppliers", "/api/expenses", "/api/inventory/items"):
        assert api_owner.get(path).json()["items"], path
        for q in ("%", "_"):
            assert api_owner.get(path, params={"q": q}).json()["items"] == [], (path, q)


@pytest.mark.parametrize("day", ["0026-12-01", "2206-12-01"])
def test_a_mistyped_year_is_refused(api_owner, day):
    assert post(api_owner, "/api/jobs", JOB | {"order_date": day}).status_code == 422
    job = post(api_owner, "/api/jobs", JOB).json()
    assert api_owner.patch(f"/api/jobs/{job['id']}", json={"order_date": day}).status_code == 422
    assert post(api_owner, "/api/payments", {"customer_id": job["customer_id"], "amount_rupees": 1, "paid_on": day}).status_code == 422


def test_the_orders_file_follows_the_lifecycle_filter(api_owner):
    post(api_owner, "/api/jobs", JOB)
    r = api_owner.get("/api/export/orders.xlsx", params={"lifecycle": "pending"})
    wb = load_workbook(io.BytesIO(r.content))
    assert not any(c.value == JOB["customer_name"] for ws in wb for row in ws.iter_rows() for c in row)


def test_a_user_date_carries_its_time_zone(api_owner):
    assert api_owner.get("/api/users").json()[0]["created_at"].endswith(("Z", "+00:00"))
