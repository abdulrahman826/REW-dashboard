"""Suppliers, their bills, payments, advances and allocations (spec C.6, D.5). Owner-only data.

Accounting rules kept here: a bill is a payable, a payment or an allocation reduces it, and NONE of them is an expense.
A supplier advance is money paid before or without a bill (an asset, no stock, never an expense); allocating it to a
bill moves no cash. Derived figures are never stored; voiding is soft with a reason and refused while dependants live."""
from datetime import date

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from rinaaz import ledger as lg
from rinaaz import services as svc
from rinaaz.models import (Purchase, Supplier, SupplierAdvance, SupplierAdvanceAllocation, SupplierPayment, User)

SUPPLIER_FIELDS = ["name", "phone", "place", "notes", "active"]
BILL_FIELDS = ["supplier_id", "invoice_no", "purchase_date", "received_on", "due_date", "additional_charges_paise",
               "charges_note", "bill_total_paise", "notes"]
PAYMENT_FIELDS = ["purchase_id", "paid_on", "amount_paise", "mode_id", "reference", "note"]
ADVANCE_FIELDS = ["supplier_id", "paid_on", "amount_paise", "mode_id", "reference", "note"]
ALLOC_FIELDS = ["advance_id", "purchase_id", "amount_paise", "allocated_on", "note"]
LIVE_PAY, LIVE_ALLOC, LIVE_ADV, LIVE_BILL = (SupplierPayment.voided_at.is_(None), SupplierAdvanceAllocation.voided_at.is_(None),
                                            SupplierAdvance.voided_at.is_(None), Purchase.voided_at.is_(None))


# ---------------------------------------------------------------- suppliers
def _name_taken(s: Session, key: str, except_id: int | None = None) -> bool:
    q = select(Supplier.id).where(Supplier.name_key == key)
    if except_id is not None:
        q = q.where(Supplier.id != except_id)
    return s.scalar(q) is not None


def save_supplier(s: Session, user: User, *, name: str, phone=None, place=None, notes=None) -> Supplier:
    name = " ".join((name or "").split())
    if not name:
        raise ValueError("enter the supplier's name")
    key = svc.customer_key(name)
    lg._write_lock(s)
    if _name_taken(s, key):
        raise svc.Conflict(f"a supplier named '{name}' already exists")
    sup = Supplier(name=name, name_key=key, phone=lg.clean(phone, 32), place=lg.clean(place, 80),
                   notes=lg.clean(notes), active=True, created_by=user.id)
    s.add(sup)
    s.flush()
    svc.audit(s, user, "supplier", sup.id, "create", after=svc.snapshot(sup, SUPPLIER_FIELDS))
    return sup


def update_supplier(s: Session, user: User, supplier_id: int, **patch) -> Supplier:
    """Only the fields present in `patch` change (None clears phone/place/notes). Suppliers are deactivated, never deleted."""
    sup = lg.get_or_404(s, Supplier, supplier_id, "supplier")
    before = svc.snapshot(sup, SUPPLIER_FIELDS)
    if "name" in patch and patch["name"] is not None:
        name = " ".join(patch["name"].split())
        if not name:
            raise ValueError("enter the supplier's name")
        lg._write_lock(s)
        if _name_taken(s, svc.customer_key(name), supplier_id):
            raise svc.Conflict(f"a supplier named '{name}' already exists")
        sup.name, sup.name_key = name, svc.customer_key(name)
    for f, limit in (("phone", 32), ("place", 80), ("notes", None)):
        if f in patch:
            setattr(sup, f, lg.clean(patch[f], limit))
    if patch.get("active") is not None:
        sup.active = bool(patch["active"])
    s.flush()
    after = svc.snapshot(sup, SUPPLIER_FIELDS)
    if after != before:
        svc.audit(s, user, "supplier", sup.id, "update", before=before, after=after)
    return sup


# ---------------------------------------------------------------- derived figures
def _settled(s: Session, bill_ids) -> dict[int, tuple[int, int]]:
    """{bill_id: (paid_paise, allocated_paise)} over live payments and live allocations."""
    paid = lg.sums_by(s, SupplierPayment.purchase_id, SupplierPayment.amount_paise, SupplierPayment.voided_at, bill_ids)
    alloc = lg.sums_by(s, SupplierAdvanceAllocation.purchase_id, SupplierAdvanceAllocation.amount_paise,
                       SupplierAdvanceAllocation.voided_at, bill_ids)
    return {b: (paid.get(b, 0), alloc.get(b, 0)) for b in bill_ids}


def bill_status(bill: Purchase, paid: int, allocated: int, today: date) -> str:
    if bill.voided_at is not None:
        return "void"
    outstanding = bill.bill_total_paise - paid - allocated
    if outstanding <= 0:
        return "paid"
    if bill.due_date is not None and bill.due_date < today:
        return "overdue"
    return "part" if paid + allocated > 0 else "unpaid"


def bill_figures(s: Session, bills: list[Purchase], today: date | None = None) -> dict[int, dict]:
    today = today or date.today()
    settled = _settled(s, [b.id for b in bills])
    out = {}
    for b in bills:
        paid, alloc = settled[b.id]
        outstanding = 0 if b.voided_at is not None else b.bill_total_paise - paid - alloc
        out[b.id] = {"paid_paise": paid, "allocated_paise": alloc, "outstanding_paise": outstanding,
                     "status": bill_status(b, paid, alloc, today),
                     "overdue": b.voided_at is None and outstanding > 0 and b.due_date is not None and b.due_date < today}
    return out


def advance_remaining(s: Session, advance: SupplierAdvance) -> int:
    used = lg.live_sum(s, SupplierAdvanceAllocation.amount_paise, SupplierAdvanceAllocation.advance_id == advance.id, LIVE_ALLOC)
    return advance.amount_paise - used


def supplier_balances(s: Session, supplier_ids: list[int], today: date | None = None) -> dict[int, dict]:
    """{supplier_id: outstanding, overdue, advance remaining, net} (net > 0: the shop owes; < 0: the supplier holds our money)."""
    today = today or date.today()
    out = {i: {"outstanding_paise": 0, "overdue_paise": 0, "bills_open": 0, "advance_remaining_paise": 0} for i in supplier_ids}
    if not supplier_ids:
        return out
    bills = s.scalars(select(Purchase).where(Purchase.supplier_id.in_(supplier_ids), LIVE_BILL)).all()
    figures = bill_figures(s, list(bills), today)
    for b in bills:
        f = figures[b.id]
        if f["outstanding_paise"] > 0:
            o = out[b.supplier_id]
            o["outstanding_paise"] += f["outstanding_paise"]
            o["bills_open"] += 1
            if f["overdue"]:
                o["overdue_paise"] += f["outstanding_paise"]
    adv = dict(s.execute(select(SupplierAdvance.supplier_id, func.sum(SupplierAdvance.amount_paise))
                         .where(SupplierAdvance.supplier_id.in_(supplier_ids), LIVE_ADV)
                         .group_by(SupplierAdvance.supplier_id)).all())
    used = dict(s.execute(select(SupplierAdvance.supplier_id, func.sum(SupplierAdvanceAllocation.amount_paise))
                          .join(SupplierAdvance, SupplierAdvance.id == SupplierAdvanceAllocation.advance_id)
                          .where(SupplierAdvance.supplier_id.in_(supplier_ids), LIVE_ADV, LIVE_ALLOC)
                          .group_by(SupplierAdvance.supplier_id)).all())
    for i in supplier_ids:
        out[i]["advance_remaining_paise"] = adv.get(i, 0) - used.get(i, 0)
        out[i]["net_paise"] = out[i]["outstanding_paise"] - out[i]["advance_remaining_paise"]
    return out


def list_suppliers(s: Session, *, q: str = "", include_inactive: bool = False, today: date | None = None) -> list[dict]:
    query = select(Supplier).order_by(Supplier.name_key)
    if not include_inactive:
        query = query.where(Supplier.active.is_(True))
    if q.strip():
        query = query.where(Supplier.name_key.contains(svc.customer_key(q), autoescape=True))
    rows = list(s.scalars(query))
    balances = supplier_balances(s, [r.id for r in rows], today)
    return [{"supplier": r, **balances[r.id]} for r in rows]


# ---------------------------------------------------------------- bills
def add_bill(s: Session, user: User, *, supplier_id: int, invoice_no: str, purchase_date: date, bill_total_rupees,
             received_on: date | None = None, due_date: date | None = None, additional_charges_rupees=None,
             charges_note=None, notes=None) -> Purchase:
    sup = lg.get_or_404(s, Supplier, supplier_id, "supplier")
    if not sup.active:
        raise ValueError("this supplier is inactive")
    invoice_no = " ".join((invoice_no or "").split())
    if not invoice_no:
        raise ValueError("enter the invoice number")
    if len(invoice_no) > 60:
        raise ValueError("the invoice number is too long")
    for d, label in ((purchase_date, "bill date"), (received_on, "received date"), (due_date, "due date")):
        lg.check_date(d, label)
    if due_date is not None and due_date < purchase_date:
        raise ValueError("the due date is before the bill date")
    charges = 0 if not additional_charges_rupees else lg.paise(additional_charges_rupees)
    total = lg.paise(bill_total_rupees)
    if charges > total:
        raise ValueError("additional charges cannot exceed the bill total")
    lg._write_lock(s)
    clash = s.scalar(select(Purchase.id).where(Purchase.supplier_id == supplier_id, LIVE_BILL,
                                               func.lower(Purchase.invoice_no) == invoice_no.lower()))
    if clash is not None:
        raise svc.Conflict(f"invoice {invoice_no} is already recorded for this supplier (bill #{clash})")
    bill = Purchase(supplier_id=supplier_id, invoice_no=invoice_no, purchase_date=purchase_date, received_on=received_on,
                    due_date=due_date, additional_charges_paise=charges, charges_note=lg.clean(charges_note),
                    bill_total_paise=total, notes=lg.clean(notes), created_by=user.id)
    s.add(bill)
    s.flush()
    svc.audit(s, user, "purchase", bill.id, "create", after=svc.snapshot(bill, BILL_FIELDS))
    return bill


def _live_bill(s: Session, bill_id: int) -> Purchase:
    bill = lg.get_or_404(s, Purchase, bill_id, "bill")
    if bill.voided_at is not None:
        raise ValueError("this bill is voided")
    return bill


def void_bill(s: Session, user: User, bill_id: int, reason: str) -> Purchase:
    lg._write_lock(s)
    bill = lg.get_or_404(s, Purchase, bill_id, "bill")
    paid, alloc = _settled(s, [bill.id])[bill.id]
    if paid or alloc:
        raise ValueError("this bill has payments or allocated advances: void those first")
    from rinaaz import inventory
    inventory.reverse_bill_stock(s, user, bill, date.today())     # the sheets leave stock, or the void is refused
    lg.void_row(s, user, "purchase", bill, reason, BILL_FIELDS)
    return bill


# ---------------------------------------------------------------- payments against a bill
def add_payment(s: Session, user: User, *, purchase_id: int, paid_on: date, amount_rupees, mode_id: int | None = None,
                reference=None, note=None) -> SupplierPayment:
    amount = lg.paise(amount_rupees)
    lg.check_date(paid_on, "payment date")
    lg.check_mode(s, mode_id)
    lg._write_lock(s)
    bill = _live_bill(s, purchase_id)
    outstanding = bill_figures(s, [bill])[bill.id]["outstanding_paise"]
    if amount > outstanding:
        raise ValueError(f"the bill has only {outstanding / 100:,.2f} outstanding; record any extra as an advance")
    pay = SupplierPayment(purchase_id=bill.id, paid_on=paid_on, amount_paise=amount, mode_id=mode_id,
                          reference=lg.clean(reference, 80), note=lg.clean(note), created_by=user.id)
    s.add(pay)
    s.flush()
    svc.audit(s, user, "supplier_payment", pay.id, "create", after=svc.snapshot(pay, PAYMENT_FIELDS))
    return pay


def void_payment(s: Session, user: User, payment_id: int, reason: str) -> SupplierPayment:
    lg._write_lock(s)
    pay = lg.get_or_404(s, SupplierPayment, payment_id, "supplier payment")
    lg.void_row(s, user, "supplier_payment", pay, reason, PAYMENT_FIELDS)
    return pay


# ---------------------------------------------------------------- advances and their allocation
def add_advance(s: Session, user: User, *, supplier_id: int, paid_on: date, amount_rupees, mode_id: int | None = None,
                reference=None, note=None) -> SupplierAdvance:
    amount = lg.paise(amount_rupees)
    lg.check_date(paid_on, "payment date")
    lg.check_mode(s, mode_id)
    sup = lg.get_or_404(s, Supplier, supplier_id, "supplier")
    if not sup.active:
        raise ValueError("this supplier is inactive")
    lg._write_lock(s)
    adv = SupplierAdvance(supplier_id=supplier_id, paid_on=paid_on, amount_paise=amount, mode_id=mode_id,
                          reference=lg.clean(reference, 80), note=lg.clean(note), created_by=user.id)
    s.add(adv)
    s.flush()
    svc.audit(s, user, "supplier_advance", adv.id, "create", after=svc.snapshot(adv, ADVANCE_FIELDS))
    return adv


def void_advance(s: Session, user: User, advance_id: int, reason: str) -> SupplierAdvance:
    lg._write_lock(s)
    adv = lg.get_or_404(s, SupplierAdvance, advance_id, "supplier advance")
    if lg.live_sum(s, SupplierAdvanceAllocation.amount_paise, SupplierAdvanceAllocation.advance_id == adv.id, LIVE_ALLOC):
        raise ValueError("this advance has been allocated to a bill: void the allocations first")
    lg.void_row(s, user, "supplier_advance", adv, reason, ADVANCE_FIELDS)
    return adv


def allocate_advance(s: Session, user: User, *, advance_id: int, purchase_id: int, amount_rupees,
                     allocated_on: date, note=None) -> SupplierAdvanceAllocation:
    """Applies part of an advance to a bill of the SAME supplier. No cash moves. Never more than the advance has left
    or the bill still owes."""
    amount = lg.paise(amount_rupees)
    lg.check_date(allocated_on, "allocation date")
    lg._write_lock(s)
    adv = lg.get_or_404(s, SupplierAdvance, advance_id, "supplier advance")
    if adv.voided_at is not None:
        raise ValueError("this advance is voided")
    bill = _live_bill(s, purchase_id)
    if bill.supplier_id != adv.supplier_id:
        raise ValueError("an advance can only be applied to a bill of the same supplier")
    left, owed = advance_remaining(s, adv), bill_figures(s, [bill])[bill.id]["outstanding_paise"]
    if amount > left:
        raise ValueError(f"the advance has only {left / 100:,.2f} left")
    if amount > owed:
        raise ValueError(f"the bill has only {owed / 100:,.2f} outstanding")
    row = SupplierAdvanceAllocation(advance_id=adv.id, purchase_id=bill.id, amount_paise=amount,
                                    allocated_on=allocated_on, note=lg.clean(note), created_by=user.id)
    s.add(row)
    s.flush()
    svc.audit(s, user, "advance_allocation", row.id, "create", after=svc.snapshot(row, ALLOC_FIELDS))
    return row


def void_allocation(s: Session, user: User, allocation_id: int, reason: str) -> SupplierAdvanceAllocation:
    lg._write_lock(s)
    row = lg.get_or_404(s, SupplierAdvanceAllocation, allocation_id, "allocation")
    lg.void_row(s, user, "advance_allocation", row, reason, ALLOC_FIELDS)
    return row


# ---------------------------------------------------------------- the supplier's account
def account(s: Session, supplier_id: int, today: date | None = None) -> dict:
    sup = lg.get_or_404(s, Supplier, supplier_id, "supplier")
    bills = list(s.scalars(select(Purchase).where(Purchase.supplier_id == supplier_id)
                           .order_by(Purchase.purchase_date.desc(), Purchase.id.desc())))
    ids = [b.id for b in bills]
    payments = list(s.scalars(select(SupplierPayment).where(SupplierPayment.purchase_id.in_(ids))
                              .order_by(SupplierPayment.paid_on.desc(), SupplierPayment.id.desc()))) if ids else []
    advances = list(s.scalars(select(SupplierAdvance).where(SupplierAdvance.supplier_id == supplier_id)
                              .order_by(SupplierAdvance.paid_on.desc(), SupplierAdvance.id.desc())))
    adv_ids = [a.id for a in advances]
    allocations = list(s.scalars(select(SupplierAdvanceAllocation).where(SupplierAdvanceAllocation.advance_id.in_(adv_ids))
                                 .order_by(SupplierAdvanceAllocation.id.desc()))) if adv_ids else []
    from rinaaz.models import PurchaseLine
    with_lines = set(s.scalars(select(PurchaseLine.purchase_id).where(PurchaseLine.purchase_id.in_(ids)))) if ids else set()
    return {"supplier": sup, "bills": bills, "figures": bill_figures(s, bills, today), "payments": payments, "with_lines": with_lines,
            "advances": advances, "allocations": allocations,
            "remaining": {a.id: (0 if a.voided_at else advance_remaining(s, a)) for a in advances},
            **supplier_balances(s, [supplier_id], today)[supplier_id]}
