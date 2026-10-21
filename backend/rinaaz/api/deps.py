"""Shared FastAPI dependencies and helpers. Session factory etc. come from request.app.state."""
from decimal import InvalidOperation
from typing import Annotated

from fastapi import Depends, HTTPException, Request
from sqlalchemy.orm import Session

from rinaaz import services as svc
from rinaaz.models import User


def get_db(request: Request):
    with request.app.state.session_factory() as s:
        try:
            yield s
            s.commit()
        except Exception:
            s.rollback()
            raise


# scope="function": commit (and any commit error) happens before the response is sent.
DB = Annotated[Session, Depends(get_db, scope="function")]


def current_user(request: Request, s: DB) -> User:
    uid = request.session.get("uid")
    user = s.get(User, uid) if uid else None
    if user is None or not user.active:
        raise HTTPException(401, "login required")
    return user


def owner_only(user: Annotated[User, Depends(current_user)]) -> User:
    if user.role != "owner":
        raise HTTPException(403, "owner only")
    return user


Me = Annotated[User, Depends(current_user)]
Owner = Annotated[User, Depends(owner_only)]


def guarded(fn):
    """Turn service-level validation/lookup errors into 422/404."""
    try:
        return fn()
    except svc.NotFound as e:
        raise HTTPException(404, str(e))
    except svc.Conflict as e:
        raise HTTPException(409, str(e))
    except ValueError as e:
        raise HTTPException(422, str(e))
    except (InvalidOperation, OverflowError):
        raise HTTPException(422, "number out of range")


OWNER_ORDER_FIELDS = ("sheet_cost_per_kg", "scrap_per_kg", "density")


def assistant_no_owner_fields(user: User, body) -> None:
    """Assistants never type rates or density on orders (D-6): any of them present -> 403."""
    if user.role != "owner" and any(getattr(body, f, None) is not None for f in OWNER_ORDER_FIELDS):
        raise HTTPException(403, "owner only")


def assistant_no_density(user: User, body) -> None:
    if user.role != "owner" and body.density is not None:
        raise HTTPException(403, "owner only")
