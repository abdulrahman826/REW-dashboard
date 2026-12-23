"""Suppliers, bills, payments, advances (owner only: supplier data is never shown to workers)."""
from datetime import date

from fastapi import APIRouter, Request
from sqlalchemy import select

from rinaaz import suppliers as sp
from rinaaz.api.deps import DB, SupplierManager, guarded
from rinaaz.api.idempotency import run_idempotent
from rinaaz.api.ledger_out import bill_out, mode_map, row_out, supplier_out
from rinaaz.api.payments import Limit, Offset
from rinaaz.api.schemas import VoidIn
from rinaaz.api.schemas_ledger import AllocateIn, BillIn, PaymentIn, SupplierIn, SupplierPatch
from rinaaz.models import Purchase, Supplier

router = APIRouter()


def _account_out(s, acc: dict) -> dict:
    modes = mode_map(s)
    sup, figs = acc["supplier"], acc["figures"]
    bills = {b.id: b for b in acc["bills"]}
    return {
        **supplier_out(sup, {k: acc[k] for k in ("outstanding_paise", "overdue_paise", "bills_open",
                                                  "advance_remaining_paise", "net_paise")}),
        "bills": [{**bill_out(b, figs[b.id]), "has_lines": b.id in acc["with_lines"]} for b in acc["bills"]],
        "payments": [row_out(p, modes, "paid_on", purchase_id=p.purchase_id, invoice_no=bills[p.purchase_id].invoice_no)
                     for p in acc["payments"]],
        "advances": [row_out(a, modes, "paid_on", remaining_paise=acc["remaining"][a.id]) for a in acc["advances"]],
        "allocations": [row_out(x, modes, "allocated_on", advance_id=x.advance_id, purchase_id=x.purchase_id)
                        for x in acc["allocations"]],
    }


@router.get("/suppliers")
def suppliers(user: SupplierManager, s: DB, q: str = "", include_inactive: bool = False):
    rows = sp.list_suppliers(s, q=q, include_inactive=include_inactive)
    return {"items": [supplier_out(r["supplier"], {k: v for k, v in r.items() if k != "supplier"}) for r in rows],
            "total": len(rows)}


@router.post("/suppliers", status_code=201)
def add_supplier(body: SupplierIn, user: SupplierManager, s: DB):
    return supplier_out(guarded(lambda: sp.save_supplier(s, user, **body.model_dump())))


@router.get("/suppliers/{supplier_id}")
def supplier_account(supplier_id: int, user: SupplierManager, s: DB):
    return _account_out(s, guarded(lambda: sp.account(s, supplier_id)))


@router.patch("/suppliers/{supplier_id}")
def edit_supplier(supplier_id: int, body: SupplierPatch, user: SupplierManager, s: DB):
    return supplier_out(guarded(lambda: sp.update_supplier(s, user, supplier_id, **body.model_dump(exclude_unset=True))))


# ---------- bills ----------
@router.get("/purchases")
def bills(user: SupplierManager, s: DB, supplier_id: int | None = None, open_only: bool = False,
          include_voided: bool = False, limit: Limit = 50, offset: Offset = 0):
    q = select(Purchase).order_by(Purchase.purchase_date.desc(), Purchase.id.desc())
    if supplier_id is not None:
        q = q.where(Purchase.supplier_id == supplier_id)
    if not include_voided:
        q = q.where(Purchase.voided_at.is_(None))
    rows = list(s.scalars(q))
    figs = sp.bill_figures(s, rows)
    if open_only:
        rows = [b for b in rows if figs[b.id]["outstanding_paise"] > 0]
    names = {x.id: x.name for x in s.scalars(select(Supplier))}
    page = rows[offset:offset + limit]
    return {"items": [bill_out(b, figs[b.id], names.get(b.supplier_id)) for b in page], "total": len(rows)}


@router.post("/purchases", status_code=201)
def add_bill(body: BillIn, request: Request, user: SupplierManager, s: DB):
    def run():
        b = guarded(lambda: sp.add_bill(s, user, **body.model_dump()))
        return bill_out(b, sp.bill_figures(s, [b])[b.id])
    return run_idempotent(request, s, user, body, run, required=True)


@router.post("/purchases/{purchase_id}/void")
def void_bill(purchase_id: int, body: VoidIn, user: SupplierManager, s: DB):
    b = guarded(lambda: sp.void_bill(s, user, purchase_id, body.reason))
    return bill_out(b, sp.bill_figures(s, [b])[b.id])


@router.post("/purchases/{purchase_id}/payments", status_code=201)
def pay_bill(purchase_id: int, body: PaymentIn, request: Request, user: SupplierManager, s: DB):
    return run_idempotent(request, s, user, body, lambda: row_out(guarded(lambda: sp.add_payment(
        s, user, purchase_id=purchase_id, paid_on=body.paid_on or date.today(), amount_rupees=body.amount_rupees,
        mode_id=body.mode_id, reference=body.reference, note=body.note)), mode_map(s), "paid_on"), required=True)


@router.post("/supplier-payments/{payment_id}/void")
def void_payment(payment_id: int, body: VoidIn, user: SupplierManager, s: DB):
    return row_out(guarded(lambda: sp.void_payment(s, user, payment_id, body.reason)), mode_map(s), "paid_on")


# ---------- advances ----------
@router.post("/suppliers/{supplier_id}/advances", status_code=201)
def add_advance(supplier_id: int, body: PaymentIn, request: Request, user: SupplierManager, s: DB):
    return run_idempotent(request, s, user, body, lambda: row_out(guarded(lambda: sp.add_advance(
        s, user, supplier_id=supplier_id, paid_on=body.paid_on or date.today(), amount_rupees=body.amount_rupees,
        mode_id=body.mode_id, reference=body.reference, note=body.note)), mode_map(s), "paid_on"), required=True)


@router.post("/supplier-advances/{advance_id}/void")
def void_advance(advance_id: int, body: VoidIn, user: SupplierManager, s: DB):
    return row_out(guarded(lambda: sp.void_advance(s, user, advance_id, body.reason)), mode_map(s), "paid_on")


@router.post("/supplier-advances/{advance_id}/allocations", status_code=201)
def allocate(advance_id: int, body: AllocateIn, request: Request, user: SupplierManager, s: DB):
    def run():
        row = guarded(lambda: sp.allocate_advance(s, user, advance_id=advance_id, purchase_id=body.purchase_id,
                                                  amount_rupees=body.amount_rupees,
                                                  allocated_on=body.allocated_on or date.today(), note=body.note))
        return row_out(row, mode_map(s), "allocated_on", advance_id=row.advance_id, purchase_id=row.purchase_id)
    return run_idempotent(request, s, user, body, run)


@router.post("/advance-allocations/{allocation_id}/void")
def void_allocation(allocation_id: int, body: VoidIn, user: SupplierManager, s: DB):
    row = guarded(lambda: sp.void_allocation(s, user, allocation_id, body.reason))
    return row_out(row, mode_map(s), "allocated_on", advance_id=row.advance_id, purchase_id=row.purchase_id)
