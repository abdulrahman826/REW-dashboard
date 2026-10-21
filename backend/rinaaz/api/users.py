"""Owner-only user management. Responses never carry password material."""
from fastapi import APIRouter, HTTPException
from sqlalchemy import select

from rinaaz import users as svc
from rinaaz.api.deps import DB, Owner, guarded
from rinaaz.api.schemas import UserIn, UserPatch
from rinaaz.models import User

router = APIRouter()


def _out(u: User) -> dict:
    return {"id": u.id, "username": u.username, "role": u.role, "active": u.active, "created_at": u.created_at}


@router.get("/users")
def list_users(user: Owner, s: DB):
    return [_out(u) for u in s.scalars(select(User).order_by(User.id))]


@router.post("/users", status_code=201)
def create_user(body: UserIn, user: Owner, s: DB):
    return _out(guarded(lambda: svc.create_user(s, user, username=body.username, password=body.password, role=body.role)))


@router.patch("/users/{user_id}")
def patch_user(user_id: int, body: UserPatch, user: Owner, s: DB):
    if body.active is None and body.password is None:
        raise HTTPException(422, "nothing to change")

    def apply():   # a failure on either part rolls the whole request back
        if body.password is not None:
            svc.set_password(s, user, user_id, body.password)
        return svc.set_active(s, user, user_id, body.active) if body.active is not None else svc.get(s, user_id)
    return _out(guarded(apply))
