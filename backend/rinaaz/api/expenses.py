"""Expenses. Entry and edit are open to every workshop user (CR-1); a worker never receives a total, a supplier or a
history. Totals, revision history, voiding and categories are owner capabilities (spec C.13)."""
from datetime import date, timedelta

from fastapi import APIRouter, HTTPException, Request

from rinaaz import expenses as ex
from rinaaz.api.deps import DB, ExpenseCategoryManager, ExpenseHistory, ExpenseVoider, ExpenseWriter, guarded
from rinaaz.api.idempotency import run_idempotent
from rinaaz.api.ledger_out import category_out, expense_out, mode_map, row_out, user_map
from rinaaz.api.payments import Limit, Offset
from rinaaz.api.schemas import VoidIn
from rinaaz.api.schemas_ledger import CategoryIn, CategoryPatch, ExpenseIn, ExpensePatch, ExpensePaymentIn
from rinaaz.api.serializers import utc

router = APIRouter()


def _owner(user) -> bool:
    return user.role == "owner"


def _no_supplier_for_worker(user, supplier_id_present: bool) -> None:
    if not _owner(user) and supplier_id_present:
        raise HTTPException(403, "owner only")


# ---------- categories ----------
@router.get("/expense-categories")
def categories(user: ExpenseWriter, s: DB):
    rows = ex.list_categories(s, owner=_owner(user))
    return {"items": [category_out(c, used if _owner(user) else None) for c, used in rows]}


@router.post("/expense-categories", status_code=201)
def add_category(body: CategoryIn, user: ExpenseCategoryManager, s: DB):
    return category_out(guarded(lambda: ex.add_category(s, user, body.name)), 0)


@router.patch("/expense-categories/{category_id}")
def edit_category(category_id: int, body: CategoryPatch, user: ExpenseCategoryManager, s: DB):
    return category_out(guarded(lambda: ex.update_category(s, user, category_id, **body.model_dump(exclude_unset=True))), 0)


# ---------- entries ----------
@router.get("/expenses")
def expenses(user: ExpenseWriter, s: DB, start: date | None = None, end: date | None = None,
             category_id: int | None = None, unpaid: bool = False, due_within_days: int | None = None, q: str = "",
             job_id: int | None = None, include_voided: bool = False, limit: Limit = 50, offset: Offset = 0):
    owner = _owner(user)
    res = guarded(lambda: ex.list_expenses(
        s, start=start, end=end, category_id=category_id, unpaid=unpaid, q=q, job_id=job_id,
        due_before=date.today() + timedelta(days=due_within_days) if due_within_days is not None else None,
        include_voided=include_voided and owner, limit=limit, offset=offset, totals=owner))
    users = user_map(s, [x for r in res["rows"] for x in (r.created_by, r.updated_by)])
    out = {"items": [expense_out(s, r, owner=owner, paid=res["paid"].get(r.id, 0), today=res["today"], users=users)
                     for r in res["rows"]], "total": res["total"]}
    if owner:
        out["totals"] = res["totals"]
    return out


@router.post("/expenses", status_code=201)
def add_expense(body: ExpenseIn, request: Request, user: ExpenseWriter, s: DB):
    _no_supplier_for_worker(user, body.supplier_id is not None)

    def run():
        values = body.model_dump(exclude={"paid"})
        values["expense_date"] = values["expense_date"] or date.today()
        e = guarded(lambda: ex.create_expense(s, user, paid=body.paid.model_dump() if body.paid else None, **values))
        return {**expense_out(s, e, owner=_owner(user), paid=e.amount_paise if body.paid else 0),
                "warnings": ex.warnings_for(e.description)}
    return run_idempotent(request, s, user, body, run, required=True)


@router.get("/expenses/payroll-lookalikes")
def payroll_lookalikes(user: ExpenseHistory, s: DB):
    """Owner report (S7): entries whose description looks like salary, wage, bonus, incentive or advance."""
    rows = ex.payroll_lookalikes(s)
    cats = None
    return {"items": [expense_out(s, r, owner=True, categories=cats) for r in rows], "total": len(rows)}


@router.get("/expenses/{expense_id}")
def expense_detail(expense_id: int, user: ExpenseWriter, s: DB):
    d = guarded(lambda: ex.detail(s, expense_id, owner=_owner(user)))
    e, modes = d["expense"], mode_map(s)
    out = {**expense_out(s, e, owner=_owner(user), paid=d["paid"]),
           "payments": [row_out(p, modes, "paid_on") for p in d["payments"]]}
    if _owner(user):
        names = user_map(s, [r.edited_by for r in d["revisions"]])
        out["revisions"] = [{"revision_no": r.revision_no, "before": r.before, "after": r.after, "reason": r.reason,
                             "edited_by": names.get(r.edited_by), "edited_at": utc(r.edited_at)} for r in d["revisions"]]
    return out


@router.patch("/expenses/{expense_id}")
def edit_expense(expense_id: int, body: ExpensePatch, user: ExpenseWriter, s: DB):
    values = body.model_dump(exclude_unset=True)
    reason = values.pop("reason", None)
    _no_supplier_for_worker(user, "supplier_id" in values)
    e = guarded(lambda: ex.update_expense(s, user, expense_id, values, reason))
    paid = ex._paid(s, [e.id]).get(e.id, 0)
    return {**expense_out(s, e, owner=_owner(user), paid=paid), "warnings": ex.warnings_for(e.description)}


@router.post("/expenses/{expense_id}/payments", status_code=201)
def pay_expense(expense_id: int, body: ExpensePaymentIn, request: Request, user: ExpenseWriter, s: DB):
    return run_idempotent(request, s, user, body, lambda: row_out(guarded(lambda: ex.add_payment(
        s, user, expense_id, paid_on=body.paid_on or date.today(), amount_rupees=body.amount_rupees,
        mode_id=body.mode_id, reference=body.reference)), mode_map(s), "paid_on"), required=True)


@router.post("/expenses/{expense_id}/void")
def void_expense(expense_id: int, body: VoidIn, user: ExpenseVoider, s: DB):
    e = guarded(lambda: ex.void_expense(s, user, expense_id, body.reason))
    return expense_out(s, e, owner=True, paid=ex._paid(s, [e.id]).get(e.id, 0))


@router.post("/expenses/{expense_id}/restore")
def restore_expense(expense_id: int, user: ExpenseVoider, s: DB):
    """Undo a mistaken void (owner)."""
    e = guarded(lambda: ex.restore_expense(s, user, expense_id))
    return expense_out(s, e, owner=True, paid=ex._paid(s, [e.id]).get(e.id, 0))


@router.post("/expense-payments/{payment_id}/void")
def void_expense_payment(payment_id: int, body: VoidIn, user: ExpenseVoider, s: DB):
    return row_out(guarded(lambda: ex.void_payment(s, user, payment_id, body.reason)), mode_map(s), "paid_on")
