"""Order lifecycle and payments (phase 3): confirm / start / complete / cancel, advances, refunds and forfeitures,
payment-history integrity (adjustments, guard and append-only triggers) and the legacy back-fill. tmp databases only."""
import sqlite3
from datetime import date

import pytest
from sqlalchemy import select, text
from sqlalchemy.exc import DBAPIError

from rinaaz import migrations, orders, payments as pay_mod, reports, services as svc
from rinaaz.models import Job, JobEvent, Payment, PaymentAdjustment, User
from tests.test_migrations import FIXTURES

D1, D2 = date(2026, 10, 22), date(2026, 10, 23)
EST = dict(pieces=2, height_in=9, width_in=88, thickness_mm=3, sell_per_kg=200, loss_share="0.3", density=8.2,
           sheet_cost_per_kg=86, scrap_per_kg=33)
CUT = dict(customer_name="Test Customer A", order_date=date(2026, 10, 21), width_in=12, height_in=48, thickness_mm=2,
           pieces=2, weight_kg=10, price_per_kg=145, sheet_cost_per_kg=70, scrap_per_kg=33, density="7.9")   # Rs 1450


@pytest.fixture()
def worker(session):
    u = User(username="worker", password_hash="x", role="assistant")
    session.add(u)
    session.flush()
    return u


def estimate(s, u, name="Test Customer A"):
    return svc.save_estimate(s, u, customer_name=name, **EST)


def confirmed(s, u, name="Test Customer A"):
    return orders.confirm_estimate(s, u, estimate(s, u, name).id)


def in_progress(s, u, **kw):
    job = confirmed(s, u, **kw)
    return orders.start_order(s, u, job.id)


def completed(s, u, weight=40, **kw):
    job = in_progress(s, u, **kw)
    return orders.complete_order(s, u, job.id, final_weight_kg=weight, completed_on=D2)


def adv(s, u, job, rupees, **kw):
    return svc.add_payment(s, u, customer_id=job.customer_id, job_id=job.id, paid_on=D1, amount_rupees=rupees, **kw)


# ------------------------------------------------------------------ transitions (unit)
@pytest.mark.parametrize("frm,to,ok", [
    ("pending", "in_progress", True), ("pending", "cancelled", True), ("in_progress", "completed", True),
    ("in_progress", "cancelled", True), ("pending", "completed", False), ("in_progress", "pending", False),
    ("completed", "cancelled", False), ("completed", "in_progress", False), ("cancelled", "pending", False),
    ("legacy", "completed", False), ("legacy", "cancelled", False)])
def test_status_transition_table(frm, to, ok):
    assert orders.can_move(frm, to) is ok


# ------------------------------------------------------------------ confirm
def test_confirm_creates_an_unbilled_pending_order_and_keeps_the_estimate_as_it_was(session, user):
    e = estimate(session, user)
    before = dict(e.inputs), dict(e.results)
    job = orders.confirm_estimate(session, user, e.id, notes="deliver Friday")
    assert (job.status, job.kind, job.amount_paise, job.weight_kg) == ("pending", "cut", 0, None)
    assert job.est_amount_paise % 100 == 0 and job.est_amount_paise > 0
    assert job.est_amount_paise == svc.calc.round_rupees(svc.calc.d(e.results["sell_value"])) * 100
    assert (job.height_in, job.width_in, job.estimate_id, job.dim_v) == (9, 88, e.id, 2)
    assert job.estimate_snapshot["inputs"] == before[0] and job.estimate_snapshot["results"] == before[1]
    assert (e.inputs, e.results) == before                                           # the estimate is untouched
    assert job.confirmed_by == user.id and job.confirmed_at is not None and job.notes == "deliver Friday"
    ev = session.scalars(select(JobEvent).where(JobEvent.job_id == job.id)).all()
    assert [(x.kind, x.to_status) for x in ev] == [("confirmed", "pending")]
    assert svc.job_status(session, job) == "OPEN"


def test_confirm_reuses_the_customer_and_refuses_a_second_live_order(session, user):
    existing = svc.save_customer(session, user, name="Test Customer A", phone="000")
    e = estimate(session, user)
    job = orders.confirm_estimate(session, user, e.id)
    assert job.customer_id == existing.id
    with pytest.raises(svc.Conflict, match=f"already order #{job.order_no}"):
        orders.confirm_estimate(session, user, e.id)
    with pytest.raises(svc.Conflict):
        svc.create_job(session, user, **CUT, estimate_id=e.id)                       # nor a direct order from it


def test_confirm_needs_a_customer_name_when_the_estimate_has_none(session, user):
    e = svc.save_estimate(session, user, customer_name=None, **EST)
    with pytest.raises(ValueError, match="no customer"):
        orders.confirm_estimate(session, user, e.id)
    job = orders.confirm_estimate(session, user, e.id, customer_name="Test Customer N")
    assert svc.get_customer(session, job.customer_id).name == "Test Customer N"


def test_the_unique_index_refuses_two_live_orders_for_an_estimate_but_not_after_cancel(session, user):
    e = estimate(session, user)
    first = orders.confirm_estimate(session, user, e.id)
    dup = Job(kind="cut", status="pending", customer_id=first.customer_id, order_date=D1, order_no=99, amount_paise=0,
              profit=0, estimate_id=e.id, created_by=user.id)
    with pytest.raises(DBAPIError):
        with session.begin_nested():
            session.add(dup)
            session.flush()
    orders.cancel_order(session, user, first.id, "changed mind")
    again = orders.confirm_estimate(session, user, e.id)                              # a cancelled order frees it
    assert again.id != first.id and again.status == "pending"


# ------------------------------------------------------------------ advances
def test_advance_on_a_pending_order_is_linked_capped_at_the_estimate_and_never_a_receivable(session, user):
    job = confirmed(session, user)
    est = job.est_amount_paise // 100
    made = adv(session, user, job, 1000, reference="UTR123", mode_id=4)
    assert [(p.job_id, p.amount_paise, p.purpose, p.reference) for p in made] == [(job.id, 100000, "advance", "UTR123")]
    over = adv(session, user, job, est)                                              # more than the room left
    assert [(p.job_id is not None, p.purpose) for p in over] == [(True, "advance"), (False, "credit")]
    assert svc.paid_paise(session, job.id) == job.est_amount_paise                   # linked money stops at the estimate
    assert svc.dues(session)["items"] == []                                          # nobody owes anything yet
    bal = svc.customer_balance(session, job.customer_id)
    assert (bal["invoiced_paise"], bal["outstanding_paise"], bal["credit_paise"]) == (0, 0, 100000)
    assert bal["collected_paise"] == job.est_amount_paise + 100000
    s = reports.summary(session, date(2026, 10, 1), date(2026, 12, 1))
    assert s["orders"] == 0 and s["billed_paise"] == 0 and s["collected_paise"] == bal["collected_paise"]


def test_payments_record_the_purpose_and_reference(session, user):
    job = svc.create_job(session, user, **CUT)
    part, final = adv(session, user, job, 500, reference=" cheque 77 "), adv(session, user, job, 950)
    assert (part[0].purpose, part[0].reference, final[0].purpose) == ("part", "cheque 77", "final")
    credit = svc.add_payment(session, user, customer_id=job.customer_id, paid_on=D1, amount_rupees=50)
    assert credit[0].purpose == "credit"
    with pytest.raises(ValueError, match="too long"):
        adv(session, user, job, 10, reference="x" * 81)


def test_a_cancelled_order_takes_no_payments(session, user):
    job = confirmed(session, user)
    orders.cancel_order(session, user, job.id, "no longer needed")
    with pytest.raises(ValueError, match="cancelled"):
        adv(session, user, job, 100)


# ------------------------------------------------------------------ start / complete
def test_start_then_complete_sets_the_final_bill_and_keeps_the_advance_linked(session, user):
    job = in_progress(session, user)
    assert job.status == "in_progress" and job.started_at is not None
    adv(session, user, job, 1000)
    done = orders.complete_order(session, user, job.id, final_weight_kg=40, completed_on=D2)
    assert (done.status, done.amount_paise, done.weight_kg, done.final_weight_kg) == ("completed", 800000, 40, 40)
    assert (done.final_price_per_kg, done.order_date, done.completed_by) == (200, D2, user.id)
    assert done.bill_finalized_at is not None and done.profit is not None and done.sheet_cost is not None
    assert svc.paid_paise(session, job.id) == 100000                                  # still linked after the bill
    assert svc.job_status(session, done) == "DUE"
    due = svc.dues(session)["items"]
    assert [(r["outstanding_paise"], r["credit_paise"]) for r in due] == [(700000, 0)]
    s = reports.summary(session, date(2026, 10, 1), date(2026, 12, 1))
    assert (s["orders"], s["billed_paise"], s["collected_paise"]) == (1, 800000, 100000)
    done_pay = adv(session, user, done, 7000)
    assert done_pay[0].purpose == "final" and svc.job_status(session, done) == "PAID"
    kinds = [(e.kind, e.from_status, e.to_status) for e in session.scalars(select(JobEvent).order_by(JobEvent.id))]
    assert kinds == [("confirmed", None, "pending"), ("status", "pending", "in_progress"),
                     ("status", "in_progress", "completed")]


def test_a_final_bill_below_the_advance_turns_the_excess_into_credit(session, user):
    job = in_progress(session, user)
    adv(session, user, job, 3000)
    done = orders.complete_order(session, user, job.id, final_weight_kg=5, final_price_per_kg=100)   # Rs 500
    assert done.amount_paise == 50000 and svc.paid_paise(session, done.id) == 50000
    assert svc.customer_balance(session, done.customer_id)["credit_paise"] == 250000
    assert svc.job_status(session, done) == "PAID"
    kinds = {a.kind for a in session.scalars(select(PaymentAdjustment))}
    assert kinds and kinds <= {"split_reduce", "trim_overpaid"}


def test_bill_adjustment_needs_a_note_and_cannot_make_the_bill_negative(session, user):
    job = in_progress(session, user)
    with pytest.raises(ValueError, match="note"):
        orders.complete_order(session, user, job.id, final_weight_kg=40, bill_adjustment_rupees=-100)
    with pytest.raises(ValueError, match="negative"):
        orders.complete_order(session, user, job.id, final_weight_kg=40, bill_adjustment_rupees=-9000, bill_note="x")
    assert job.status == "in_progress"
    done = orders.complete_order(session, user, job.id, final_weight_kg=40, bill_adjustment_rupees=-100,
                                 bill_note="regular customer")
    assert done.amount_paise == 790000 and done.bill_adjustment_paise == -10000 and done.bill_note == "regular customer"
    session.flush()
    edited = svc.update_job(session, user, done.id, weight_kg=41)                    # a later edit keeps the adjustment
    assert edited.amount_paise == 8200 * 100 - 10000
    ev = [e for e in session.scalars(select(JobEvent)) if e.kind == "bill_changed"]
    assert [(e.details["before_amount_paise"], e.details["after_amount_paise"]) for e in ev] == [(790000, 810000)]


def test_forbidden_transitions_are_refused_with_the_reason(session, user):
    job = confirmed(session, user)
    with pytest.raises(ValueError, match="pending to completed"):
        orders.complete_order(session, user, job.id, final_weight_kg=40)
    done = completed(session, user, name="Test Customer B")
    for fn in (lambda: orders.start_order(session, user, done.id),
               lambda: orders.cancel_order(session, user, done.id, "x")):
        with pytest.raises(ValueError, match="completed"):
            fn()


def test_open_orders_edit_only_the_specification_and_every_change_is_an_event(session, user):
    job = confirmed(session, user)
    with pytest.raises(ValueError, match="before the order is completed"):
        svc.update_job(session, user, job.id, weight_kg=40)
    svc.update_job(session, user, job.id, pieces=3, price_per_kg=210, notes="more pieces")
    assert (job.pieces, job.price_per_kg, job.amount_paise, job.notes) == (3, 210, 0, "more pieces")
    ev = [e for e in session.scalars(select(JobEvent)) if e.kind == "spec_change"]
    assert len(ev) == 1 and ev[0].details["before"]["pieces"] == "2" and ev[0].details["after"]["pieces"] == "3"
    orders.cancel_order(session, user, job.id, "x")
    with pytest.raises(ValueError, match="cancelled"):
        svc.update_job(session, user, job.id, notes="again")


# ------------------------------------------------------------------ cancel
def test_cancel_turns_the_advance_into_credit_and_nothing_becomes_income(session, user):
    job = confirmed(session, user)
    adv(session, user, job, 1500)
    collected_before = svc.customer_balance(session, job.customer_id)["collected_paise"]
    cancelled, credited = orders.cancel_order(session, user, job.id, "customer withdrew")
    assert (cancelled.status, cancelled.cancel_reason, credited) == ("cancelled", "customer withdrew", 150000)
    bal = svc.customer_balance(session, job.customer_id)
    assert (bal["credit_paise"], bal["collected_paise"], bal["refunded_paise"], bal["forfeited_paise"]) == \
        (150000, collected_before, 0, 0)
    p = session.scalars(select(Payment)).one()
    assert p.job_id is None and p.orig_job_id == job.id and p.amount_paise == p.orig_amount_paise == 150000
    adj = session.scalars(select(PaymentAdjustment)).one()
    assert adj.kind == "detach_order_cancelled" and "cancelled" in adj.reason and adj.before_job_id == job.id
    s = reports.summary(session, date(2026, 10, 1), date(2026, 12, 1))
    assert (s["orders"], s["billed_paise"], s["credit_now_paise"], s["refunded_paise"], s["forfeited_paise"]) == \
        (0, 0, 150000, 0, 0)
    assert svc.list_jobs(session, status="OPEN")[1] == 1 and svc.list_jobs(session, lifecycle="cancelled")[1] == 1
    ev = [(e.kind, e.to_status) for e in session.scalars(select(JobEvent).order_by(JobEvent.id))]
    assert ev[-1] == ("cancelled", "cancelled")


def test_cancel_needs_a_reason(session, user):
    with pytest.raises(ValueError, match="reason"):
        orders.cancel_order(session, user, confirmed(session, user).id, "  ")


# ------------------------------------------------------------------ refunds and forfeitures
def credit_of(s, u, rupees=1500):
    job = confirmed(s, u)
    adv(s, u, job, rupees)
    orders.cancel_order(s, u, job.id, "withdrew")
    return job


def test_refund_is_a_real_payout_that_consumes_credit_and_leaves_revenue_alone(session, user):
    job = credit_of(session, user)
    r1 = svc.refund_credit(session, user, customer_id=job.customer_id, amount_rupees=500, refunded_on=D2,
                           reason="paid back by UPI", mode_id=4, reference="UTR9", origin_job_id=job.id)
    bal = svc.customer_balance(session, job.customer_id)
    assert (bal["credit_paise"], bal["refunded_paise"], bal["collected_paise"]) == (100000, 50000, 150000)
    with pytest.raises(ValueError, match="holds only Rs 1000"):
        svc.refund_credit(session, user, customer_id=job.customer_id, amount_rupees=1001, refunded_on=D2, reason="x")
    with pytest.raises(ValueError, match="reason"):
        svc.refund_credit(session, user, customer_id=job.customer_id, amount_rupees=10, refunded_on=D2, reason=" ")
    other = svc.save_customer(session, user, name="Test Customer B")
    with pytest.raises(ValueError, match="does not belong"):
        svc.refund_credit(session, user, customer_id=other.id, amount_rupees=10, refunded_on=D2, reason="x",
                          origin_job_id=job.id)
    assert svc.dues(session)["total_credit_paise"] == 100000
    s = reports.summary(session, date(2026, 10, 1), date(2026, 12, 1))
    assert (s["refunded_paise"], s["forfeited_paise"], s["billed_paise"], s["credit_now_paise"]) == (50000, 0, 0, 100000)
    svc.void_refund(session, user, r1.id, "entered twice")
    assert svc.customer_balance(session, job.customer_id)["credit_paise"] == 150000
    with pytest.raises(ValueError, match="already voided"):
        svc.void_refund(session, user, r1.id, "again")


def test_forfeiture_needs_a_reason_and_is_the_only_way_credit_becomes_income(session, user):
    job = credit_of(session, user)
    f = svc.forfeit_credit(session, user, customer_id=job.customer_id, amount_rupees=1000, decided_on=D2,
                           reason="customer agreed to keep the advance as a cancellation fee")
    bal = svc.customer_balance(session, job.customer_id)
    assert (bal["credit_paise"], bal["forfeited_paise"]) == (50000, 100000)
    s = reports.summary(session, date(2026, 10, 1), date(2026, 12, 1))
    assert s["forfeited_paise"] == 100000 and s["credit_now_paise"] == 50000
    with pytest.raises(ValueError, match="holds only"):
        svc.forfeit_credit(session, user, customer_id=job.customer_id, amount_rupees=501, decided_on=D2, reason="x")
    svc.void_forfeiture(session, user, f.id, "owner changed his mind")
    assert svc.customer_balance(session, job.customer_id)["credit_paise"] == 150000


def test_credit_already_refunded_cannot_be_applied_or_voided(session, user):
    job = credit_of(session, user, 1000)
    svc.refund_credit(session, user, customer_id=job.customer_id, amount_rupees=900, refunded_on=D2, reason="back")
    new = svc.create_job(session, user, **CUT)                                       # an order that owes Rs 1450
    assert new.customer_id == job.customer_id
    applied = svc.apply_credit(session, user, job.customer_id)
    assert sum(p.amount_paise for p in applied) == 10000                              # only the Rs 100 still held
    bal = svc.customer_balance(session, job.customer_id)
    assert bal["credit_paise"] == 0 and bal["outstanding_paise"] == 135000
    credit_row = session.scalars(select(Payment).where(Payment.job_id.is_(None), Payment.voided_at.is_(None))).first()
    again = svc.add_payment(session, user, customer_id=job.customer_id, paid_on=D1, amount_rupees=20)[0]
    svc.refund_credit(session, user, customer_id=job.customer_id, amount_rupees=20, refunded_on=D2, reason="back")
    with pytest.raises(ValueError, match="refunded or forfeited"):
        svc.void_payment(session, user, again.id, "typo")
    assert credit_row is None or credit_row.id != again.id


# ------------------------------------------------------------------ payment history integrity
def reconstruct(s) -> None:
    """The C.4 rule: folding a payment's adjustments from its original values gives its current values."""
    for p in s.scalars(select(Payment)).all():
        amount, job_id = p.orig_amount_paise, p.orig_job_id
        for a in s.scalars(select(PaymentAdjustment).where(PaymentAdjustment.payment_id == p.id)
                           .order_by(PaymentAdjustment.seq)):
            assert (a.before_amount_paise, a.before_job_id) == (amount, job_id), (p.id, a.seq)
            if a.kind == "split_reduce":
                other = s.get(Payment, a.counterpart_payment_id)
                assert other is not None and other.orig_amount_paise == a.before_amount_paise - a.after_amount_paise
            amount, job_id = a.after_amount_paise, a.after_job_id
        assert (amount, job_id) == (p.amount_paise, p.job_id), p.id


def test_every_in_place_change_is_recorded_and_the_history_reconstructs(session, user):
    a = svc.create_job(session, user, **CUT)
    svc.add_payment(session, user, customer_id=a.customer_id, paid_on=D1, amount_rupees=3000)    # 1450 + 1550 credit
    b = svc.create_job(session, user, **{**CUT, "customer_name": "Test Customer A", "weight_kg": 20})   # owes 2900
    before_total = svc.customer_balance(session, a.customer_id)["collected_paise"]
    c_total_before = 100000
    svc.apply_credit(session, user, a.customer_id)                                    # splits / moves the credit row
    svc.update_job(session, user, a.id, weight_kg=5)                                  # lowers the bill -> trim
    svc.soft_delete_job(session, user, b.id, "duplicate")                             # detaches its payments
    c = svc.create_job(session, user, **{**CUT, "customer_name": "Test Customer C"})
    for rupees in (500, 500):
        adv(session, user, c, rupees)
    svc.update_job(session, user, c.id, weight_kg=2.7)                                # Rs 392: both payments exceed it
    reconstruct(session)
    assert svc.customer_balance(session, a.customer_id)["collected_paise"] == before_total     # nothing created or lost
    assert svc.customer_balance(session, c.customer_id)["collected_paise"] == c_total_before    # trimming moved money to credit, not out
    kinds = {x.kind for x in session.scalars(select(PaymentAdjustment))}
    assert {"apply_credit", "split_reduce", "trim_overpaid", "detach_order_deleted"} <= kinds
    seqs = {}
    for x in session.scalars(select(PaymentAdjustment).order_by(PaymentAdjustment.id)):
        seqs.setdefault(x.payment_id, []).append(x.seq)
    assert all(v == list(range(1, len(v) + 1)) for v in seqs.values())
    assert all(x.audit_id is not None and x.reason for x in session.scalars(select(PaymentAdjustment)))


def test_a_payment_changed_without_an_adjustment_is_refused_by_the_database(session, user):
    job = svc.create_job(session, user, **CUT)
    p = adv(session, user, job, 1000)[0]
    session.flush()
    for sql in ("UPDATE payments SET amount_paise = 5000 WHERE id = :i", "UPDATE payments SET job_id = NULL WHERE id = :i"):
        with pytest.raises(DBAPIError, match="adjustment"):
            with session.begin_nested():
                session.execute(text(sql), {"i": p.id})
    session.execute(text("UPDATE payments SET note = 'ok', reference = 'r' WHERE id = :i"), {"i": p.id})   # not money
    assert session.scalar(text("SELECT amount_paise FROM payments WHERE id = :i"), {"i": p.id}) == 100000


def test_original_values_and_history_tables_cannot_be_rewritten(session, user):
    job = svc.create_job(session, user, **CUT)
    p = adv(session, user, job, 1000)[0]
    svc.update_job(session, user, job.id, weight_kg=1)
    session.flush()
    assert (p.orig_amount_paise, p.orig_job_id, p.orig_source) == (100000, job.id, "insert")
    forbidden = ["UPDATE payments SET orig_amount_paise = 1 WHERE id = :i", "UPDATE payments SET orig_job_id = NULL WHERE id = :i",
                 "UPDATE payment_adjustments SET reason = 'x'", "DELETE FROM payment_adjustments"]
    for sql in forbidden:
        with pytest.raises(DBAPIError, match="immutable|append-only"):
            with session.begin_nested():
                session.execute(text(sql), {"i": p.id})
    ev = session.scalars(select(JobEvent)).first()
    session.add(JobEvent(job_id=job.id, kind="note"))
    session.flush()
    for sql in ("UPDATE job_events SET kind = 'note'", "DELETE FROM job_events"):
        with pytest.raises(DBAPIError, match="append-only"):
            with session.begin_nested():
                session.execute(text(sql))
    assert ev is None or ev.id


def test_a_raw_insert_still_gets_its_original_values(session, user):
    job = svc.create_job(session, user, **CUT)
    session.execute(text("INSERT INTO payments (customer_id, job_id, paid_on, amount_paise, created_by, created_at, purpose) "
                         "VALUES (:c, :j, '2026-10-22', 700, :u, '2026-10-22 00:00:00', 'part')"),
                    {"c": job.customer_id, "j": job.id, "u": user.id})
    row = session.execute(text("SELECT orig_amount_paise, orig_job_id, orig_source FROM payments")).one()
    assert tuple(row) == (700, job.id, "insert")


# ------------------------------------------------------------------ legacy
def test_orders_created_directly_are_completed_and_old_rows_default_to_legacy(session, user):
    job = svc.create_job(session, user, **CUT)
    assert (job.status, job.dim_v, job.confirmed_at, job.est_amount_paise) == ("completed", 2, None, None)
    session.execute(text("INSERT INTO jobs (order_no, kind, customer_id, order_date, amount_paise, profit, rates_source, created_at, "
                         "created_by) VALUES (50, 'extra_cutting', :c, '2026-10-21', 30000, '300', 'entered', "
                         "'2026-10-21 00:00:00', :u)"),
                    {"c": job.customer_id, "u": user.id})
    old = session.scalars(select(Job).where(Job.order_no == 50)).one()
    assert (old.status, old.dim_v, old.confirmed_by) == ("legacy", 1, None)
    assert svc.job_status(session, old) == "DUE" and svc.list_jobs(session, status="DUE")[1] == 2     # this one and the unpaid order above


def test_marking_a_legacy_order_completed_changes_nothing_but_its_status(session, user):
    job = svc.create_job(session, user, **CUT)
    adv(session, user, job, 400)
    job.status = "legacy"
    session.flush()
    figures = (job.amount_paise, svc.paid_paise(session, job.id), svc.dues(session)["total_outstanding_paise"])
    done = orders.mark_legacy_completed(session, user, job.id, completed_on=D2)
    assert done.status == "completed" and done.completed_at.date() == D2
    assert (done.amount_paise, svc.paid_paise(session, job.id), svc.dues(session)["total_outstanding_paise"]) == figures
    with pytest.raises(ValueError, match="only an order recorded before tracking"):
        orders.mark_legacy_completed(session, user, job.id)


# ------------------------------------------------------------------ migration back-fill (frozen v3 data)
def migrated_with_history(tmp_path):
    path = tmp_path / "h.db"
    con = sqlite3.connect(path)
    con.executescript((FIXTURES / "v3_small.sql").read_text(encoding="utf-8"))
    audit = ("INSERT INTO audit_log (at, user_id, entity, entity_id, action, before, after) VALUES "
             "('2026-11-22 18:00:00', 1, 'payment', ?, ?, ?, ?)")
    snap = lambda amount, job: ('{"customer_id": 1, "job_id": %s, "paid_on": "2026-11-22", "amount_paise": %d, '
                                '"mode_id": null, "note": null, "voided_at": null, "void_reason": null}'
                                % ("null" if job is None else job, amount))
    # payment 1 was created as a Rs 200 credit, split down to Rs 100, then applied to order 1 (current: 10000 -> order 1)
    con.execute("DELETE FROM audit_log WHERE entity = 'payment' AND entity_id = 1")
    con.execute(audit, (1, "create", "null", snap(20000, None)))
    con.execute(audit, (1, "update", snap(20000, None), snap(10000, None)))
    con.execute(audit, (1, "update", snap(10000, None), snap(10000, 1)))
    con.execute("DELETE FROM audit_log WHERE entity = 'payment' AND entity_id = 2")      # payment 2: no history at all
    con.commit()
    notes = migrations.run_steps(con)
    return con, notes


def test_backfill_rebuilds_history_from_the_audit_log_and_lists_what_it_cannot(tmp_path):
    con, notes = migrated_with_history(tmp_path)
    assert con.execute("SELECT orig_amount_paise, orig_job_id, orig_source FROM payments WHERE id = 1").fetchone() == \
        (20000, None, "audit_backfill")
    chain = con.execute("SELECT seq, kind, before_amount_paise, before_job_id, after_amount_paise, after_job_id "
                        "FROM payment_adjustments WHERE payment_id = 1 ORDER BY seq").fetchall()
    assert chain == [(1, "legacy_from_audit", 20000, None, 10000, None), (2, "legacy_from_audit", 10000, None, 10000, 1)]
    assert con.execute("SELECT orig_amount_paise, orig_job_id, orig_source FROM payments WHERE id = 2").fetchone() == \
        (5000, 2, "migration_current")
    assert any("payment(s) have no complete audit history" in n and "[2]" in n for n in notes)
    assert con.execute("SELECT count(*) FROM payment_adjustments WHERE payment_id = 2").fetchone()[0] == 0
    con.close()


def test_a_chain_that_does_not_end_at_the_current_values_falls_back_instead_of_guessing(tmp_path):
    path = tmp_path / "g.db"
    con = sqlite3.connect(path)
    con.executescript((FIXTURES / "v3_small.sql").read_text(encoding="utf-8"))
    con.execute("UPDATE payments SET amount_paise = 7000 WHERE id = 1")                # audit still says 10000
    con.commit()
    notes = migrations.run_steps(con)
    assert con.execute("SELECT orig_amount_paise, orig_source FROM payments WHERE id = 1").fetchone() == \
        (7000, "migration_current")
    assert any("[1" in n for n in notes) and con.execute("SELECT count(*) FROM payment_adjustments").fetchone()[0] == 0
    con.close()


def test_migration_preserves_every_legacy_figure_and_marks_old_orders_legacy(tmp_path):
    path = tmp_path / "f.db"
    con = sqlite3.connect(path)
    con.executescript((FIXTURES / "v3_small.sql").read_text(encoding="utf-8"))
    before = migrations.legacy_totals(con)
    migrations.run_steps(con)
    assert migrations.legacy_totals(con) == before
    assert {r[0] for r in con.execute("SELECT status FROM jobs")} == {"legacy"}
    assert {r[0] for r in con.execute("SELECT purpose FROM payments")} == {"part"}
    con.close()


# ------------------------------------------------------------------ API
EST_API = {"pieces": 2, "height_in": 9, "width_in": 88, "thickness_mm": 3, "sell_per_kg": 200, "density": 8.2,
           "sheet_cost_per_kg": 86, "scrap_per_kg": 33, "loss_share": 0.3, "customer_name": "Test Customer A"}


def hdr(key):
    return {"Idempotency-Key": key}


def test_confirm_with_an_advance_over_the_api_replays_and_requires_a_key(api_owner):
    eid = api_owner.post("/api/estimates", json=EST_API).json()["id"]
    assert api_owner.post(f"/api/estimates/{eid}/confirm", json={}).status_code == 422          # key required
    body = {"advance": {"amount_rupees": 1000, "reference": "UTR55", "mode_id": 4}, "notes": "urgent"}
    a = api_owner.post(f"/api/estimates/{eid}/confirm", json=body, headers=hdr("c-1"))
    b = api_owner.post(f"/api/estimates/{eid}/confirm", json=body, headers=hdr("c-1"))           # lost reply, retried
    assert a.status_code == 201 and b.status_code == 201 and b.headers["Idempotency-Replayed"] == "true"
    assert a.json() == b.json()
    order = a.json()["order"]
    assert (order["lifecycle"], order["status"], order["amount_rupees"], order["advance_paise"]) == ("pending", "OPEN", 0, 100000)
    assert order["expected_amount_rupees"] > 0 and a.json()["payments"][0]["purpose"] == "advance"
    assert len(api_owner.get("/api/jobs", params={"lifecycle": "pending"}).json()["items"]) == 1
    assert len(api_owner.get("/api/payments").json()["items"]) == 1                              # one advance, not two
    again = api_owner.post(f"/api/estimates/{eid}/confirm", json=body, headers=hdr("c-2"))      # a fresh key, same estimate
    assert again.status_code == 409 and "already order" in again.json()["detail"]
    assert api_owner.get(f"/api/estimates/{eid}").json()["converted_order_no"] == order["order_no"]


def test_worker_can_run_the_lifecycle_but_not_cancel_discount_or_touch_credit(api_owner, api_asst):
    api_owner.put("/api/settings", json={"default_sheet_cost_per_kg": 70, "default_scrap_per_kg": 33})
    est = {k: v for k, v in EST_API.items() if k not in ("density", "sheet_cost_per_kg", "scrap_per_kg")}
    eid = api_asst.post("/api/estimates", json=est).json()["id"]
    order = api_asst.post(f"/api/estimates/{eid}/confirm", json={"advance": {"amount_rupees": 500}},
                          headers=hdr("w-1")).json()["order"]
    oid = order["id"]
    assert "estimate_snapshot" not in order and "margin" not in order and order["rates_configured" if False else "lifecycle"]
    assert api_asst.post(f"/api/jobs/{oid}/start").json()["lifecycle"] == "in_progress"
    assert api_asst.post(f"/api/jobs/{oid}/complete",
                         json={"final_weight_kg": 40, "bill_adjustment_rupees": -50, "bill_note": "x"}).status_code == 403
    done = api_asst.post(f"/api/jobs/{oid}/complete", json={"final_weight_kg": 40}).json()
    assert (done["lifecycle"], done["amount_rupees"], done["status"], done["due_paise"]) == ("completed", 8000, "DUE", 750000)
    assert api_asst.post(f"/api/jobs/{oid}/cancel", json={"reason": "x"}).status_code == 403
    cid = done["customer_id"]
    for url, body in ((f"/api/customers/{cid}/refunds", {"amount_rupees": 1, "reason": "x"}),
                      (f"/api/customers/{cid}/forfeitures", {"amount_rupees": 1, "reason": "x"})):
        assert api_asst.post(url, json=body, headers=hdr("w-2")).status_code == 403
    assert api_asst.get(f"/api/customers/{cid}/credit-moves").status_code == 403
    events = api_asst.get(f"/api/jobs/{oid}/events").json()["items"]
    assert [e["kind"] for e in events] == ["confirmed", "status", "status"]
    assert api_owner.get(f"/api/jobs/{oid}").json()["estimate_snapshot"]["inputs"]["pieces"] == "2"


def test_cancel_refund_and_forfeit_over_the_api(api_owner):
    eid = api_owner.post("/api/estimates", json=EST_API).json()["id"]
    order = api_owner.post(f"/api/estimates/{eid}/confirm", json={"advance": {"amount_rupees": 1500}},
                           headers=hdr("a-1")).json()["order"]
    cid = order["customer_id"]
    cancelled = api_owner.post(f"/api/jobs/{order['id']}/cancel", json={"reason": "withdrew"}).json()
    assert (cancelled["lifecycle"], cancelled["advance_to_credit_paise"]) == ("cancelled", 150000)
    assert api_owner.get(f"/api/customers/{cid}").json()["credit_paise"] == 150000
    r = api_owner.post(f"/api/customers/{cid}/refunds", json={"amount_rupees": 500, "reason": "UPI back", "mode_id": 4,
                                                              "reference": "UTR1", "origin_job_id": order["id"]},
                       headers=hdr("a-2"))
    assert r.status_code == 201 and r.json()["amount_paise"] == 50000 and r.json()["origin_job_id"] == order["id"]
    assert api_owner.post(f"/api/customers/{cid}/refunds", json={"amount_rupees": 5000, "reason": "x"},
                          headers=hdr("a-3")).status_code == 422                                   # more than held
    assert api_owner.post(f"/api/customers/{cid}/forfeitures", json={"amount_rupees": 100},
                          headers=hdr("a-4")).status_code == 422                                   # reason required
    f = api_owner.post(f"/api/customers/{cid}/forfeitures", json={"amount_rupees": 1000, "reason": "kept as fee"},
                       headers=hdr("a-5"))
    assert f.status_code == 201
    cust = api_owner.get(f"/api/customers/{cid}").json()
    assert (cust["credit_paise"], cust["refunded_paise"], cust["forfeited_paise"]) == (0, 50000, 100000)
    moves = api_owner.get(f"/api/customers/{cid}/credit-moves").json()
    assert [m["amount_paise"] for m in moves["refunds"]] == [50000] and [m["amount_paise"] for m in moves["forfeitures"]] == [100000]
    assert api_owner.post(f"/api/refunds/{r.json()['id']}/void", json={"reason": "typo"}).json()["voided"] is True
    assert api_owner.get(f"/api/customers/{cid}").json()["credit_paise"] == 50000
    hist = api_owner.get(f"/api/jobs/{order['id']}/history").json()["items"]
    assert "status" in [h["action"] for h in hist]
