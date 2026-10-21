"""Read side of the audit log: filtered, paged, newest first."""
from datetime import date, datetime, time, timezone

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from rinaaz.models import AuditLog, User


def _local_tz():
    """The server's current local UTC offset (works on Windows without tzdata).
    ponytail: a fixed offset, so a day spanning a DST change is off by an hour; upgrade to zoneinfo if that matters."""
    return datetime.now().astimezone().tzinfo


def _utc_midnight(day: date) -> datetime:
    """Local midnight of `day` as the naive UTC datetime the `at` column holds."""
    return datetime.combine(day, time.min, tzinfo=_local_tz()).astimezone(timezone.utc).replace(tzinfo=None)


def list_audit(s: Session, *, entity: str | None = None, entity_id: int | None = None, user_id: int | None = None,
               action: str | None = None, start: date | None = None, end: date | None = None,
               limit: int = 50, offset: int = 0) -> tuple[list, int]:
    """([(AuditLog, username or None)], total matching). `start` is inclusive, `end` exclusive; they are dates in the
    server's local timezone (the `at` column itself is UTC)."""
    conds = []
    for col, value in ((AuditLog.entity, entity), (AuditLog.entity_id, entity_id), (AuditLog.user_id, user_id),
                       (AuditLog.action, action)):
        if value is not None:
            conds.append(col == value)
    if start is not None:
        conds.append(AuditLog.at >= _utc_midnight(start))
    if end is not None:
        conds.append(AuditLog.at < _utc_midnight(end))
    total = s.scalar(select(func.count()).select_from(AuditLog).where(*conds))
    rows = s.execute(select(AuditLog, User.username).outerjoin(User, User.id == AuditLog.user_id).where(*conds)
                     .order_by(AuditLog.at.desc(), AuditLog.id.desc()).limit(limit).offset(offset)).all()
    return rows, total
