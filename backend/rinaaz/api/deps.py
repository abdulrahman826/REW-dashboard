"""Shared FastAPI dependencies and helpers. Session factory etc. come from request.app.state."""
from decimal import InvalidOperation
from typing import Annotated

from fastapi import Depends, HTTPException, Request
from sqlalchemy.orm import Session

from rinaaz import permissions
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
    """The logged-in user. 401 when the cookie lacks the login markers, is older than the (absolute) session
    lifetime, predates a password change or deactivation, or belongs to an inactive user."""
    sess, state = request.session, request.app.state
    uid, iat, cv = sess.get("uid"), sess.get("iat"), sess.get("cv")
    if not uid or not isinstance(iat, (int, float)) or cv is None or state.clock() - iat > state.session_hours * 3600:
        raise HTTPException(401, "login required")
    user = s.get(User, uid)
    if user is None or not user.active or user.credential_version != cv:
        raise HTTPException(401, "login required")
    return user


def owner_only(user: Annotated[User, Depends(current_user)]) -> User:
    if user.role != "owner":
        raise HTTPException(403, "owner only")
    return user


def needs(capability: str):
    """A dependency that admits only roles holding `capability` (spec C.13). 401 when not logged in, 403 otherwise."""
    permissions.has("owner", capability)                     # unknown capability: fail at import time

    def check(user: Annotated[User, Depends(current_user)]) -> User:
        if not permissions.has(user.role, capability):
            raise HTTPException(403, "not allowed")
        return user
    check.capability = capability
    return check


# Every route has exactly one of these tags (tests/test_permissions.py walks the route table): "session" = any logged-in
# user, "owner" = owner by nature, or a named capability from rinaaz.permissions.
current_user.capability = "session"
owner_only.capability = "owner"

Me = Annotated[User, Depends(current_user)]
Owner = Annotated[User, Depends(owner_only)]
ExpenseWriter = Annotated[User, Depends(needs("expenses.write"))]
ExpenseVoider = Annotated[User, Depends(needs("expenses.void"))]
ExpenseCategoryManager = Annotated[User, Depends(needs("expenses.manage_categories"))]
ExpenseHistory = Annotated[User, Depends(needs("expenses.history"))]
SupplierManager = Annotated[User, Depends(needs("suppliers.manage"))]
WorkerManager = Annotated[User, Depends(needs("workers.manage"))]
SalaryManager = Annotated[User, Depends(needs("salary.manage"))]
DrawingManager = Annotated[User, Depends(needs("drawings.manage"))]
FinanceViewer = Annotated[User, Depends(needs("finance.view"))]
InventoryViewer = Annotated[User, Depends(needs("inventory.view_qty"))]
InventoryAdmin = Annotated[User, Depends(needs("inventory.adjust"))]


UNREADABLE = "the text contains a character that cannot be saved"


def guarded(fn):
    """Turn service-level validation/lookup errors into 422/404."""
    try:
        return fn()
    except svc.NotFound as e:
        raise HTTPException(404, str(e))
    except svc.Conflict as e:
        raise HTTPException(409, str(e))
    except UnicodeEncodeError:
        raise HTTPException(422, UNREADABLE)
    except ValueError as e:
        raise HTTPException(422, str(e))
    except (InvalidOperation, OverflowError):
        raise HTTPException(422, "number out of range")


OWNER_ORDER_FIELDS = ("sheet_cost_per_kg", "scrap_per_kg", "density")


def assistant_no_owner_fields(user: User, body) -> None:
    """Assistants never type rates or density on orders (D-6): any of them present -> 403."""
    if user.role != "owner" and any(getattr(body, f, None) is not None for f in OWNER_ORDER_FIELDS):
        raise HTTPException(403, "owner only")

