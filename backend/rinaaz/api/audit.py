"""Owner-only audit viewer."""
from datetime import date

from fastapi import APIRouter, Query

from rinaaz.api.deps import DB, Owner
from rinaaz.api.serializers import audit_out
from rinaaz.audit_view import list_audit

router = APIRouter()


@router.get("/audit")
def audit(user: Owner, s: DB, entity: str | None = None, entity_id: int | None = None, user_id: int | None = None,
          action: str | None = None, start: date | None = None, end: date | None = None,
          limit: int = Query(50, ge=1, le=1000), offset: int = Query(0, ge=0)):
    rows, total = list_audit(s, entity=entity, entity_id=entity_id, user_id=user_id, action=action, start=start,
                             end=end, limit=limit, offset=offset)
    return {"items": [audit_out(row, name) for row, name in rows], "total": total}
