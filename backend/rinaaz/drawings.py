"""Owner drawings (spec C.9): money the owner takes out. Never joined to expenses; shown below operating profit.
Owner-only; every write is audited; voiding is soft with a reason."""
from datetime import date

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from rinaaz import ledger as lg
from rinaaz import services as svc
from rinaaz.models import OwnerDrawing, User

FIELDS = ["drawn_on", "amount_paise", "mode_id", "note"]
LIVE = OwnerDrawing.voided_at.is_(None)


def add_drawing(s: Session, user: User, *, drawn_on: date, amount_rupees, mode_id: int | None = None, note=None) -> OwnerDrawing:
    amount = lg.paise(amount_rupees)
    lg.check_date(drawn_on, "date")
    lg.check_mode(s, mode_id)
    lg._write_lock(s)
    row = OwnerDrawing(drawn_on=drawn_on, amount_paise=amount, mode_id=mode_id, note=lg.clean(note), created_by=user.id)
    s.add(row)
    s.flush()
    svc.audit(s, user, "owner_drawing", row.id, "create", after=svc.snapshot(row, FIELDS))
    return row


def void_drawing(s: Session, user: User, drawing_id: int, reason: str) -> OwnerDrawing:
    lg._write_lock(s)
    row = lg.get_or_404(s, OwnerDrawing, drawing_id, "drawing")
    lg.void_row(s, user, "owner_drawing", row, reason, FIELDS)
    return row


def list_drawings(s: Session, *, start: date | None = None, end: date | None = None, include_voided: bool = False,
                  limit: int = 50, offset: int = 0) -> dict:
    where = []
    if start is not None:
        where.append(OwnerDrawing.drawn_on >= start)
    if end is not None:
        where.append(OwnerDrawing.drawn_on < end)
    live = [*where, LIVE]
    if not include_voided:
        where = live
    rows = list(s.scalars(select(OwnerDrawing).where(*where).order_by(OwnerDrawing.drawn_on.desc(), OwnerDrawing.id.desc())
                          .limit(limit).offset(offset)))
    return {"rows": rows, "total": s.scalar(select(func.count()).select_from(OwnerDrawing).where(*where)),
            "total_paise": s.scalar(select(func.coalesce(func.sum(OwnerDrawing.amount_paise), 0)).where(*live)) or 0}
