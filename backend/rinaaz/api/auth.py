import ipaddress
import logging
from datetime import datetime, timezone

from fastapi import APIRouter, HTTPException, Request
from sqlalchemy import select

from rinaaz import users
from rinaaz.api.deps import DB, Me, guarded
from rinaaz.api.schemas import LoginIn, PasswordIn
from rinaaz.models import Meta, User
from rinaaz.security import hash_password, verify_password

router = APIRouter()
log = logging.getLogger("rinaaz.auth")

# Unknown usernames are verified against this, so they cost the same scrypt run as a wrong password.
_DUMMY_HASH = hash_password("dummy-password-for-timing")
_TOO_MANY = "too many attempts, try again later"      # generic: names no user and says nothing about the account


def _address(request: Request) -> str:
    """The caller's address; for IPv6 its /64 network, because one customer has billions of addresses inside it."""
    host = request.client.host if request.client else "unknown"
    try:
        ip = ipaddress.ip_address(host)
    except ValueError:
        return host
    return str(ipaddress.ip_network((ip, 64), strict=False)) if ip.version == 6 else host


def _key(username: str, request: Request) -> tuple:
    return username.lower(), _address(request)


def _attempt(request: Request, key: tuple, what: str) -> None:
    """Counts this attempt; 429 + Retry-After while `key` is locked. Refused attempts are not recorded, so they never extend the lock."""
    wait = request.app.state.throttle.attempt(key)
    if wait is not None:
        log.warning("%s refused, locked: user=%.64r ip=%s retry_after=%ss", what, key[0], key[1], wait)
        raise HTTPException(429, _TOO_MANY, headers={"Retry-After": str(wait)})


def _failed(request: Request, key: tuple, what: str) -> None:
    if request.app.state.throttle.retry_after(key) is not None:
        log.warning("%s locked after repeated failures: user=%.64r ip=%s", what, key[0], key[1])


def _session_out(request: Request, user: User) -> dict:
    expires = datetime.fromtimestamp(request.session["iat"] + request.app.state.session_hours * 3600, timezone.utc)
    return {"id": user.id, "username": user.username, "role": user.role, "expires_at": expires.replace(microsecond=0)}


@router.post("/login")
def login(body: LoginIn, request: Request, s: DB):
    key = _key(body.username, request)
    by_address = request.app.state.address_throttle
    if (wait := by_address.retry_after(key[1])) is not None:
        log.warning("login refused, address locked: ip=%s retry_after=%ss", key[1], wait)
        raise HTTPException(429, _TOO_MANY, headers={"Retry-After": str(wait)})
    _attempt(request, key, "login")
    by_address.fail(key[1])
    user = s.scalars(select(User).where(User.username == body.username)).first()
    password_ok = verify_password(body.password, user.password_hash if user else _DUMMY_HASH)
    if not (user and user.active and password_ok):
        log.warning("login failed: user=%.64r ip=%s", body.username, key[1])
        _failed(request, key, "login")
        raise HTTPException(401, "wrong username or password")
    request.app.state.throttle.clear(key)
    by_address.clear(key[1])
    request.session.clear()
    request.session.update(uid=user.id, iat=request.app.state.clock(), cv=user.credential_version)
    log.info("login ok: user=%.64r ip=%s", user.username, key[1])
    return _session_out(request, user)


@router.post("/logout")
def logout(request: Request):
    request.session.clear()
    return {"ok": True}


@router.get("/me")
def me(request: Request, user: Me):
    return _session_out(request, user)


@router.post("/me/password")
def change_password(body: PasswordIn, request: Request, user: Me, s: DB):
    key = _key(user.username, request)
    _attempt(request, key, "password change")

    def change():
        try:
            users.change_own_password(s, user, body.current, body.new)
        except users.WrongPassword:
            log.warning("password change rejected, wrong current password: user_id=%s ip=%s", user.id, key[1])
            _failed(request, key, "password change")
            raise
        except ValueError:                      # the current password was right, the new one is not acceptable
            request.app.state.throttle.clear(key)
            raise
    guarded(change)
    request.app.state.throttle.clear(key)
    request.session["cv"] = user.credential_version      # this session survives; every other one of the user ends
    log.info("password changed: user_id=%s by user_id=%s", user.id, user.id)
    return {"ok": True}


@router.get("/health")
def health(s: DB):
    """Unauthenticated liveness check: status and schema version only, no data."""
    return {"status": "ok", "schema_version": int(s.get(Meta, "schema_version").value)}
