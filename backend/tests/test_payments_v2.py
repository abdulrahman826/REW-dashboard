"""Payments v2 (D-2..D-5): capped payments + credit, apply-credit, void, detach on delete, dues totals."""
import sqlite3
import threading
from datetime import date, datetime

import pytest
from sqlalchemy import func, select

from rinaaz import payments as pay_mod, reports, services as svc, settings_store as ss
from rinaaz.db import init_db, make_engine, make_session_factory
from rinaaz.models import AuditLog, Payment, User

T1 = dict(customer_name="Test Customer A", order_date=date(2026, 10, 21), width_in=12, height_in=48, thickness_mm=2,
          pieces=2, weight_kg=10, price_per_kg=145, sheet_cost_per_kg=70, scrap_per_kg=33, density="7.9")   # Rs 1450
D1, D2, D3 = date(2026, 10, 22), date(2026, 10, 23), date(2026, 10, 24)
JOB = {k: v for k, v in T1.items() if k != "order_date"} | {"order_date": "2026-10-21"}
JOB_ASST = {k: v for k, v in JOB.items() if k not in ("density", "sheet_cost_per_kg", "scrap_per_kg")}   # D-6
OWNER_ONLY = {"profit", "margin", "sheet_cost", "sheet_cost_per_kg", "scrap_per_kg", "scrap_value", "material_cost",
              "margin_incl_scrap", "rates_source", "excel_profit", "est_scrap_value"}
PAYMENT_OUT_KEYS = {"id", "customer_id", "customer", "job_id", "order_no", "paid_on", "amount_paise", "mode_id", "mode",
                    "note", "voided", "void_reason", "created_at", "created_by", "reference", "purpose"}


def job(s, u, **kw):
    return svc.create_job(s, u, **{**T1, **kw})


def pay(s, u, j, rupees, **kw):
    return svc.add_payment(s, u, customer_id=j.customer_id, job_id=j.id, paid_on=kw.pop("paid_on", D1),
                           amount_rupees=rupees, **kw)


def credit_only(s, u, j, rupees, paid_on=D1, **kw):
    return svc.add_payment(s, u, customer_id=j.customer_id, paid_on=paid_on, amount_rupees=rupees, **kw)


def rows(s, customer_id):
    return list(s.scalars(select(Payment).where(Payment.customer_id == customer_id).order_by(Payment.id)))


def payment_audits(s):
    return list(s.scalars(select(AuditLog).where(AuditLog.entity == "payment").order_by(AuditLog.id)))


def keys(node):
    if isinstance(node, dict):
        return set(node) | set().union(*(keys(v) for v in node.values()), set())
    if isinstance(node, list):
        return set().union(*(keys(v) for v in node), set())
    return set()


# ---------- cap and split (D-3) ----------
def test_add_payment_returns_a_list_and_caps_at_owed(session, user):
    j = job(session, user)
    made = pay(session, user, j, 2000, mode_id=3, note="advance")
    assert [(p.job_id, p.amount_paise) for p in made] == [(j.id, 145000), (None, 55000)]
    linked, credit = made
    assert (linked.note, linked.mode_id, linked.paid_on) == ("advance", 3, D1)
    assert (credit.note, credit.mode_id, credit.paid_on) == ("credit from overpayment", 3, D1)
    assert svc.job_status(session, j) == "PAID" and svc.paid_paise(session, j.id) == 145000
    assert svc.customer_balance(session, j.customer_id) == {
        "invoiced_paise": 145000, "collected_paise": 200000, "outstanding_paise": 0, "credit_paise": 55000, "refunded_paise": 0, "forfeited_paise": 0}


def test_partial_payment_creates_no_credit(session, user):
    j = job(session, user)
    made = pay(session, user, j, 500)
    assert [(p.job_id, p.amount_paise) for p in made] == [(j.id, 50000)]
    assert svc.customer_balance(session, j.customer_id)["outstanding_paise"] == 95000
    assert svc.customer_balance(session, j.customer_id)["credit_paise"] == 0


def test_payment_on_an_order_that_owes_nothing_is_all_credit(session, user):
    j = job(session, user)
    pay(session, user, j, 1450)
    made = pay(session, user, j, 300)
    assert [(p.job_id, p.amount_paise, p.note) for p in made] == [(None, 30000, "credit from overpayment")]
    assert svc.paid_paise(session, j.id) == 145000
    bal = svc.customer_balance(session, j.customer_id)
    assert (bal["collected_paise"], bal["credit_paise"], bal["outstanding_paise"]) == (175000, 30000, 0)


def test_outstanding_and_credit_are_never_netted(session, user):
    first = job(session, user)
    pay(session, user, first, 2000)                          # 1450 linked + 550 credit
    second = job(session, user)                              # new 1450 order stays DUE
    assert svc.job_status(session, second) == "DUE"
    assert svc.customer_balance(session, first.customer_id) == {
        "invoiced_paise": 290000, "collected_paise": 200000, "outstanding_paise": 145000, "credit_paise": 55000, "refunded_paise": 0, "forfeited_paise": 0}


def test_outstanding_is_sum_of_per_order_owed_floored_at_zero(session, user):
    a, b = job(session, user), job(session, user)
    pay(session, user, a, 1450)
    pay(session, user, b, 400)
    assert svc.customer_balance(session, a.customer_id)["outstanding_paise"] == 105000


def test_settle_oldest_first_exact_amounts(session, user):
    a = job(session, user, order_date=date(2026, 10, 1))
    b = job(session, user, order_date=date(2026, 10, 2))
    made = svc.settle_oldest_first(session, user, customer_id=a.customer_id, paid_on=D1, amount_rupees=2000)
    assert [(p.job_id, p.amount_paise) for p in made] == [(a.id, 145000), (b.id, 55000)]
    made = svc.settle_oldest_first(session, user, customer_id=a.customer_id, paid_on=D2, amount_rupees=3000)
    assert [(p.job_id, p.amount_paise) for p in made] == [(b.id, 90000), (None, 210000)]
    bal = svc.customer_balance(session, a.customer_id)
    assert (bal["outstanding_paise"], bal["credit_paise"], bal["collected_paise"]) == (0, 210000, 500000)


def test_settle_with_nothing_owed_is_all_credit(session, user):
    j = job(session, user, paid=True)
    made = svc.settle_oldest_first(session, user, customer_id=j.customer_id, paid_on=D1, amount_rupees=100)
    assert [(p.job_id, p.amount_paise) for p in made] == [(None, 10000)]


# ---------- apply credit ----------
def two_orders_two_credits(session, user):
    a = job(session, user, order_date=date(2026, 10, 1))
    b = job(session, user, order_date=date(2026, 10, 2))
    c1 = credit_only(session, user, a, 2000, D1, mode_id=1)[0]
    c2 = credit_only(session, user, a, 1000, D2, mode_id=2)[0]
    return a, b, c1, c2


def test_apply_credit_splits_across_two_orders_with_exact_paise(session, user):
    a, b, c1, c2 = two_orders_two_credits(session, user)
    cid = a.customer_id
    before = svc.customer_balance(session, cid)
    assert (before["collected_paise"], before["credit_paise"], before["outstanding_paise"]) == (300000, 300000, 290000)
    audits = len(payment_audits(session))

    made = svc.apply_credit(session, user, cid)

    # A (1450): split c1 -> new linked 145000, c1 keeps 55000. B (1450): c1's 55000 moves whole, then split c2.
    assert [(p.job_id, p.amount_paise, p.paid_on, p.mode_id) for p in made] == [
        (a.id, 145000, D1, 1), (b.id, 55000, D1, 1), (b.id, 90000, D2, 2)]
    assert [p.note for p in made] == ["applied to order #1", "applied to order #2", "applied to order #2"]
    assert c2.note is None                                           # the leftover credit keeps its own note
    assert (c1.job_id, c1.amount_paise) == (b.id, 55000) and c1 in made
    assert (c2.job_id, c2.amount_paise) == (None, 10000)
    assert svc.job_status(session, a) == svc.job_status(session, b) == "PAID"
    after = svc.customer_balance(session, cid)
    assert (after["collected_paise"], after["credit_paise"], after["outstanding_paise"]) == (300000, 10000, 0)
    # c1 split + c1 moved + c2 split = 3 updates; 2 new rows = 2 creates
    new = payment_audits(session)[audits:]
    assert sorted(a_.action for a_ in new) == ["create", "create", "update", "update", "update"]
    assert all(a_.user_id == user.id and a_.before is not None for a_ in new if a_.action == "update")


def test_apply_credit_is_idempotent(session, user):
    a, b, _, _ = two_orders_two_credits(session, user)
    svc.apply_credit(session, user, a.customer_id)
    logs, count = len(payment_audits(session)), len(rows(session, a.customer_id))
    assert svc.apply_credit(session, user, a.customer_id) == []
    assert (len(payment_audits(session)), len(rows(session, a.customer_id))) == (logs, count)


def test_apply_credit_partial_when_credit_is_short(session, user):
    a = job(session, user)
    credit_only(session, user, a, 600)
    made = svc.apply_credit(session, user, a.customer_id)
    assert [(p.job_id, p.amount_paise) for p in made] == [(a.id, 60000)]
    bal = svc.customer_balance(session, a.customer_id)
    assert (bal["outstanding_paise"], bal["credit_paise"], bal["collected_paise"]) == (85000, 0, 60000)
    assert svc.apply_credit(session, user, a.customer_id) == []


def test_apply_credit_noop_without_credit_or_without_open_orders(session, user):
    a = job(session, user)
    assert svc.apply_credit(session, user, a.customer_id) == []           # no credit
    paid = job(session, user, customer_name="Test Customer B", paid=True)
    credit_only(session, user, paid, 100)
    assert svc.apply_credit(session, user, paid.customer_id) == []        # no open order
    assert svc.customer_balance(session, paid.customer_id)["credit_paise"] == 10000


def test_apply_credit_skips_voided_credit_and_unknown_customer(session, user):
    a = job(session, user)
    c = credit_only(session, user, a, 500)[0]
    svc.void_payment(session, user, c.id, "typo")
    assert svc.apply_credit(session, user, a.customer_id) == []
    with pytest.raises(svc.NotFound):
        svc.apply_credit(session, user, 999)


# ---------- void (D-5) ----------
def test_voided_payment_is_excluded_everywhere(session, user):
    j = job(session, user)
    p = pay(session, user, j, 500)[0]
    assert svc.job_status(session, j) == "DUE"
    svc.void_payment(session, user, p.id, "wrong order")
    assert svc.paid_paise(session, j.id) == 0
    bal = svc.customer_balance(session, j.customer_id)
    assert (bal["collected_paise"], bal["outstanding_paise"], bal["credit_paise"]) == (0, 145000, 0)
    assert svc.dues(session)["items"][0]["outstanding_paise"] == 145000
    s = reports.summary(session, date(2026, 10, 1), date(2026, 11, 1))
    assert (s["income_paise"], s["paid_paise"], s["due_paise"]) == (145000, 0, 145000)


def test_voiding_a_payment_that_paid_in_full_reopens_the_order(session, user):
    j = job(session, user, paid=True)
    assert svc.dues(session)["items"] == []
    svc.void_payment(session, user, rows(session, j.customer_id)[0].id, "bounced")
    assert svc.job_status(session, j) == "DUE"
    assert [r["customer_id"] for r in svc.dues(session)["items"]] == [j.customer_id]


def test_void_is_audited_with_before_and_after(session, user):
    j = job(session, user)
    p = pay(session, user, j, 500)[0]
    svc.void_payment(session, user, p.id, "  wrong order ")
    log = payment_audits(session)[-1]
    assert (log.entity_id, log.action, log.user_id) == (p.id, "void", user.id)
    assert log.before["voided_at"] is None and log.before["void_reason"] is None
    assert log.after["voided_at"] is not None and log.after["void_reason"] == "wrong order"
    assert (p.void_reason, p.voided_by) == ("wrong order", user.id) and isinstance(p.voided_at, datetime)


def test_void_validation_writes_nothing(session, user):
    j = job(session, user)
    p = pay(session, user, j, 500)[0]
    logs = len(payment_audits(session))
    for reason in ("", "   ", "\n"):
        with pytest.raises(ValueError):
            svc.void_payment(session, user, p.id, reason)
    with pytest.raises(svc.NotFound):
        svc.void_payment(session, user, 999, "x")
    assert p.voided_at is None and len(payment_audits(session)) == logs
    svc.void_payment(session, user, p.id, "once")
    with pytest.raises(ValueError, match="already voided"):
        svc.void_payment(session, user, p.id, "twice")
    assert p.void_reason == "once" and len(payment_audits(session)) == logs + 1


def test_void_of_a_detached_payment(session, user):
    j = job(session, user)
    pay(session, user, j, 500)
    svc.soft_delete_job(session, user, j.id, "dup")
    detached = rows(session, j.customer_id)[0]
    assert detached.job_id is None
    svc.void_payment(session, user, detached.id, "refunded")
    bal = svc.customer_balance(session, j.customer_id)
    assert (bal["collected_paise"], bal["credit_paise"]) == (0, 0)


# ---------- delete detaches (D-4) ----------
def test_delete_order_detaches_payments_as_credit_and_audits_each(session, user):
    j = job(session, user)
    p1 = pay(session, user, j, 500, note="advance")[0]
    p2 = pay(session, user, j, 400, paid_on=D2)[0]
    gone = pay(session, user, j, 100)[0]
    svc.void_payment(session, user, gone.id, "oops")
    other = job(session, user, customer_name="Test Customer B")
    pay(session, user, other, 300)
    cid = j.customer_id
    before = svc.customer_balance(session, cid)
    audits = len(payment_audits(session))

    svc.soft_delete_job(session, user, j.id, "entered twice")

    assert (p1.job_id, p2.job_id) == (None, None)
    assert p1.note == "advance; order #1 deleted" and p2.note == "order #1 deleted"
    assert gone.job_id == j.id                                    # voided rows are left alone
    after = svc.customer_balance(session, cid)
    assert (before["collected_paise"], after["collected_paise"]) == (90000, 90000)   # cash total unchanged
    assert (after["credit_paise"], after["outstanding_paise"], after["invoiced_paise"]) == (90000, 0, 0)
    assert svc.customer_balance(session, other.customer_id)["outstanding_paise"] == 115000
    new = payment_audits(session)[audits:]
    assert [(a.entity_id, a.action, a.before["job_id"], a.after["job_id"]) for a in new] == [
        (p1.id, "detach", j.id, None), (p2.id, "detach", j.id, None)]
    assert all(a.user_id == user.id for a in new)


def test_delete_order_without_payments_adds_no_payment_audit(session, user):
    j = job(session, user)
    svc.soft_delete_job(session, user, j.id, "dup")
    assert payment_audits(session) == []


def test_deleted_orders_credit_can_be_applied_to_the_next_order(session, user):
    old = job(session, user)
    pay(session, user, old, 1450)
    svc.soft_delete_job(session, user, old.id, "wrong customer name typed")
    new = job(session, user)
    made = svc.apply_credit(session, user, new.customer_id)
    assert [(p.job_id, p.amount_paise) for p in made] == [(new.id, 145000)]
    assert svc.job_status(session, new) == "PAID"


# ---------- dues ----------
def test_dues_shape_totals_and_paging(session, user):
    a1 = job(session, user, order_date=date(2026, 10, 5))
    job(session, user, order_date=date(2026, 10, 1))                      # oldest open order of A
    pay(session, user, a1, 500)                                           # A owes 950 + 1450 = 2400
    b = job(session, user, customer_name="Test Customer B")
    credit_only(session, user, b, 300)                                    # B owes 1450, holds 300 credit
    paid = job(session, user, customer_name="Test Customer C", paid=True)
    credit_only(session, user, paid, 999)                                 # credit but nothing owed: not listed
    d = svc.dues(session)
    assert set(d) == {"items", "total", "total_outstanding_paise", "total_credit_paise"}
    # total_credit is the credit held for ALL customers (B's 300 + C's 999), not just the listed ones
    assert (d["total"], d["total_outstanding_paise"], d["total_credit_paise"]) == (2, 240000 + 145000, 129900)
    assert d["items"][0] == {"customer_id": a1.customer_id, "name": "Test Customer A", "phone": None,
                             "outstanding_paise": 240000, "credit_paise": 0,
                             "oldest_due_date": date(2026, 10, 1), "open_orders": 2}
    assert [(r["name"], r["outstanding_paise"], r["credit_paise"], r["open_orders"]) for r in d["items"]] == [
        ("Test Customer A", 240000, 0, 2), ("Test Customer B", 145000, 30000, 1)]
    page = svc.dues(session, limit=1, offset=1)
    assert [r["name"] for r in page["items"]] == ["Test Customer B"]
    assert (page["total"], page["total_outstanding_paise"]) == (2, 385000)
    assert svc.dues(session, limit=5, offset=5)["items"] == []


def test_dues_oldest_due_date_ignores_paid_orders(session, user):
    old = job(session, user, order_date=date(2026, 10, 1), paid=True)
    job(session, user, order_date=date(2026, 10, 9))
    assert svc.dues(session)["items"][0]["oldest_due_date"] == date(2026, 10, 9)
    assert old.order_date == date(2026, 10, 1)


def test_dues_ignores_deleted_orders(session, user):
    j = job(session, user)
    svc.soft_delete_job(session, user, j.id, "dup")
    assert svc.dues(session) == {"items": [], "total": 0, "total_outstanding_paise": 0, "total_credit_paise": 0}


# ---------- list_payments ----------
def test_list_payments_filters_paging_and_voided(session, user):
    a = job(session, user)
    b = job(session, user, customer_name="Test Customer B")
    p1 = pay(session, user, a, 100, paid_on=date(2026, 10, 1))[0]
    p2 = pay(session, user, a, 200, paid_on=date(2026, 10, 5))[0]
    p3 = pay(session, user, b, 300, paid_on=date(2026, 10, 5))[0]
    p4 = credit_only(session, user, a, 400, date(2026, 10, 9))[0]
    svc.void_payment(session, user, p2.id, "dup")
    ids = lambda **kw: [p.id for p in svc.list_payments(session, **kw)[0]]   # noqa: E731
    assert svc.list_payments(session)[1] == 3
    assert ids() == [p4.id, p3.id, p1.id]                                    # newest first, voided hidden
    assert ids(include_voided=True) == [p4.id, p3.id, p2.id, p1.id]
    assert ids(customer_id=a.customer_id) == [p4.id, p1.id]
    assert ids(job_id=a.id, include_voided=True) == [p2.id, p1.id]
    assert ids(start=date(2026, 10, 5), end=date(2026, 10, 9)) == [p3.id]    # end exclusive
    assert ids(start=date(2026, 10, 5)) == [p4.id, p3.id]
    page, total = svc.list_payments(session, limit=1, offset=1)
    assert ([p.id for p in page], total) == ([p3.id], 3)


# ---------- payment mode must exist AND be active ----------
def test_inactive_payment_mode_is_rejected_for_new_records_only(session, user):
    old = job(session, user, payment_mode_id=3)
    p = pay(session, user, old, 100, mode_id=3)[0]
    ss.update_payment_mode(session, user, 3, active=False)
    other = job(session, user)
    logs, payments = session.query(AuditLog).count(), session.query(Payment).count()
    with pytest.raises(ValueError, match="inactive"):
        job(session, user, payment_mode_id=3)
    with pytest.raises(ValueError, match="inactive"):
        svc.create_extra_cutting(session, user, customer_name="Test Customer A", order_date=D1, amount_rupees=5,
                                 payment_mode_id=3)
    with pytest.raises(ValueError, match="inactive"):
        pay(session, user, old, 100, mode_id=3)
    with pytest.raises(ValueError, match="inactive"):
        credit_only(session, user, old, 100, mode_id=3)
    with pytest.raises(ValueError, match="inactive"):
        svc.settle_oldest_first(session, user, customer_id=old.customer_id, paid_on=D1, amount_rupees=100, mode_id=3)
    with pytest.raises(ValueError, match="inactive"):
        svc.update_job(session, user, other.id, payment_mode_id=3)
    with pytest.raises(ValueError, match="unknown payment mode"):
        pay(session, user, old, 100, mode_id=99)
    assert (session.query(Payment).count(), session.query(AuditLog).count()) == (payments, logs)
    svc.update_job(session, user, old.id, payment_mode_id=3, notes="x")      # unchanged mode on an old order is fine
    assert p.mode_id == 3


# ---------- reports use the new rules ----------
def test_reports_summary_exact_with_cap_and_void(session, user):
    j = job(session, user)
    made = pay(session, user, j, 2000)
    s = reports.summary(session, date(2026, 10, 1), date(2026, 11, 1))
    assert (s["income_paise"], s["paid_paise"], s["due_paise"]) == (145000, 145000, 0)
    svc.void_payment(session, user, made[0].id, "x")
    s = reports.summary(session, date(2026, 10, 1), date(2026, 11, 1))
    assert (s["paid_paise"], s["due_paise"]) == (0, 145000)


def test_paid_by_job_is_one_grouped_result(session, user):
    a, b = job(session, user), job(session, user)
    pay(session, user, a, 100)
    pay(session, user, a, 50)
    void = pay(session, user, b, 70)[0]
    svc.void_payment(session, user, void.id, "x")
    assert pay_mod.paid_by_job(session, [a.id, b.id]) == {a.id: 15000}
    assert pay_mod.paid_by_job(session) == {a.id: 15000}
    assert svc.paid_paise(session, a.id) == 15000
    assert session.scalar(select(func.count()).select_from(Payment)) == 3


# ======================= API =======================
def mkjob(client, **kw):
    r = client.post("/api/jobs", json={**(JOB if client.role == "owner" else JOB_ASST), **kw})
    assert r.status_code == 201, r.text
    return r.json()


@pytest.fixture()
def owner(api_owner):
    api_owner.role = "owner"
    return api_owner


@pytest.fixture()
def asst(api_asst, api_owner):
    api_owner.put("/api/settings", json={"default_sheet_cost_per_kg": 70, "default_scrap_per_kg": 33})   # assistants use these
    api_asst.role = "assistant"
    return api_asst


def test_post_payment_with_job_caps_and_reports_credit(owner):
    j = mkjob(owner)
    r = owner.post("/api/payments", json={"customer_id": j["customer_id"], "job_id": j["id"], "amount_rupees": 2000,
                                          "mode_id": 3, "note": "advance", "paid_on": "2026-10-22"})
    assert r.status_code == 201
    body = r.json()
    assert set(body) == {"payments", "credit_created_paise"} and body["credit_created_paise"] == 55000
    linked, credit = body["payments"]
    assert set(linked) == PAYMENT_OUT_KEYS
    assert (linked["job_id"], linked["order_no"], linked["amount_paise"], linked["customer"], linked["mode"],
            linked["note"], linked["voided"], linked["void_reason"], linked["paid_on"], linked["created_by"]) == (
        j["id"], j["order_no"], 145000, "Test Customer A", "Cash", "advance", False, None, "2026-10-22", "owner")
    assert (credit["job_id"], credit["order_no"], credit["amount_paise"], credit["note"], credit["mode"]) == (
        None, None, 55000, "credit from overpayment", "Cash")
    got = owner.get(f"/api/jobs/{j['id']}").json()
    assert (got["status"], got["paid_paise"], got["due_paise"]) == ("PAID", 145000, 0)


def test_post_payment_without_job_settles_oldest_first(owner):
    a = mkjob(owner, order_date="2026-10-01")
    b = mkjob(owner, order_date="2026-10-02")
    r = owner.post("/api/payments", json={"customer_id": a["customer_id"], "amount_rupees": 3000}).json()
    assert [(p["job_id"], p["amount_paise"]) for p in r["payments"]] == [(a["id"], 145000), (b["id"], 145000),
                                                                         (None, 10000)]
    assert r["credit_created_paise"] == 10000


def test_post_payment_errors(owner):
    j = mkjob(owner)
    other = owner.post("/api/customers", json={"name": "Test Customer B"}).json()["id"]
    assert owner.post("/api/payments", json={"customer_id": other, "job_id": j["id"], "amount_rupees": 5}).status_code == 422
    assert owner.post("/api/payments", json={"customer_id": 999, "amount_rupees": 5}).status_code == 404
    assert owner.post("/api/payments", json={"customer_id": j["customer_id"], "amount_rupees": 0}).status_code == 422
    assert owner.post("/api/payments", json={"customer_id": j["customer_id"], "amount_rupees": 5,
                                             "mode_id": 99}).status_code == 422
    assert owner.get("/api/payments").json() == {"items": [], "total": 0}


def test_get_payments_filters_paging_and_voided_flag(owner):
    a, b = mkjob(owner), mkjob(owner, customer_name="Test Customer B")
    post = lambda j, amt, day: owner.post("/api/payments", json={   # noqa: E731
        "customer_id": j["customer_id"], "job_id": j["id"], "amount_rupees": amt, "paid_on": day}).json()["payments"][0]
    p1, p2, p3 = post(a, 100, "2026-10-01"), post(a, 200, "2026-10-05"), post(b, 300, "2026-10-09")
    assert owner.post(f"/api/payments/{p2['id']}/void", json={"reason": "dup"}).status_code == 200
    ids = lambda **q: [p["id"] for p in owner.get("/api/payments", params=q).json()["items"]]   # noqa: E731
    assert ids() == [p3["id"], p1["id"]]
    assert owner.get("/api/payments").json()["total"] == 2
    assert ids(include_voided="true") == [p3["id"], p2["id"], p1["id"]]
    assert ids(customer_id=a["customer_id"]) == [p1["id"]]
    assert ids(job_id=a["id"], include_voided="true") == [p2["id"], p1["id"]]
    assert ids(start="2026-10-05", end="2026-10-09", include_voided="true") == [p2["id"]]
    page = owner.get("/api/payments", params={"limit": 1, "offset": 1, "include_voided": "true"}).json()
    assert [p["id"] for p in page["items"]] == [p2["id"]] and page["total"] == 3
    voided = next(p for p in owner.get("/api/payments", params={"include_voided": "true"}).json()["items"]
                  if p["id"] == p2["id"])
    assert (voided["voided"], voided["void_reason"]) == (True, "dup")
    for bad in ({"limit": 0}, {"limit": 1001}, {"offset": -1}):
        assert owner.get("/api/payments", params=bad).status_code == 422


def test_void_endpoint_owner_only_and_validates(owner, asst):
    j = mkjob(owner)
    pid = owner.post("/api/payments", json={"customer_id": j["customer_id"], "job_id": j["id"],
                                            "amount_rupees": 500}).json()["payments"][0]["id"]
    assert asst.post(f"/api/payments/{pid}/void", json={"reason": "x"}).status_code == 403
    assert owner.get(f"/api/jobs/{j['id']}").json()["paid_paise"] == 50000      # forbidden void did nothing
    assert owner.post(f"/api/payments/{pid}/void", json={}).status_code == 422
    assert owner.post(f"/api/payments/{pid}/void", json={"reason": "  "}).status_code == 422
    assert owner.post("/api/payments/9999/void", json={"reason": "x"}).status_code == 404
    r = owner.post(f"/api/payments/{pid}/void", json={"reason": "wrong order"})
    assert r.status_code == 200 and r.json()["voided"] is True and r.json()["void_reason"] == "wrong order"
    assert owner.post(f"/api/payments/{pid}/void", json={"reason": "again"}).status_code == 422
    got = owner.get(f"/api/jobs/{j['id']}").json()
    assert (got["status"], got["paid_paise"], got["due_paise"]) == ("DUE", 0, 145000)


@pytest.mark.parametrize("who", ["owner", "asst"])
def test_apply_credit_endpoint_both_roles(request, owner, who):
    client = request.getfixturevalue(who)
    j = mkjob(owner)
    owner.post("/api/payments", json={"customer_id": j["customer_id"], "job_id": j["id"], "amount_rupees": 1450})
    owner.post("/api/payments", json={"customer_id": j["customer_id"], "amount_rupees": 2000})   # nothing owed: credit
    two = mkjob(owner)
    r = client.post(f"/api/customers/{j['customer_id']}/apply-credit")
    assert r.status_code == 200
    body = r.json()
    assert set(body) == {"applied_paise", "payments"} and body["applied_paise"] == 145000
    assert [(p["job_id"], p["amount_paise"]) for p in body["payments"]] == [(two["id"], 145000)]
    assert set(body["payments"][0]) == PAYMENT_OUT_KEYS
    again = client.post(f"/api/customers/{j['customer_id']}/apply-credit").json()
    assert again == {"applied_paise": 0, "payments": []}
    assert client.post("/api/customers/9999/apply-credit").status_code == 404
    assert owner.get(f"/api/jobs/{two['id']}").json()["status"] == "PAID"


def test_dues_endpoint_shape_totals_and_limits(owner, asst):
    a, b = mkjob(owner, order_date="2026-10-01"), mkjob(owner, customer_name="Test Customer B")
    mkjob(owner, order_date="2026-10-03")
    owner.post("/api/payments", json={"customer_id": a["customer_id"], "job_id": a["id"], "amount_rupees": 2000})
    paid = mkjob(owner, customer_name="Test Customer C", paid=True)
    owner.post("/api/payments", json={"customer_id": paid["customer_id"], "amount_rupees": 100})   # credit, owes nothing
    for client in (owner, asst):
        d = client.get("/api/dues").json()
        assert set(d) == {"items", "total", "total_outstanding_paise", "total_credit_paise"}
        assert (d["total"], d["total_outstanding_paise"], d["total_credit_paise"]) == (2, 145000 + 145000, 55000 + 10000)
        assert d["items"][0] == {"customer_id": a["customer_id"], "name": "Test Customer A", "phone": None,
                                 "outstanding_paise": 145000, "credit_paise": 55000,
                                 "oldest_due_date": "2026-10-03", "open_orders": 1}
        assert d["items"][1]["customer_id"] == b["customer_id"]
    page = owner.get("/api/dues", params={"limit": 1, "offset": 1}).json()
    assert [r["customer_id"] for r in page["items"]] == [b["customer_id"]] and page["total"] == 2
    for bad in ({"limit": 0}, {"limit": 1001}, {"offset": -1}):
        assert owner.get("/api/dues", params=bad).status_code == 422
    assert owner.get("/api/dues", params={"limit": 1000}).status_code == 200


def test_job_out_has_paid_and_due_for_every_role_in_lists(owner, asst):
    a, b = mkjob(owner), mkjob(owner)
    owner.post("/api/payments", json={"customer_id": a["customer_id"], "job_id": a["id"], "amount_rupees": 500})
    owner.post("/api/payments", json={"customer_id": a["customer_id"], "job_id": b["id"], "amount_rupees": 1450})
    assert (a["paid_paise"], a["due_paise"]) == (0, 145000)                 # created DUE
    for client in (owner, asst):
        by_id = {j["id"]: j for j in client.get("/api/jobs").json()["items"]}
        assert (by_id[a["id"]]["paid_paise"], by_id[a["id"]]["due_paise"], by_id[a["id"]]["status"]) == (50000, 95000, "DUE")
        assert (by_id[b["id"]]["paid_paise"], by_id[b["id"]]["due_paise"], by_id[b["id"]]["status"]) == (145000, 0, "PAID")
        one = client.get(f"/api/jobs/{a['id']}").json()
        assert (one["paid_paise"], one["due_paise"]) == (50000, 95000)
    assert owner.get("/api/jobs", params={"status": "paid"}).json()["items"][0]["id"] == b["id"]
    patched = owner.patch(f"/api/jobs/{a['id']}", json={"weight_kg": 9.5}).json()
    assert (patched["paid_paise"], patched["due_paise"]) == (50000, 137800 - 50000)


def test_job_list_uses_a_constant_number_of_payment_queries(owner, api_app):
    from sqlalchemy import event
    for n in range(6):
        j = mkjob(owner, customer_name=f"Test Customer {n % 3}")
        owner.post("/api/payments", json={"customer_id": j["customer_id"], "job_id": j["id"], "amount_rupees": 100})
    seen = []
    engine = api_app.state.engine
    hook = lambda conn, cur, stmt, *a: seen.append(stmt)   # noqa: E731
    event.listen(engine, "before_cursor_execute", hook)
    try:
        assert len(owner.get("/api/jobs").json()["items"]) == 6
    finally:
        event.remove(engine, "before_cursor_execute", hook)
    assert sum("FROM payments" in q for q in seen) == 1           # one grouped subquery, joined (no per-row query)
    assert sum("FROM customers" in q for q in seen) == 0          # customer names come from the same JOIN


def test_delete_order_detaches_payments_via_api(owner):
    j = mkjob(owner)
    owner.post("/api/payments", json={"customer_id": j["customer_id"], "job_id": j["id"], "amount_rupees": 500})
    assert owner.post(f"/api/jobs/{j['id']}/delete", json={"reason": "dup"}).status_code == 200
    items = owner.get("/api/payments", params={"customer_id": j["customer_id"]}).json()["items"]
    assert [(p["job_id"], p["order_no"], p["amount_paise"], p["note"]) for p in items] == [
        (None, None, 50000, f"order #{j['order_no']} deleted")]
    assert owner.get("/api/dues").json()["items"] == []


def test_inactive_mode_rejected_by_api_but_history_keeps_the_name(owner):
    j = mkjob(owner, payment_mode_id=3)
    pid = owner.post("/api/payments", json={"customer_id": j["customer_id"], "job_id": j["id"], "amount_rupees": 100,
                                            "mode_id": 3}).json()["payments"][0]["id"]
    assert owner.patch("/api/settings/payment-modes/3", json={"active": False}).status_code == 200
    assert owner.post("/api/payments", json={"customer_id": j["customer_id"], "job_id": j["id"],
                                             "amount_rupees": 100, "mode_id": 3}).status_code == 422
    assert owner.post("/api/jobs", json={**JOB, "payment_mode_id": 3}).status_code == 422
    assert owner.post("/api/jobs/extra", json={"customer_name": "Test Customer A", "amount_rupees": 5,
                                               "payment_mode_id": 3}).status_code == 422
    listed = owner.get("/api/payments").json()["items"]
    assert [(p["id"], p["mode"]) for p in listed] == [(pid, "Cash")]


def test_assistant_payloads_carry_no_owner_only_keys(owner, asst):
    j = mkjob(asst)
    cid = j["customer_id"]
    calls = [
        asst.post("/api/payments", json={"customer_id": cid, "job_id": j["id"], "amount_rupees": 2000}),
        asst.post("/api/payments", json={"customer_id": cid, "amount_rupees": 100}),
        asst.get("/api/payments"), asst.get("/api/dues"), asst.get("/api/jobs"), asst.get(f"/api/jobs/{j['id']}"),
        asst.post(f"/api/customers/{cid}/apply-credit"),
    ]
    mkjob(asst)
    calls.append(asst.post(f"/api/customers/{cid}/apply-credit"))
    for r in calls:
        assert r.status_code < 300, (r.request.url, r.text)
        assert keys(r.json()) & OWNER_ONLY == set(), (str(r.request.url), keys(r.json()) & OWNER_ONLY)
    assert owner.get("/api/payments").json()["total"] >= 2


# ======================= review fixes =======================
# ---------- write lock ----------
def test_write_lock_blocks_a_second_writer(engine):
    with make_session_factory(engine)() as s1:
        pay_mod._write_lock(s1)
        other = sqlite3.connect(engine.url.database, timeout=0.2)
        try:
            with pytest.raises(sqlite3.OperationalError, match="locked"):
                other.execute("UPDATE meta SET value=value WHERE key='schema_version'")
        finally:
            other.close()
        s1.rollback()
    other = sqlite3.connect(engine.url.database, timeout=0.2)    # released again after rollback
    other.execute("UPDATE meta SET value=value WHERE key='schema_version'")
    other.rollback()
    other.close()


def test_concurrent_apply_credit_never_double_applies(tmp_path):
    eng = make_engine(f"sqlite:///{tmp_path / 'race.db'}")
    init_db(eng)
    factory = make_session_factory(eng)
    with factory() as s:
        u = User(username="owner", password_hash="x", role="owner")
        s.add(u)
        s.flush()
        uid, customers = u.id, []
        for n in range(8):
            j = job(s, u, customer_name=f"Test Customer {n}")
            job(s, u, customer_name=f"Test Customer {n}")                    # owes 2 x 1450
            credit_only(s, u, j, 2000, D1)
            credit_only(s, u, j, 1000, D2)                                   # holds 3000 credit
            customers.append(j.customer_id)
        s.commit()

    def worker(cid, barrier, errors):
        with factory() as s:
            me = s.get(User, uid)
            barrier.wait()
            try:
                svc.apply_credit(s, me, cid)
                s.commit()
            except Exception as exc:   # noqa: BLE001 - reported by the test
                s.rollback()
                errors.append(exc)

    for cid in customers:
        barrier, errors = threading.Barrier(2), []
        threads = [threading.Thread(target=worker, args=(cid, barrier, errors)) for _ in range(2)]
        for t in threads:
            t.start()
        for t in threads:
            t.join()
        assert errors == []
    with factory() as s:
        me = s.get(User, uid)
        for cid in customers:
            bal = svc.customer_balance(s, cid)
            assert (bal["collected_paise"], bal["credit_paise"], bal["outstanding_paise"]) == (300000, 10000, 0)
            ids = [j for (j,) in s.execute(select(Payment.job_id).where(Payment.customer_id == cid,
                                                                       Payment.job_id.is_not(None)))]
            assert max(pay_mod.paid_by_job(s, ids).values()) <= 145000
            assert svc.apply_credit(s, me, cid) == []                        # a second round is a no-op


# ---------- lowering an order trims overpaid cash into credit ----------
def test_lowering_an_order_turns_the_overpaid_part_into_credit(session, user):
    j = job(session, user, paid=True)
    audits = len(payment_audits(session))
    svc.update_job(session, user, j.id, weight_kg="9.5")                     # 1450 -> 1378
    assert j.amount_paise == 137800
    bal = svc.customer_balance(session, j.customer_id)
    assert bal == {"invoiced_paise": 137800, "collected_paise": 145000, "outstanding_paise": 0, "credit_paise": 7200, "refunded_paise": 0, "forfeited_paise": 0}
    assert svc.job_status(session, j) == "PAID" and svc.paid_paise(session, j.id) == 137800
    linked, credit = rows(session, j.customer_id)
    assert (linked.job_id, linked.amount_paise) == (j.id, 137800)
    assert (credit.job_id, credit.amount_paise, credit.note) == (None, 7200, "credit from lowered order #1")
    assert (credit.paid_on, credit.mode_id) == (linked.paid_on, linked.mode_id)
    assert [(a.action, a.entity_id) for a in payment_audits(session)[audits:]] == [
        ("update", linked.id), ("create", credit.id)]
    nxt = job(session, user)
    bal = svc.customer_balance(session, j.customer_id)
    assert (bal["outstanding_paise"], bal["credit_paise"]) == (145000, 7200)
    assert [(p.job_id, p.amount_paise) for p in svc.apply_credit(session, user, j.customer_id)] == [(nxt.id, 7200)]


def test_trim_walks_rows_newest_first(session, user):
    j = job(session, user)
    old = pay(session, user, j, 1000, paid_on=D1)[0]
    new = pay(session, user, j, 450, paid_on=D2)[0]
    svc.update_job(session, user, j.id, weight_kg="1")                       # 1450 -> 145; excess 1305
    assert (j.amount_paise, new.job_id, new.amount_paise) == (14500, None, 45000)   # newest row fits: detached whole
    assert (old.job_id, old.amount_paise) == (j.id, 14500)                          # next row reduced
    extra = [p for p in rows(session, j.customer_id) if p.id not in (old.id, new.id)]
    assert [(p.job_id, p.amount_paise, p.paid_on) for p in extra] == [(None, 85500, D1)]
    bal = svc.customer_balance(session, j.customer_id)
    assert (bal["collected_paise"], bal["credit_paise"], bal["outstanding_paise"]) == (145000, 130500, 0)


def test_no_trim_when_amount_rises_or_order_is_not_overpaid(session, user):
    j = job(session, user)
    pay(session, user, j, 500)
    audits = len(payment_audits(session))
    svc.update_job(session, user, j.id, weight_kg="9.5")
    svc.update_job(session, user, j.id, weight_kg="11")
    assert len(payment_audits(session)) == audits
    assert svc.customer_balance(session, j.customer_id)["credit_paise"] == 0


def test_lowering_an_order_via_api_creates_credit(owner):
    j = mkjob(owner, paid=True)
    r = owner.patch(f"/api/jobs/{j['id']}", json={"weight_kg": 9.5}).json()
    assert (r["paid_paise"], r["due_paise"], r["status"]) == (137800, 0, "PAID")
    items = owner.get("/api/payments", params={"customer_id": j["customer_id"]}).json()["items"]
    assert sorted((p["job_id"], p["amount_paise"]) for p in items if p["job_id"] is None) == [(None, 7200)]


# ---------- notes ----------
def test_all_credit_payment_keeps_the_typed_note(session, user):
    j = job(session, user, paid=True)
    made = pay(session, user, j, 100, note="thanks")
    assert [(p.job_id, p.note) for p in made] == [(None, "credit from overpayment | thanks")]
    made = pay(session, user, j, 100)
    assert made[0].note == "credit from overpayment"


def test_settle_passes_the_note_to_every_row(session, user):
    a = job(session, user)
    made = svc.settle_oldest_first(session, user, customer_id=a.customer_id, paid_on=D1, amount_rupees=2000,
                                   note="cheque 12")
    assert [(p.job_id, p.amount_paise, p.note) for p in made] == [(a.id, 145000, "cheque 12"),
                                                                  (None, 55000, "cheque 12")]
    made = svc.settle_oldest_first(session, user, customer_id=a.customer_id, paid_on=D1, amount_rupees=10)
    assert made[0].note == "unallocated credit"


def test_post_payment_without_job_keeps_note(owner):
    j = mkjob(owner)
    r = owner.post("/api/payments", json={"customer_id": j["customer_id"], "amount_rupees": 2000, "note": "  cheque 12 "})
    assert [(p["amount_paise"], p["note"]) for p in r.json()["payments"]] == [(145000, "cheque 12"), (55000, "cheque 12")]


# ---------- request validation ----------
def test_reason_and_note_are_trimmed_and_bounded(owner):
    j = mkjob(owner)
    base = {"customer_id": j["customer_id"], "job_id": j["id"], "amount_rupees": 10}
    assert owner.post("/api/payments", json={**base, "note": "x" * 501}).status_code == 422
    assert owner.post("/api/payments", json={**base, "note": ""}).json()["payments"][0]["note"] is None
    assert owner.post("/api/payments", json={**base, "note": None}).status_code == 201
    pid = owner.post("/api/payments", json={**base, "note": "x" * 500}).json()["payments"][0]["id"]
    assert owner.post(f"/api/payments/{pid}/void", json={"reason": "x" * 501}).status_code == 422
    assert owner.post(f"/api/payments/{pid}/void", json={"reason": ""}).status_code == 422
    r = owner.post(f"/api/payments/{pid}/void", json={"reason": "  typo  "})
    assert r.status_code == 200 and r.json()["void_reason"] == "typo"


# ---------- more dues cases ----------
def test_dues_counts_an_order_with_several_payments_once(session, user):
    j = job(session, user)
    for rupees in (300, 200, 100):
        pay(session, user, j, rupees)
    d = svc.dues(session)
    assert (d["total"], d["total_outstanding_paise"]) == (1, 85000)
    assert (d["items"][0]["outstanding_paise"], d["items"][0]["open_orders"]) == (85000, 1)


def test_dues_credit_ignores_voided_credit_rows(session, user):
    j = job(session, user)
    kept = credit_only(session, user, j, 300)[0]
    gone = credit_only(session, user, j, 700)[0]
    svc.void_payment(session, user, gone.id, "typo")
    d = svc.dues(session)
    assert (d["items"][0]["credit_paise"], d["total_credit_paise"]) == (30000, 30000)
    svc.void_payment(session, user, kept.id, "typo")
    assert svc.dues(session)["total_credit_paise"] == 0
