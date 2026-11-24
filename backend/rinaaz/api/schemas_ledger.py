"""Request models of the phase 4 ledgers. Money is rupees with at most two decimals (stored as integer paise)."""
from datetime import date
from decimal import Decimal
from typing import Annotated

from pydantic import BaseModel, Field, StringConstraints

from rinaaz.api.schemas import Note, Phone, Place, Reason, Reference

Money = Annotated[Decimal, Field(gt=0, le=100_000_000, decimal_places=2)]
Salary = Annotated[Decimal, Field(ge=0, le=100_000_000, decimal_places=2)]
Name = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=120)]
Text200 = Annotated[str, StringConstraints(strip_whitespace=True, max_length=200)]
Invoice = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=60)]
Period = Annotated[str, StringConstraints(pattern=r"^\d{4}-\d{2}$")]


class SupplierIn(BaseModel):
    name: Name
    phone: Phone | None = None
    place: Place | None = None
    notes: Note | None = None


class SupplierPatch(BaseModel):
    name: Name | None = None
    phone: Phone | None = None
    place: Place | None = None
    notes: Note | None = None
    active: bool | None = None


class BillIn(BaseModel):
    supplier_id: int
    invoice_no: Invoice
    purchase_date: date
    bill_total_rupees: Money
    received_on: date | None = None
    due_date: date | None = None
    additional_charges_rupees: Annotated[Decimal, Field(ge=0, le=100_000_000, decimal_places=2)] | None = None
    charges_note: Note | None = None
    notes: Note | None = None


class PaymentIn(BaseModel):
    """A payment (or advance, or salary payment, or drawing): date defaults to today."""
    amount_rupees: Money
    paid_on: date | None = None
    mode_id: int | None = None
    reference: Reference | None = None
    note: Note | None = None


class AllocateIn(BaseModel):
    purchase_id: int
    amount_rupees: Money
    allocated_on: date | None = None
    note: Note | None = None


class PaidAtEntry(BaseModel):
    paid_on: date | None = None
    mode_id: int | None = None
    reference: Reference | None = None


class ExpenseIn(BaseModel):
    expense_date: date | None = None
    category_id: int
    description: Text200
    amount_rupees: Money
    vendor: Annotated[str, StringConstraints(strip_whitespace=True, max_length=120)] | None = None
    supplier_id: int | None = None
    due_date: date | None = None
    job_id: int | None = None
    paid: PaidAtEntry | None = None


class ExpensePatch(BaseModel):
    expense_date: date | None = None
    category_id: int | None = None
    description: Text200 | None = None
    amount_rupees: Money | None = None
    vendor: Annotated[str, StringConstraints(strip_whitespace=True, max_length=120)] | None = None
    supplier_id: int | None = None
    due_date: date | None = None
    job_id: int | None = None
    reason: Note | None = None


class ExpensePaymentIn(BaseModel):
    amount_rupees: Money
    paid_on: date | None = None
    mode_id: int | None = None
    reference: Reference | None = None


class CategoryIn(BaseModel):
    name: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=60)]


class CategoryPatch(BaseModel):
    name: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=60)] | None = None
    active: bool | None = None


class WorkerIn(BaseModel):
    name: Name
    joined_on: date
    monthly_salary_rupees: Salary
    phone: Phone | None = None


class WorkerPatch(BaseModel):
    name: Name | None = None
    phone: Phone | None = None
    left_on: date | None = None
    active: bool | None = None


class SalaryIn(BaseModel):
    effective_from: date
    monthly_salary_rupees: Salary


class GenerateIn(BaseModel):
    period: Period


class AdjustIn(BaseModel):
    kind: Annotated[str, StringConstraints(pattern=r"^(bonus|incentive|deduction)$")]
    amount_rupees: Money
    reason: Reason


class RecoveryIn(BaseModel):
    amount_rupees: Money
    note: Note | None = None


class DrawingIn(BaseModel):
    amount_rupees: Money
    drawn_on: date | None = None
    mode_id: int | None = None
    note: Note | None = None
