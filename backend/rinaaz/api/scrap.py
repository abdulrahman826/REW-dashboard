"""Scrap sales (owner only: they are revenue figures)."""
from datetime import date

from fastapi import APIRouter, Request

from rinaaz import scrap
from rinaaz.api.deps import DB, Owner, guarded
from rinaaz.api.idempotency import run_idempotent
from rinaaz.api.payments import Limit, Offset
from rinaaz.api.schemas import ScrapSaleIn, VoidIn
from rinaaz.api.serializers import scrap_sale_out

router = APIRouter()


@router.post("/scrap-sales", status_code=201)
def record(body: ScrapSaleIn, request: Request, user: Owner, s: DB):
    return run_idempotent(request, s, user, body, lambda: scrap_sale_out(guarded(
        lambda: scrap.record_sale(s, user, sold_on=body.sold_on, weight_kg=body.weight_kg,
                                  amount_rupees=body.amount_rupees, buyer=body.buyer, note=body.note))))


@router.get("/scrap-sales")
def list_sales(user: Owner, s: DB, start: date | None = None, end: date | None = None, include_voided: bool = False,
               limit: Limit = 50, offset: Offset = 0):
    rows, total, kg, paise = scrap.list_sales(s, start=start, end=end, include_voided=include_voided, limit=limit,
                                              offset=offset)
    return {"items": [scrap_sale_out(r) for r in rows], "total": total, "total_weight_kg": kg,
            "total_amount_paise": paise}


@router.post("/scrap-sales/{scrap_id}/void")
def void(scrap_id: int, body: VoidIn, user: Owner, s: DB):
    return scrap_sale_out(guarded(lambda: scrap.void_sale(s, user, scrap_id, body.reason)))
