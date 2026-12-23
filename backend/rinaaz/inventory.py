"""Inventory (spec C.5, C.6, D.4): materials, items, the append-only stock ledger, opening stock, purchase lines,
adjustments and counts.

Stock on hand is the SUM of an item's ledger rows and is never stored. Cost is the moving weighted average per item,
derived from the ledger: value / priced quantity. Rows out leave at the average and are stored with their cost, which is
never recalculated. A line of stock whose cost is unknown (opening stock without a price) is `unpriced`: it counts in the
quantity, carries no value, and anything issued from it is flagged by the job costing phase. Callers own the transaction;
every write is audited and takes the shared write lock first."""
from dataclasses import dataclass
from datetime import date, datetime, timezone
from decimal import ROUND_HALF_UP, Decimal

from sqlalchemy import case, func, select
from sqlalchemy.orm import Session

from rinaaz import calc
from rinaaz import ledger as lg
from rinaaz import services as svc
from rinaaz.models import (InventoryItem, Material, MaterialDensityHistory, OffcutRecord, OffcutValuationEvent, OpeningStockLine,
                           OpeningStockSession, Purchase, PurchaseLine, StockCount, StockCountLine, StockMovement, User)

NEEDS_REASON = ("adjust_plus", "adjust_minus", "damage_general", "damage_job", "count_correction")
MAX_DIM = Decimal(100000)


def half_up(value: Decimal) -> int:
    return int(Decimal(value).quantize(Decimal(1), rounding=ROUND_HALF_UP))


def canon(value, label: str) -> Decimal:
    """A positive dimension or density in its canonical text form ('2.0' and '2' are the same number), so that the
    unique index sees identical items as identical."""
    try:
        d = calc.d(value)
    except Exception:
        raise ValueError(f"{label} must be a number") from None
    if not d.is_finite() or d <= 0 or d > MAX_DIM:
        raise ValueError(f"{label} must be greater than 0")
    return Decimal(format(d.normalize(), "f"))


def whole(value, label: str, *, minimum: int = 1) -> int:
    if isinstance(value, bool) or not isinstance(value, int) or value < minimum or value > 10_000_000:
        raise ValueError(f"{label} must be a whole number of at least {minimum}")
    return value


# ---------------------------------------------------------------- materials
def add_material(s: Session, user: User, *, name: str, density, kind: str = "sheet metal") -> Material:
    name = " ".join((name or "").split())
    if not name or len(name) > 64:
        raise ValueError("enter a material name of up to 64 characters")
    dens = canon(density, "density")
    if dens > 100:
        raise ValueError("density must be at most 100 g/cm3")
    lg._write_lock(s)
    if s.scalar(select(Material.id).where(func.lower(Material.name) == name.lower())) is not None:
        raise svc.Conflict(f"a material named '{name}' already exists")
    mat = Material(name=name, density=dens, kind=lg.clean(kind, 20) or "sheet metal", active=True)
    s.add(mat)
    s.flush()
    s.add(MaterialDensityHistory(material_id=mat.id, density=dens, effective_from=date.today(), changed_by=user.id))
    svc.audit(s, user, "material", mat.id, "create", after={"name": name, "density": str(dens), "kind": mat.kind})
    return mat


def set_density(s: Session, user: User, material_id: int, density, effective_from: date | None = None) -> Material:
    """Changes the density used for NEW calculations. Every stored weight keeps the density it was calculated with."""
    mat = lg.get_or_404(s, Material, material_id, "material")
    dens = canon(density, "density")
    if dens > 100:
        raise ValueError("density must be at most 100 g/cm3")
    before = str(mat.density)
    lg._write_lock(s)
    mat.density = dens
    s.add(MaterialDensityHistory(material_id=mat.id, density=dens, effective_from=effective_from or date.today(),
                                 changed_by=user.id))
    s.flush()
    svc.audit(s, user, "material", mat.id, "density", before={"density": before}, after={"density": str(dens)})
    return mat


def set_material_active(s: Session, user: User, material_id: int, active: bool) -> Material:
    mat = lg.get_or_404(s, Material, material_id, "material")
    if mat.active != active:
        mat.active = active
        s.flush()
        svc.audit(s, user, "material", mat.id, "update", before={"active": not active}, after={"active": active})
    return mat


# ---------------------------------------------------------------- items
def item_label(material: Material, thickness: Decimal, length: Decimal, width: Decimal, kind: str) -> str:
    return f"{material.name} {thickness} mm {length} x {width} in" + (" offcut" if kind == "offcut" else "")


def create_item(s: Session, user: User, *, material_id: int, thickness_mm, length_in, width_in, kind: str = "sheet",
                min_stock_qty: int | None = None, irregular: bool = False) -> InventoryItem:
    mat = lg.get_or_404(s, Material, material_id, "material")
    if not mat.active:
        raise ValueError("this material is switched off")
    if kind not in ("sheet", "offcut"):
        raise ValueError("kind must be sheet or offcut")
    t, l, w = canon(thickness_mm, "thickness"), canon(length_in, "length"), canon(width_in, "width")
    if min_stock_qty is not None:
        whole(min_stock_qty, "the low-stock level", minimum=0)
    lg._write_lock(s)
    if not irregular:
        clash = s.scalar(select(InventoryItem.id).where(
            InventoryItem.material_id == mat.id, InventoryItem.thickness_mm == t, InventoryItem.length_in == l,
            InventoryItem.width_in == w, InventoryItem.kind == kind, InventoryItem.irregular.is_(False)))
        if clash is not None:
            raise svc.Conflict(f"this item already exists (item #{clash})")
    item = InventoryItem(material_id=mat.id, thickness_mm=t, length_in=l, width_in=w, kind=kind,
                         label=item_label(mat, t, l, w, kind), min_stock_qty=min_stock_qty, irregular=irregular,
                         active=True, created_by=user.id)
    s.add(item)
    s.flush()
    svc.audit(s, user, "inventory_item", item.id, "create", after={"label": item.label, "min_stock_qty": min_stock_qty})
    return item


def update_item(s: Session, user: User, item_id: int, **patch) -> InventoryItem:
    item = lg.get_or_404(s, InventoryItem, item_id, "item")
    before = {"min_stock_qty": item.min_stock_qty, "active": item.active}
    if "min_stock_qty" in patch:
        if patch["min_stock_qty"] is not None:
            whole(patch["min_stock_qty"], "the low-stock level", minimum=0)
        item.min_stock_qty = patch["min_stock_qty"]
    if patch.get("active") is not None:
        if not patch["active"] and stock_of(s, [item.id])[item.id].qty > 0:
            raise ValueError("this item still has stock: adjust it to zero first")
        item.active = bool(patch["active"])
    s.flush()
    after = {"min_stock_qty": item.min_stock_qty, "active": item.active}
    if after != before:
        svc.audit(s, user, "inventory_item", item.id, "update", before=before, after=after)
    return item


# ---------------------------------------------------------------- the ledger
@dataclass
class Stock:
    qty: int = 0            # all units on hand
    priced_qty: int = 0     # the units whose cost is known
    value: int = 0          # paise, of the priced units

    @property
    def unpriced_qty(self) -> int:
        return self.qty - self.priced_qty

    @property
    def average_paise(self) -> Decimal | None:
        return Decimal(self.value) / self.priced_qty if self.priced_qty else None


def stock_of(s: Session, item_ids) -> dict[int, Stock]:
    out = {i: Stock() for i in item_ids}
    if not out:
        return out
    priced = case((StockMovement.cost_status == "priced", StockMovement.qty), else_=0)
    rows = s.execute(select(StockMovement.item_id, func.sum(StockMovement.qty), func.sum(priced),
                            func.coalesce(func.sum(StockMovement.total_cost_paise), 0))
                     .where(StockMovement.item_id.in_(list(out))).group_by(StockMovement.item_id)).all()
    for item_id, qty, pq, value in rows:
        out[item_id] = Stock(int(qty or 0), int(pq or 0), int(value or 0))
    # an owner's weighing of a provisional offcut changes the value of its item without moving a unit (spec C.5a rule 5)
    for item_id, delta in s.execute(select(OffcutValuationEvent.item_id, func.sum(OffcutValuationEvent.delta_paise))
                                    .where(OffcutValuationEvent.item_id.in_(list(out))).group_by(OffcutValuationEvent.item_id)):
        out[item_id].value += int(delta or 0)
    return out


def _movement(s, user, item_id, mtype, qty, moved_on, *, total=None, unit=None, basis=None, reason=None,
              **refs) -> StockMovement:
    if mtype in NEEDS_REASON:
        reason = lg.reason_text(reason)
    m = StockMovement(item_id=item_id, moved_on=lg.check_date(moved_on, "date"), type=mtype, qty=qty,
                      unit_cost_paise=unit, total_cost_paise=total, cost_status="priced" if total is not None else "unpriced",
                      unit_cost_basis=basis, reason=lg.clean(reason), created_by=user.id, **refs)
    s.add(m)
    s.flush()
    svc.audit(s, user, "stock_movement", m.id, "create", after={
        "item_id": item_id, "type": mtype, "qty": qty, "total_cost_paise": total, "moved_on": moved_on.isoformat()})
    return m


def put_in(s, user, item_id: int, mtype: str, qty: int, moved_on: date, *, total_cost_paise: int | None = None,
           basis: str | None = None, reason=None, **refs) -> StockMovement:
    """Stock in with a known total cost (or None: unpriced)."""
    unit = None if total_cost_paise is None else half_up(Decimal(total_cost_paise) / qty)
    return _movement(s, user, item_id, mtype, qty, moved_on, total=total_cost_paise, unit=unit, basis=basis,
                     reason=reason, **refs)


def put_in_at_average(s, user, item_id: int, mtype: str, qty: int, moved_on: date, *, owner_unit_cost_paise=None,
                      reason=None, **refs) -> StockMovement:
    """Stock found or counted in: priced at the owner's cost when given, else at the item's current average (which it
    therefore leaves unchanged), else unpriced."""
    if owner_unit_cost_paise is not None:
        return put_in(s, user, item_id, mtype, qty, moved_on, total_cost_paise=qty * owner_unit_cost_paise,
                      basis="owner_valuation", reason=reason, **refs)
    st = stock_of(s, [item_id])[item_id]
    if st.priced_qty > 0:
        return put_in(s, user, item_id, mtype, qty, moved_on, total_cost_paise=half_up(Decimal(qty) * st.value / st.priced_qty),
                      basis="average", reason=reason, **refs)
    return put_in(s, user, item_id, mtype, qty, moved_on, reason=reason, **refs)


def unweighed(s: Session, item_id: int) -> bool:
    """The item is an odd-shaped offcut the owner has not weighed (each such piece is an item of its own)."""
    return s.scalar(select(OffcutRecord.id).where(
        OffcutRecord.item_id == item_id, OffcutRecord.valuation_status == "provisional",
        ~select(OffcutValuationEvent.id).where(OffcutValuationEvent.offcut_id == OffcutRecord.id).exists())) is not None


def take_out(s, user, item_id: int, mtype: str, qty: int, moved_on: date, *, reason=None, **refs) -> list[StockMovement]:
    """Stock out at the item's average (priced units first, the rest unpriced). Never more than is on hand."""
    whole(qty, "quantity")
    st = stock_of(s, [item_id])[item_id]
    if qty > st.qty:
        raise ValueError(f"only {st.qty} in stock")
    if unweighed(s, item_id):       # it would leave at no cost, and a later weighing would value a piece that is gone
        raise ValueError("this offcut has no weight yet: the owner must weigh it first (Inventory > Needs review)")
    out: list[StockMovement] = []
    priced_take = min(qty, st.priced_qty)
    if priced_take:
        total = st.value if priced_take == st.priced_qty else half_up(Decimal(priced_take) * st.value / st.priced_qty)
        out.append(_movement(s, user, item_id, mtype, -priced_take, moved_on, total=-total,
                             unit=half_up(Decimal(total) / priced_take), basis="average", reason=reason, **refs))
    if qty - priced_take:
        out.append(_movement(s, user, item_id, mtype, -(qty - priced_take), moved_on, reason=reason, **refs))
    return out


# ---------------------------------------------------------------- reading
def list_items(s: Session, *, q: str = "", include_inactive: bool = False, low_only: bool = False,
               material_id: int | None = None) -> list[dict]:
    query = select(InventoryItem).order_by(InventoryItem.label)
    if not include_inactive:
        query = query.where(InventoryItem.active.is_(True))
    if material_id is not None:
        query = query.where(InventoryItem.material_id == material_id)
    if q.strip():
        query = query.where(func.lower(InventoryItem.label).contains(q.strip().lower(), autoescape=True))
    items = list(s.scalars(query))
    stocks = stock_of(s, [i.id for i in items])
    rows = [{"item": i, "stock": stocks[i.id],
             "low": i.min_stock_qty is not None and stocks[i.id].qty <= i.min_stock_qty} for i in items]
    return [r for r in rows if r["low"]] if low_only else rows


def list_movements(s: Session, *, item_id: int | None = None, mtype: str | None = None, start: date | None = None,
                   end: date | None = None, limit: int = 50, offset: int = 0) -> tuple[list[StockMovement], int]:
    where = []
    if item_id is not None:
        where.append(StockMovement.item_id == item_id)
    if mtype:
        where.append(StockMovement.type == mtype)
    if start:
        where.append(StockMovement.moved_on >= start)
    if end:
        where.append(StockMovement.moved_on < end)
    total = s.scalar(select(func.count()).select_from(StockMovement).where(*where))
    rows = s.scalars(select(StockMovement).where(*where).order_by(StockMovement.id.desc()).limit(limit).offset(offset))
    return list(rows), total


# ---------------------------------------------------------------- adjustments and counts
def adjust(s: Session, user: User, *, item_id: int, kind: str, qty: int, reason: str, moved_on: date,
           unit_cost_rupees=None) -> list[StockMovement]:
    """kind: plus (found stock), minus (lost or corrected), damage_general (a write-off charged to operating cost)."""
    if kind not in ("plus", "minus", "damage_general"):
        raise ValueError("kind must be plus, minus or damage_general")
    whole(qty, "quantity")
    reason = lg.reason_text(reason)
    lg._write_lock(s)
    item = lg.get_or_404(s, InventoryItem, item_id, "item")
    if not item.active:
        raise ValueError("this item is switched off")
    if kind == "plus":
        unit = None if unit_cost_rupees in (None, "") else _unit_paise(unit_cost_rupees)
        return [put_in_at_average(s, user, item.id, "adjust_plus", qty, moved_on, owner_unit_cost_paise=unit, reason=reason)]
    if unit_cost_rupees not in (None, ""):
        raise ValueError("a cost applies only to stock found (plus)")
    return take_out(s, user, item.id, "adjust_minus" if kind == "minus" else "damage_general", qty, moved_on, reason=reason)


def _unit_paise(rupees) -> int:
    d = Decimal(str(rupees)) * 100
    if not d.is_finite() or d != d.to_integral_value() or d < 0 or d > lg.MAX_PAISE:
        raise ValueError("a cost per sheet takes at most two decimals and cannot be negative")
    return int(d)


def record_count(s: Session, user: User, *, count_date: date, lines: list[dict], note=None) -> StockCount:
    """A physical count: the expected quantity is read from the ledger now and stored; every difference needs a reason
    and becomes a count_correction movement (found stock at the average, missing stock out at the average)."""
    if not lines:
        raise ValueError("count at least one item")
    lg.check_date(count_date, "count date")
    lg._write_lock(s)
    seen: set[int] = set()
    for ln in lines:
        if ln["item_id"] in seen:
            raise ValueError("an item appears twice in the count")
        seen.add(ln["item_id"])
        whole(ln["counted_qty"], "the counted quantity", minimum=0)
        lg.get_or_404(s, InventoryItem, ln["item_id"], "item")
    stocks = stock_of(s, list(seen))
    for ln in lines:
        if ln["counted_qty"] != stocks[ln["item_id"]].qty:
            lg.reason_text(ln.get("reason"))
    count = StockCount(count_date=count_date, note=lg.clean(note), created_by=user.id)
    s.add(count)
    s.flush()
    for ln in lines:
        expected = stocks[ln["item_id"]].qty
        variance = ln["counted_qty"] - expected
        s.add(StockCountLine(count_id=count.id, item_id=ln["item_id"], expected_qty=expected, counted_qty=ln["counted_qty"],
                             variance_qty=variance, reason=lg.clean(ln.get("reason"))))
        s.flush()
        if variance > 0:
            put_in_at_average(s, user, ln["item_id"], "count_correction", variance, count_date, reason=ln.get("reason"),
                              ref_count_id=count.id)
        elif variance < 0:
            take_out(s, user, ln["item_id"], "count_correction", -variance, count_date, reason=ln.get("reason"),
                     ref_count_id=count.id)
    svc.audit(s, user, "stock_count", count.id, "create", after={"lines": len(lines), "date": count_date.isoformat()})
    return count


def count_detail(s: Session, count_id: int) -> tuple[StockCount, list[StockCountLine]]:
    c = lg.get_or_404(s, StockCount, count_id, "count")
    return c, list(s.scalars(select(StockCountLine).where(StockCountLine.count_id == c.id).order_by(StockCountLine.id)))


def list_counts(s: Session) -> list[StockCount]:
    return list(s.scalars(select(StockCount).order_by(StockCount.id.desc()).limit(100)))


# ---------------------------------------------------------------- opening stock
def _finalized_exists(s: Session) -> bool:
    return s.scalar(select(OpeningStockSession.id).where(OpeningStockSession.status == "finalized")) is not None


def create_opening(s: Session, user: User, *, count_date: date, note=None) -> OpeningStockSession:
    lg.check_date(count_date, "count date")
    lg._write_lock(s)
    if _finalized_exists(s):
        raise ValueError("the opening stock has been finalized: record later corrections as adjustments or a count")
    if s.scalar(select(OpeningStockSession.id).where(OpeningStockSession.status == "draft")) is not None:
        raise svc.Conflict("there is already an opening stock draft: finish or reuse it")
    sess = OpeningStockSession(count_date=count_date, status="draft", note=lg.clean(note), counted_by=user.id)
    s.add(sess)
    s.flush()
    svc.audit(s, user, "opening_stock", sess.id, "create", after={"count_date": count_date.isoformat()})
    return sess


def _draft(s: Session, session_id: int) -> OpeningStockSession:
    sess = lg.get_or_404(s, OpeningStockSession, session_id, "opening stock")
    if sess.status != "draft":
        raise ValueError("a finalized opening stock cannot be changed")
    return sess


def set_opening_lines(s: Session, user: User, session_id: int, lines: list[dict]) -> list[OpeningStockLine]:
    """Replaces the whole grid of a draft. Each line: item_id, qty, unit_cost_rupees (optional: unpriced when absent),
    weight_kg (optional), note."""
    lg._write_lock(s)
    sess = _draft(s, session_id)
    seen: set[int] = set()
    rows = []
    for ln in lines:
        item = lg.get_or_404(s, InventoryItem, ln["item_id"], "item")
        if not item.active:
            raise ValueError(f"{item.label} is switched off")
        if item.id in seen:
            raise ValueError("an item appears twice")
        seen.add(item.id)
        cost = ln.get("unit_cost_rupees")
        rows.append(OpeningStockLine(session_id=sess.id, item_id=item.id, qty=whole(ln["qty"], "quantity"),
                                     unit_cost_paise=None if cost in (None, "") else _unit_paise(cost),
                                     weight_kg=None if ln.get("weight_kg") in (None, "") else canon(ln["weight_kg"], "weight"),
                                     note=lg.clean(ln.get("note"))))
    for old in s.scalars(select(OpeningStockLine).where(OpeningStockLine.session_id == sess.id)):
        s.delete(old)
    s.flush()
    s.add_all(rows)
    s.flush()
    svc.audit(s, user, "opening_stock", sess.id, "lines", after={"lines": len(rows)})
    return rows


def finalize_opening(s: Session, user: User, session_id: int) -> OpeningStockSession:
    """Creates the opening movements once. After this the session and its lines are read-only (a trigger)."""
    lg._write_lock(s)
    sess = _draft(s, session_id)
    if _finalized_exists(s):
        raise ValueError("the opening stock has been finalized already")
    lines = list(s.scalars(select(OpeningStockLine).where(OpeningStockLine.session_id == sess.id).order_by(OpeningStockLine.id)))
    if not lines:
        raise ValueError("add at least one item before finalizing")
    for ln in lines:
        total = None if ln.unit_cost_paise is None else ln.qty * ln.unit_cost_paise
        put_in(s, user, ln.item_id, "opening", ln.qty, sess.count_date, total_cost_paise=total, ref_session_id=sess.id)
    sess.status, sess.finalized_by = "finalized", user.id
    sess.finalized_at = datetime.now(timezone.utc)
    s.flush()
    svc.audit(s, user, "opening_stock", sess.id, "finalize", after={"lines": len(lines)})
    return sess


def opening_sessions(s: Session) -> list[tuple[OpeningStockSession, list[OpeningStockLine]]]:
    out = []
    for sess in s.scalars(select(OpeningStockSession).order_by(OpeningStockSession.id.desc())):
        out.append((sess, list(s.scalars(select(OpeningStockLine).where(OpeningStockLine.session_id == sess.id)
                                         .order_by(OpeningStockLine.id)))))
    return out


# ---------------------------------------------------------------- purchase lines (stock from a supplier bill)
def allocate(total: int, weights: list[int]) -> list[int]:
    """Splits `total` paise in proportion to `weights`, exactly (largest remainder, ties by position)."""
    s = sum(weights)
    base = [total * w // s for w in weights]
    rest = total - sum(base)
    for i in sorted(range(len(weights)), key=lambda i: (-(total * weights[i] % s), i))[:rest]:
        base[i] += 1
    return base


def bill_lines(s: Session, purchase_id: int) -> list[PurchaseLine]:
    return list(s.scalars(select(PurchaseLine).where(PurchaseLine.purchase_id == purchase_id).order_by(PurchaseLine.id)))


def post_lines(s: Session, user: User, purchase_id: int, lines: list[dict], received_on: date | None = None) -> list[PurchaseLine]:
    """Adds the lines of a bill and puts the received sheets into stock at their landed cost (line amount plus a share of
    the bill's additional charges, pro rata to line amounts). The lines plus the charges must equal the bill total. A bill
    takes its lines once."""
    if not lines:
        raise ValueError("add at least one line")
    lg._write_lock(s)
    bill = lg.get_or_404(s, Purchase, purchase_id, "bill")
    if bill.voided_at is not None:
        raise ValueError("this bill is voided")
    if bill_lines(s, bill.id):
        raise svc.Conflict("this bill already has its lines")
    prepared = []
    for ln in lines:
        item = lg.get_or_404(s, InventoryItem, ln["item_id"], "item")
        if not item.active or item.kind != "sheet":
            raise ValueError(f"{item.label}: only active sheet items can be bought")
        unit = ln["billing_unit"]
        if unit not in ("kg", "sheet"):
            raise ValueError("billing unit must be kg or sheet")
        billed, price = calc.d(ln["billed_qty"]), calc.d(ln["unit_price"])
        if not billed.is_finite() or billed <= 0 or not price.is_finite() or price < 0 or price > 1_000_000:
            raise ValueError("billed quantity and price must be positive numbers")
        if ln.get("line_amount_rupees") not in (None, ""):
            amount = lg.paise(ln["line_amount_rupees"])
        else:
            amount = half_up(billed * price * 100)
            if amount <= 0:
                raise ValueError("the line amount works out as zero")
        received = whole(ln["received_sheets"], "received sheets")
        density = s.get(Material, item.material_id).density
        calc_kg = calc.plate_weight_kg(item.length_in, item.width_in, item.thickness_mm, received, density)
        measured = None if ln.get("weight_measured_kg") in (None, "") else canon(ln["weight_measured_kg"], "measured weight")
        prepared.append((item, unit, billed, price, amount, received, density, calc_kg, measured))
    amounts = [p[4] for p in prepared]
    charges = bill.additional_charges_paise
    if sum(amounts) + charges != bill.bill_total_paise:
        raise ValueError(f"the lines ({sum(amounts) / 100:,.2f}) plus the charges ({charges / 100:,.2f}) must equal the bill "
                         f"total ({bill.bill_total_paise / 100:,.2f})")
    shares = allocate(charges, amounts)
    when = received_on or bill.received_on or bill.purchase_date
    out = []
    for (item, unit, billed, price, amount, received, density, calc_kg, measured), share in zip(prepared, shares):
        landed = amount + share
        row = PurchaseLine(purchase_id=bill.id, item_id=item.id, billing_unit=unit, billed_qty=billed, unit_price=price,
                           line_amount_paise=amount, received_sheets=received, weight_calc_kg=calc_kg, density_used=density,
                           weight_measured_kg=measured, weight_basis="measured" if measured is not None else "calculated",
                           allocated_charges_paise=share, landed_cost_paise=landed,
                           cost_per_sheet_paise=half_up(Decimal(landed) / received), created_by=user.id)
        s.add(row)
        s.flush()
        put_in(s, user, item.id, "purchase", received, when, total_cost_paise=landed, basis="average",
               ref_purchase_line_id=row.id)
        svc.audit(s, user, "purchase_line", row.id, "create", after={"purchase_id": bill.id, "item_id": item.id,
                                                                       "received_sheets": received, "landed_cost_paise": landed})
        out.append(row)
    return out


def reverse_bill_stock(s: Session, user: User, bill: Purchase, when: date) -> None:
    """Voiding a bill takes its sheets back out at exactly their landed cost - only if all of them are still in stock."""
    lines = bill_lines(s, bill.id)
    if not lines:
        return
    need: dict[int, int] = {}
    cost: dict[int, int] = {}
    for ln in lines:
        need[ln.item_id] = need.get(ln.item_id, 0) + ln.received_sheets
        cost[ln.item_id] = cost.get(ln.item_id, 0) + ln.landed_cost_paise
    stocks = stock_of(s, list(need))
    for item_id, qty in need.items():
        st = stocks[item_id]
        value_left = st.value - cost[item_id]
        # sheets that left went out at the average cost: with too little value left (or value left on no sheets) this
        # bill's cost is partly in what was used
        if st.qty < qty or st.priced_qty < qty or value_left < 0 or (value_left and st.priced_qty == qty):
            label = s.get(InventoryItem, item_id).label
            raise ValueError(f"the sheets of {label} from this bill have been used or adjusted: it cannot be voided")
    for ln in lines:
        # dated like the purchase it undoes: a voided bill never existed, so the finance statements see no trace of it
        origin = s.scalar(select(StockMovement.moved_on).where(StockMovement.ref_purchase_line_id == ln.id,
                                                                StockMovement.type == "purchase")) or when
        put_in(s, user, ln.item_id, "purchase_reversal", -ln.received_sheets, origin, total_cost_paise=-ln.landed_cost_paise,
               basis="average", reason="bill voided", ref_purchase_line_id=ln.id)
