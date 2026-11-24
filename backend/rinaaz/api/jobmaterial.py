"""Material for an order: issue, damage, closeout (worker and owner), shortage resolution, offcut weighing and
reclassification (owner). A worker's responses carry quantities and weights only: never a cost."""
from datetime import date
from decimal import Decimal
from typing import Annotated

from fastapi import APIRouter, Request
from pydantic import BaseModel, Field, StringConstraints
from sqlalchemy import select

from rinaaz import jobcost as jc
from rinaaz.api.deps import DB, Me, guarded, needs
from rinaaz.api.idempotency import run_idempotent
from rinaaz.api.schemas import Note, Reason
from rinaaz.api.serializers import utc
from rinaaz.models import InventoryItem, Job, OffcutRecord, StockShortage, StockShortageResolution
from fastapi import Depends

from rinaaz.models import User

router = APIRouter()
Qty = Annotated[int, Field(ge=1, le=10_000_000)]
Kg = Annotated[Decimal, Field(gt=0, le=1_000_000)]
Dim = Annotated[Decimal, Field(gt=0, le=100000)]
Issuer = Annotated[User, Depends(needs("inventory.issue"))]
Closer = Annotated[User, Depends(needs("inventory.closeout"))]
Resolver = Annotated[User, Depends(needs("shortage.resolve"))]
Reclassifier = Annotated[User, Depends(needs("inventory.reclassify"))]


class IssueIn(BaseModel):
    item_id: int
    qty: Qty
    note: Note | None = None
    moved_on: date | None = None


class DamageIn(BaseModel):
    item_id: int
    qty: Qty
    reason: Reason
    moved_on: date | None = None


class LeftoverIn(BaseModel):
    kind: Annotated[str, StringConstraints(pattern=r"^(offcut|scrap)$")]
    weight_kg: Kg | None = None
    source_item_id: int | None = None
    length_in: Dim | None = None
    width_in: Dim | None = None
    irregular: bool = False
    weight_measured_kg: Kg | None = None
    note: Note | None = None


class CloseoutIn(BaseModel):
    finished_weight_kg: Annotated[Decimal, Field(ge=0, le=1_000_000)] | None = None
    leftovers: Annotated[list[LeftoverIn], Field(max_length=50)] = []
    moved_on: date | None = None


class ResolveIn(BaseModel):
    action: Annotated[str, StringConstraints(pattern=r"^(stock_found|owner_valuation|no_cost_material|entry_error|reversal)$")]
    qty: Qty | None = None
    reason: Reason
    unit_cost_rupees: Annotated[Decimal, Field(ge=0, le=100_000_000, decimal_places=2)] | None = None
    valuation_basis: Note | None = None
    reverses_resolution_id: int | None = None
    moved_on: date | None = None


class WeighIn(BaseModel):
    weight_kg: Kg
    reason: Reason


class ToScrapIn(BaseModel):
    reason: Reason
    weight_kg: Kg | None = None
    moved_on: date | None = None


class ToOffcutIn(BaseModel):
    source_item_id: int
    length_in: Dim
    width_in: Dim
    irregular: bool = False
    weight_measured_kg: Kg | None = None
    reason: Reason
    moved_on: date | None = None


def _labels(s, ids) -> dict[int, str]:
    ids = list(set(ids))
    return {i.id: i.label for i in s.scalars(select(InventoryItem).where(InventoryItem.id.in_(ids)))} if ids else {}


def shortage_out(s, sh: StockShortage, open_qty: int, labels: dict, *, owner: bool) -> dict:
    out = {"id": sh.id, "job_id": sh.job_id, "item_id": sh.item_id, "item": labels.get(sh.item_id), "issued_on": sh.issued_on,
           "attempted_qty": sh.attempted_qty, "covered_qty": sh.covered_qty, "shortage_qty": sh.shortage_qty, "open_qty": open_qty,
           "note": sh.note, "recorded_at": utc(sh.recorded_at)}
    if owner:
        rows = s.scalars(select(StockShortageResolution).where(StockShortageResolution.shortage_id == sh.id).order_by(StockShortageResolution.id))
        out["resolutions"] = [{"id": r.id, "action": r.action, "qty": r.qty, "unit_cost_paise": r.unit_cost_paise,
                               "valuation_basis": r.valuation_basis, "reason": r.reason,
                               "reverses_resolution_id": r.reverses_resolution_id, "at": utc(r.resolved_at)} for r in rows]
    return out


def offcut_out(o: OffcutRecord, label: str | None, value: int, reviewed: bool) -> dict:
    return {"id": o.id, "item_id": o.item_id, "item": label, "job_id": o.origin_job_id, "length_in": o.length_in,
            "width_in": o.width_in, "irregular": o.irregular, "weight_calc_kg": o.weight_calc_kg,
            "weight_measured_kg": o.weight_measured_kg, "weight_basis": o.weight_basis, "valuation_status": o.valuation_status,
            "provisional": o.valuation_status == "provisional" and not reviewed, "provisional_reason": o.provisional_reason,
            "allocated_cost_paise": o.allocated_cost_paise, "value_paise": value}


def closeout_out(co, *, owner: bool) -> dict:
    out = {"id": co.id, "job_id": co.job_id, "status": co.status, "provisional": co.status == "provisional",
           "reasons": co.provisional_reasons or [], "needs_review": co.needs_review, "issued_weight_kg": co.issued_weight_kg,
           "finished_weight_kg": co.finished_weight_kg, "offcut_weight_kg": co.offcut_weight_kg,
           "scrap_weight_kg": co.scrap_weight_kg, "unaccounted_kg": co.unaccounted_kg, "unvalued_qty": co.unvalued_qty,
           "closed_at": utc(co.closed_at)}
    if owner:
        out.update(issued_cost_paise=co.issued_cost_paise, offcut_value_paise=co.offcut_value_paise,
                   material_cost_paise=co.material_cost_paise)
    return out


def _job_material(s, user, job_id: int) -> dict:
    owner = user.role == "owner"
    guarded(lambda: jc._job(s, job_id))
    net = jc.issued_net(s, job_id)
    labels = _labels(s, list(net))
    shorts = jc.job_shortages(s, job_id)
    slabels = _labels(s, [x.item_id for x, _ in shorts])
    co = jc.get_closeout(s, job_id)
    out = {"job_id": job_id, "issued": [{"item_id": i, "item": labels.get(i), "qty": q} for i, q in net.items() if q],
           "shortages": [shortage_out(s, x, o, slabels, owner=owner) for x, o in shorts],
           "open_shortage_qty": sum(o for _, o in shorts), "closeout": closeout_out(co, owner=owner) if co else None}
    if owner:
        cost, unpriced = jc.issued_cost(s, job_id)
        out.update(issued_cost_paise=cost, unpriced_qty=unpriced, damage_paise=jc.damage_cost(s, job_id))
        if co:
            recs = list(s.scalars(select(OffcutRecord).where(OffcutRecord.origin_job_id == job_id)))
            olabels = _labels(s, [r.item_id for r in recs])
            out["offcuts"] = [offcut_out(r, olabels.get(r.item_id), jc.offcut_value(s, r), not jc.is_provisional(s, r)) for r in recs]
    return out


@router.get("/jobs/{job_id}/material")
def job_material(job_id: int, user: Me, s: DB):
    from rinaaz import permissions
    if not permissions.has(user.role, "inventory.view_qty"):
        from fastapi import HTTPException
        raise HTTPException(403, "not allowed")
    return _job_material(s, user, job_id)


@router.post("/jobs/{job_id}/issue", status_code=201)
def issue(job_id: int, body: IssueIn, request: Request, user: Issuer, s: DB):
    def run():
        res = guarded(lambda: jc.issue_material(s, user, job_id=job_id, item_id=body.item_id, qty=body.qty,
                                                moved_on=body.moved_on or date.today(), note=body.note))
        sh = res["shortage"]
        return {"covered": res["covered"], "attempted": body.qty,
                "shortage_qty": sh.shortage_qty if sh else 0,
                "warning": (f"Only {res['covered']} of {body.qty} were in recorded stock. The rest is recorded as a shortage for "
                            "the owner to review; this order's cost stays provisional until then.") if sh else None}
    return run_idempotent(request, s, user, body, run, required=True)


@router.post("/jobs/{job_id}/damage", status_code=201)
def damage(job_id: int, body: DamageIn, request: Request, user: Closer, s: DB):
    def run():
        made = guarded(lambda: jc.damage_for_job(s, user, job_id=job_id, item_id=body.item_id, qty=body.qty, reason=body.reason,
                                                 moved_on=body.moved_on or date.today()))
        return {"qty": sum(-m.qty for m in made)}
    return run_idempotent(request, s, user, body, run, required=True)


@router.post("/jobs/{job_id}/closeout", status_code=201)
def closeout(job_id: int, body: CloseoutIn, request: Request, user: Closer, s: DB):
    def run():
        co = guarded(lambda: jc.closeout(s, user, job_id=job_id, finished_weight_kg=body.finished_weight_kg,
                                         leftovers=[x.model_dump() for x in body.leftovers], when=body.moved_on or date.today()))
        return _job_material(s, user, co.job_id)
    return run_idempotent(request, s, user, body, run, required=True)


# ---------------------------------------------------------------- owner: review
@router.get("/inventory/shortages")
def shortages(user: Resolver, s: DB, open_only: bool = True):
    rows = list(s.scalars(select(StockShortage).order_by(StockShortage.id.desc())))
    pairs = [(r, jc.open_qty(s, r)) for r in rows]
    if open_only:
        pairs = [(r, o) for r, o in pairs if o > 0]
    labels = _labels(s, [r.item_id for r, _ in pairs])
    orders = {j.id: j.order_no for j in s.scalars(select(Job).where(Job.id.in_([r.job_id for r, _ in pairs] or [0])))}
    return {"items": [{**shortage_out(s, r, o, labels, owner=True), "order_no": orders.get(r.job_id)} for r, o in pairs],
            "total": len(pairs)}


@router.post("/inventory/shortages/{shortage_id}/resolve", status_code=201)
def resolve(shortage_id: int, body: ResolveIn, request: Request, user: Resolver, s: DB):
    def run():
        r = guarded(lambda: jc.resolve_shortage(
            s, user, shortage_id, action=body.action, qty=body.qty, reason=body.reason, moved_on=body.moved_on or date.today(),
            unit_cost_rupees=body.unit_cost_rupees, valuation_basis=body.valuation_basis,
            reverses_resolution_id=body.reverses_resolution_id))
        sh = s.get(StockShortage, shortage_id)
        return shortage_out(s, sh, jc.open_qty(s, sh), _labels(s, [sh.item_id]), owner=True) | {"resolution_id": r.id}
    return run_idempotent(request, s, user, body, run, required=True)


@router.get("/inventory/offcuts")
def offcuts(user: Resolver, s: DB, provisional_only: bool = False):
    recs = list(s.scalars(select(OffcutRecord).order_by(OffcutRecord.id.desc())))
    labels = _labels(s, [r.item_id for r in recs])
    out = []
    for r in recs:
        value = jc.offcut_value(s, r)
        row = offcut_out(r, labels.get(r.item_id), value, not jc.is_provisional(s, r))
        if not provisional_only or row["provisional"]:
            out.append(row)
    return {"items": out, "total": len(out)}


@router.post("/inventory/offcuts/{offcut_id}/weigh", status_code=201)
def weigh(offcut_id: int, body: WeighIn, user: Resolver, s: DB):
    ev = guarded(lambda: jc.weigh_offcut(s, user, offcut_id, weight_kg=body.weight_kg, reason=body.reason))
    return {"offcut_id": offcut_id, "old_value_paise": ev.old_value_paise, "new_value_paise": ev.new_value_paise,
            "delta_paise": ev.delta_paise}


@router.post("/inventory/offcuts/{offcut_id}/to-scrap", status_code=201)
def to_scrap(offcut_id: int, body: ToScrapIn, user: Reclassifier, s: DB):
    row = guarded(lambda: jc.reclassify_offcut_to_scrap(s, user, offcut_id, reason=body.reason, when=body.moved_on or date.today(),
                                                       weight_kg=body.weight_kg))
    return {"offcut_id": offcut_id, "kind_after": row.kind_after, "weight_kg": row.weight_kg}


@router.post("/jobs/{job_id}/scrap-to-offcut", status_code=201)
def to_offcut(job_id: int, body: ToOffcutIn, user: Reclassifier, s: DB):
    rec = guarded(lambda: jc.reclassify_scrap_to_offcut(
        s, user, job_id=job_id, source_item_id=body.source_item_id, reason=body.reason, when=body.moved_on or date.today(),
        spec={"length_in": body.length_in, "width_in": body.width_in, "irregular": body.irregular,
              "weight_measured_kg": body.weight_measured_kg}))
    return {"offcut_id": rec.id, "value_paise": rec.allocated_cost_paise}


@router.get("/inventory/needs-review")
def needs_review(user: Resolver, s: DB):
    shorts = [(r, jc.open_qty(s, r)) for r in s.scalars(select(StockShortage))]
    open_ = [r for r, o in shorts if o > 0]
    provisional = [r for r in s.scalars(select(OffcutRecord)) if jc.is_provisional(s, r)]
    from rinaaz.models import JobMaterialCloseout
    flagged = list(s.scalars(select(JobMaterialCloseout).where(JobMaterialCloseout.status == "provisional")))
    return {"open_shortages": len(open_), "provisional_offcuts": len(provisional), "provisional_closeouts": len(flagged),
            "total": len(open_) + len(provisional)}
