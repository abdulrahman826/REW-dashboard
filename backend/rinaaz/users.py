"""User management. Passwords are hashed with scrypt (security) and never stored, logged or audited in clear.
Callers own the transaction. Audit rows (entity 'user') carry no password material at all."""
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from rinaaz.models import User
from rinaaz.payments import _write_lock
from rinaaz.security import hash_password, verify_password
from rinaaz.services import Conflict, NotFound, audit

ROLES = ("owner", "assistant")
MIN_PASSWORD, MAX_PASSWORD = 8, 128


class WrongPassword(ValueError):
    """The current password given for a password change was wrong (the API throttles these)."""   # the cap keeps a huge request from burning scrypt time


def _check_password(password) -> None:
    if not isinstance(password, str) or not MIN_PASSWORD <= len(password) <= MAX_PASSWORD:
        raise ValueError(f"password must be {MIN_PASSWORD}-{MAX_PASSWORD} characters")


def get(s: Session, user_id: int) -> User:
    user = s.get(User, user_id)
    if user is None:
        raise NotFound(f"user {user_id}")
    return user


def create_user(s: Session, actor: User | None, *, username: str, password: str, role: str) -> User:
    username = (username or "").strip()
    if not 3 <= len(username) <= 64:
        raise ValueError("username must be 3-64 characters")
    if role not in ROLES:
        raise ValueError("role must be owner or assistant")
    _check_password(password)
    if s.scalar(select(User.id).where(func.lower(User.username) == username.lower())) is not None:
        raise Conflict("that username is already taken")
    user = User(username=username, password_hash=hash_password(password), role=role)
    s.add(user)
    s.flush()
    if actor is not None:           # the command line (actor None) bootstraps users outside the audit trail, as before
        audit(s, actor, "user", user.id, "create", after={"username": username, "role": role, "active": True})
    return user


def set_active(s: Session, actor: User, user_id: int, active: bool) -> User:
    _write_lock(s)      # two owners deactivating each other at once must not both see the other as still active
    user = get(s, user_id)
    s.refresh(user)
    if user.active == active:
        return user
    if not active:
        if user.id == actor.id:
            raise ValueError("you cannot deactivate yourself")
        others = s.scalar(select(func.count()).select_from(User).where(
            User.role == "owner", User.active.is_(True), User.id != user.id))
        if user.role == "owner" and not others:
            raise ValueError("cannot deactivate the last active owner")
    user.active = active
    if not active:
        user.credential_version += 1      # a reactivated user must log in again; old cookies stay dead
    audit(s, actor, "user", user.id, "activate" if active else "deactivate",
          before={"active": not active}, after={"active": active})
    return user


def set_password(s: Session, actor: User, user_id: int, new: str) -> User:
    user = get(s, user_id)
    _check_password(new)
    user.password_hash = hash_password(new)
    user.credential_version += 1          # every session of this user ends
    audit(s, actor, "user", user.id, "set_password")
    return user


def change_own_password(s: Session, user: User, current: str, new: str) -> None:
    if not verify_password(current, user.password_hash):
        raise WrongPassword("current password is wrong")
    _check_password(new)
    user.password_hash = hash_password(new)
    user.credential_version += 1          # other sessions end; the caller refreshes this one
    audit(s, user, "user", user.id, "change_password")
