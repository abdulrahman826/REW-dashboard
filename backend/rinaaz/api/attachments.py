"""Receipts and bill scans, and recurring expense templates. A worker may attach to an expense (CR-1); removal, templates and
purchase attachments are owner capabilities."""
from decimal import Decimal
from typing import Annotated

from fastapi import APIRouter, HTTPException, Request
from fastapi.responses import Response
from pydantic import BaseModel, Field, StringConstraints

from rinaaz import attachments as at
from rinaaz import permissions
from rinaaz.api.deps import DB, ExpenseCategoryManager, ExpenseVoider, ExpenseWriter, Me, SupplierManager, guarded
from rinaaz.api.idempotency import run_idempotent
from rinaaz.api.ledger_out import user_map
from rinaaz.api.schemas import Reason
from rinaaz.api.serializers import utc
from rinaaz.models import Attachment

router = APIRouter()


class AttachIn(BaseModel):
    filename: Annotated[str, StringConstraints(strip_whitespace=True, max_length=200)] | None = None
    data_base64: Annotated[str, Field(min_length=4, max_length=4_400_000)]


class TemplateIn(BaseModel):
    category_id: int
    description: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=200)]
    amount_rupees: Annotated[Decimal, Field(gt=0, le=100_000_000, decimal_places=2)]
    day_of_month: Annotated[int, Field(ge=1, le=28)]


class TemplatePatch(BaseModel):
    category_id: int | None = None
    description: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=200)] | None = None
    amount_rupees: Annotated[Decimal, Field(gt=0, le=100_000_000, decimal_places=2)] | None = None
    day_of_month: Annotated[int, Field(ge=1, le=28)] | None = None
    active: bool | None = None


class GenerateIn(BaseModel):
    month: Annotated[str, StringConstraints(pattern=r"^\d{4}-\d{2}$")]


def _meta(row: Attachment, users: dict) -> dict:
    return {"id": row.id, "entity": row.entity, "entity_id": row.entity_id, "filename": row.filename, "mime": row.mime,
            "size_bytes": row.size_bytes, "sha256": row.sha256, "added_by": users.get(row.created_by), "added_at": utc(row.created_at)}


def _list(s, entity: str, entity_id: int) -> dict:
    guarded(lambda: at.lg.get_or_404(s, at.ENTITIES[entity], entity_id, entity))
    rows = at.list_attachments(s, entity, entity_id)
    users = user_map(s, [r.created_by for r in rows])
    return {"items": [_meta(r, users) for r in rows]}


def _add(request, s, user, entity: str, entity_id: int, body: AttachIn):
    def run():
        row = guarded(lambda: at.add_attachment(s, user, entity=entity, entity_id=entity_id, filename=body.filename,
                                                data_base64=body.data_base64))
        return _meta(row, user_map(s, [user.id]))
    return run_idempotent(request, s, user, body, run, required=True)


@router.get("/expenses/{expense_id}/attachments")
def expense_attachments(expense_id: int, user: ExpenseWriter, s: DB):
    return _list(s, "expense", expense_id)


@router.post("/expenses/{expense_id}/attachments", status_code=201)
def attach_to_expense(expense_id: int, body: AttachIn, request: Request, user: ExpenseWriter, s: DB):
    return _add(request, s, user, "expense", expense_id, body)


@router.get("/purchases/{purchase_id}/attachments")
def purchase_attachments(purchase_id: int, user: SupplierManager, s: DB):
    return _list(s, "purchase", purchase_id)


@router.post("/purchases/{purchase_id}/attachments", status_code=201)
def attach_to_purchase(purchase_id: int, body: AttachIn, request: Request, user: SupplierManager, s: DB):
    return _add(request, s, user, "purchase", purchase_id, body)


@router.get("/attachments/{attachment_id}/download")
def download(attachment_id: int, user: Me, s: DB):
    row = s.get(Attachment, attachment_id)
    if row is None or row.voided_at is not None:
        raise HTTPException(404, "attachment not found")
    needed = "expenses.write" if row.entity == "expense" else "suppliers.manage"
    if not permissions.has(user.role, needed):
        raise HTTPException(403, "not allowed")
    return Response(row.data, media_type=row.mime, headers={
        "Content-Disposition": f'attachment; filename="{row.filename}"', "X-Content-Type-Options": "nosniff", "Cache-Control": "private, no-store"})


class RemoveIn(BaseModel):
    reason: Reason


@router.post("/attachments/{attachment_id}/void")
def remove_attachment(attachment_id: int, body: RemoveIn, user: ExpenseVoider, s: DB):
    row = guarded(lambda: at.remove_attachment(s, user, attachment_id, body.reason))
    return {"id": row.id, "removed": True}


# ---------------------------------------------------------------- recurring expenses
def _template(t) -> dict:
    return {"id": t.id, "category_id": t.category_id, "description": t.description, "amount_paise": t.amount_paise,
            "day_of_month": t.day_of_month, "active": t.active}


@router.get("/recurring-expenses")
def templates(user: ExpenseCategoryManager, s: DB):
    return {"items": [_template(t) for t in at.list_templates(s)]}


@router.post("/recurring-expenses", status_code=201)
def add_template(body: TemplateIn, user: ExpenseCategoryManager, s: DB):
    return _template(guarded(lambda: at.create_template(s, user, **body.model_dump())))


@router.post("/recurring-expenses/generate")
def generate(body: GenerateIn, user: ExpenseCategoryManager, s: DB):
    res = guarded(lambda: at.generate_month(s, user, body.month))
    return {"created": [{"id": e.id, "description": e.description, "amount_paise": e.amount_paise, "expense_date": e.expense_date}
                        for e in res["created"]], "existing": res["existing"]}


@router.patch("/recurring-expenses/{template_id}")
def edit_template(template_id: int, body: TemplatePatch, user: ExpenseCategoryManager, s: DB):
    return _template(guarded(lambda: at.update_template(s, user, template_id, **body.model_dump(exclude_unset=True))))
