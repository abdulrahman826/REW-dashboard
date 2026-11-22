"""Excel's cached values (numbers only) checked through calc and through the owner API."""
import json
from pathlib import Path

import pytest

from rinaaz import calc

V = json.loads((Path(__file__).parent / "golden_vectors.json").read_text())
ORDER, EST = V["order_row15"], V["estimator_sheet1"]
TOL = 1e-9


def close(actual, expected):
    assert abs(float(actual) - expected) < TOL, (actual, expected)


def test_order_vector_through_calc():
    f = calc.order_figures(**ORDER["inputs"])
    for k, v in ORDER["expected"].items():
        close(getattr(f, k), v)


def test_estimate_vector_through_calc():
    f = calc.estimate_figures(**EST["inputs"])
    for k, v in EST["expected"].items():
        close(getattr(f, k), v)


def test_order_vector_through_api(api_owner):
    r = api_owner.post("/api/calc/order", json=ORDER["inputs"])
    assert r.status_code == 200
    renamed = {"profit": "excel_profit", "scrap_value": "est_scrap_value"}      # owner outputs per docs/API.md
    for k, v in ORDER["expected"].items():
        close(r.json()[renamed.get(k, k)], v)


def test_estimate_vector_through_api(api_owner):
    api_names = {"side_a_in": "height_in", "side_b_in": "width_in"}      # the Excel vector keeps Side A / Side B (D-23)
    r = api_owner.post("/api/calc/estimate", json={api_names.get(k, k): v for k, v in EST["inputs"].items()})
    assert r.status_code == 200
    renamed = {"scrap_value": "est_scrap_value", "margin_incl_scrap": "margin_incl_est_scrap"}   # per docs/API.md
    for k, v in EST["expected"].items():
        close(r.json()[renamed.get(k, k)], v)


def test_order_vector_saved_as_job(api_owner):
    r = api_owner.post("/api/jobs", json={**ORDER["inputs"], "customer_name": "Test Customer A"})
    assert r.status_code == 201
    for k, name in (("amount_rupees", "amount_rupees"), ("sheet_weight_kg", "sheet_weight_kg"),
                    ("waste_kg", "waste_kg"), ("profit", "excel_profit")):
        close(r.json()[name], ORDER["expected"][k])
