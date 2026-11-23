"""Payments, dues, deletion and audit rules at service level (plus one API list check)."""
from datetime import date

import pytest
from sqlalchemy import func, select

from rinaaz import reports, services as svc
from rinaaz.models import AuditLog, Payment

T1 = dict(customer_name="Test Customer A", order_date=date(2026, 10, 21), width_in=12, height_in=48, thickness_mm=2,
          pieces=2, weight_kg=10, price_per_kg=145, sheet_cost_per_kg=70, scrap_per_kg=33, density="7.9")
DAY = date(2026, 10, 22)


def pay(s, u, job, rupees, **kw):
    return svc.add_payment(s, u, customer_id=job.customer_id, job_id=job.id, paid_on=DAY, amount_rupees=rupees, **kw)


def count(s, model):
    return s.scalar(select(func.count()).select_from(model))


# ---------- payments and dues ----------
def test_partial_then_full_payment(session, user):
    job = svc.create_job(session, user, **T1)
    pay(session, user, job, 500)
    assert svc.job_status(session, job) == "DUE"
    assert svc.customer_balance(session, job.customer_id)["outstanding_paise"] == 95000
    pay(session, user, job, 950)
    assert svc.job_status(session, job) == "PAID"
    assert svc.customer_balance(session, job.customer_id)["outstanding_paise"] == 0
    assert svc.dues(session)["items"] == []


def test_overpayment_on_order_is_credit(session, user):
    job = svc.create_job(session, user, **T1)
    pay(session, user, job, 2000)
    assert svc.job_status(session, job) == "PAID"
    bal = svc.customer_balance(session, job.customer_id)   # D-3: capped at what the order owes, excess is credit
    assert (bal["outstanding_paise"], bal["credit_paise"], bal["collected_paise"]) == (0, 55000, 200000)
    assert svc.dues(session)["items"] == []


def test_settle_oldest_first_keeps_remainder_as_unallocated_payment(session, user):
    job = svc.create_job(session, user, **T1)
    made = svc.settle_oldest_first(session, user, customer_id=job.customer_id, paid_on=DAY, amount_rupees=2000)
    assert [(p.job_id, p.amount_paise) for p in made] == [(job.id, 145000), (None, 55000)]
    bal = svc.customer_balance(session, job.customer_id)
    assert (bal["outstanding_paise"], bal["credit_paise"]) == (0, 55000)   # D-3: never netted


def test_credit_is_not_applied_to_next_order(session, user):
    # R4 / D-3: credit is never auto-applied; outstanding and credit are reported separately
    first = svc.create_job(session, user, **T1)
    pay(session, user, first, 2000)
    second = svc.create_job(session, user, **T1)
    assert svc.job_status(session, second) == "DUE"
    bal = svc.customer_balance(session, first.customer_id)
    assert (bal["outstanding_paise"], bal["credit_paise"]) == (145000, 55000)


@pytest.mark.parametrize("amount", [0, -1, -500])
def test_non_positive_payment_rejected_and_writes_nothing(session, user, amount):
    job = svc.create_job(session, user, **T1)
    payments, logs = count(session, Payment), count(session, AuditLog)
    with pytest.raises(ValueError):
        pay(session, user, job, amount)
    with pytest.raises(ValueError):
        svc.settle_oldest_first(session, user, customer_id=job.customer_id, paid_on=DAY, amount_rupees=amount)
    assert (count(session, Payment), count(session, AuditLog)) == (payments, logs)


def test_payment_cannot_be_attached_to_deleted_order(session, user):
    # Already enforced by add_payment (characterization: passed on first run, not a RED test).
    job = svc.create_job(session, user, **T1)
    svc.soft_delete_job(session, user, job.id, "entered twice")
    payments = count(session, Payment)
    with pytest.raises(svc.NotFound):
        pay(session, user, job, 100)
    assert count(session, Payment) == payments


# ---------- deletion ----------
def test_deleted_order_disappears_everywhere_and_payments_are_detached_as_credit(session, user):
    # D-4: deleting a paid order detaches its payments; they stand as customer credit (cash unchanged).
    job = svc.create_job(session, user, **T1)
    pay(session, user, job, 500)
    svc.soft_delete_job(session, user, job.id, "entered twice")
    with pytest.raises(svc.NotFound):
        svc.get_job(session, job.id)
    assert svc.dues(session)["items"] == []
    bal = svc.customer_balance(session, job.customer_id)
    assert bal == {"invoiced_paise": 0, "collected_paise": 50000, "outstanding_paise": 0, "credit_paise": 50000,
                   "refunded_paise": 0, "forfeited_paise": 0}
    s = reports.summary(session, date(2026, 10, 1), date(2026, 11, 1))
    assert (s["orders"], s["income_paise"], s["paid_paise"], s["due_paise"]) == (0, 0, 0, 0)
    assert count(session, Payment) == 1
    assert session.scalars(select(Payment)).one().job_id is None


def test_deleted_order_not_listed_by_api(api_owner):
    body = {k: v for k, v in T1.items() if k != "order_date"}
    job = api_owner.post("/api/jobs", json=body).json()
    assert [j["id"] for j in api_owner.get("/api/jobs").json()["items"]] == [job["id"]]
    assert api_owner.post(f"/api/jobs/{job['id']}/delete", json={"reason": "dup"}).status_code == 200
    assert api_owner.get("/api/jobs").json() == {"items": [], "total": 0}


@pytest.mark.parametrize("reason", ["", "   ", "\n\t"])
def test_delete_requires_reason(session, user, reason):
    job = svc.create_job(session, user, **T1)
    logs = count(session, AuditLog)
    with pytest.raises(ValueError):
        svc.soft_delete_job(session, user, job.id, reason)
    assert count(session, AuditLog) == logs
    assert svc.get_job(session, job.id) is job


def test_deleting_twice_raises_not_found(session, user):
    job = svc.create_job(session, user, **T1)
    svc.soft_delete_job(session, user, job.id, "entered twice")
    with pytest.raises(svc.NotFound):
        svc.soft_delete_job(session, user, job.id, "again")


# ---------- audit ----------
def job_history(s, job_id):
    return list(s.scalars(select(AuditLog).where(AuditLog.entity == "job", AuditLog.entity_id == job_id)
                          .order_by(AuditLog.id)))


def test_audit_history_create_update_delete(session, user):
    job = svc.create_job(session, user, **T1)
    svc.update_job(session, user, job.id, weight_kg=9.5)
    svc.soft_delete_job(session, user, job.id, "entered twice")
    h = job_history(session, job.id)
    assert [a.action for a in h] == ["create", "update", "delete"]
    assert h[1].before["weight_kg"] == "10" and h[1].after["weight_kg"] == "9.5"
    assert h[2].after["deleted_at"] is not None and h[2].before["deleted_at"] is None
    assert all(a.user_id == user.id for a in h)


def test_payment_writes_audit_row_with_amount(session, user):
    job = svc.create_job(session, user, **T1)
    p = pay(session, user, job, 500)[0]   # add_payment returns a list now
    log = session.scalars(select(AuditLog).where(AuditLog.entity == "payment")).one()
    assert (log.entity_id, log.action, log.user_id) == (p.id, "create", user.id)
    assert log.after["amount_paise"] == 50000


def test_no_audit_row_when_service_call_raises_value_error(session, user):
    job = svc.create_job(session, user, **T1)
    before = count(session, AuditLog)
    bad_calls = [
        lambda: svc.create_job(session, user, **{**T1, "pieces": 0, "customer_name": "Test Customer B"}),
        lambda: svc.create_extra_cutting(session, user, customer_name="Test Customer B", order_date=DAY,
                                         amount_rupees=0),
        lambda: svc.update_job(session, user, job.id, pieces=0),
        lambda: svc.soft_delete_job(session, user, job.id, " "),
        lambda: pay(session, user, job, 0),
        lambda: svc.save_estimate(session, user, customer_name="Test Customer B", pieces=0, height_in=9,
                                  width_in=88, thickness_mm=3, density="8.2", sell_per_kg=200,
                                  sheet_cost_per_kg=86, scrap_per_kg=33, loss_share="0.3"),
    ]
    for call in bad_calls:
        with pytest.raises(ValueError):
            call()
    assert count(session, AuditLog) == before
