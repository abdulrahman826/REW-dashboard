"""Receipts and bill scans (spec RD-10) and recurring expenses (RD-11).

An attachment is a pdf, jpg or png of at most 3 MB, checked by its first bytes (not by the name or the declared type), stored
inside the database so the existing backup carries it, never changed afterwards and only ever removed (soft, with a reason).
A recurring template creates ordinary expenses only when the owner presses the button; pressing it twice, from two screens,
or after the owner voided an entry never creates a second one (a unique index per template and month)."""
import base64
import binascii
import hashlib
import re
from datetime import date
from decimal import Decimal

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from rinaaz import expenses as ex
from rinaaz import ledger as lg
from rinaaz import services as svc
from rinaaz.models import Attachment, Expense, ExpenseCategory, Purchase, RecurringExpense, User
from rinaaz.schema_v9 import MAX_ATTACHMENT_BYTES

MAGIC = (("application/pdf", b"%PDF-"), ("image/png", b"\x89PNG\r\n\x1a\n"), ("image/jpeg", b"\xff\xd8\xff"))
ENTITIES = {"expense": Expense, "purchase": Purchase}
SAFE_NAME = re.compile(r"[^A-Za-z0-9._ ()-]")


def sniff(data: bytes) -> str | None:
    return next((mime for mime, magic in MAGIC if data.startswith(magic)), None)


def clean_name(name: str | None, mime: str) -> str:
    base = (name or "").replace("\\", "/").rsplit("/", 1)[-1]                 # never a path
    base = SAFE_NAME.sub("_", base).strip(" .")[:100] or "receipt"
    ext = {"application/pdf": ".pdf", "image/png": ".png", "image/jpeg": ".jpg"}[mime]
    lower = base.lower()
    return base if lower.endswith(ext) or (mime == "image/jpeg" and lower.endswith(".jpeg")) else base + ext


def add_attachment(s: Session, user: User, *, entity: str, entity_id: int, filename: str | None, data_base64: str) -> Attachment:
    if entity not in ENTITIES:
        raise ValueError("unknown kind of record")
    try:
        data = base64.b64decode(data_base64, validate=True)
    except (binascii.Error, ValueError):
        raise ValueError("the file could not be read") from None
    if not data:
        raise ValueError("the file is empty")
    if len(data) > MAX_ATTACHMENT_BYTES:
        raise ValueError("the file is larger than 3 MB")
    mime = sniff(data)
    if mime is None:
        raise ValueError("only PDF, JPEG and PNG files can be attached")
    lg._write_lock(s)
    target = lg.get_or_404(s, ENTITIES[entity], entity_id, entity)
    if target.voided_at is not None:
        raise ValueError("this record is voided")
    digest = hashlib.sha256(data).hexdigest()
    if s.scalar(select(Attachment.id).where(Attachment.entity == entity, Attachment.entity_id == entity_id,
                                            Attachment.sha256 == digest, Attachment.voided_at.is_(None))) is not None:
        raise svc.Conflict("this file is already attached")
    row = Attachment(entity=entity, entity_id=entity_id, filename=clean_name(filename, mime), mime=mime, sha256=digest,
                     size_bytes=len(data), data=data, created_by=user.id)
    s.add(row)
    s.flush()
    svc.audit(s, user, "attachment", row.id, "create", after={"entity": entity, "entity_id": entity_id, "filename": row.filename,
                                                            "sha256": digest, "size_bytes": len(data)})
    return row


def list_attachments(s: Session, entity: str, entity_id: int) -> list[Attachment]:
    return list(s.scalars(select(Attachment).where(Attachment.entity == entity, Attachment.entity_id == entity_id,
                                                   Attachment.voided_at.is_(None)).order_by(Attachment.id)))


def remove_attachment(s: Session, user: User, attachment_id: int, reason: str) -> Attachment:
    lg._write_lock(s)
    row = lg.get_or_404(s, Attachment, attachment_id, "attachment")
    lg.void_row(s, user, "attachment", row, reason, ["entity", "entity_id", "filename", "sha256", "size_bytes"])
    return row


# ---------------------------------------------------------------- recurring expenses
def create_template(s: Session, user: User, *, category_id: int, description: str, amount_rupees, day_of_month: int) -> RecurringExpense:
    cols = ex._validated(s, {"category_id": category_id, "description": description, "amount_rupees": amount_rupees})
    if isinstance(day_of_month, bool) or not isinstance(day_of_month, int) or not 1 <= day_of_month <= 28:
        raise ValueError("the day of the month must be 1 to 28")
    lg._write_lock(s)
    row = RecurringExpense(category_id=cols["category_id"], description=cols["description"], amount_paise=cols["amount_paise"],
                           day_of_month=day_of_month, active=True, created_by=user.id)
    s.add(row)
    s.flush()
    svc.audit(s, user, "recurring_expense", row.id, "create", after=svc.snapshot(row, ["category_id", "description", "amount_paise", "day_of_month", "active"]))
    return row


def update_template(s: Session, user: User, template_id: int, **patch) -> RecurringExpense:
    row = lg.get_or_404(s, RecurringExpense, template_id, "recurring expense")
    fields = ["category_id", "description", "amount_paise", "day_of_month", "active"]
    before = svc.snapshot(row, fields)
    if patch.get("description") is not None or patch.get("amount_rupees") is not None or patch.get("category_id") is not None:
        cols = ex._validated(s, {k: v for k, v in (("category_id", patch.get("category_id") or row.category_id),
                                                   ("description", patch.get("description") or row.description),
                                                   ("amount_rupees", patch.get("amount_rupees") if patch.get("amount_rupees") is not None
                                                    else row.amount_paise / 100)) if v is not None})
        row.category_id, row.description, row.amount_paise = cols["category_id"], cols["description"], cols["amount_paise"]
    if patch.get("day_of_month") is not None:
        if not 1 <= patch["day_of_month"] <= 28:
            raise ValueError("the day of the month must be 1 to 28")
        row.day_of_month = patch["day_of_month"]
    if patch.get("active") is not None:
        row.active = bool(patch["active"])
    s.flush()
    after = svc.snapshot(row, fields)
    if after != before:
        svc.audit(s, user, "recurring_expense", row.id, "update", before=before, after=after)
    return row


def list_templates(s: Session) -> list[RecurringExpense]:
    return list(s.scalars(select(RecurringExpense).order_by(RecurringExpense.id)))


def generate_month(s: Session, user: User, month: str) -> dict:
    """Creates this month's entry of every active template that does not have one yet (a voided entry counts as having one)."""
    if not re.fullmatch(r"\d{4}-(0[1-9]|1[0-2])", month or ""):
        raise ValueError("the month must look like 2026-11")
    year, mon = int(month[:4]), int(month[5:])
    lg._write_lock(s)
    created, existing = [], 0
    for t in s.scalars(select(RecurringExpense).where(RecurringExpense.active.is_(True)).order_by(RecurringExpense.id)):
        if s.scalar(select(Expense.id).where(Expense.recurring_id == t.id, func.strftime("%Y-%m", Expense.expense_date) == month)) is not None:
            existing += 1
            continue
        cat = s.get(ExpenseCategory, t.category_id)
        if cat is None or cat.kind != "ordinary" or not cat.active:
            continue                                   # a template whose category was switched off creates nothing
        exp = ex.create_expense(s, user, expense_date=date(year, mon, t.day_of_month), category_id=t.category_id,
                                description=t.description, amount_rupees=Decimal(t.amount_paise) / 100)
        exp.recurring_id = t.id
        s.flush()
        created.append(exp)
    return {"created": created, "existing": existing}
