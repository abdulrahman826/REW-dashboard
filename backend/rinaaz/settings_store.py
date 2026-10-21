"""Owner-editable settings (key/value text) plus the one density value, which lives on Material.
Callers own the transaction. Numeric settings come back as Decimal, text settings as str."""
from decimal import Decimal, InvalidOperation

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from rinaaz.models import Material, PaymentMode, Setting, ThicknessOption, User
from rinaaz.services import Conflict, NotFound, audit

TEXT_KEYS = ("business_name", "business_address", "business_phone", "quote_footer")
NUMERIC_KEYS = ("default_sheet_cost_per_kg", "default_scrap_per_kg")
KNOWN_KEYS = TEXT_KEYS + NUMERIC_KEYS


def _decimal(name: str, value) -> Decimal:
    if isinstance(value, bool) or value is None or (isinstance(value, str) and not value.strip()):
        raise ValueError(f"{name} must be a number")
    try:
        number = Decimal(str(value).strip())
    except InvalidOperation:
        raise ValueError(f"{name} must be a number") from None
    if not number.is_finite():
        raise ValueError(f"{name} must be a number")
    return number


def _clean(key: str, value) -> str:
    if key in NUMERIC_KEYS:
        number = _decimal(key, value)
        if number < 0:
            raise ValueError(f"{key} must be 0 or more")
        return str(number)
    if not isinstance(value, str):
        raise ValueError(f"{key} must be text")
    return value.strip()


def _out(key: str, raw: str):
    return Decimal(raw) if key in NUMERIC_KEYS else raw


def get(s: Session, key: str, default=None):
    row = s.get(Setting, key)
    return default if row is None else _out(key, row.value)


def get_all(s: Session) -> dict:
    return {r.key: _out(r.key, r.value) for r in s.scalars(select(Setting).order_by(Setting.key))}


def set(s: Session, user: User, key: str, value) -> None:  # noqa: A001 - public name from the interface
    if key not in KNOWN_KEYS:
        raise ValueError(f"unknown setting {key!r}")
    new = _clean(key, value)
    row = s.get(Setting, key)
    old = None if row is None else row.value
    if old == new:
        return
    if row is None:
        s.add(Setting(key=key, value=new))
    else:
        row.value = new
    s.flush()
    audit(s, user, "setting", 0, "update", before={key: old}, after={key: new})  # settings have no numeric id


def _material(s: Session) -> Material:
    return s.scalars(select(Material).order_by(Material.id)).first()


def get_density(s: Session) -> Decimal:
    return _material(s).density


def set_density(s: Session, user: User, value) -> None:
    number = _decimal("density", value)
    if not 0 < number <= 100:
        raise ValueError("density must be greater than 0 and at most 100")
    material = _material(s)
    if material.density == number:
        return
    before = str(material.density)
    material.density = number
    audit(s, user, "setting", 0, "update", before={"density": before}, after={"density": str(number)})


# ---- helpers shared by /reference and /settings ----
BUSINESS_FIELDS = {"name": "business_name", "address": "business_address", "phone": "business_phone",
                   "quote_footer": "quote_footer"}


def business_block(s: Session) -> dict:
    return {field: get(s, key, "") for field, key in BUSINESS_FIELDS.items()}


def rates_configured(s: Session) -> bool:
    return all(get(s, k) is not None for k in NUMERIC_KEYS)


def thickness_options(s: Session) -> list[ThicknessOption]:
    return sorted(s.scalars(select(ThicknessOption)), key=lambda t: t.mm)


def add_thickness(s: Session, user: User, mm) -> ThicknessOption:
    mm = Decimal(format(Decimal(mm).normalize(), "f"))   # 7.0 and 7 are the same option; never '1E+1'
    if not 0 < mm <= 1000:
        raise ValueError("thickness must be greater than 0 and at most 1000 mm")
    if any(t.mm == mm for t in thickness_options(s)):
        raise Conflict("that thickness already exists")
    row = ThicknessOption(mm=mm)
    s.add(row)
    s.flush()
    audit(s, user, "setting", row.id, "create", after={"thickness_mm": str(mm)})
    return row


def delete_thickness(s: Session, user: User, thickness_id: int) -> None:
    row = s.get(ThicknessOption, thickness_id)
    if row is None:
        raise NotFound(f"thickness {thickness_id}")
    s.delete(row)
    audit(s, user, "setting", row.id, "delete", before={"thickness_mm": str(row.mm)})


def _mode_name(s: Session, name, own_id: int | None = None) -> str:
    name = (name or "").strip() if isinstance(name, str) else ""
    if not 1 <= len(name) <= 32:
        raise ValueError("payment mode name must be 1-32 characters")
    clash = s.scalar(select(PaymentMode.id).where(func.lower(PaymentMode.name) == name.lower(),
                                                  PaymentMode.id != (own_id or 0)))
    if clash is not None:
        raise Conflict("a payment mode with that name already exists")
    return name


def add_payment_mode(s: Session, user: User, name: str) -> PaymentMode:
    mode = PaymentMode(name=_mode_name(s, name))
    s.add(mode)
    s.flush()
    audit(s, user, "setting", mode.id, "create", after={"payment_mode": mode.name, "active": True})
    return mode


def update_payment_mode(s: Session, user: User, mode_id: int, *, name: str | None = None,
                        active: bool | None = None) -> PaymentMode:
    """Never deletes: old records keep resolving the name. Each real change is audited."""
    mode = s.get(PaymentMode, mode_id)
    if mode is None:
        raise NotFound(f"payment mode {mode_id}")
    if name is not None and (name := _mode_name(s, name, mode.id)) != mode.name:
        audit(s, user, "setting", mode.id, "rename", before={"payment_mode": mode.name}, after={"payment_mode": name})
        mode.name = name
    if active is not None and active != mode.active:
        audit(s, user, "setting", mode.id, "activate" if active else "deactivate",
              before={"payment_mode": mode.name, "active": mode.active}, after={"payment_mode": mode.name, "active": active})
        mode.active = active
    return mode
