from datetime import date

from fastapi import APIRouter, HTTPException, Request

from rinaaz import payments as pay
from rinaaz import services as svc
from rinaaz.api.deps import DB, Me, Owner, assistant_no_owner_fields, guarded
from rinaaz.api.idempotency import run_idempotent
from rinaaz.api.payments import Limit, Offset
from rinaaz.api.schemas import DeleteIn, ExtraIn, JobIn, JobPatch
from rinaaz.api.serializers import audit_out, job_out, payments_out

router = APIRouter()


@router.post("/jobs", status_code=201)
def create_job(body: JobIn, request: Request, user: Me, s: DB):
    assistant_no_owner_fields(user, body)
    data = body.model_dump(exclude={"order_date"})
    return run_idempotent(request, s, user, body, lambda: job_out(s, guarded(
        lambda: svc.create_job(s, user, order_date=body.order_date or date.today(), **data)), user))


@router.post("/jobs/extra", status_code=201)
def create_extra(body: ExtraIn, request: Request, user: Me, s: DB):
    return run_idempotent(request, s, user, body, lambda: job_out(s, guarded(lambda: svc.create_extra_cutting(
        s, user, **{**body.model_dump(), "order_date": body.order_date or date.today()})), user))


@router.get("/jobs")
def list_jobs(user: Me, s: DB, q: str | None = None, status: str | None = None, start: date | None = None,
              end: date | None = None, customer_id: int | None = None, kind: str | None = None,
              rates_source: str | None = None, sort: str = "order_date", order: str = "desc", limit: Limit = 50,
              offset: Offset = 0):
    if rates_source is not None and user.role != "owner":
        raise HTTPException(403, "owner only")
    rows, total = guarded(lambda: svc.list_jobs(
        s, q=q, status=status, start=start, end=end, customer_id=customer_id, kind=kind, rates_source=rates_source,
        sort=sort, order=order, limit=limit, offset=offset))
    return {"items": [job_out(s, j, user, paid, name) for j, name, paid in rows], "total": total}


# Fixed paths first: "/jobs/prefill" must not be swallowed by "/jobs/{job_id}".
@router.get("/jobs/prefill")
def prefill(user: Owner, s: DB):
    return svc.prefill_rates(s)


@router.get("/jobs/{job_id}")
def get_job(job_id: int, user: Me, s: DB):
    job = guarded(lambda: svc.get_job(s, job_id))
    rows, _ = pay.list_payments(s, job_id=job.id, include_voided=True, limit=1000)
    return {**job_out(s, job, user), "payments": payments_out(s, rows)}


@router.get("/jobs/{job_id}/history")
def job_history(job_id: int, user: Owner, s: DB):
    rows = guarded(lambda: svc.job_history(s, job_id))
    return {"items": [audit_out(row, name) for row, name in rows], "total": len(rows)}


@router.patch("/jobs/{job_id}")
def patch_job(job_id: int, body: JobPatch, user: Me, s: DB):
    assistant_no_owner_fields(user, body)
    changes = body.model_dump(exclude_none=True)
    changes.update({k: getattr(body, k) for k in ("notes", "payment_mode_id") if k in body.model_fields_set})  # null clears
    job = guarded(lambda: svc.get_job(s, job_id))
    if job.kind == "extra_cutting":
        extra = set(changes) - set(svc.EXTRA_EDITABLE)
        if extra:
            raise HTTPException(422, f"cannot edit on an extra cutting order: {sorted(extra)}")
        return job_out(s, guarded(lambda: svc.update_extra_cutting(s, user, job_id, **changes)), user)
    return job_out(s, guarded(lambda: svc.update_job(s, user, job_id, **changes)), user)


@router.post("/jobs/{job_id}/delete")
def delete_job(job_id: int, body: DeleteIn, user: Owner, s: DB):
    guarded(lambda: svc.soft_delete_job(s, user, job_id, body.reason))
    return {"ok": True}
