"""Workers, the salary ledger and owner drawings (owner only)."""
from datetime import date

from fastapi import APIRouter, Request

from rinaaz import drawings as dr
from rinaaz import workers as wk
from rinaaz.api.deps import DB, DrawingManager, SalaryManager, WorkerManager, guarded
from rinaaz.api.idempotency import run_idempotent
from rinaaz.api.ledger_out import mode_map, period_out, row_out, worker_out
from rinaaz.api.payments import Limit, Offset
from rinaaz.api.schemas import VoidIn
from rinaaz.api.schemas_ledger import (AdjustIn, DrawingIn, GenerateIn, PaymentIn, RecoveryIn, SalaryIn, WorkerIn,
                                       WorkerPatch)
from rinaaz.api.serializers import utc

router = APIRouter()


def _worker_detail(s, d: dict) -> dict:
    modes, figs = mode_map(s), d["figures"]
    return {**worker_out(d["worker"], advance_outstanding_paise=d["advance_outstanding_paise"]),
            "salary_history": [{"effective_from": h.effective_from, "monthly_paise": h.monthly_paise,
                                "set_at": utc(h.set_at)} for h in d["history"]],
            "periods": [period_out(p, figs[p.id]) for p in d["periods"]],
            "advances": [row_out(a, modes, "given_on") for a in d["advances"]]}


# ---------- workers ----------
@router.get("/workers")
def workers(user: WorkerManager, s: DB, include_inactive: bool = False):
    rows = wk.list_workers(s, include_inactive)
    return {"items": [worker_out(r["worker"], monthly_paise=r["monthly_paise"],
                                 advance_outstanding_paise=r["advance_outstanding_paise"],
                                 salary_outstanding_paise=r["salary_outstanding_paise"]) for r in rows],
            "total": len(rows)}


@router.post("/workers", status_code=201)
def add_worker(body: WorkerIn, user: WorkerManager, s: DB):
    return worker_out(guarded(lambda: wk.add_worker(s, user, name=body.name, joined_on=body.joined_on,
                                                    monthly_salary_rupees=body.monthly_salary_rupees, phone=body.phone)))


@router.get("/workers/{worker_id}")
def worker_detail(worker_id: int, user: WorkerManager, s: DB):
    return _worker_detail(s, guarded(lambda: wk.detail(s, worker_id)))


@router.patch("/workers/{worker_id}")
def edit_worker(worker_id: int, body: WorkerPatch, user: WorkerManager, s: DB):
    return worker_out(guarded(lambda: wk.update_worker(s, user, worker_id, **body.model_dump(exclude_unset=True))))


@router.post("/workers/{worker_id}/salary", status_code=201)
def set_salary(worker_id: int, body: SalaryIn, user: SalaryManager, s: DB):
    h = guarded(lambda: wk.set_salary(s, user, worker_id, effective_from=body.effective_from,
                                      monthly_salary_rupees=body.monthly_salary_rupees))
    return {"effective_from": h.effective_from, "monthly_paise": h.monthly_paise}


@router.post("/workers/{worker_id}/advances", status_code=201)
def give_advance(worker_id: int, body: PaymentIn, request: Request, user: SalaryManager, s: DB):
    return run_idempotent(request, s, user, body, lambda: row_out(guarded(lambda: wk.add_advance(
        s, user, worker_id, given_on=body.paid_on or date.today(), amount_rupees=body.amount_rupees,
        mode_id=body.mode_id, reference=body.reference, note=body.note)), mode_map(s), "given_on"), required=True)


@router.post("/worker-advances/{advance_id}/void")
def void_worker_advance(advance_id: int, body: VoidIn, user: SalaryManager, s: DB):
    return row_out(guarded(lambda: wk.void_advance(s, user, advance_id, body.reason)), mode_map(s), "given_on")


# ---------- salary periods ----------
@router.post("/salary-periods/generate")
def generate(body: GenerateIn, user: SalaryManager, s: DB):
    res = guarded(lambda: wk.generate_period(s, user, body.period))
    figs = wk.period_figures(s, res["created"])
    names = {w["worker"].id: w["worker"].name for w in wk.list_workers(s, True)}
    return {"created": [period_out(p, figs[p.id], names.get(p.worker_id)) for p in res["created"]],
            "existing": res["existing"], "skipped": res["skipped"]}


@router.get("/salary-periods")
def periods(period: str, user: SalaryManager, s: DB):
    rows = guarded(lambda: wk.list_periods(s, period))
    return {"items": [period_out(r["period"], r["figures"], r["worker_name"]) for r in rows], "total": len(rows)}


@router.get("/salary-periods/{period_id}")
def period_detail(period_id: int, user: SalaryManager, s: DB):
    d = guarded(lambda: wk.period_detail(s, period_id))
    modes = mode_map(s)
    return {**period_out(d["period"], d["figures"], d["worker"].name),
            "advance_outstanding_paise": d["advance_outstanding_paise"],
            "adjustments": [{"id": a.id, "kind": a.kind, "amount_paise": a.amount_paise, "reason": a.reason,
                             "voided": a.voided_at is not None, "void_reason": a.void_reason,
                             "created_at": utc(a.created_at)} for a in d["adjustments"]],
            "recoveries": [row_out(r, modes, "created_at") for r in d["recoveries"]],
            "payments": [row_out(p, modes, "paid_on") for p in d["payments"]]}


@router.post("/salary-periods/{period_id}/delete")
def delete_period(period_id: int, body: VoidIn, user: SalaryManager, s: DB):
    """Remove a salary month generated by mistake: only while nothing was recorded in it."""
    guarded(lambda: wk.remove_empty_period(s, user, period_id, body.reason))
    return {"id": period_id, "deleted": True}


@router.post("/salary-periods/{period_id}/close")
def close(period_id: int, user: SalaryManager, s: DB):
    p = guarded(lambda: wk.close_period(s, user, period_id))
    return period_out(p, wk.period_figures(s, [p])[p.id])


@router.post("/salary-periods/{period_id}/adjustments", status_code=201)
def adjust(period_id: int, body: AdjustIn, request: Request, user: SalaryManager, s: DB):
    def run():
        a = guarded(lambda: wk.add_adjustment(s, user, period_id, kind=body.kind, amount_rupees=body.amount_rupees,
                                              reason=body.reason))
        return {"id": a.id, "kind": a.kind, "amount_paise": a.amount_paise, "reason": a.reason}
    return run_idempotent(request, s, user, body, run)


@router.post("/salary-adjustments/{adjustment_id}/void")
def void_adjustment(adjustment_id: int, body: VoidIn, user: SalaryManager, s: DB):
    a = guarded(lambda: wk.void_adjustment(s, user, adjustment_id, body.reason))
    return {"id": a.id, "voided": True}


@router.post("/salary-periods/{period_id}/recoveries", status_code=201)
def recover(period_id: int, body: RecoveryIn, request: Request, user: SalaryManager, s: DB):
    return run_idempotent(request, s, user, body, lambda: row_out(guarded(lambda: wk.recover_advance(
        s, user, period_id, amount_rupees=body.amount_rupees, note=body.note)), mode_map(s), "created_at"))


@router.post("/advance-recoveries/{recovery_id}/void")
def void_recovery(recovery_id: int, body: VoidIn, user: SalaryManager, s: DB):
    return row_out(guarded(lambda: wk.void_recovery(s, user, recovery_id, body.reason)), mode_map(s), "created_at")


@router.post("/salary-periods/{period_id}/payments", status_code=201)
def pay(period_id: int, body: PaymentIn, request: Request, user: SalaryManager, s: DB):
    return run_idempotent(request, s, user, body, lambda: row_out(guarded(lambda: wk.pay_salary(
        s, user, period_id, paid_on=body.paid_on or date.today(), amount_rupees=body.amount_rupees,
        mode_id=body.mode_id, reference=body.reference)), mode_map(s), "paid_on"), required=True)


@router.post("/salary-payments/{payment_id}/void")
def void_salary_payment(payment_id: int, body: VoidIn, user: SalaryManager, s: DB):
    return row_out(guarded(lambda: wk.void_payment(s, user, payment_id, body.reason)), mode_map(s), "paid_on")


# ---------- owner drawings ----------
@router.get("/drawings")
def drawings(user: DrawingManager, s: DB, start: date | None = None, end: date | None = None,
             include_voided: bool = False, limit: Limit = 50, offset: Offset = 0):
    res = dr.list_drawings(s, start=start, end=end, include_voided=include_voided, limit=limit, offset=offset)
    modes = mode_map(s)
    return {"items": [row_out(r, modes, "drawn_on") for r in res["rows"]], "total": res["total"],
            "total_paise": res["total_paise"]}


@router.post("/drawings", status_code=201)
def add_drawing(body: DrawingIn, request: Request, user: DrawingManager, s: DB):
    return run_idempotent(request, s, user, body, lambda: row_out(guarded(lambda: dr.add_drawing(
        s, user, drawn_on=body.drawn_on or date.today(), amount_rupees=body.amount_rupees, mode_id=body.mode_id,
        note=body.note)), mode_map(s), "drawn_on"), required=True)


@router.post("/drawings/{drawing_id}/void")
def void_drawing(drawing_id: int, body: VoidIn, user: DrawingManager, s: DB):
    return row_out(guarded(lambda: dr.void_drawing(s, user, drawing_id, body.reason)), mode_map(s), "drawn_on")
