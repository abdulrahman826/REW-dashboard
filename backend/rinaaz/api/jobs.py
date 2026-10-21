from datetime import date
from typing import Annotated

from fastapi import APIRouter, HTTPException, Query
from sqlalchemy import select

from rinaaz import services as svc
from rinaaz.api.deps import DB, Me, Owner, assistant_no_density, guarded
from rinaaz.api.schemas import DeleteIn, ExtraIn, JobIn, JobPatch
from rinaaz.api.serializers import job_out
from rinaaz.models import Customer, Job
from rinaaz.payments import paid_by_job

router = APIRouter()


@router.post("/jobs", status_code=201)
def create_job(body: JobIn, user: Me, s: DB):
    assistant_no_density(user, body)
    data = body.model_dump(exclude={"order_date"})
    job = guarded(lambda: svc.create_job(s, user, order_date=body.order_date or date.today(), **data))
    return job_out(s, job, user)


@router.post("/jobs/extra", status_code=201)
def create_extra(body: ExtraIn, user: Me, s: DB):
    job = guarded(lambda: svc.create_extra_cutting(
        s, user, **{**body.model_dump(), "order_date": body.order_date or date.today()}))
    return job_out(s, job, user)


@router.get("/jobs")
def list_jobs(user: Me, s: DB, start: date | None = None, end: date | None = None, customer_id: int | None = None,
              status: str | None = None, limit: Annotated[int, Query(ge=1, le=1000)] = 200):
    stmt = select(Job).where(Job.deleted_at.is_(None)).order_by(Job.order_date.desc(), Job.order_no.desc())
    if start:
        stmt = stmt.where(Job.order_date >= start)
    if end:
        stmt = stmt.where(Job.order_date < end)
    if customer_id:
        stmt = stmt.where(Job.customer_id == customer_id)
    jobs = list(s.scalars(stmt))
    paid = paid_by_job(s, [j.id for j in jobs])
    ids = {j.customer_id for j in jobs}
    names = dict(s.execute(select(Customer.id, Customer.name).where(Customer.id.in_(ids))).all()) if ids else {}
    rows = [job_out(s, j, user, paid.get(j.id, 0), names[j.customer_id]) for j in jobs]
    if status:
        rows = [r for r in rows if r["status"] == status.upper()]
    return rows[:limit]


@router.get("/jobs/{job_id}")
def get_job(job_id: int, user: Me, s: DB):
    return job_out(s, guarded(lambda: svc.get_job(s, job_id)), user)


@router.patch("/jobs/{job_id}")
def patch_job(job_id: int, body: JobPatch, user: Me, s: DB):
    changes = body.model_dump(exclude_none=True)
    if user.role != "owner" and {"sheet_cost_per_kg", "scrap_per_kg", "density"} & set(changes):
        raise HTTPException(403, "owner only")
    return job_out(s, guarded(lambda: svc.update_job(s, user, job_id, **changes)), user)


@router.post("/jobs/{job_id}/delete")
def delete_job(job_id: int, body: DeleteIn, user: Owner, s: DB):
    guarded(lambda: svc.soft_delete_job(s, user, job_id, body.reason))
    return {"ok": True}
