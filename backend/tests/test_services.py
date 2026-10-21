from datetime import date
from decimal import Decimal

import pytest
from sqlalchemy import select

from rinaaz import services as svc
from rinaaz.models import AuditLog, Customer, Job, Payment

T1 = dict(customer_name="Test Customer A", order_date=date(2026, 10, 21), width_in=12, height_in=48, thickness_mm=2, pieces=2,
          weight_kg=10, price_per_kg=145, sheet_cost_per_kg=70, scrap_per_kg=33, density="7.9")


def test_create_job_matches_workbook_row_and_audits(session, user):
    job = svc.create_job(session, user, **T1)
    assert job.order_no == 1 and job.amount_paise == 145000
    assert abs(job.profit - Decimal("685.511062528")) < Decimal("1e-9")
    assert svc.job_status(session, job) == "DUE"
    log = session.scalars(select(AuditLog).where(AuditLog.entity == "job")).one()
    assert log.action == "create" and log.after["order_no"] == 1


def test_density_defaults_to_8_2(session, user):
    args = {k: v for k, v in T1.items() if k != "density"}
    assert svc.create_job(session, user, **args).density == Decimal("8.2")


def test_order_numbers_are_never_reused_after_delete(session, user):
    a = svc.create_job(session, user, **T1)
    svc.soft_delete_job(session, user, a.id, "entered twice")
    b = svc.create_job(session, user, **T1)
    assert (a.order_no, b.order_no) == (1, 2)


def test_customer_names_are_matched_case_and_space_insensitively(session, user):
    a = svc.create_job(session, user, **T1)
    b = svc.create_job(session, user, **{**T1, "customer_name": "  test customer a  "})
    assert a.customer_id == b.customer_id


def test_paid_flag_creates_full_payment_and_status_is_derived(session, user):
    job = svc.create_job(session, user, **T1, paid=True)
    assert svc.job_status(session, job) == "PAID"
    assert svc.paid_paise(session, job.id) == 145000


def test_invalid_input_stores_nothing(session, user):
    with pytest.raises(ValueError):
        svc.create_job(session, user, **{**T1, "pieces": 0})
    assert session.query(Job).count() == 0
    assert session.query(Customer).count() == 0
    assert session.query(AuditLog).count() == 0


def test_update_changes_only_named_fields_and_keeps_order_date(session, user):
    job = svc.create_job(session, user, **T1)
    svc.update_job(session, user, job.id, weight_kg="9.5")
    assert job.order_date == date(2026, 10, 21)   # VBA used to re-stamp this; we must not
    assert job.amount_paise == 137800             # 145 * 9.5 = 1377.5 -> 1378 (half-up)
    assert [a.action for a in session.scalars(select(AuditLog).where(AuditLog.entity == "job"))] == ["create", "update"]


def test_update_rejects_unknown_fields(session, user):
    job = svc.create_job(session, user, **T1)
    with pytest.raises(ValueError):
        svc.update_job(session, user, job.id, order_no=99)


def test_deleted_job_is_not_found(session, user):
    job = svc.create_job(session, user, **T1)
    svc.soft_delete_job(session, user, job.id, "test")
    with pytest.raises(svc.NotFound):
        svc.get_job(session, job.id)
    with pytest.raises(ValueError):
        svc.soft_delete_job(session, user, job.id, " ")


def test_extra_cutting_counts_fully_as_profit(session, user):
    job = svc.create_extra_cutting(session, user, customer_name="Test Customer B", order_date=date(2026, 10, 21),
                                   amount_rupees=500)
    assert job.kind == "extra_cutting" and job.profit == Decimal(500) and job.amount_paise == 50000


def test_settle_oldest_first_with_credit_remainder(session, user):
    a = svc.create_job(session, user, **{**T1, "order_date": date(2026, 10, 1)})   # 1450
    b = svc.create_job(session, user, **{**T1, "order_date": date(2026, 10, 2)})   # 1450
    svc.settle_oldest_first(session, user, customer_id=a.customer_id, paid_on=date(2026, 10, 5), amount_rupees=2000)
    assert svc.job_status(session, a) == "PAID"
    assert svc.job_status(session, b) == "DUE"
    assert svc.paid_paise(session, b.id) == 55000
    svc.settle_oldest_first(session, user, customer_id=a.customer_id, paid_on=date(2026, 10, 6), amount_rupees=1000)
    assert svc.job_status(session, b) == "PAID"
    bal = svc.customer_balance(session, a.customer_id)
    assert (bal["outstanding_paise"], bal["credit_paise"]) == (0, 10000)   # 1000 - 900 owed = ₹100 credit, not netted


def test_dues_lists_only_customers_who_owe(session, user):
    svc.create_job(session, user, **T1)
    svc.create_job(session, user, **{**T1, "customer_name": "Test Customer D"}, paid=True)
    rows = svc.dues(session)["items"]
    assert [r["name"] for r in rows] == ["Test Customer A"] and rows[0]["outstanding_paise"] == 145000


def test_payment_must_be_positive(session, user):
    job = svc.create_job(session, user, **T1)
    with pytest.raises(ValueError):
        svc.add_payment(session, user, customer_id=job.customer_id, paid_on=date.today(), amount_rupees=0)


def test_save_estimate_stores_inputs_and_results(session, user):
    e = svc.save_estimate(session, user, customer_name=None, pieces=2, side_a_in=9, side_b_in=88, thickness_mm=3,
                          density="8.2", sell_per_kg=200, sheet_cost_per_kg=86, scrap_per_kg=33, loss_share="0.3")
    assert e.results["total_weight_kg"].startswith("25.139562624")


def test_order_number_collision_is_retried(session, user, monkeypatch):
    svc.create_job(session, user, **T1)                      # takes order_no 1
    numbers = iter([1, 1, 2])                                # simulate two clerks racing for the same number
    monkeypatch.setattr(svc, "_next_order_no", lambda s: next(numbers))
    assert svc.create_job(session, user, **T1).order_no == 2


def _nothing_stored(session, jobs=0, payments=0):
    assert session.query(Job).count() == jobs
    assert session.query(Payment).count() == payments


def test_failed_update_leaves_job_and_audit_untouched(session, user):
    job = svc.create_job(session, user, **T1)
    saved = (job.weight_kg, job.amount_paise, job.profit)
    audits = session.query(AuditLog).count()
    with pytest.raises(ValueError):
        svc.update_job(session, user, job.id, weight_kg=0)
    assert (job.weight_kg, job.amount_paise, job.profit) == saved
    assert job.updated_at is None
    assert session.query(AuditLog).count() == audits


def test_unknown_payment_mode_stores_nothing(session, user):
    with pytest.raises(ValueError, match="unknown payment mode"):
        svc.create_job(session, user, **T1, payment_mode_id=999)
    with pytest.raises(ValueError, match="unknown payment mode"):
        svc.create_extra_cutting(session, user, customer_name="Test Customer B", order_date=date(2026, 10, 21),
                                 amount_rupees=500, payment_mode_id=999)
    _nothing_stored(session)
    assert session.query(Customer).count() == 0 and session.query(AuditLog).count() == 0


def test_unknown_estimate_stores_nothing(session, user):
    with pytest.raises(ValueError, match="unknown estimate"):
        svc.create_job(session, user, **T1, estimate_id=999)
    _nothing_stored(session)
    assert session.query(Customer).count() == 0 and session.query(AuditLog).count() == 0


def test_invalid_extra_cutting_stores_no_customer(session, user):
    with pytest.raises(ValueError):
        svc.create_extra_cutting(session, user, customer_name="Test Customer B", order_date=date(2026, 10, 21), amount_rupees=0)
    assert session.query(Customer).count() == 0 and session.query(AuditLog).count() == 0


def test_non_collision_integrity_error_is_not_retried(session, user, monkeypatch):
    from sqlalchemy.exc import IntegrityError
    job = svc.create_job(session, user, **T1)
    calls = []
    real = svc._next_order_no
    monkeypatch.setattr(svc, "_next_order_no", lambda s: calls.append(1) or real(s))
    bad = Job(kind="extra_cutting", customer_id=job.customer_id, order_date=date(2026, 10, 21), amount_paise=150,
              profit=Decimal(1), created_by=user.id)   # violates ck_job_whole_rupees, not order_no
    with pytest.raises(IntegrityError):
        svc._insert_job(session, user, bad, False)
    assert len(calls) == 1


def test_payment_on_deleted_job_is_not_found(session, user):
    job = svc.create_job(session, user, **T1)
    svc.soft_delete_job(session, user, job.id, "oops")
    with pytest.raises(svc.NotFound):
        svc.add_payment(session, user, customer_id=job.customer_id, job_id=job.id, paid_on=date.today(),
                        amount_rupees=100)
    _nothing_stored(session, jobs=1)


def test_payment_on_other_customers_job_is_rejected(session, user):
    a = svc.create_job(session, user, **T1)
    b = svc.create_job(session, user, **{**T1, "customer_name": "Other"})
    audits = session.query(AuditLog).count()
    with pytest.raises(ValueError, match="different customer"):
        svc.add_payment(session, user, customer_id=b.customer_id, job_id=a.id, paid_on=date.today(),
                        amount_rupees=100)
    _nothing_stored(session, jobs=2)
    assert session.query(AuditLog).count() == audits


@pytest.mark.parametrize("bad", [10.5, True])
def test_payment_amount_must_be_a_real_int(session, user, bad):
    job = svc.create_job(session, user, **T1)
    audits = session.query(AuditLog).count()
    with pytest.raises(ValueError):
        svc.add_payment(session, user, customer_id=job.customer_id, paid_on=date.today(), amount_rupees=bad)
    with pytest.raises(ValueError):
        svc.settle_oldest_first(session, user, customer_id=job.customer_id, paid_on=date.today(), amount_rupees=bad)
    _nothing_stored(session, jobs=1)
    assert session.query(AuditLog).count() == audits


def test_payment_needs_existing_customer_and_mode(session, user):
    job = svc.create_job(session, user, **T1)
    with pytest.raises(svc.NotFound):
        svc.add_payment(session, user, customer_id=999, paid_on=date.today(), amount_rupees=100)
    with pytest.raises(ValueError, match="unknown payment mode"):
        svc.add_payment(session, user, customer_id=job.customer_id, paid_on=date.today(), amount_rupees=100,
                        mode_id=999)
    _nothing_stored(session, jobs=1)


def test_update_audit_snapshots_include_derived_figures(session, user):
    job = svc.create_job(session, user, **T1)
    svc.update_job(session, user, job.id, weight_kg="9.5")
    log = session.scalars(select(AuditLog).where(AuditLog.action == "update")).one()
    assert log.before["waste_kg"] != log.after["waste_kg"]
