from fastapi import APIRouter, HTTPException, Request
from sqlalchemy import select

from rinaaz.api.deps import DB, Me
from rinaaz.api.schemas import LoginIn
from rinaaz.models import User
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
