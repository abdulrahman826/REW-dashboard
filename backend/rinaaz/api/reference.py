"""Reference data and live calculation previews (no writes)."""
from fastapi import APIRouter
from sqlalchemy import select

from rinaaz import calc, services as svc, settings_store as ss
from rinaaz.api.deps import DB, Me, assistant_no_owner_fields, guarded
from rinaaz.api.schemas import EstimateIn, OrderCalcIn
from rinaaz.api.serializers import mask_estimate
from rinaaz.models import PaymentMode

router = APIRouter()


@router.get("/reference")
def reference(user: Me, s: DB):
    """Rate VALUES are never returned, only whether the defaults are set (same for both roles)."""
    modes = s.scalars(select(PaymentMode).where(PaymentMode.active.is_(True)).order_by(PaymentMode.id))
    return {
        "density": ss.get_density(s),
        "thickness_mm": [t.mm for t in ss.thickness_options(s)],
        "payment_modes": [{"id": m.id, "name": m.name} for m in modes],
        "business": ss.business_block(s),
        "rates_configured": ss.rates_configured(s),
        "rounding": "half-up (provisional)",
    }


@router.post("/calc/order")
def calc_order(body: OrderCalcIn, user: Me, s: DB):
    assistant_no_owner_fields(user, body)

    def figures():
        sheet, scrap, _ = svc.resolve_rates(s, body.sheet_cost_per_kg, body.scrap_per_kg)
        return calc.order_figures(body.width_in, body.height_in, body.thickness_mm, body.pieces, body.weight_kg,
                                  body.price_per_kg, body.density or svc.default_density(s), sheet, scrap)
    f = guarded(figures)
    out = {"sheet_weight_kg": f.sheet_weight_kg, "amount_rupees": f.amount_rupees, "waste_kg": f.waste_kg,
           "negative_waste": f.negative_waste}
    if user.role == "owner":
        out.update(sheet_cost=f.sheet_cost, margin=f.margin, est_scrap_value=f.scrap_value, excel_profit=f.profit)
    return out


@router.post("/calc/estimate")
def calc_estimate(body: EstimateIn, user: Me, s: DB):
    assistant_no_owner_fields(user, body)
    _, results = guarded(lambda: svc.estimate_calc(
        s, **body.model_dump(exclude={"customer_name", "note"})))
    out = mask_estimate(user, {}, results)[1]
    # one sheet is the calculated total shared over the sheets (not a second formula), sent together so they always agree
    out.update(pieces=body.pieces, weight_per_sheet_kg=out["total_weight_kg"] / body.pieces)
    return out
