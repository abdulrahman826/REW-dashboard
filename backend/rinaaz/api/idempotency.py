"""Idempotency-Key support for the money-creating POSTs. The key row and the write share one transaction (the DB
dependency commits once), so a failed write stores nothing. The stored response is the one already masked for the
caller's role, so a replay can never show more than the original reply did."""
import hashlib
import json

from fastapi import HTTPException, Request
from fastapi.encoders import jsonable_encoder
from fastapi.responses import JSONResponse
from sqlalchemy import delete
from sqlalchemy.orm import Session

from rinaaz.models import IdempotencyKey, User

TTL_SECONDS = 24 * 3600


def run_idempotent(request: Request, s: Session, user: User, body, run, status: int = 201, required: bool = False):
    """Run `run()` (does the write, returns a JSON-able reply) once per Idempotency-Key; replay it afterwards."""
    key = request.headers.get("Idempotency-Key")
    if key is None:
        if required:
            raise HTTPException(422, "an Idempotency-Key header is required")
        return run()
    if not 1 <= len(key) <= 200:
        raise HTTPException(422, "invalid Idempotency-Key")
    now = request.app.state.clock()
    route = f"{request.method} {request.url.path}"
    digest = hashlib.sha256(body.model_dump_json().encode()).hexdigest()
    row = s.get(IdempotencyKey, key)
    if row is not None and now - row.created_at > TTL_SECONDS:
        s.delete(row)
        s.flush()
        row = None
    if row is not None:
        if (row.user_id, row.method_path, row.request_hash) != (user.id, route, digest):
            raise HTTPException(422, "key reused with different request")
        return JSONResponse(json.loads(row.response_json), status_code=row.response_status,
                            headers={"Idempotency-Replayed": "true"})
    # ponytail: two truly simultaneous first requests with one key race on the primary key (one gets a 500 and its
    # retry replays); a per-key lock would only matter with several server processes.
    reply = jsonable_encoder(run())
    s.execute(delete(IdempotencyKey).where(IdempotencyKey.created_at < now - TTL_SECONDS))
    s.add(IdempotencyKey(key=key, user_id=user.id, method_path=route, request_hash=digest, response_status=status,
                         response_json=json.dumps(reply), created_at=now))
    s.flush()
    return reply
