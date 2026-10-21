"""HTTP API. Thin: parse input, check role, call services/calc/reports, shape output.
Assistants never receive profit, cost or scrap-value fields."""
from datetime import date
from decimal import Decimal, InvalidOperation
from typing import Annotated

from fastapi import APIRouter, Depends, FastAPI, HTTPException, Query, Request
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.orm import Session
from starlette.middleware.sessions import SessionMiddleware

from rinaaz import calc, reports, services as svc
from rinaaz.db import init_db, make_engine, make_session_factory
from rinaaz.models import Customer, Estimate, Job, Material, PaymentMode, ThicknessOption, User
from rinaaz.security import verify_password

# pydantic v2 reads JSON numbers or strings into Decimal exactly. Bounds keep absurd input a 422 instead of an arithmetic overflow (500).
Inches = Annotated[Decimal, Field(gt=0, le=10_000)]
Mm = Annotated[Decimal, Field(gt=0, le=1_000)]
Kg = Annotated[Decimal, Field(gt=0, le=1_000_000)]
Rate = Annotated[Decimal, Field(ge=0, le=1_000_000)]        # per-kg cost/scrap rates (may be 0)
Price = Annotated[Decimal, Field(gt=0, le=1_000_000)]       # per-kg selling prices (must be > 0)
Density = Annotated[Decimal, Field(gt=0, le=100)]
Pieces = Annotated[int, Field(ge=1, le=1_000_000)]
Rupees = Annotated[int, Field(ge=1, le=100_000_000)]


# ---------- request models ----------
class LoginIn(BaseModel):
    username: str
    password: str


class OrderCalcIn(BaseModel):
    width_in: Inches
    height_in: Inches
    thickness_mm: Mm
    pieces: Pieces
    weight_kg: Kg
    price_per_kg: Price
    sheet_cost_per_kg: Rate
    scrap_per_kg: Rate
    density: Density | None = None


class JobIn(OrderCalcIn):
    customer_name: str
    order_date: date | None = None
    payment_mode_id: int | None = None
    paid: bool = False
    estimate_id: int | None = None
    notes: str | None = None


class JobPatch(BaseModel):
    order_date: date | None = None
    width_in: Inches | None = None
    height_in: Inches | None = None
    thickness_mm: Mm | None = None
    pieces: Pieces | None = None
    weight_kg: Kg | None = None
    price_per_kg: Price | None = None
    density: Density | None = None
    sheet_cost_per_kg: Rate | None = None
    scrap_per_kg: Rate | None = None
    payment_mode_id: int | None = None
    notes: str | None = None


class ExtraIn(BaseModel):
    customer_name: str
    order_date: date | None = None
    amount_rupees: Rupees
    payment_mode_id: int | None = None
    paid: bool = False
    notes: str | None = None


class EstimateIn(BaseModel):
    customer_name: str | None = None
    pieces: Pieces
    side_a_in: Inches
    side_b_in: Inches
    thickness_mm: Mm
    density: Density | None = None
    sell_per_kg: Price
    sheet_cost_per_kg: Rate
    scrap_per_kg: Rate
    loss_share: Annotated[Decimal, Field(ge=0, lt=1)] = Decimal("0.3")


class PaymentIn(BaseModel):
    customer_id: int
    amount_rupees: Rupees
    paid_on: date | None = None
    mode_id: int | None = None
    job_id: int | None = None   # omit to settle oldest orders first


class DeleteIn(BaseModel):
    reason: str


class CustomerIn(BaseModel):
    name: str
    phone: str | None = None
    place: str | None = None


# ---------- app factory ----------
def create_app(database_url: str, secret_key: str) -> FastAPI:
    engine = make_engine(database_url)
    init_db(engine)
    factory = make_session_factory(engine)
    app = FastAPI(title="Rinaaz", docs_url=None, redoc_url=None, openapi_url=None)
    app.add_middleware(SessionMiddleware, secret_key=secret_key, same_site="lax", https_only=False)
    app.state.engine, app.state.session_factory = engine, factory

    def db():
        with factory() as s:
            try:
                yield s
                s.commit()
            except Exception:
                s.rollback()
                raise

    # scope="function": commit (and any commit error) happens before the response is sent.
    DB = Annotated[Session, Depends(db, scope="function")]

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
        except ValueError as e:
            raise HTTPException(422, str(e))
        except (InvalidOperation, OverflowError):
            raise HTTPException(422, "number out of range")

    def assistant_no_density(user: User, body) -> None:
        if user.role != "owner" and body.density is not None:
            raise HTTPException(403, "owner only")

    def job_out(s: Session, job: Job, user: User) -> dict:
        out = {
            "id": job.id, "order_no": job.order_no, "kind": job.kind, "customer_id": job.customer_id,
            "customer": s.get(Customer, job.customer_id).name, "order_date": job.order_date,
            "width_in": job.width_in, "height_in": job.height_in, "thickness_mm": job.thickness_mm,
            "pieces": job.pieces, "weight_kg": job.weight_kg, "price_per_kg": job.price_per_kg,
            "density": job.density, "amount_rupees": job.amount_paise // 100,
            "payment_mode_id": job.payment_mode_id, "status": svc.job_status(s, job), "notes": job.notes,
            "sheet_weight_kg": job.sheet_weight_kg, "waste_kg": job.waste_kg,
            "negative_waste": bool(job.waste_kg is not None and job.waste_kg < 0),
        }
        if user.role == "owner":
            out.update(sheet_cost_per_kg=job.sheet_cost_per_kg, scrap_per_kg=job.scrap_per_kg,
                       sheet_cost=job.sheet_cost, scrap_value=job.scrap_value, profit=job.profit)
        return out

    def mask_estimate(user: User, inputs: dict, results: dict) -> tuple[dict, dict]:
        """Assistants never see cost, margin or scrap figures (R5); the owner gets everything."""
        if user.role == "owner":
            return inputs, results
        return ({k: v for k, v in inputs.items() if k not in ("sheet_cost_per_kg", "scrap_per_kg")},
                {k: v for k, v in results.items()
                 if k not in ("material_cost", "margin", "scrap_value", "margin_incl_scrap")})

    api = APIRouter(prefix="/api")

    # ----- auth -----
    @api.post("/login")
    def login(body: LoginIn, request: Request, s: DB):
        user = s.scalars(select(User).where(User.username == body.username)).first()
        if not user or not user.active or not verify_password(body.password, user.password_hash):
            raise HTTPException(401, "wrong username or password")
        request.session["uid"] = user.id
        return {"username": user.username, "role": user.role}

    @api.post("/logout")
    def logout(request: Request):
        request.session.clear()
        return {"ok": True}

    @api.get("/me")
    def me(user: Me):
        return {"username": user.username, "role": user.role}

    # ----- reference data -----
    @api.get("/reference")
    def reference(user: Me, s: DB):
        return {
            "density": s.scalars(select(Material).order_by(Material.id)).first().density,
            "thickness_mm": [t.mm for t in s.scalars(select(ThicknessOption))],
            "payment_modes": [{"id": m.id, "name": m.name} for m in s.scalars(select(PaymentMode))],
        }

    # ----- live calculation previews (no writes) -----
    @api.post("/calc/order")
    def calc_order(body: OrderCalcIn, user: Me, s: DB):
        assistant_no_density(user, body)
        f = guarded(lambda: calc.order_figures(
            body.width_in, body.height_in, body.thickness_mm, body.pieces, body.weight_kg, body.price_per_kg,
            body.density or svc.default_density(s), body.sheet_cost_per_kg, body.scrap_per_kg))
        out = {"sheet_weight_kg": f.sheet_weight_kg, "amount_rupees": f.amount_rupees, "waste_kg": f.waste_kg,
               "negative_waste": f.negative_waste}
        if user.role == "owner":
            out.update(sheet_cost=f.sheet_cost, margin=f.margin, scrap_value=f.scrap_value, profit=f.profit)
        return out

    @api.post("/calc/estimate")
    def calc_estimate(body: EstimateIn, user: Me, s: DB):
        assistant_no_density(user, body)
        f = guarded(lambda: calc.estimate_figures(
            body.pieces, body.side_a_in, body.side_b_in, body.thickness_mm, body.density or svc.default_density(s),
            body.sell_per_kg, body.sheet_cost_per_kg, body.scrap_per_kg, body.loss_share))
        return mask_estimate(user, {}, f.__dict__)[1]

    # ----- customers -----
    @api.get("/customers")
    def customers(user: Me, s: DB, q: str = ""):
        stmt = select(Customer).order_by(Customer.name)
        if q:
            stmt = stmt.where(Customer.name_key.contains(svc.customer_key(q)))
        return [{"id": c.id, "name": c.name, "phone": c.phone, "place": c.place} for c in s.scalars(stmt.limit(50))]

    @api.post("/customers")
    def add_customer(body: CustomerIn, user: Me, s: DB):
        c = guarded(lambda: svc.save_customer(s, user, name=body.name, phone=body.phone, place=body.place))
        return {"id": c.id, "name": c.name}

    # ----- jobs -----
    @api.post("/jobs", status_code=201)
    def create_job(body: JobIn, user: Me, s: DB):
        assistant_no_density(user, body)
        data = body.model_dump(exclude={"order_date"})
        job = guarded(lambda: svc.create_job(s, user, order_date=body.order_date or date.today(), **data))
        return job_out(s, job, user)

    @api.post("/jobs/extra", status_code=201)
    def create_extra(body: ExtraIn, user: Me, s: DB):
        job = guarded(lambda: svc.create_extra_cutting(
            s, user, **{**body.model_dump(), "order_date": body.order_date or date.today()}))
        return job_out(s, job, user)

    @api.get("/jobs")
    def list_jobs(user: Me, s: DB, start: date | None = None, end: date | None = None, customer_id: int | None = None,
                  status: str | None = None, limit: Annotated[int, Query(ge=1, le=1000)] = 200):
        stmt = select(Job).where(Job.deleted_at.is_(None)).order_by(Job.order_date.desc(), Job.order_no.desc())
        if start:
            stmt = stmt.where(Job.order_date >= start)
        if end:
            stmt = stmt.where(Job.order_date < end)
        if customer_id:
            stmt = stmt.where(Job.customer_id == customer_id)
        rows = [job_out(s, j, user) for j in s.scalars(stmt)]
        if status:
            rows = [r for r in rows if r["status"] == status.upper()]
        return rows[:limit]

    @api.get("/jobs/{job_id}")
    def get_job(job_id: int, user: Me, s: DB):
        return job_out(s, guarded(lambda: svc.get_job(s, job_id)), user)

    @api.patch("/jobs/{job_id}")
    def patch_job(job_id: int, body: JobPatch, user: Me, s: DB):
        changes = body.model_dump(exclude_none=True)
        if user.role != "owner" and {"sheet_cost_per_kg", "scrap_per_kg", "density"} & set(changes):
            raise HTTPException(403, "owner only")
        return job_out(s, guarded(lambda: svc.update_job(s, user, job_id, **changes)), user)

    @api.post("/jobs/{job_id}/delete")
    def delete_job(job_id: int, body: DeleteIn, user: Owner, s: DB):
        guarded(lambda: svc.soft_delete_job(s, user, job_id, body.reason))
        return {"ok": True}

    # ----- payments & dues -----
    @api.post("/payments", status_code=201)
    def pay(body: PaymentIn, user: Me, s: DB):
        when = body.paid_on or date.today()
        if body.job_id:
            made = [guarded(lambda: svc.add_payment(s, user, customer_id=body.customer_id, job_id=body.job_id,
                                                    paid_on=when, amount_rupees=body.amount_rupees,
                                                    mode_id=body.mode_id))]
        else:
            made = guarded(lambda: svc.settle_oldest_first(s, user, customer_id=body.customer_id, paid_on=when,
                                                           amount_rupees=body.amount_rupees, mode_id=body.mode_id))
        return {"payments": [{"id": p.id, "job_id": p.job_id, "amount_rupees": p.amount_paise // 100} for p in made]}

    @api.get("/dues")
    def dues(user: Me, s: DB):
        return svc.dues(s)

    # ----- estimates -----
    @api.post("/estimates", status_code=201)
    def save_estimate(body: EstimateIn, user: Me, s: DB):
        assistant_no_density(user, body)
        data = body.model_dump(exclude={"customer_name"})
        data["density"] = body.density or svc.default_density(s)
        e = guarded(lambda: svc.save_estimate(s, user, customer_name=body.customer_name, **data))
        inputs, results = mask_estimate(user, e.inputs, e.results)
        return {"id": e.id, "inputs": inputs, "results": results}

    @api.get("/estimates/{estimate_id}")
    def get_estimate(estimate_id: int, user: Me, s: DB):
        e = s.get(Estimate, estimate_id)
        if e is None:
            raise HTTPException(404, f"estimate {estimate_id}")
        inputs, results = mask_estimate(user, e.inputs, e.results)
        return {"id": e.id, "customer_id": e.customer_id, "inputs": inputs, "results": results}

    # ----- reports (owner only: they expose profit) -----
    @api.get("/reports/summary")
    def report_summary(user: Owner, s: DB, start: date, end: date):
        return reports.summary(s, start, end)

    @api.get("/reports/weekly")
    def report_weekly(user: Owner, s: DB, start: date, weeks: Annotated[int, Query(ge=1, le=520)] = 12):
        return reports.weekly_profit(s, start, weeks)

    @api.get("/reports/monthly")
    def report_monthly(user: Owner, s: DB, year: Annotated[int, Query(ge=2000, le=2100)]):
        return reports.monthly_income(s, year)

    app.include_router(api)
    return app
