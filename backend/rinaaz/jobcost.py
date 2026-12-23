"""Material for a job (spec C.5a-C.5c, D.3, D.4): issue to an order, shortages and their resolution, the closeout with
offcut valuation by weight share, scrap, damage, and the owner's corrections.

Rules kept here:
* A worker may always issue. Stock the ledger does not have is recorded as a SHORTAGE (immutable, no cost, the ledger never
  goes negative); the job's closeout stays provisional until the owner resolves it.
* The cost of an issue is the item's average at that moment and never changes. The job's material cost = cost issued minus
  the value of offcuts returned (issued cost x offcut weight / issued weight, half-up). An irregular offcut with no measured
  weight is valued 0 and is provisional: its bounding rectangle is never taken as its area.
* Scrap has no book value; its cost stays in the job's material cost.
* Provisional figures may change when reviewed; a closeout that is final is frozen (trigger) and never restated: later
  corrections are dated events (reclassification, a reversal).
Callers own the transaction; every write is audited and takes the shared write lock first."""
from datetime import date, datetime, timezone
from decimal import ROUND_DOWN, Decimal

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from rinaaz import calc
from rinaaz import inventory as inv
from rinaaz import ledger as lg
from rinaaz import services as svc
from rinaaz.models import (InventoryItem, Job, JobMaterialCloseout, LeftoverClassification, Material, OffcutRecord,
                           OffcutValuationEvent, ScrapMovement, ScrapSale, StockMovement, StockShortage,
                           StockShortageResolution, User)

ISSUE_STATES = ("pending", "in_progress")
CLOSEOUT_STATES = ("in_progress", "completed", "cancelled")
PLAUSIBLE = Decimal("1.02")                                   # offcut + scrap + finished above 102 % of issued: review
JOB_TYPES = ("issue", "return_unused")


def _job(s: Session, job_id: int) -> Job:
    job = lg.get_or_404(s, Job, job_id, "order")
    if job.deleted_at is not None:
        raise svc.NotFound(f"order {job_id}")
    return job


def _sheet_kg(item: InventoryItem, density) -> Decimal:
    return calc.plate_weight_kg(item.length_in, item.width_in, item.thickness_mm, 1, density)


# ---------------------------------------------------------------- what has been issued to a job
def issued_net(s: Session, job_id: int) -> dict[int, int]:
    """{item_id: sheets issued net of returns}."""
    rows = s.execute(select(StockMovement.item_id, func.sum(StockMovement.qty)).where(
        StockMovement.ref_job_id == job_id, StockMovement.type.in_(JOB_TYPES)).group_by(StockMovement.item_id)).all()
    return {i: -int(q) for i, q in rows if q}


def issued_cost(s: Session, job_id: int) -> tuple[int, int]:
    """(cost in paise of the priced units issued net of returns, unpriced units issued net)."""
    rows = s.execute(select(StockMovement.cost_status, func.sum(StockMovement.qty), func.coalesce(func.sum(StockMovement.total_cost_paise), 0))
                     .where(StockMovement.ref_job_id == job_id, StockMovement.type.in_(JOB_TYPES))
                     .group_by(StockMovement.cost_status)).all()
    cost = sum(-int(t) for st, q, t in rows if st == "priced")
    unpriced = sum(-int(q) for st, q, t in rows if st == "unpriced")
    return cost, unpriced


def damage_cost(s: Session, job_id: int) -> int:
    """Damage charged to the job (a direct job cost, never part of material cost)."""
    total = s.scalar(select(func.coalesce(func.sum(StockMovement.total_cost_paise), 0)).where(
        StockMovement.ref_job_id == job_id, StockMovement.type == "damage_job"))
    return -int(total or 0)


def open_qty(s: Session, shortage: StockShortage) -> int:
    rows = list(s.scalars(select(StockShortageResolution).where(StockShortageResolution.shortage_id == shortage.id)))
    reversed_ids = {r.reverses_resolution_id for r in rows if r.action == "reversal"}
    taken = sum(r.qty for r in rows if r.action != "reversal" and r.id not in reversed_ids)
    return shortage.shortage_qty - taken


def open_shortages(s: Session) -> list[tuple[StockShortage, int]]:
    """[(shortage, sheets still open)] for the owner to settle, newest first. A deleted order's are only history."""
    rows = s.scalars(select(StockShortage).join(Job, Job.id == StockShortage.job_id).where(Job.deleted_at.is_(None))
                     .order_by(StockShortage.id.desc()))
    return [(r, left) for r in rows if (left := open_qty(s, r)) > 0]


def job_shortages(s: Session, job_id: int) -> list[tuple[StockShortage, int]]:
    rows = s.scalars(select(StockShortage).where(StockShortage.job_id == job_id).order_by(StockShortage.id))
    return [(r, open_qty(s, r)) for r in rows]


# ---------------------------------------------------------------- issue and damage
def issue_material(s: Session, user: User, *, job_id: int, item_id: int, qty: int, moved_on: date,
                   note: str | None = None) -> dict:
    """Issues `qty` sheets to an order that has not been completed. Never blocked: what the ledger cannot cover becomes
    an unverified shortage with no cost."""
    inv.whole(qty, "quantity")
    lg._write_lock(s)
    job = _job(s, job_id)
    if job.status not in ISSUE_STATES:
        raise ValueError("material can be issued only to a pending or in-progress order")
    if s.scalar(select(JobMaterialCloseout.id).where(JobMaterialCloseout.job_id == job.id)) is not None:
        raise ValueError("this order has been closed out")
    item = lg.get_or_404(s, InventoryItem, item_id, "item")
    if not item.active:
        raise ValueError("this item is switched off")
    covered = min(qty, inv.stock_of(s, [item.id])[item.id].qty)
    shortage = None
    refs: dict = {"ref_job_id": job.id}
    if qty > covered:
        shortage = StockShortage(item_id=item.id, job_id=job.id, issued_on=moved_on, attempted_qty=qty, covered_qty=covered,
                                 shortage_qty=qty - covered, note=lg.clean(note), recorded_by=user.id)
        s.add(shortage)
        s.flush()
        svc.audit(s, user, "stock_shortage", shortage.id, "create", after={
            "job_id": job.id, "item_id": item.id, "attempted": qty, "covered": covered, "shortage": qty - covered})
        refs["ref_shortage_id"] = shortage.id
    moves = inv.take_out(s, user, item.id, "issue", covered, moved_on, **refs) if covered else []
    return {"movements": moves, "shortage": shortage, "covered": covered}


def damage_for_job(s: Session, user: User, *, job_id: int, item_id: int, qty: int, reason: str, moved_on: date) -> list[StockMovement]:
    """Damaged material charged to the job's direct cost (counted once: it is one movement)."""
    inv.whole(qty, "quantity")
    lg._write_lock(s)
    job = _job(s, job_id)
    if job.status not in CLOSEOUT_STATES + ISSUE_STATES:
        raise ValueError("this order cannot take a damage charge")
    lg.get_or_404(s, InventoryItem, item_id, "item")
    return inv.take_out(s, user, item_id, "damage_job", qty, moved_on, reason=reason, ref_job_id=job.id)


# ---------------------------------------------------------------- offcut creation (shared by closeout and reclassification)
def _regular_offcut_item(s: Session, user: User, src: InventoryItem, length: Decimal, width: Decimal) -> InventoryItem:
    found = s.scalar(select(InventoryItem).where(
        InventoryItem.material_id == src.material_id, InventoryItem.thickness_mm == src.thickness_mm,
        InventoryItem.length_in == length, InventoryItem.width_in == width, InventoryItem.kind == "offcut",
        InventoryItem.irregular.is_(False)))
    if found is not None:
        if not found.active:
            found.active = True
        return found
    return inv.create_item(s, user, material_id=src.material_id, thickness_mm=src.thickness_mm, length_in=length,
                           width_in=width, kind="offcut")


def _make_offcut(s: Session, user: User, *, job: Job, closeout: JobMaterialCloseout, src: InventoryItem, spec: dict,
                 issued_cost_paise: int, issued_weight: Decimal, when: date, movement_type: str,
                 cap_value: int | None = None) -> tuple[OffcutRecord, StockMovement]:
    mat = s.get(Material, src.material_id)
    length, width = inv.canon(spec["length_in"], "length"), inv.canon(spec["width_in"], "width")
    irregular = bool(spec.get("irregular"))
    calc_kg = None if irregular else calc.plate_weight_kg(length, width, src.thickness_mm, 1, mat.density)
    measured = None if spec.get("weight_measured_kg") in (None, "") else inv.canon(spec["weight_measured_kg"], "measured weight")
    weight = measured if measured is not None else calc_kg                  # an irregular piece with no weighing has none
    reason = None
    if weight is None:
        allocated, status, reason = 0, "provisional", "weight not established"
    else:
        if issued_weight <= 0:
            raise ValueError("the weight of the material issued is unknown, so the offcut cannot be valued")
        if weight > issued_weight:
            raise ValueError("an offcut cannot weigh more than the material issued")
        allocated = inv.half_up(Decimal(issued_cost_paise) * weight / issued_weight)
        if cap_value is not None:
            allocated = min(allocated, max(cap_value, 0))
        status = "final"
    item = (inv.create_item(s, user, material_id=src.material_id, thickness_mm=src.thickness_mm, length_in=length,
                            width_in=width, kind="offcut", irregular=True)
            if irregular else _regular_offcut_item(s, user, src, length, width))
    mv = inv.put_in(s, user, item.id, movement_type, 1, when, total_cost_paise=allocated, basis="average", ref_job_id=job.id)
    rec = OffcutRecord(item_id=item.id, offcut_movement_id=mv.id, origin_job_id=job.id, origin_closeout_id=closeout.id,
                       origin_item_id=src.id, length_in=length, width_in=width, irregular=irregular, weight_calc_kg=calc_kg,
                       density_used=mat.density, weight_measured_kg=measured,
                       weight_basis="measured" if measured is not None else "calculated",
                       measurement_note=lg.clean(spec.get("note")), issued_cost_paise=issued_cost_paise,
                       issued_weight_kg=issued_weight, allocation_basis="weight_share", allocated_cost_paise=allocated,
                       valuation_status=status, provisional_reason=reason, recorded_by=user.id)
    s.add(rec)
    s.flush()
    svc.audit(s, user, "offcut", rec.id, "create", after={"job_id": job.id, "item_id": item.id, "allocated_cost_paise": allocated,
                                                          "valuation_status": status})
    return rec, mv


def _classify(s, user, closeout, job_id, *, offcut=None, scrap=None, before, after, weight, initial, reason=None) -> LeftoverClassification:
    row = LeftoverClassification(closeout_id=closeout.id, job_id=job_id, offcut_record_id=offcut.id if offcut else None,
                                 scrap_movement_id=scrap.id if scrap else None, kind_before=before, kind_after=after,
                                 weight_kg=weight, initial=initial, reason=lg.clean(reason), user_id=user.id,
                                 role_at_time=user.role)
    s.add(row)
    s.flush()
    return row


# ---------------------------------------------------------------- closeout
def closeout(s: Session, user: User, *, job_id: int, finished_weight_kg=None, leftovers: list[dict], when: date) -> JobMaterialCloseout:
    """Closes out the material of an order: the finished weight and every leftover, classified as a reusable offcut or scrap.
    A worker may do this; only the owner can change a classification afterwards."""
    lg._write_lock(s)
    job = _job(s, job_id)
    if job.status not in CLOSEOUT_STATES:
        raise ValueError("close out an order once work has started")
    if s.scalar(select(JobMaterialCloseout.id).where(JobMaterialCloseout.job_id == job.id)) is not None:
        raise svc.Conflict("this order has already been closed out")
    net = {i: q for i, q in issued_net(s, job.id).items() if q > 0}
    if not net:
        raise ValueError("nothing was issued to this order")
    if finished_weight_kg in (None, ""):
        finished_weight_kg = job.final_weight_kg
    if finished_weight_kg is None and job.status != "cancelled":
        raise ValueError("enter the finished weight")
    finished = Decimal(0) if finished_weight_kg in (None, "") else calc.d(finished_weight_kg)
    if not finished.is_finite() or finished < 0:
        raise ValueError("the finished weight cannot be negative")
    items = {i.id: i for i in s.scalars(select(InventoryItem).where(InventoryItem.id.in_(list(net))))}
    issued_weight = sum((_sheet_kg(items[i], s.get(Material, items[i].material_id).density) * q for i, q in net.items()), Decimal(0))
    cost, unpriced = issued_cost(s, job.id)
    co = JobMaterialCloseout(job_id=job.id, issued_weight_kg=issued_weight, finished_weight_kg=finished, offcut_weight_kg=Decimal(0),
                             scrap_weight_kg=Decimal(0), unaccounted_kg=issued_weight - finished, issued_cost_paise=cost,
                             offcut_value_paise=0, material_cost_paise=cost, unvalued_qty=0, status="provisional",
                             provisional_reasons=[], needs_review=False, closed_by=user.id)
    s.add(co)
    s.flush()
    offcut_kg = scrap_kg = Decimal(0)
    allocated_total = 0
    for sp in leftovers:
        kind = sp.get("kind")
        if kind == "scrap":
            kg = calc.d(sp.get("weight_kg"))
            if not kg.is_finite() or kg <= 0:
                raise ValueError("scrap weight must be greater than 0")
            mv = ScrapMovement(moved_on=when, kg=kg, source="job_closeout", job_id=job.id, created_by=user.id)
            s.add(mv)
            s.flush()
            _classify(s, user, co, job.id, scrap=mv, before=None, after="scrap", weight=kg, initial=True)
            scrap_kg += kg
        elif kind == "offcut":
            src = items.get(sp.get("source_item_id"))
            if src is None:
                raise ValueError("say which issued sheet the offcut was cut from")
            rec, _ = _make_offcut(s, user, job=job, closeout=co, src=src, spec=sp, issued_cost_paise=cost, issued_weight=issued_weight,
                                  when=when, movement_type="offcut_in", cap_value=cost - allocated_total)
            allocated_total += rec.allocated_cost_paise
            w = rec.weight_measured_kg if rec.weight_measured_kg is not None else (rec.weight_calc_kg or Decimal(0))
            offcut_kg += w
            _classify(s, user, co, job.id, offcut=rec, before=None, after="offcut", weight=w, initial=True)
        else:
            raise ValueError("a leftover is either an offcut or scrap")
    co.offcut_weight_kg, co.scrap_weight_kg = offcut_kg, scrap_kg
    co.unaccounted_kg = issued_weight - finished - offcut_kg - scrap_kg
    co.needs_review = bool(issued_weight > 0 and finished + offcut_kg + scrap_kg > issued_weight * PLAUSIBLE)
    s.flush()
    svc.audit(s, user, "material_closeout", co.id, "create", after={"job_id": job.id, "issued_weight_kg": str(issued_weight)})
    return refresh(s, co)


def refresh(s: Session, co: JobMaterialCloseout) -> JobMaterialCloseout:
    """Recomputes a PROVISIONAL closeout from the ledger and the offcut records; a final one is never touched."""
    if co.status == "final":
        return co
    cost, unpriced = issued_cost(s, co.job_id)
    recs = list(s.scalars(select(OffcutRecord).where(OffcutRecord.origin_job_id == co.job_id,
                                                      OffcutRecord.origin_closeout_id == co.id)))
    deltas = dict(s.execute(select(OffcutValuationEvent.offcut_id, func.sum(OffcutValuationEvent.delta_paise))
                            .where(OffcutValuationEvent.offcut_id.in_([r.id for r in recs] or [0]))
                            .group_by(OffcutValuationEvent.offcut_id)).all())
    reviewed = set(deltas)
    offcut_value = sum(r.allocated_cost_paise + int(deltas.get(r.id, 0)) for r in recs)
    open_total = sum(o for _, o in job_shortages(s, co.job_id))
    reasons = []
    if open_total:
        reasons.append("open stock shortage")
    if unpriced:
        reasons.append("material issued from stock whose cost is not set")
    if any(r.valuation_status == "provisional" and r.id not in reviewed for r in recs):
        reasons.append("offcut weight not established")
    if co.needs_review:
        reasons.append("weights do not add up (more than 2 % over the issued weight)")
    co.issued_cost_paise, co.offcut_value_paise = cost, offcut_value
    co.material_cost_paise, co.unvalued_qty = cost - offcut_value, open_total
    co.provisional_reasons = reasons
    co.status = "provisional" if reasons else "final"
    s.flush()
    return co


def get_closeout(s: Session, job_id: int) -> JobMaterialCloseout | None:
    return s.scalar(select(JobMaterialCloseout).where(JobMaterialCloseout.job_id == job_id))


# ---------------------------------------------------------------- shortage resolution (owner)
def resolve_shortage(s: Session, user: User, shortage_id: int, *, action: str, qty: int | None, reason: str,
                     moved_on: date, unit_cost_rupees=None, valuation_basis: str | None = None,
                     reverses_resolution_id: int | None = None) -> StockShortageResolution:
    reason = lg.reason_text(reason)
    lg._write_lock(s)
    sh = lg.get_or_404(s, StockShortage, shortage_id, "shortage")
    job = _job(s, sh.job_id)
    ids: list[int] = []
    unit: int | None = None
    if action == "reversal":
        co_now = get_closeout(s, job.id)
        if co_now is not None and co_now.status == "final":
            raise ValueError("this order's material cost is final and is never restated: record a correction as an adjustment instead")
        orig = lg.get_or_404(s, StockShortageResolution, reverses_resolution_id or 0, "resolution")
        if orig.shortage_id != sh.id or orig.action == "reversal":
            raise ValueError("that is not a resolution of this shortage")
        if s.scalar(select(StockShortageResolution.id).where(StockShortageResolution.reverses_resolution_id == orig.id)) is not None:
            raise ValueError("that resolution has already been reversed")
        qty, unit = orig.qty, orig.unit_cost_paise
        for mid in orig.resulting_movement_ids or []:
            m = s.get(StockMovement, mid)
            if m.type == "issue":                      # undo the issue: the units and their cost come back to the job
                ids.append(inv.put_in(s, user, m.item_id, "return_unused", -m.qty, moved_on,
                                      total_cost_paise=None if m.total_cost_paise is None else -m.total_cost_paise,
                                      basis=m.unit_cost_basis, ref_job_id=job.id, ref_shortage_id=sh.id).id)
                if orig.action == "owner_valuation":   # and the stock that was added only to be issued goes again
                    ids.append(inv.put_in(s, user, m.item_id, "adjust_minus", m.qty, moved_on,
                                          total_cost_paise=m.total_cost_paise, basis=m.unit_cost_basis,
                                          reason=f"reversal of a stock shortage resolution: {reason}", ref_shortage_id=sh.id).id)
    else:
        if action not in ("stock_found", "owner_valuation", "no_cost_material", "entry_error"):
            raise ValueError("unknown resolution")
        qty = inv.whole(qty, "quantity")
        left = open_qty(s, sh)
        if qty > left:
            raise ValueError(f"only {left} of this shortage is still open")
        if action == "stock_found":
            # the missing stock has been recorded (a purchase or an adjustment) and is now issued at its average
            ids = [m.id for m in inv.take_out(s, user, sh.item_id, "issue", qty, moved_on, ref_job_id=job.id, ref_shortage_id=sh.id)]
        elif action == "owner_valuation":
            if unit_cost_rupees in (None, ""):
                raise ValueError("enter the cost per sheet")
            basis = lg.reason_text(valuation_basis) if valuation_basis else None
            if not basis:
                raise ValueError("state the basis of the valuation (a quote, the last price paid ...)")
            valuation_basis = basis
            unit = inv._unit_paise(unit_cost_rupees)
            total = qty * unit
            ids.append(inv.put_in(s, user, sh.item_id, "adjust_plus", qty, moved_on, total_cost_paise=total, basis="owner_valuation",
                                  reason=f"owner valuation of a stock shortage: {valuation_basis}", ref_shortage_id=sh.id).id)
            ids.append(inv.put_in(s, user, sh.item_id, "issue", -qty, moved_on, total_cost_paise=-total, basis="owner_valuation",
                                  ref_job_id=job.id, ref_shortage_id=sh.id).id)
    row = StockShortageResolution(shortage_id=sh.id, action=action, qty=qty, unit_cost_paise=unit,
                                  valuation_basis=lg.clean(valuation_basis), reason=reason, resulting_movement_ids=ids,
                                  reverses_resolution_id=reverses_resolution_id if action == "reversal" else None,
                                  resolved_by=user.id)
    s.add(row)
    s.flush()
    svc.audit(s, user, "shortage_resolution", row.id, "create", after={"shortage_id": sh.id, "action": action, "qty": qty})
    co = get_closeout(s, job.id)
    if co is not None:
        refresh(s, co)
    return row


# ---------------------------------------------------------------- the owner weighs a provisional offcut
def has_event(s: Session, offcut_id: int) -> bool:
    return s.scalar(select(OffcutValuationEvent.id).where(OffcutValuationEvent.offcut_id == offcut_id)) is not None


def is_provisional(s: Session, rec: OffcutRecord) -> bool:
    """Provisional until the owner has weighed it."""
    return rec.valuation_status == "provisional" and not has_event(s, rec.id)


def offcut_value(s: Session, rec: OffcutRecord) -> int:
    return rec.allocated_cost_paise + int(s.scalar(select(func.coalesce(func.sum(OffcutValuationEvent.delta_paise), 0)).where(
        OffcutValuationEvent.offcut_id == rec.id)) or 0)


def _offcut_kg(s: Session, rec: OffcutRecord) -> Decimal:
    """The weight on record: the owner's weighing, else the one measured at closeout, else the calculated one."""
    weighed = s.scalar(select(OffcutValuationEvent.new_weight_kg).where(OffcutValuationEvent.offcut_id == rec.id)
                       .order_by(OffcutValuationEvent.id.desc()))
    return next((w for w in (weighed, rec.weight_measured_kg, rec.weight_calc_kg) if w is not None), Decimal(0))


def weigh_offcut(s: Session, user: User, offcut_id: int, *, weight_kg, reason: str) -> OffcutValuationEvent:
    reason = lg.reason_text(reason)
    lg._write_lock(s)
    rec = lg.get_or_404(s, OffcutRecord, offcut_id, "offcut")
    if not is_provisional(s, rec):
        raise ValueError("this offcut already has an established weight")
    w = inv.canon(weight_kg, "weight")
    if w > rec.issued_weight_kg:
        raise ValueError("an offcut cannot weigh more than the material issued")
    others = [r for r in s.scalars(select(OffcutRecord).where(OffcutRecord.origin_closeout_id == rec.origin_closeout_id,
                                                              OffcutRecord.id != rec.id))]
    room = rec.issued_weight_kg - sum((_offcut_kg(s, r) for r in others), Decimal(0))
    if w > room > 0:
        most = room.quantize(Decimal("0.001"), ROUND_DOWN)
        raise ValueError(f"the offcuts of this order would together weigh more than its sheets: this one can weigh at most {most} kg")
    old = offcut_value(s, rec)
    new = 0                             # the piece has already left stock (at no cost): there is nothing left to value
    if inv.stock_of(s, [rec.item_id])[rec.item_id].qty > 0:
        left = rec.issued_cost_paise - sum(offcut_value(s, r) for r in others)      # D-46: never above the issued cost
        new = min(inv.half_up(Decimal(rec.issued_cost_paise) * w / rec.issued_weight_kg), max(left, 0))
    ev = OffcutValuationEvent(offcut_id=rec.id, item_id=rec.item_id, old_weight_kg=rec.weight_measured_kg or rec.weight_calc_kg,
                              new_weight_kg=w, old_value_paise=old, new_value_paise=new, delta_paise=new - old, reason=reason,
                              user_id=user.id)
    s.add(ev)
    s.flush()
    svc.audit(s, user, "offcut", rec.id, "weigh", before={"value_paise": old}, after={"value_paise": new, "weight_kg": str(w)})
    co = get_closeout(s, rec.origin_job_id)
    if co is not None:
        refresh(s, co)
    return ev


# ---------------------------------------------------------------- the owner reclassifies a leftover
def scrap_available_kg(s: Session) -> Decimal:
    """Scrap recorded by the system that has not been sold. Conservative: sold scrap is taken from this pool first."""
    made = sum((m.kg for m in s.scalars(select(ScrapMovement))), Decimal(0))
    sold = sum((x.weight_kg for x in s.scalars(select(ScrapSale).where(ScrapSale.voided_at.is_(None)))), Decimal(0))
    return made - sold


def reclassify_offcut_to_scrap(s: Session, user: User, offcut_id: int, *, reason: str, when: date, weight_kg=None) -> LeftoverClassification:
    """The offcut leaves stock at its recorded value, the weight becomes scrap at zero value, and the removed value is
    the signed operating line "Inventory reclassification" of the period of THIS correction (the job is not restated)."""
    reason = lg.reason_text(reason)
    lg._write_lock(s)
    rec = lg.get_or_404(s, OffcutRecord, offcut_id, "offcut")
    co = s.get(JobMaterialCloseout, rec.origin_closeout_id)
    last = s.scalar(select(LeftoverClassification).where(LeftoverClassification.offcut_record_id == rec.id)
                    .order_by(LeftoverClassification.id.desc()))
    if last is not None and last.kind_after == "scrap":
        raise ValueError("this offcut has already been reclassified as scrap")
    w = rec.weight_measured_kg or rec.weight_calc_kg
    if weight_kg not in (None, ""):
        w = inv.canon(weight_kg, "weight")
    if w is None:
        raise ValueError("this offcut has no weight: enter the weight to record as scrap")
    value, st = offcut_value(s, rec), inv.stock_of(s, [rec.item_id])[rec.item_id]
    if st.qty < 1 or st.priced_qty < 1 or value > st.value:
        raise ValueError("this offcut is no longer in stock (it was issued or adjusted), so it cannot be reclassified")
    inv.put_in(s, user, rec.item_id, "reclass_out", -1, when, total_cost_paise=-value, basis="average", reason=reason,
               ref_job_id=rec.origin_job_id)
    mv = ScrapMovement(moved_on=when, kg=w, source="reclass", job_id=rec.origin_job_id, created_by=user.id)
    s.add(mv)
    s.flush()
    row = _classify(s, user, co, rec.origin_job_id, offcut=rec, scrap=mv, before="offcut", after="scrap", weight=w, initial=False, reason=reason)
    svc.audit(s, user, "offcut", rec.id, "reclassify", before={"kind": "offcut", "value_paise": value}, after={"kind": "scrap", "kg": str(w)})
    return row


def reclassify_scrap_to_offcut(s: Session, user: User, *, job_id: int, source_item_id: int, spec: dict, reason: str,
                               when: date) -> OffcutRecord:
    """Only while that scrap is unsold. The offcut is valued by the weight-share rule from the job's original closeout."""
    reason = lg.reason_text(reason)
    lg._write_lock(s)
    job = _job(s, job_id)
    co = get_closeout(s, job.id)
    if co is None:
        raise ValueError("this order has no closeout")
    src = lg.get_or_404(s, InventoryItem, source_item_id, "item")
    if source_item_id not in issued_net(s, job.id):
        raise ValueError("that sheet was not issued to this order")
    measured = spec.get("weight_measured_kg")
    probe_w = inv.canon(measured, "measured weight") if measured not in (None, "") else None
    mat = s.get(Material, src.material_id)
    weight = probe_w or (None if spec.get("irregular") else calc.plate_weight_kg(
        inv.canon(spec["length_in"], "length"), inv.canon(spec["width_in"], "width"), src.thickness_mm, 1, mat.density))
    if weight is None:
        raise ValueError("an irregular piece needs a measured weight to leave scrap")
    if weight > scrap_available_kg(s):
        raise ValueError("that much unsold scrap is not on record: sold scrap cannot be reclassified")
    rec, _ = _make_offcut(s, user, job=job, closeout=co, src=src, spec=spec, issued_cost_paise=co.issued_cost_paise,
                          issued_weight=co.issued_weight_kg, when=when, movement_type="reclass_in")
    mv = ScrapMovement(moved_on=when, kg=-weight, source="reclass", job_id=job.id, created_by=user.id)
    s.add(mv)
    s.flush()
    _classify(s, user, co, job.id, offcut=rec, scrap=mv, before="scrap", after="offcut", weight=weight, initial=False, reason=reason)
    svc.audit(s, user, "offcut", rec.id, "reclassify", before={"kind": "scrap", "kg": str(weight)},
              after={"kind": "offcut", "value_paise": rec.allocated_cost_paise})
    return rec
