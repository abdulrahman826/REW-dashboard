"""The owner's health panel: is the safety net intact? Read-only."""
from fastapi import APIRouter, Request

from rinaaz import health
from rinaaz.api.deps import Owner

router = APIRouter()


@router.get("/system/health")
def system_health(request: Request, user: Owner):
    auto = request.app.state.auto_backup
    return health.check(request.app.state.options, auto.status if auto else {"enabled": False})
