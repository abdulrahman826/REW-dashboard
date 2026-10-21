"""Owner-only settings: business details, density, default rates, thickness list and payment modes."""
from fastapi import APIRouter, Request
from sqlalchemy import select

from rinaaz import settings_store as ss
from rinaaz.api.deps import DB, Owner, guarded
from rinaaz.api.schemas import PaymentModeIn, PaymentModePatch, SettingsIn, ThicknessIn
from rinaaz.models import PaymentMode

router = APIRouter()


def _mode_out(m: PaymentMode) -> dict:
    return {"id": m.id, "name": m.name, "active": m.active}


def _settings_out(s, request: Request) -> dict:
    opts = request.app.state.options
    backup_dir = opts.get("backup_dir")
    return {
        "density": ss.get_density(s),
        "business": ss.business_block(s),
        "default_sheet_cost_per_kg": ss.get(s, "default_sheet_cost_per_kg"),
        "default_scrap_per_kg": ss.get(s, "default_scrap_per_kg"),
        "thickness": [{"id": t.id, "mm": t.mm} for t in ss.thickness_options(s)],
        "payment_modes": [_mode_out(m) for m in s.scalars(select(PaymentMode).order_by(PaymentMode.id))],
        "session_hours": opts.get("session_hours", 12),
        "backup_dir": None if backup_dir is None else str(backup_dir),
    }


@router.get("/settings")
def get_settings(request: Request, user: Owner, s: DB):
    return _settings_out(s, request)


@router.put("/settings")
def put_settings(body: SettingsIn, request: Request, user: Owner, s: DB):
    def apply():   # one transaction: any invalid key rolls the whole update back
        if body.density is not None:
            ss.set_density(s, user, body.density)
        for field, key in ss.BUSINESS_FIELDS.items():
            if (value := getattr(body.business, field, None)) is not None:
                ss.set(s, user, key, value)
        for key in ss.NUMERIC_KEYS:
            if (value := getattr(body, key)) is not None:
                ss.set(s, user, key, value)
    guarded(apply)
    return _settings_out(s, request)


@router.post("/settings/thickness", status_code=201)
def add_thickness(body: ThicknessIn, user: Owner, s: DB):
    row = guarded(lambda: ss.add_thickness(s, user, body.mm))
    return {"id": row.id, "mm": row.mm}


@router.delete("/settings/thickness/{thickness_id}")
def delete_thickness(thickness_id: int, user: Owner, s: DB):
    guarded(lambda: ss.delete_thickness(s, user, thickness_id))
    return {"ok": True}


@router.post("/settings/payment-modes", status_code=201)
def add_payment_mode(body: PaymentModeIn, user: Owner, s: DB):
    return _mode_out(guarded(lambda: ss.add_payment_mode(s, user, body.name)))


@router.patch("/settings/payment-modes/{mode_id}")
def patch_payment_mode(mode_id: int, body: PaymentModePatch, user: Owner, s: DB):
    return _mode_out(guarded(lambda: ss.update_payment_mode(s, user, mode_id, name=body.name, active=body.active)))
