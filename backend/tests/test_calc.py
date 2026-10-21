from decimal import Decimal as D

import pytest

from rinaaz import calc

TOL = D("1e-9")


def close(actual, expected):
    assert abs(D(actual) - D(expected)) <= TOL, (actual, expected)


def test_unit_conversions():
    assert calc.inches_to_mm(1) == D("25.4")
    assert calc.inches_to_mm(D("0.0625")) == D("1.5875")  # 1/16 in, Weight!Sheet1 AG8
    close(calc.mm_to_inches(1), "0.03937007874015748")  # Weight!Sheet6 C11


def test_round_rupees_half_up():
    assert calc.round_rupees("1449.50") == 1450
    assert calc.round_rupees("1449.49") == 1449
    assert calc.round_rupees(0) == 0


def test_order_t1_matches_workbook_row_15():
    """Excel cached values, Record row 15 (density 7.9, rates 70/33). See audit/data/recompute_checks.csv."""
    f = calc.order_figures(12, 48, 2, 2, 10, 145, density="7.9", sheet_cost_per_kg=70, scrap_per_kg=33)
    close(f.sheet_weight_kg, "11.742944256")
    assert f.amount_rupees == 1450
    close(f.sheet_cost, "822.00609792")
    close(f.waste_kg, "1.742944256")
    close(f.margin, "627.99390208")
    close(f.scrap_value, "57.517160448")
    close(f.profit, "685.511062528")
    assert f.negative_waste is False


def test_order_negative_waste_is_flagged_not_blocked():
    f = calc.order_figures(12, 48, 2, 2, 20, 145, "7.9", 70, 33)
    assert f.negative_waste is True
    close(f.waste_kg, "-8.257055744")


def test_order_amount_is_rounded_to_rupees_but_profit_uses_billed_amount():
    f = calc.order_figures(12, 48, 2, 2, "10.333", 145, "7.9", 70, 33)
    assert f.amount_rupees == 1498  # 145 * 10.333 = 1498.285
    close(f.margin, D(1498) - f.sheet_cost)


@pytest.mark.parametrize("kwargs", [
    dict(width_in=0), dict(height_in=-1), dict(thickness_mm=0), dict(pieces=0),
    dict(pieces="1.5"), dict(weight_kg=0), dict(price_per_kg=0), dict(density=0),
    dict(sheet_cost_per_kg=-1), dict(scrap_per_kg=-1),
])
def test_order_rejects_invalid_inputs(kwargs):
    base = dict(width_in=12, height_in=48, thickness_mm=2, pieces=2, weight_kg=10,
                price_per_kg=145, density="7.9", sheet_cost_per_kg=70, scrap_per_kg=33)
    base.update(kwargs)
    with pytest.raises(ValueError):
        calc.order_figures(**base)


def test_estimate_t2_matches_weight_sheet1():
    """Weight!Sheet1 F21..G29 cached values (density 8.2, 70% usable = 30% loss)."""
    f = calc.estimate_figures(pieces=2, side_a_in=9, side_b_in=88, thickness_mm=3, density="8.2",
                              sell_per_kg=200, sheet_cost_per_kg=86, scrap_per_kg=33, loss_share="0.3")
    close(f.total_weight_kg, "25.139562624")
    close(f.usable_weight_kg, "17.5976938368")
    close(f.loss_weight_kg, "7.5418687872")
    close(f.sell_value, "3519.53876736")
    close(f.material_cost, "2162.002385664")
    close(f.margin, "1357.536381696")
    close(f.scrap_value, "248.8816699776")
    close(f.margin_incl_scrap, "1606.4180516736")


@pytest.mark.parametrize("loss", ["-0.1", "1", "1.5"])
def test_estimate_rejects_bad_loss_share(loss):
    with pytest.raises(ValueError):
        calc.estimate_figures(1, 10, 10, 2, "8.2", 100, 80, 30, loss)
