"""Pure business calculations. No database, no web. Mirrors the Excel formulas audited in audit/02_FORMULA_CATALOG.md."""
from dataclasses import dataclass
from decimal import ROUND_HALF_UP, Decimal

D = Decimal
INCH_MM = D("25.4")
THOUSAND = D(1000)


def d(value) -> Decimal:
    """Convert int/float/str/Decimal to Decimal without float noise."""
    return value if isinstance(value, Decimal) else D(str(value))


def inches_to_mm(inches) -> Decimal:
    return d(inches) * INCH_MM


def mm_to_inches(mm) -> Decimal:
    return d(mm) / INCH_MM


def round_rupees(amount) -> int:
    """Whole rupees, half-up (owner decision; rounding mode still to be confirmed)."""
    return int(d(amount).quantize(D(1), rounding=ROUND_HALF_UP))


def _positive(name: str, value: Decimal) -> None:
    if value <= 0:
        raise ValueError(f"{name} must be greater than 0")


def plate_weight_kg(side_a_in, side_b_in, thickness_mm, pieces, density) -> Decimal:
    """Excel: =P/1000*Q/1000*H*G*density with P,Q = inches*25.4 (Record!T, Weight!Sheet1!F21)."""
    a, b, t, rho = d(side_a_in), d(side_b_in), d(thickness_mm), d(density)
    n = d(pieces)
    _positive("side A", a)
    _positive("side B", b)
    _positive("thickness", t)
    _positive("density", rho)
    if n < 1 or n != n.to_integral_value():
        raise ValueError("pieces must be a whole number >= 1")
    return inches_to_mm(a) / THOUSAND * inches_to_mm(b) / THOUSAND * n * t * rho


@dataclass(frozen=True)
class OrderFigures:
    sheet_weight_kg: Decimal
    amount_rupees: int
    sheet_cost: Decimal
    waste_kg: Decimal
    margin: Decimal
    scrap_value: Decimal
    profit: Decimal
    negative_waste: bool


def order_figures(width_in, height_in, thickness_mm, pieces, weight_kg, price_per_kg,
                  density, sheet_cost_per_kg, scrap_per_kg) -> OrderFigures:
    """Ledger row chain: Record T, L, W, X, Y, Z, AA. Amount is billed in whole rupees;
    cost, waste, scrap and profit stay unrounded (round only when displaying)."""
    sheet = plate_weight_kg(width_in, height_in, thickness_mm, pieces, density)
    weight, price = d(weight_kg), d(price_per_kg)
    _positive("weight", weight)
    _positive("price per kg", price)
    sheet_rate, scrap_rate = d(sheet_cost_per_kg), d(scrap_per_kg)
    if sheet_rate < 0 or scrap_rate < 0:
        raise ValueError("rates cannot be negative")
    amount = round_rupees(price * weight)
    sheet_cost = sheet * sheet_rate
    waste = sheet - weight
    margin = D(amount) - sheet_cost
    scrap_value = waste * scrap_rate
    return OrderFigures(sheet, amount, sheet_cost, waste, margin, scrap_value,
                        margin + scrap_value, waste < 0)


@dataclass(frozen=True)
class EstimateFigures:
    total_weight_kg: Decimal
    usable_weight_kg: Decimal
    loss_weight_kg: Decimal
    sell_value: Decimal
    material_cost: Decimal
    margin: Decimal
    scrap_value: Decimal
    margin_incl_scrap: Decimal


def estimate_figures(pieces, side_a_in, side_b_in, thickness_mm, density,
                     sell_per_kg, sheet_cost_per_kg, scrap_per_kg, loss_share) -> EstimateFigures:
    """Weight workbook Sheet1: F21, J21, M21, F25, I25, G27, J27, G29.
    loss_share is the fraction lost to cutting (Excel stores usable share 0.7 = loss 0.3)."""
    loss = d(loss_share)
    if not (D(0) <= loss < D(1)):
        raise ValueError("loss share must be from 0 up to (not including) 1")
    total = plate_weight_kg(side_a_in, side_b_in, thickness_mm, pieces, density)
    usable, lost = total * (1 - loss), total * loss
    sell_value = usable * d(sell_per_kg)
    material_cost = total * d(sheet_cost_per_kg)
    margin = sell_value - material_cost
    scrap_value = lost * d(scrap_per_kg)
    return EstimateFigures(total, usable, lost, sell_value, material_cost, margin,
                           scrap_value, margin + scrap_value)
