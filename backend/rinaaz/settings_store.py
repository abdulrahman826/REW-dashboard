"""Owner-editable settings (key/value text) plus the one density value, which lives on Material.
Callers own the transaction. Numeric settings come back as Decimal, text settings as str."""
from decimal import Decimal, InvalidOperation

from sqlalchemy import select
from sqlalchemy.orm import Session

from rinaaz.models import Material, Setting, User
from rinaaz.services import audit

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
