"""Inventory routes. A worker sees item names and quantities (and low-stock flags) only; cost, value, movements, openings,
adjustments and counts are owner capabilities (spec C.13)."""
from datetime import date

from fastapi import APIRouter, Request
from pydantic import BaseModel, Field, StringConstraints
from decimal import Decimal
from typing import Annotated

from rinaaz import inventory as inv
from rinaaz.api.deps import DB, InventoryAdmin, InventoryViewer, Me, SupplierManager, guarded
from rinaaz.api.idempotency import run_idempotent
from rinaaz.api.ledger_out import user_map
from rinaaz.api.payments import Limit, Offset
from rinaaz.api.schemas import Note, Reason
from rinaaz.api.serializers import utc
from rinaaz.models import InventoryItem, Material, PurchaseLine

router = APIRouter()
Dim = Annotated[Decimal, Field(gt=0, le=100000)]
Qty = Annotated[int, Field(ge=1, le=10_000_000)]
Money = Annotated[Decimal, Field(ge=0, le=100_000_000, decimal_places=2)]


class MaterialIn(BaseModel):
    name: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=64)]
    density: Annotated[Decimal, Field(gt=0, le=100)]
    kind: Annotated[str, StringConstraints(strip_whitespace=True, max_length=20)] | None = None


class DensityIn(BaseModel):
    density: Annotated[Decimal, Field(gt=0, le=100)]
    effective_from: date | None = None


class MaterialPatch(BaseModel):
    active: bool


class ItemIn(BaseModel):
    material_id: int
    thickness_mm: Dim
    length_in: Dim
    width_in: Dim
    kind: Annotated[str, StringConstraints(pattern=r"^(sheet|offcut)$")] = "sheet"
    min_stock_qty: Annotated[int, Field(ge=0, le=10_000_000)] | None = None


class ItemPatch(BaseModel):
    min_stock_qty: Annotated[int, Field(ge=0, le=10_000_000)] | None = None
    active: bool | None = None


class AdjustIn(BaseModel):
    item_id: int
    kind: Annotated[str, StringConstraints(pattern=r"^(plus|minus|damage_general)$")]
    qty: Qty
    reason: Reason
    moved_on: date | None = None
    unit_cost_rupees: Money | None = None


class CountLineIn(BaseModel):
    item_id: int
    counted_qty: Annotated[int, Field(ge=0, le=10_000_000)]
    reason: Note | None = None


class CountIn(BaseModel):
    count_date: date | None = None
    note: Note | None = None
    lines: Annotated[list[CountLineIn], Field(min_length=1, max_length=500)]


class OpeningIn(BaseModel):
    count_date: date
    note: Note | None = None


class OpeningLineIn(BaseModel):
    item_id: int
    qty: Qty
    unit_cost_rupees: Money | None = None
    weight_kg: Dim | None = None
    note: Note | None = None


class OpeningLinesIn(BaseModel):
    lines: Annotated[list[OpeningLineIn], Field(max_length=500)]


class BillLineIn(BaseModel):
    item_id: int
    billing_unit: Annotated[str, StringConstraints(pattern=r"^(kg|sheet)$")]
    billed_qty: Dim
    unit_price: Annotated[Decimal, Field(ge=0, le=1_000_000)]
    received_sheets: Qty
    line_amount_rupees: Money | None = None
    weight_measured_kg: Dim | None = None


class BillLinesIn(BaseModel):
    lines: Annotated[list[BillLineIn], Field(min_length=1, max_length=100)]
    received_on: date | None = None


# ---------------------------------------------------------------- shaping
def item_out(row: dict, mat: str | None, *, owner: bool) -> dict:
    i, st = row["item"], row["stock"]
    out = {"id": i.id, "label": i.label, "material_id": i.material_id, "material": mat, "thickness_mm": i.thickness_mm,
           "length_in": i.length_in, "width_in": i.width_in, "kind": i.kind, "on_hand": st.qty,
           "min_stock_qty": i.min_stock_qty, "low": row["low"], "active": i.active}
    if owner:
        avg = st.average_paise
        out.update(irregular=i.irregular, unpriced_qty=st.unpriced_qty, value_paise=st.value,
                   average_cost_paise=None if avg is None else round(avg, 2))
    return out


def movement_out(m, label: str | None, users: dict) -> dict:
    return {"id": m.id, "item_id": m.item_id, "item": label, "moved_on": m.moved_on, "type": m.type, "qty": m.qty,
            "unit_cost_paise": m.unit_cost_paise, "total_cost_paise": m.total_cost_paise, "cost_status": m.cost_status,
            "reason": m.reason, "ref_purchase_line_id": m.ref_purchase_line_id, "ref_job_id": m.ref_job_id,
            "ref_session_id": m.ref_session_id, "ref_count_id": m.ref_count_id, "created_by": users.get(m.created_by),
            "created_at": utc(m.created_at)}


def _mats(s) -> dict[int, str]:
    from sqlalchemy import select
    return {m.id: m.name for m in s.scalars(select(Material))}


def _labels(s, ids) -> dict[int, str]:
    from sqlalchemy import select
    ids = list(set(ids))
    return {i.id: i.label for i in s.scalars(select(InventoryItem).where(InventoryItem.id.in_(ids)))} if ids else {}


def line_out(l: PurchaseLine, label: str | None) -> dict:
    return {"id": l.id, "item_id": l.item_id, "item": label, "billing_unit": l.billing_unit, "billed_qty": l.billed_qty,
            "unit_price": l.unit_price, "line_amount_paise": l.line_amount_paise, "received_sheets": l.received_sheets,
            "weight_calc_kg": l.weight_calc_kg, "density_used": l.density_used, "weight_measured_kg": l.weight_measured_kg,
            "weight_basis": l.weight_basis, "estimated_weight": l.weight_basis == "calculated",
            "allocated_charges_paise": l.allocated_charges_paise, "landed_cost_paise": l.landed_cost_paise,
            "cost_per_sheet_paise": l.cost_per_sheet_paise}


# ---------------------------------------------------------------- materials (owner)
@router.get("/inventory/materials")
def materials(user: InventoryAdmin, s: DB):
    from sqlalchemy import select
    return {"items": [{"id": m.id, "name": m.name, "density": m.density, "kind": m.kind, "active": m.active}
                      for m in s.scalars(select(Material).order_by(Material.id))]}


@router.post("/inventory/materials", status_code=201)
def add_material(body: MaterialIn, user: InventoryAdmin, s: DB):
    m = guarded(lambda: inv.add_material(s, user, name=body.name, density=body.density, kind=body.kind or "sheet metal"))
    return {"id": m.id, "name": m.name, "density": m.density, "kind": m.kind, "active": m.active}


@router.post("/inventory/materials/{material_id}/density")
def density(material_id: int, body: DensityIn, user: InventoryAdmin, s: DB):
    m = guarded(lambda: inv.set_density(s, user, material_id, body.density, body.effective_from))
    return {"id": m.id, "name": m.name, "density": m.density, "kind": m.kind, "active": m.active}


@router.patch("/inventory/materials/{material_id}")
def material_active(material_id: int, body: MaterialPatch, user: InventoryAdmin, s: DB):
    m = guarded(lambda: inv.set_material_active(s, user, material_id, body.active))
    return {"id": m.id, "name": m.name, "density": m.density, "kind": m.kind, "active": m.active}


# ---------------------------------------------------------------- items
@router.get("/inventory/items")
def items(user: InventoryViewer, s: DB, q: str = "", low_only: bool = False, material_id: int | None = None,
          include_inactive: bool = False):
    owner = user.role == "owner"
    rows = inv.list_items(s, q=q, low_only=low_only, material_id=material_id, include_inactive=include_inactive and owner)
    mats = _mats(s)
    out = {"items": [item_out(r, mats.get(r["item"].material_id), owner=owner) for r in rows], "total": len(rows)}
    if owner:
        out["total_value_paise"] = sum(r["stock"].value for r in rows)
    return out


@router.post("/inventory/items", status_code=201)
def add_item(body: ItemIn, user: InventoryAdmin, s: DB):
    i = guarded(lambda: inv.create_item(s, user, **body.model_dump()))
    return item_out({"item": i, "stock": inv.Stock(), "low": False}, _mats(s).get(i.material_id), owner=True)


@router.patch("/inventory/items/{item_id}")
def edit_item(item_id: int, body: ItemPatch, user: InventoryAdmin, s: DB):
    i = guarded(lambda: inv.update_item(s, user, item_id, **body.model_dump(exclude_unset=True)))
    st = inv.stock_of(s, [i.id])[i.id]
    return item_out({"item": i, "stock": st, "low": i.min_stock_qty is not None and st.qty <= i.min_stock_qty},
                    _mats(s).get(i.material_id), owner=True)


@router.get("/inventory/items/{item_id}")
def item_detail(item_id: int, user: InventoryViewer, s: DB):
    owner = user.role == "owner"
    i = guarded(lambda: inv.lg.get_or_404(s, InventoryItem, item_id, "item"))
    st = inv.stock_of(s, [i.id])[i.id]
    out = item_out({"item": i, "stock": st, "low": i.min_stock_qty is not None and st.qty <= i.min_stock_qty},
                   _mats(s).get(i.material_id), owner=owner)
    if owner:
        rows, total = inv.list_movements(s, item_id=i.id, limit=100)
        users = user_map(s, [m.created_by for m in rows])
        out["movements"] = [movement_out(m, i.label, users) for m in rows]
    return out


@router.get("/inventory/movements")
def movements(user: InventoryAdmin, s: DB, item_id: int | None = None, type: str | None = None, start: date | None = None,
              end: date | None = None, limit: Limit = 50, offset: Offset = 0):
    rows, total = inv.list_movements(s, item_id=item_id, mtype=type, start=start, end=end, limit=limit, offset=offset)
    users, labels = user_map(s, [m.created_by for m in rows]), _labels(s, [m.item_id for m in rows])
    return {"items": [movement_out(m, labels.get(m.item_id), users) for m in rows], "total": total}


# ---------------------------------------------------------------- adjustments and counts (owner)
@router.post("/inventory/adjustments", status_code=201)
def adjust(body: AdjustIn, request: Request, user: InventoryAdmin, s: DB):
    def run():
        made = guarded(lambda: inv.adjust(s, user, item_id=body.item_id, kind=body.kind, qty=body.qty, reason=body.reason,
                                          moved_on=body.moved_on or date.today(), unit_cost_rupees=body.unit_cost_rupees))
        labels, users = _labels(s, [m.item_id for m in made]), user_map(s, [user.id])
        return {"movements": [movement_out(m, labels.get(m.item_id), users) for m in made]}
    return run_idempotent(request, s, user, body, run, required=True)


def _count_out(s, c, lines) -> dict:
    labels = _labels(s, [l.item_id for l in lines])
    return {"id": c.id, "count_date": c.count_date, "note": c.note, "created_at": utc(c.created_at),
            "lines": [{"item_id": l.item_id, "item": labels.get(l.item_id), "expected_qty": l.expected_qty,
                       "counted_qty": l.counted_qty, "variance_qty": l.variance_qty, "reason": l.reason} for l in lines]}


@router.post("/inventory/counts", status_code=201)
def count(body: CountIn, request: Request, user: InventoryAdmin, s: DB):
    def run():
        c = guarded(lambda: inv.record_count(s, user, count_date=body.count_date or date.today(), note=body.note,
                                             lines=[l.model_dump() for l in body.lines]))
        return _count_out(s, *inv.count_detail(s, c.id))
    return run_idempotent(request, s, user, body, run, required=True)


@router.get("/inventory/counts")
def counts(user: InventoryAdmin, s: DB):
    return {"items": [{"id": c.id, "count_date": c.count_date, "note": c.note} for c in inv.list_counts(s)]}


@router.get("/inventory/counts/{count_id}")
def count_detail(count_id: int, user: InventoryAdmin, s: DB):
    return _count_out(s, *guarded(lambda: inv.count_detail(s, count_id)))


# ---------------------------------------------------------------- opening stock (owner)
def _opening_out(s, sess, lines) -> dict:
    labels = _labels(s, [l.item_id for l in lines])
    return {"id": sess.id, "count_date": sess.count_date, "status": sess.status, "note": sess.note,
            "finalized_at": utc(sess.finalized_at),
            "lines": [{"item_id": l.item_id, "item": labels.get(l.item_id), "qty": l.qty, "unit_cost_paise": l.unit_cost_paise,
                       "priced": l.unit_cost_paise is not None, "weight_kg": l.weight_kg, "note": l.note} for l in lines]}


@router.get("/inventory/opening")
def opening(user: InventoryAdmin, s: DB):
    return {"items": [_opening_out(s, sess, lines) for sess, lines in inv.opening_sessions(s)]}


@router.post("/inventory/opening", status_code=201)
def create_opening(body: OpeningIn, user: InventoryAdmin, s: DB):
    sess = guarded(lambda: inv.create_opening(s, user, count_date=body.count_date, note=body.note))
    return _opening_out(s, sess, [])


@router.put("/inventory/opening/{session_id}/lines")
def opening_lines(session_id: int, body: OpeningLinesIn, user: InventoryAdmin, s: DB):
    rows = guarded(lambda: inv.set_opening_lines(s, user, session_id, [l.model_dump() for l in body.lines]))
    return _opening_out(s, inv.lg.get_or_404(s, inv.OpeningStockSession, session_id, "opening stock"), rows)


@router.post("/inventory/opening/{session_id}/finalize")
def finalize(session_id: int, user: InventoryAdmin, s: DB):
    sess = guarded(lambda: inv.finalize_opening(s, user, session_id))
    from sqlalchemy import select
    lines = list(s.scalars(select(inv.OpeningStockLine).where(inv.OpeningStockLine.session_id == sess.id)))
    return _opening_out(s, sess, lines)


# ---------------------------------------------------------------- the lines of a supplier bill
@router.get("/purchases/{purchase_id}/lines")
def lines(purchase_id: int, user: SupplierManager, s: DB):
    guarded(lambda: inv.lg.get_or_404(s, inv.Purchase, purchase_id, "bill"))
    rows = inv.bill_lines(s, purchase_id)
    labels = _labels(s, [l.item_id for l in rows])
    return {"items": [line_out(l, labels.get(l.item_id)) for l in rows]}


@router.post("/purchases/{purchase_id}/lines", status_code=201)
def post_lines(purchase_id: int, body: BillLinesIn, request: Request, user: SupplierManager, s: DB):
    def run():
        rows = guarded(lambda: inv.post_lines(s, user, purchase_id, [l.model_dump() for l in body.lines], body.received_on))
        labels = _labels(s, [l.item_id for l in rows])
        return {"items": [line_out(l, labels.get(l.item_id)) for l in rows]}
    return run_idempotent(request, s, user, body, run, required=True)
