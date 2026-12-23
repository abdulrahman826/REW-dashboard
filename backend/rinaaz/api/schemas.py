"""Pydantic request models. Bounds keep absurd input a 422 instead of an arithmetic overflow (500)."""
from datetime import date
from decimal import Decimal
from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, StringConstraints

Day = Annotated[date, Field(ge=date(2000, 1, 1), le=date(2100, 12, 31))]     # the same range as the ledgers
Inches = Annotated[Decimal, Field(gt=0, le=10_000)]
Mm = Annotated[Decimal, Field(gt=0, le=1_000)]
Kg = Annotated[Decimal, Field(gt=0, le=1_000_000)]
Rate = Annotated[Decimal, Field(ge=0, le=1_000_000)]        # per-kg cost/scrap rates (may be 0)
Price = Annotated[Decimal, Field(gt=0, le=1_000_000)]       # per-kg selling prices (must be > 0)
Density = Annotated[Decimal, Field(gt=0, le=100)]
Pieces = Annotated[int, Field(ge=1, le=1_000_000)]
Rupees = Annotated[int, Field(ge=1, le=100_000_000)]
Reason = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=500)]
Note = Annotated[str, StringConstraints(strip_whitespace=True, max_length=500)]
CustomerName = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=120)]
Phone = Annotated[str, StringConstraints(strip_whitespace=True, max_length=32)]
Place = Annotated[str, StringConstraints(strip_whitespace=True, max_length=80)]
Reference = Annotated[str, StringConstraints(strip_whitespace=True, max_length=80)]     # UPI / UTR / cheque number
Adjustment = Annotated[int, Field(ge=-100_000_000, le=100_000_000)]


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
    sheet_cost_per_kg: Rate | None = None     # omit BOTH -> the owner's default rates (D-6); assistants may not send
    scrap_per_kg: Rate | None = None
    density: Density | None = None


class JobIn(OrderCalcIn):
    customer_name: CustomerName
    order_date: Day | None = None
    payment_mode_id: int | None = None
    paid: bool = False
    estimate_id: int | None = None
    notes: Note | None = None


class JobPatch(BaseModel):
    order_date: Day | None = None
    width_in: Inches | None = None
    height_in: Inches | None = None
    thickness_mm: Mm | None = None
    pieces: Pieces | None = None
    weight_kg: Kg | None = None
    price_per_kg: Price | None = None
    density: Density | None = None
    sheet_cost_per_kg: Rate | None = None
    scrap_per_kg: Rate | None = None
    amount_rupees: Rupees | None = None       # extra-cutting orders only
    payment_mode_id: int | None = None
    notes: Note | None = None            # null clears (also payment_mode_id); the other fields ignore null


class ExtraIn(BaseModel):
    customer_name: CustomerName
    order_date: Day | None = None
    amount_rupees: Rupees
    payment_mode_id: int | None = None
    paid: bool = False
    notes: Note | None = None


class EstimateIn(BaseModel):
    pieces: Pieces
    height_in: Inches
    width_in: Inches
    thickness_mm: Mm
    sell_per_kg: Price
    loss_share: Annotated[Decimal, Field(ge=0, lt=1)] = Decimal("0.3")
    customer_name: Annotated[str, StringConstraints(strip_whitespace=True, max_length=120)] | None = None
    note: Note | None = None
    density: Density | None = None            # owner only; omitted -> Material density
    sheet_cost_per_kg: Rate | None = None     # owner only; omit BOTH -> the owner's default rates (D-6)
    scrap_per_kg: Rate | None = None


class PaymentIn(BaseModel):
    customer_id: int
    amount_rupees: Rupees
    paid_on: Day | None = None
    mode_id: int | None = None
    job_id: int | None = None   # omit to settle oldest orders first
    note: Note | None = None
    reference: Reference | None = None


class VoidIn(BaseModel):
    reason: Reason


class AdvanceIn(BaseModel):
    amount_rupees: Rupees
    paid_on: Day | None = None
    mode_id: int | None = None
    reference: Reference | None = None
    note: Note | None = None


class ConfirmIn(BaseModel):
    """Confirm a saved estimate as an order; an advance may be taken in the same step."""
    customer_name: CustomerName | None = None          # only needed when the estimate has no customer
    order_date: Day | None = None
    notes: Note | None = None
    advance: AdvanceIn | None = None


class CompleteIn(BaseModel):
    final_weight_kg: Kg
    final_price_per_kg: Price | None = None            # omitted -> the order's price
    bill_adjustment_rupees: Adjustment = 0             # owner only; negative = discount; needs a note
    bill_note: Note | None = None
    completed_on: Day | None = None


class AdjustBillIn(BaseModel):
    adjustment_rupees: Adjustment                     # negative = discount, 0 = remove the adjustment
    note: Note | None = None                          # required when the adjustment is not 0


class MarkCompletedIn(BaseModel):
    completed_on: Day | None = None


class RefundIn(BaseModel):
    amount_rupees: Rupees
    reason: Reason
    refunded_on: Day | None = None
    mode_id: int | None = None
    reference: Reference | None = None
    origin_job_id: int | None = None


class ForfeitIn(BaseModel):
    amount_rupees: Rupees
    reason: Reason
    decided_on: Day | None = None
    origin_job_id: int | None = None


class ScrapSaleIn(BaseModel):
    sold_on: Day
    weight_kg: Kg
    amount_rupees: Rupees
    buyer: Annotated[str, StringConstraints(strip_whitespace=True, max_length=120)] | None = None
    note: Note | None = None


class DeleteIn(BaseModel):
    reason: Reason


class CustomerIn(BaseModel):
    name: CustomerName
    phone: Phone | None = None
    place: Place | None = None


class CustomerPatch(BaseModel):
    name: str | None = None
    phone: str | None = None
    place: str | None = None
    notes: str | None = None


class MergeIn(BaseModel):
    into_id: int


class PasswordIn(BaseModel):
    current: str
    new: str


class BusinessIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    name: str | None = Field(None, max_length=500)
    address: str | None = Field(None, max_length=500)
    phone: str | None = Field(None, max_length=500)
    quote_footer: str | None = Field(None, max_length=500)


class SettingsIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    density: Density | None = None
    business: BusinessIn | None = None
    default_sheet_cost_per_kg: Rate | None = None
    default_scrap_per_kg: Rate | None = None


class ThicknessIn(BaseModel):
    mm: Mm


class PaymentModeIn(BaseModel):
    name: str


class PaymentModePatch(BaseModel):
    name: str | None = None
    active: bool | None = None


class UserIn(BaseModel):
    username: str
    password: str
    role: Literal["assistant"] = "assistant"


class UserPatch(BaseModel):
    active: bool | None = None
    password: str | None = None
