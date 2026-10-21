"""Read side of the audit log: filtered, paged, newest first."""
from datetime import date, datetime, time

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from rinaaz.models import AuditLog, User


def list_audit(s: Session, *, entity: str | None = None, entity_id: int | None = None, user_id: int | None = None,
               action: str | None = None, start: date | None = None, end: date | None = None,
               limit: int = 50, offset: int = 0) -> tuple[list, int]:
    """([(AuditLog, username or None)], total matching). `start` is inclusive, `end` exclusive; days are UTC days,
    the same clock the `at` column uses."""
    conds = []
    for col, value in ((AuditLog.entity, entity), (AuditLog.entity_id, entity_id), (AuditLog.user_id, user_id),
                       (AuditLog.action, action)):
        if value is not None:
            conds.append(col == value)
    if start is not None:
        conds.append(AuditLog.at >= datetime.combine(start, time.min))
    if end is not None:
        conds.append(AuditLog.at < datetime.combine(end, time.min))
    total = s.scalar(select(func.count()).select_from(AuditLog).where(*conds))
    rows = s.execute(select(AuditLog, User.username).outerjoin(User, User.id == AuditLog.user_id).where(*conds)
                     .order_by(AuditLog.at.desc(), AuditLog.id.desc()).limit(limit).offset(offset)).all()
    return rows, total
