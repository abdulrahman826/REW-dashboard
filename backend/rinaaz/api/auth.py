from fastapi import APIRouter, HTTPException, Request
from sqlalchemy import select

from rinaaz import users
from rinaaz.api.deps import DB, Me, guarded
from rinaaz.api.schemas import LoginIn, PasswordIn
from rinaaz.models import Meta, User
from rinaaz.security import verify_password

router = APIRouter()


@router.post("/login")
def login(body: LoginIn, request: Request, s: DB):
    user = s.scalars(select(User).where(User.username == body.username)).first()
    if not user or not user.active or not verify_password(body.password, user.password_hash):
        raise HTTPException(401, "wrong username or password")
    request.session["uid"] = user.id
    return {"username": user.username, "role": user.role}


@router.post("/logout")
def logout(request: Request):
    request.session.clear()
    return {"ok": True}


@router.get("/me")
def me(user: Me):
    return {"username": user.username, "role": user.role}


@router.post("/me/password")
def change_password(body: PasswordIn, user: Me, s: DB):
    guarded(lambda: users.change_own_password(s, user, body.current, body.new))
    return {"ok": True}


@router.get("/health")
def health(s: DB):
    """Unauthenticated liveness check: status and schema version only, no data."""
    return {"status": "ok", "schema_version": int(s.get(Meta, "schema_version").value)}
