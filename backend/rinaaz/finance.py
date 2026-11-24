"""Finance engine (spec D.1-D.9): the operating profit statement, the cash flow statement with its bridge from operating
profit, and the balances. Owner only. A MANAGEMENT figure, not audited accounts: no tax, depreciation or provisions.

Every money flow is counted in exactly ONE place and every statement is derived from the same flows, so they reconcile by
construction:  net cash = operating profit + the balance changes of the bridge (each line is a flow of the period), and the
bridge ends with `unreconciled_paise`, which is 0 unless the data has a gap (the tests prove 0 on every scenario).
Periods are half-open [start, end). Voided rows never existed.

Material cost is recognised when its order is: a completed order at its order date (the completion date), a cancelled or
deleted order at its cancel / delete date. Until then the material issued to it is work in progress (an asset). Flows that
arrive after recognition (an offcut recorded late, a weighing) reach the statement on their own date: a recognised figure
is never restated."""
from datetime import date, datetime, time
from decimal import Decimal

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from rinaaz.inventory import half_up
from rinaaz.models import (AdvanceRecovery, CreditForfeiture, CustomerRefund, Expense, ExpenseCategory, ExpensePayment,
                           Job, JobMaterialCloseout, OffcutRecord, OffcutValuationEvent, OwnerDrawing, Payment, Purchase,
                           PurchaseLine, SalaryAdjustment, SalaryPayment, SalaryPeriod, ScrapSale, StockMovement, SupplierAdvance,
                           SupplierAdvanceAllocation, SupplierPayment, WorkerAdvance)

JOB_FLOW_TYPES = ("issue", "return_unused", "offcut_in")
ADJUST_TYPES = ("adjust_plus", "adjust_minus", "count_correction")
NOTES = ["A management figure, not audited accounts: no tax, depreciation or provisions.",
         "Bill rounding (half-up to the rupee) and the profit basis are still awaiting the owner's confirmation (P-1, P-2)."]


def _midnight(d: date) -> datetime:
    return datetime.combine(d, time.min)


def _sum(s: Session, expr, *where) -> int:
    return int(s.scalar(select(func.coalesce(func.sum(expr), 0)).where(*where)) or 0)


def _in(col, lo: date, hi: date):
    return (col >= lo) & (col < hi)


def _in_dt(col, lo: date, hi: date):
    return (col >= _midnight(lo)) & (col < _midnight(hi))


def _day(moment) -> date | None:
    return None if moment is None else (moment.date() if isinstance(moment, datetime) else moment)


# ---------------------------------------------------------------- material flows per job (the work-in-progress model)
def _job_flows(s: Session) -> tuple[dict[int, list[tuple[date, int]]], dict[int, Job]]:
    """{job_id: [(date, cost paise flowing INTO the job's material cost)]}: sheets issued (+), returned (-), and the value of
    offcuts recorded or weighed (-). The sum up to a date is the material cost the job has absorbed by then."""
    flows: dict[int, list[tuple[date, int]]] = {}
    for jid, moved, t, total in s.execute(select(StockMovement.ref_job_id, StockMovement.moved_on, StockMovement.type,
                                                 StockMovement.total_cost_paise).where(
            StockMovement.ref_job_id.is_not(None), StockMovement.type.in_(JOB_FLOW_TYPES), StockMovement.total_cost_paise.is_not(None))):
        flows.setdefault(jid, []).append((moved, -int(total)))
    owners = {oid: jid for oid, jid in s.execute(select(OffcutRecord.id, OffcutRecord.origin_job_id))}
    for oid, at, delta in s.execute(select(OffcutValuationEvent.offcut_id, OffcutValuationEvent.at, OffcutValuationEvent.delta_paise)):
        flows.setdefault(owners[oid], []).append((_day(at), -int(delta)))
    jobs = {j.id: j for j in s.scalars(select(Job).where(Job.id.in_(list(flows) or [0])))}
    return flows, jobs


def _recognised_on(job: Job) -> tuple[date | None, str]:
    """(date material cost is recognised, 'completed' | 'cancelled'), or (None, ...) while the order is still open."""
    if job.deleted_at is not None:
        return _day(job.deleted_at), "cancelled"
    if job.status == "cancelled":
        return _day(job.cancelled_at), "cancelled"
    if job.status in ("legacy", "completed"):
        return job.order_date, "completed"
    return None, "open"


def _absorbed(flows: list[tuple[date, int]], before: date) -> int:
    return sum(v for d, v in flows if d < before)


def material_model(s: Session, lo: date, hi: date) -> dict:
    """Recognised material cost of the period (completed vs cancelled), and work in progress at lo and hi."""
    flows, jobs = _job_flows(s)
    done = lost = wip_lo = wip_hi = 0
    for jid, fl in flows.items():
        job = jobs.get(jid)
        if job is None:
            continue
        rec, kind = _recognised_on(job)
        for t, is_hi in ((lo, False), (hi, True)):
            value = _absorbed(fl, t)
            recognised = rec is not None and rec < t
            if recognised:
                if is_hi:
                    done += value if kind == "completed" else 0
                    lost += value if kind == "cancelled" else 0
                else:
                    done -= value if kind == "completed" else 0
                    lost -= value if kind == "cancelled" else 0
            elif is_hi:
                wip_hi += value
            else:
                wip_lo += value
    return {"completed": done, "cancelled": lost, "wip_start": wip_lo, "wip_end": wip_hi, "job_ids": set(flows)}


# ---------------------------------------------------------------- the operating profit statement
def statement(s: Session, start: date, end: date) -> dict:
    mm = material_model(s, start, end)
    flows_jobs = mm["job_ids"]
    revenue = _sum(s, Job.amount_paise, Job.deleted_at.is_(None), _in(Job.order_date, start, end))
    # orders billed in the period that never had material issued: their stored rate-based estimate stands in (flagged)
    est = Decimal(0)
    for sheet_cost, jid in s.execute(select(Job.sheet_cost, Job.id).where(
            Job.deleted_at.is_(None), Job.kind == "cut", Job.status.in_(("legacy", "completed")), _in(Job.order_date, start, end),
            Job.sheet_cost.is_not(None))):
        if jid not in flows_jobs:
            est += sheet_cost
    estimated = half_up(est * 100)
    direct_exp = _sum(s, Expense.amount_paise, Expense.voided_at.is_(None), Expense.job_id.is_not(None), _in(Expense.expense_date, start, end))
    dmg_job = -_sum(s, StockMovement.total_cost_paise, StockMovement.type == "damage_job", _in(StockMovement.moved_on, start, end))
    material = mm["completed"] + estimated
    gross = revenue - material - direct_exp - dmg_job
    scrap_rev = _sum(s, ScrapSale.amount_paise, ScrapSale.voided_at.is_(None), _in(ScrapSale.sold_on, start, end))
    other_income = _sum(s, CreditForfeiture.amount_paise, CreditForfeiture.voided_at.is_(None), _in(CreditForfeiture.decided_on, start, end))

    salaries = bonuses = 0
    for p in s.scalars(select(SalaryPeriod)):
        first = date(int(p.period[:4]), int(p.period[5:7]), 1)
        if start <= first < end:
            adj = {k: v for k, v in s.execute(select(SalaryAdjustment.kind, func.coalesce(func.sum(SalaryAdjustment.amount_paise), 0))
                                              .where(SalaryAdjustment.period_id == p.id, SalaryAdjustment.voided_at.is_(None))
                                              .group_by(SalaryAdjustment.kind))}
            salaries += p.base_paise - int(adj.get("deduction", 0))
            bonuses += int(adj.get("bonus", 0)) + int(adj.get("incentive", 0))
    by_cat = [(name, int(total)) for name, total in s.execute(
        select(ExpenseCategory.name, func.sum(Expense.amount_paise)).join(Expense, Expense.category_id == ExpenseCategory.id)
        .where(Expense.voided_at.is_(None), Expense.job_id.is_(None), _in(Expense.expense_date, start, end))
        .group_by(ExpenseCategory.id).order_by(ExpenseCategory.sort))]
    dmg_general = -_sum(s, StockMovement.total_cost_paise, StockMovement.type == "damage_general", _in(StockMovement.moved_on, start, end))
    loss = mm["cancelled"]
    adjustments = -_sum(s, StockMovement.total_cost_paise, StockMovement.type.in_(ADJUST_TYPES), StockMovement.ref_shortage_id.is_(None),
                        _in(StockMovement.moved_on, start, end))
    reclass = -_sum(s, StockMovement.total_cost_paise, StockMovement.type.in_(("reclass_out", "reclass_in")), _in(StockMovement.moved_on, start, end))
    opex = salaries + bonuses + sum(v for _, v in by_cat) + dmg_general + loss + adjustments + reclass
    profit = gross + scrap_rev + other_income - opex
    drawings = _sum(s, OwnerDrawing.amount_paise, OwnerDrawing.voided_at.is_(None), _in(OwnerDrawing.drawn_on, start, end))

    reasons = _provisional_reasons(s, start, end, estimated)
    return {"start": start, "end": end, "revenue_paise": revenue, "material_cost_paise": material, "material_estimated_paise": estimated,
            "direct_job_costs_paise": direct_exp + dmg_job, "direct_expenses_paise": direct_exp, "direct_damage_paise": dmg_job,
            "gross_profit_paise": gross, "scrap_revenue_paise": scrap_rev, "other_income_paise": other_income,
            "operating_expenses": {"salaries_paise": salaries, "bonuses_paise": bonuses,
                                   "categories": [{"name": n, "amount_paise": v} for n, v in by_cat],
                                   "general_damage_paise": dmg_general, "loss_on_cancelled_jobs_paise": loss,
                                   "stock_adjustments_paise": adjustments, "reclassification_paise": reclass, "total_paise": opex},
            "operating_profit_paise": profit, "owner_drawings_paise": drawings, "retained_paise": profit - drawings,
            "provisional": bool(reasons), "provisional_reasons": reasons, "notes": NOTES}


def _provisional_reasons(s: Session, start: date, end: date, estimated: int) -> list[str]:
    reasons = []
    if estimated:
        reasons.append("material cost of some orders is the rate-based estimate (no material was issued to them)")
    flows, jobs = _job_flows(s)
    closeouts = {c.job_id: c for c in s.scalars(select(JobMaterialCloseout))}
    unclosed = provisional = 0
    for jid in flows:
        job = jobs.get(jid)
        rec = _recognised_on(job)[0] if job else None
        if rec is None or not (start <= rec < end):
            continue
        co = closeouts.get(jid)
        if co is None:
            unclosed += 1
        elif co.status == "provisional":
            provisional += 1
    if unclosed:
        reasons.append(f"{unclosed} order(s) used material but were never closed out (cost is what was issued)")
    if provisional:
        reasons.append(f"{provisional} order(s) have a provisional closeout (open shortage, unweighed offcut or unpriced stock)")
    return reasons


# ---------------------------------------------------------------- cash flow and the bridge
def cash_flow(s: Session, start: date, end: date) -> dict:
    rng = lambda col: _in(col, start, end)                                                    # noqa: E731
    collections = _sum(s, Payment.amount_paise, Payment.voided_at.is_(None), rng(Payment.paid_on))
    scrap_sales = _sum(s, ScrapSale.amount_paise, ScrapSale.voided_at.is_(None), rng(ScrapSale.sold_on))
    supplier_pay = _sum(s, SupplierPayment.amount_paise, SupplierPayment.voided_at.is_(None), rng(SupplierPayment.paid_on))
    supplier_adv = _sum(s, SupplierAdvance.amount_paise, SupplierAdvance.voided_at.is_(None), rng(SupplierAdvance.paid_on))
    exp_pay = lambda *w: _sum(s, ExpensePayment.amount_paise, ExpensePayment.voided_at.is_(None), rng(ExpensePayment.paid_on), *w)  # noqa: E731
    direct_paid = _sum(s, ExpensePayment.amount_paise, ExpensePayment.voided_at.is_(None), rng(ExpensePayment.paid_on),
                       ExpensePayment.expense_id.in_(select(Expense.id).where(Expense.job_id.is_not(None))))
    other_paid = exp_pay() - direct_paid
    salary_paid = _sum(s, SalaryPayment.amount_paise, SalaryPayment.voided_at.is_(None), rng(SalaryPayment.paid_on))
    worker_adv = _sum(s, WorkerAdvance.amount_paise, WorkerAdvance.voided_at.is_(None), rng(WorkerAdvance.given_on))
    refunds = _sum(s, CustomerRefund.amount_paise, CustomerRefund.voided_at.is_(None), rng(CustomerRefund.refunded_on))
    drawings = _sum(s, OwnerDrawing.amount_paise, OwnerDrawing.voided_at.is_(None), rng(OwnerDrawing.drawn_on))
    total_in = collections + scrap_sales
    out = {"supplier_payments_paise": supplier_pay, "supplier_advances_paise": supplier_adv, "direct_job_costs_paise": direct_paid,
           "operating_expenses_paise": other_paid, "salary_payments_paise": salary_paid, "worker_advances_paise": worker_adv,
           "customer_refunds_paise": refunds, "owner_drawings_paise": drawings}
    total_out = sum(out.values())
    net = total_in - total_out
    bridge = _bridge(s, start, end, statement(s, start, end))
    bridge["net_cash_paise"] = net
    bridge["unreconciled_paise"] = net - bridge["total_paise"]
    return {"start": start, "end": end, "in": {"customer_collections_paise": collections, "scrap_sales_paise": scrap_sales,
                                                "total_paise": total_in},
            "out": {**out, "total_paise": total_out}, "net_paise": net, "bridge": bridge}


def _bridge(s: Session, start: date, end: date, st: dict) -> dict:
    rng = lambda col: _in(col, start, end)                                                    # noqa: E731
    billed = st["revenue_paise"]
    collected = _sum(s, Payment.amount_paise, Payment.voided_at.is_(None), rng(Payment.paid_on))
    refunds = _sum(s, CustomerRefund.amount_paise, CustomerRefund.voided_at.is_(None), rng(CustomerRefund.refunded_on))
    forfeits = st["other_income_paise"]
    d_customers = billed - collected + refunds + forfeits           # customers owe us more (or hold less of our money)
    moves = lambda *w: _sum(s, StockMovement.total_cost_paise, rng(StockMovement.moved_on), *w)    # noqa: E731
    events = _sum(s, OffcutValuationEvent.delta_paise, _in_dt(OffcutValuationEvent.at, start, end))
    d_inventory = moves() + events
    mm = material_model(s, start, end)
    d_wip = mm["wip_end"] - mm["wip_start"]
    bills = _sum(s, Purchase.bill_total_paise, Purchase.voided_at.is_(None), rng(Purchase.purchase_date))
    stock_in = moves(StockMovement.type.in_(("purchase", "purchase_reversal")))
    sup_pay = _sum(s, SupplierPayment.amount_paise, SupplierPayment.voided_at.is_(None), rng(SupplierPayment.paid_on))
    alloc = _sum(s, SupplierAdvanceAllocation.amount_paise, SupplierAdvanceAllocation.voided_at.is_(None), rng(SupplierAdvanceAllocation.allocated_on))
    adv = _sum(s, SupplierAdvance.amount_paise, SupplierAdvance.voided_at.is_(None), rng(SupplierAdvance.paid_on))
    d_payable = bills - sup_pay - alloc
    d_sup_adv = adv - alloc
    d_unitemised = bills - stock_in                                 # bills with no stock yet (or stock dated in another period)
    ops = st["operating_expenses"]
    salary_cost = ops["salaries_paise"] + ops["bonuses_paise"]
    recoveries = _sum(s, AdvanceRecovery.amount_paise, AdvanceRecovery.voided_at.is_(None), _in_dt(AdvanceRecovery.created_at, start, end))
    salary_paid = _sum(s, SalaryPayment.amount_paise, SalaryPayment.voided_at.is_(None), rng(SalaryPayment.paid_on))
    worker_adv = _sum(s, WorkerAdvance.amount_paise, WorkerAdvance.voided_at.is_(None), rng(WorkerAdvance.given_on))
    d_salary_payable = salary_cost - recoveries - salary_paid
    d_worker_adv = worker_adv - recoveries
    exp_total = _sum(s, Expense.amount_paise, Expense.voided_at.is_(None), rng(Expense.expense_date))
    exp_paid = _sum(s, ExpensePayment.amount_paise, ExpensePayment.voided_at.is_(None), rng(ExpensePayment.paid_on))
    d_unpaid_exp = exp_total - exp_paid
    opening = moves(StockMovement.type == "opening")
    found = moves(StockMovement.ref_shortage_id.is_not(None), StockMovement.type.in_(("adjust_plus", "adjust_minus")))
    items = [
        ("Increase in customer receivables (net of money customers hold)", -d_customers),
        ("Increase in stock value (sheets and offcuts)", -d_inventory),
        ("Increase in material issued to unfinished orders", -d_wip),
        ("Increase in supplier payable", d_payable),
        ("Supplier bills not yet matched by stock lines (timing)", -d_unitemised),
        ("Increase in supplier advances (asset)", -d_sup_adv),
        ("Increase in salary payable", d_salary_payable),
        ("Increase in worker advances receivable", -d_worker_adv),
        ("Increase in unpaid expenses", d_unpaid_exp),
        ("Opening stock brought in (no cash)", opening),
        ("Stock valued by the owner after a shortage (no cash)", found),
        ("Estimated material cost of orders with no material recorded (no purchase recorded)", st["material_estimated_paise"]),
        ("Owner drawings", -st["owner_drawings_paise"]),
    ]
    return {"operating_profit_paise": st["operating_profit_paise"], "items": [{"label": l, "amount_paise": v} for l, v in items],
            "total_paise": st["operating_profit_paise"] + sum(v for _, v in items)}


# ---------------------------------------------------------------- balances (as recorded today)
def balances(s: Session) -> dict:
    from rinaaz import payments as pay
    from rinaaz import suppliers as sp
    from rinaaz import inventory as inv
    from rinaaz import workers as wk
    from rinaaz.models import InventoryItem, SupplierAdvance as SA, Worker
    dues = pay.dues(s, limit=1)
    live_bills = list(s.scalars(select(Purchase).where(Purchase.voided_at.is_(None))))
    figs = sp.bill_figures(s, live_bills)
    payable = sum(f["outstanding_paise"] for f in figs.values())
    overdue = sum(f["outstanding_paise"] for f in figs.values() if f["overdue"])
    adv_left = sum(sp.advance_remaining(s, a) for a in s.scalars(select(SA).where(SA.voided_at.is_(None))))
    stocks = inv.stock_of(s, [i for (i,) in s.execute(select(InventoryItem.id))])
    periods = list(s.scalars(select(SalaryPeriod)))
    salary_due = sum(f["outstanding_paise"] for f in wk.period_figures(s, periods).values())
    worker_adv = sum(wk.advance_outstanding(s, w) for (w,) in s.execute(select(Worker.id)))
    unpaid_exp = _sum(s, Expense.amount_paise, Expense.voided_at.is_(None)) - _sum(s, ExpensePayment.amount_paise, ExpensePayment.voided_at.is_(None))
    mm = material_model(s, date(2000, 1, 1), date(2100, 1, 1))
    return {"customer_dues_paise": dues["total_outstanding_paise"], "customer_credit_paise": dues["total_credit_paise"],
            "supplier_payable_paise": payable, "supplier_overdue_paise": overdue, "supplier_advances_paise": adv_left,
            "salary_payable_paise": salary_due, "worker_advances_paise": worker_adv, "unpaid_expenses_paise": unpaid_exp,
            "stock_value_paise": sum(x.value for x in stocks.values()), "stock_unpriced_units": sum(x.unpriced_qty for x in stocks.values()),
            "work_in_progress_paise": mm["wip_end"]}
