"""Excel exports (Plan 2A Task 9): owner-only .xlsx files whose numbers equal the JSON endpoints."""
import io
import re
from datetime import date, datetime
from math import fsum

import pytest
from fastapi.testclient import TestClient
from openpyxl import load_workbook

from rinaaz.exports import safe_filename_part

XLSX = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
EVIL = '=HYPERLINK("http://example.invalid","x")'     # a customer name typed by a user
MONEY_FMT, KG_FMT, DATE_FMT = "#,##0.00", "0.000", "DD-MMM-YYYY"
ORDER_MONEY = ["Price/kg", "Amount", "Paid", "Due", "Sheet cost", "Margin", "Est. unrealized scrap value"]
ORDER_HEADERS = ["No.", "Date", "Customer", "Kind", "Size H x W (in)", "Thickness (mm)", "Pieces", "Weight (kg)",
                 "Price/kg", "Amount", "Paid", "Due", "Status", "Sheet cost", "Margin",
                 "Est. unrealized scrap value", "Rates source", "Notes"]
URLS = ["/api/export/orders.xlsx", "/api/export/dues.xlsx", "/api/export/payments.xlsx",
        "/api/export/report.xlsx?start=2026-10-01&end=2026-11-01&granularity=week", "/api/export/customer/1.xlsx"]


# ---------- helpers ----------
def post(c, path, **body):
    r = c.post(path, json=body)
    assert r.status_code < 300, (path, r.text)
    return r.json()


def cut(c, name, day, weight, **extra):
    return post(c, "/api/jobs", customer_name=name, order_date=day, width_in=12, height_in=48, thickness_mm=2,
                pieces=2, weight_kg=weight, price_per_kg=145, sheet_cost_per_kg=70, scrap_per_kg=33, **extra)


def book(resp, sheet=None):
    assert resp.status_code == 200, resp.text
    wb = load_workbook(io.BytesIO(resp.content))               # formulas stay formulas (data_only=False)
    return wb[sheet] if sheet else wb.active


def table(ws, top=1):
    """(headers, [ {header: cell} ], totals {header: cell} | None) for the table whose header row is `top`."""
    headers = [c.value for c in ws[top]]
    body, total = [], None
    for row in ws.iter_rows(min_row=top + 1):
        if all(c.value is None for c in row):
            break
        rec = dict(zip(headers, row))
        if row[0].value == "Total":
            total = rec
            break
        body.append(rec)
    return headers, body, total


def vals(rec):
    return {k: c.value for k, c in rec.items()}


def evaluate(ws, formula):
    """Tiny evaluator for the only formulas the exports may contain: SUM(range) and SUMIF(range,"x",range)."""
    m = re.fullmatch(r"=SUM\(([A-Z]+)(\d+):([A-Z]+)(\d+)\)", formula)
    if m:
        col, a, col2, b = m.groups()
        assert col == col2
        return fsum(ws[f"{col}{r}"].value or 0 for r in range(int(a), int(b) + 1))
    m = re.fullmatch(r'=SUMIF\(([A-Z]+)(\d+):[A-Z]+(\d+),">0"\)', formula)      # sum of the positive values only
    if m:
        col, a, b = m.groups()
        return fsum(v for r in range(int(a), int(b) + 1) if (v := ws[f"{col}{r}"].value or 0) > 0)
    m = re.fullmatch(r'=SUMIF\(([A-Z]+)(\d+):[A-Z]+(\d+),"([^"]+)",([A-Z]+)\d+:[A-Z]+\d+\)', formula)
    assert m, formula
    crit, a, b, want, col = m.groups()
    return fsum(ws[f"{col}{r}"].value or 0 for r in range(int(a), int(b) + 1) if ws[f"{crit}{r}"].value == want)


def opt(x):
    """JSON number -> float, keeping null (extra cutting orders have no sheet cost)."""
    return None if x is None else float(x)


def as_date(cell):
    assert isinstance(cell.value, datetime) and cell.is_date and cell.number_format == DATE_FMT
    return cell.value.date()


# ---------- data ----------
@pytest.fixture()
def data(api_owner, api_asst):
    """Cut + extra orders, partial/full payments, a voided payment, credit, a deleted order, an assistant order and
    user-typed text that looks like formulas."""
    o = api_owner
    a1 = cut(o, "Test Customer A", "2026-10-05", 10)
    a2 = cut(o, "Test Customer A", "2026-10-12", 7.5)
    b1 = post(o, "/api/jobs/extra", customer_name="Test Customer B", order_date="2026-10-10", amount_rupees=800,
              notes="-2+3")
    c1 = cut(o, "=HYPERLINK(\"http://example.invalid\",\"x\")", "2026-10-15", 4, notes="@SUM(1,1)")
    doomed = cut(o, "Test Customer A", "2026-10-20", 3)
    cid = a1["customer_id"]
    # a1: paid in full plus 50 rupees extra -> 50 credit
    full = post(o, "/api/payments", customer_id=cid, job_id=a1["id"], amount_rupees=a1["amount_rupees"] + 50,
                paid_on="2026-10-06", note="=1+1")
    part = post(o, "/api/payments", customer_id=cid, job_id=a2["id"], amount_rupees=300, paid_on="2026-10-13")
    typo = post(o, "/api/payments", customer_id=cid, job_id=a2["id"], amount_rupees=100, paid_on="2026-10-14")
    post(o, f"/api/payments/{typo['payments'][0]['id']}/void", reason="typo +cmd")
    post(o, "/api/payments", customer_id=b1["customer_id"], amount_rupees=500, paid_on="2026-10-11", mode_id=1)
    post(o, f"/api/jobs/{doomed['id']}/delete", reason="duplicate")
    o.put("/api/settings", json={"default_sheet_cost_per_kg": 70, "default_scrap_per_kg": 33})
    asst = post(api_asst, "/api/jobs", customer_name="Test Customer B", order_date="2026-10-25", width_in=10,
                height_in=10, thickness_mm=2, pieces=1, weight_kg=2, price_per_kg=150)
    return dict(a1=a1, a2=a2, b1=b1, c1=c1, doomed=doomed, asst=asst, cid=cid, bid=b1["customer_id"],
                evil_id=c1["customer_id"], full=full, part=part, typo=typo)


# ---------- orders ----------
def test_orders_export_equals_jobs_json(api_owner, data):
    ws = book(api_owner.get("/api/export/orders.xlsx"))
    headers, rows, total = table(ws)
    items = api_owner.get("/api/jobs", params={"limit": 1000, "sort": "order_date", "order": "desc"}).json()["items"]
    assert headers == ORDER_HEADERS
    assert len(rows) == len(items) == 5                                   # 5 live orders, the deleted one is absent
    assert data["doomed"]["order_no"] not in [r["No."].value for r in rows]
    for rec, j in zip(rows, items):
        v = vals(rec)
        assert v["No."] == j["order_no"] and v["Customer"] == j["customer"] and v["Status"] == j["status"]
        assert as_date(rec["Date"]) == date.fromisoformat(j["order_date"])
        assert v["Kind"] == ("Cut" if j["kind"] == "cut" else "Extra cutting")
        assert v["Amount"] == j["amount_rupees"] and v["Paid"] == j["paid_paise"] / 100
        assert v["Due"] == j["due_paise"] / 100
        assert v["Sheet cost"] == opt(j["sheet_cost"]) and v["Margin"] == opt(j["margin"])
        assert v["Est. unrealized scrap value"] == opt(j["est_scrap_value"])
        assert v["Rates source"] == j["rates_source"].capitalize() and v["Notes"] == j["notes"]
        if j["kind"] == "cut":
            assert v["Size H x W (in)"] == f"{float(j['height_in']):g} x {float(j['width_in']):g}"
            assert v["Thickness (mm)"] == float(j["thickness_mm"]) and v["Pieces"] == j["pieces"]
            assert v["Weight (kg)"] == float(j["weight_kg"]) and v["Price/kg"] == float(j["price_per_kg"])
        else:
            assert v["Pieces"] is None and v["Weight (kg)"] is None and v["Size H x W (in)"] is None
    assert any(vals(r)["Status"] == "PAID" for r in rows) and any(vals(r)["Status"] == "DUE" for r in rows)
    assert any(vals(r)["Rates source"] == "Default" for r in rows)       # the assistant's order


def test_orders_totals_use_sum_formulas(api_owner, data):
    ws = book(api_owner.get("/api/export/orders.xlsx"))
    _, rows, total = table(ws)
    items = api_owner.get("/api/jobs", params={"limit": 1000}).json()["items"]
    first, last = 2, 1 + len(rows)
    expected = {"Amount": sum(j["amount_rupees"] for j in items), "Paid": sum(j["paid_paise"] for j in items) / 100,
                "Due": sum(j["due_paise"] for j in items) / 100, "Sheet cost": sum(opt(j["sheet_cost"]) or 0 for j in items),
                "Margin": sum(opt(j["margin"]) or 0 for j in items),
                "Est. unrealized scrap value": sum(max(opt(j["est_scrap_value"]) or 0, 0) for j in items)}
    assert total["No."].value == "Total" and total["No."].font.bold
    for header, want in expected.items():
        letter = total[header].column_letter
        clamped = header == "Est. unrealized scrap value"             # each order counts at >= 0, like the reports
        assert total[header].value == (f'=SUMIF({letter}{first}:{letter}{last},">0")' if clamped
                                       else f"=SUM({letter}{first}:{letter}{last})")
        assert total[header].number_format == MONEY_FMT
        assert evaluate(ws, total[header].value) == pytest.approx(want, abs=1e-6)
    assert total["Notes"].value is None and total["Customer"].value is None


def test_empty_orders_export_still_valid(api_owner):
    ws = book(api_owner.get("/api/export/orders.xlsx"))
    _, rows, total = table(ws)
    assert rows == [] and total["Amount"].value == 0 and ws.max_row == 2


def test_orders_styling_and_cell_types(api_owner, data):
    ws = book(api_owner.get("/api/export/orders.xlsx"))
    headers, rows, total = table(ws)
    assert ws.title == "Orders" and ws.freeze_panes == "A2"
    for cell in ws[1]:
        assert cell.font.bold
        assert (ws.column_dimensions[cell.column_letter].width or 0) >= 8
    for rec in rows:
        assert rec["Date"].number_format == DATE_FMT
        for h in ORDER_MONEY:
            if rec[h].value is not None:
                assert rec[h].number_format == MONEY_FMT
        for h in ("No.", "Pieces", "Weight (kg)", "Thickness (mm)", *ORDER_MONEY):
            if rec[h].value is not None:      # never text where a number belongs
                assert isinstance(rec[h].value, (int, float)) and rec[h].data_type == "n", (h, rec[h].value)
        if rec["Weight (kg)"].value is not None:
            assert rec["Weight (kg)"].number_format == KG_FMT


@pytest.mark.parametrize("params", [
    {"status": "DUE"}, {"status": "PAID"}, {"kind": "extra_cutting"}, {"kind": "cut"}, {"q": "Customer B"},
    {"start": "2026-10-11", "end": "2026-10-16"}, {"rates_source": "default"}, {"sort": "amount", "order": "asc"},
    {"sort": "order_no", "order": "desc", "status": "DUE"}, {"q": "no-such-customer"}])
def test_orders_export_applies_the_jobs_filters(api_owner, data, params):
    ws = book(api_owner.get("/api/export/orders.xlsx", params=params))
    _, rows, _ = table(ws)
    items = api_owner.get("/api/jobs", params={**params, "limit": 1000}).json()["items"]
    assert [r["No."].value for r in rows] == [j["order_no"] for j in items]
    if params.get("q") != "no-such-customer":
        assert rows


def test_orders_filter_by_customer_id(api_owner, data):
    ws = book(api_owner.get("/api/export/orders.xlsx", params={"customer_id": data["bid"]}))
    _, rows, _ = table(ws)
    assert {r["Customer"].value for r in rows} == {"Test Customer B"} and len(rows) == 2


def test_orders_export_is_not_capped_by_paging(api_owner):
    for _ in range(60):
        post(api_owner, "/api/jobs/extra", customer_name="Test Customer A", amount_rupees=10)
    _, rows, total = table(book(api_owner.get("/api/export/orders.xlsx")))
    assert len(rows) == 60 and total["Amount"].value == "=SUM(J2:J61)"


@pytest.mark.parametrize("params", [{"status": "bogus"}, {"kind": "x"}, {"sort": "nope"}, {"order": "up"}])
def test_orders_export_rejects_bad_filters(api_owner, params):
    assert api_owner.get("/api/export/orders.xlsx", params=params).status_code == 422


# ---------- dues ----------
def test_dues_export_equals_dues_json(api_owner, data):
    ws = book(api_owner.get("/api/export/dues.xlsx"))
    headers, rows, total = table(ws)
    d = api_owner.get("/api/dues", params={"limit": 1000}).json()
    assert ws.title == "Dues" and ws.freeze_panes == "A2"
    assert headers == ["Customer", "Phone", "Outstanding", "Credit held", "Oldest due date", "Open orders"]
    assert len(rows) == len(d["items"]) == 3
    for rec, item in zip(rows, d["items"]):
        v = vals(rec)
        assert v["Customer"] == item["name"] and v["Phone"] == item["phone"]
        assert v["Outstanding"] == item["outstanding_paise"] / 100 and v["Credit held"] == item["credit_paise"] / 100
        assert as_date(rec["Oldest due date"]) == date.fromisoformat(item["oldest_due_date"])
        assert v["Open orders"] == item["open_orders"]
        assert rec["Outstanding"].number_format == MONEY_FMT and rec["Credit held"].number_format == MONEY_FMT
    assert evaluate(ws, total["Outstanding"].value) == pytest.approx(d["total_outstanding_paise"] / 100)
    assert evaluate(ws, total["Credit held"].value) == pytest.approx(sum(i["credit_paise"] for i in d["items"]) / 100)
    assert any(r["Credit held"].value > 0 for r in rows)                 # credit is shown, not netted


def test_dues_export_not_capped_by_paging(api_owner):
    for i in range(55):
        post(api_owner, "/api/jobs/extra", customer_name=f"Test Customer {i:02d}", amount_rupees=10 + i)
    _, rows, _ = table(book(api_owner.get("/api/export/dues.xlsx")))
    assert len(rows) == 55


# ---------- payments ----------
def test_payments_export_marks_voided_payments(api_owner, data):
    ws = book(api_owner.get("/api/export/payments.xlsx", params={"include_voided": True}))
    headers, rows, total = table(ws)
    items = api_owner.get("/api/payments", params={"include_voided": True, "limit": 1000}).json()["items"]
    assert ws.title == "Payments" and ws.freeze_panes == "A2"
    assert headers == ["Date", "Customer", "Order No.", "Amount", "Mode", "Voided", "Void reason", "Note",
                       "Recorded by"]
    assert len(rows) == len(items) == 5
    for rec, p in zip(rows, items):
        v = vals(rec)
        assert as_date(rec["Date"]) == date.fromisoformat(p["paid_on"])
        assert v["Customer"] == p["customer"] and v["Order No."] == p["order_no"] and v["Mode"] == p["mode"]
        assert v["Amount"] == p["amount_paise"] / 100 and rec["Amount"].number_format == MONEY_FMT
        assert v["Voided"] == ("Yes" if p["voided"] else "No") and v["Void reason"] == p["void_reason"]
        assert v["Note"] == p["note"] and v["Recorded by"] == p["created_by"]
    voided = [r for r in rows if r["Voided"].value == "Yes"]
    assert len(voided) == 1 and voided[0]["Void reason"].value == "typo +cmd"
    live = sum(p["amount_paise"] for p in items if not p["voided"]) / 100
    assert evaluate(ws, total["Amount"].value) == pytest.approx(live)      # voided money is not in the total
    assert any(r["Order No."].value is None for r in rows)                 # unlinked (credit) payments have no order


def test_payments_export_hides_voided_by_default_and_filters(api_owner, data):
    _, rows, total = table(book(api_owner.get("/api/export/payments.xlsx")))
    assert len(rows) == 4 and all(r["Voided"].value == "No" for r in rows)
    for params in ({"customer_id": data["bid"]}, {"start": "2026-10-11", "end": "2026-10-14"},
                   {"job_id": data["a2"]["id"], "include_voided": True}):
        _, rows, _ = table(book(api_owner.get("/api/export/payments.xlsx", params=params)))
        items = api_owner.get("/api/payments", params={**params, "limit": 1000}).json()["items"]
        assert len(rows) == len(items) > 0
        assert [vals(r)["Amount"] for r in rows] == [p["amount_paise"] / 100 for p in items]


# ---------- report ----------
def test_report_export_has_summary_and_series(api_owner, data):
    q = {"start": "2026-10-01", "end": "2026-11-01"}
    wb = load_workbook(io.BytesIO(api_owner.get("/api/export/report.xlsx", params={**q, "granularity": "week"}).content))
    assert wb.sheetnames == ["Summary", "Series"]
    summary = api_owner.get("/api/reports/summary", params=q).json()
    ws = wb["Summary"]
    assert ws.freeze_panes == "A2" and [c.value for c in ws[1]] == ["Figure", "Value"]
    cells = {ws.cell(r, 1).value: ws.cell(r, 2) for r in range(2, ws.max_row + 1)}
    assert as_date(cells["Period start"]) == date(2026, 10, 1)
    assert as_date(cells["Period end (not included)"]) == date(2026, 11, 1)
    rupees = {"Billed (value of orders dated in the period)": "billed_paise",
              "Collected (payments received in the period)": "collected_paise",
              "Outstanding now (all customers, all time)": "outstanding_now_paise",
              "Credit held now (all customers, all time)": "credit_now_paise",
              "Orders in the period: paid so far": "paid_on_period_orders_paise",
              "Orders in the period: still unpaid": "due_on_period_orders_paise",
              "Scrap sold (realized, rupees)": None}
    for label, key in rupees.items():
        want = summary["scrap_sold"]["amount_paise"] / 100 if key is None else summary[key] / 100
        assert cells[label].value == want and cells[label].number_format == MONEY_FMT, label
    assert cells["Orders in the period"].value == summary["orders"] and cells["Orders in the period"].number_format == "0"
    assert cells["Margin on billed orders (scrap excluded)"].value == float(summary["margin"])
    assert cells["Profit (margin plus scrap actually sold)"].value == float(summary["profit"])
    assert cells["Estimated unsold scrap value (not counted as profit)"].value == float(summary["est_unsold_scrap_value"])
    for label, key in {"Scrap sold (kg)": ("scrap_sold", "weight_kg"), "Estimated scrap made (kg)": "est_scrap_weight_kg",
                       "Scrap on hand (kg)": "scrap_on_hand_kg", "Sheet weight used (kg)": "sheet_weight_kg"}.items():
        want = summary[key[0]][key[1]] if isinstance(key, tuple) else summary[key]
        assert cells[label].value == float(want) and cells[label].number_format == KG_FMT, label
    for c in cells.values():
        if c.value is not None:
            assert c.data_type in ("n", "d"), c.value                  # numbers and dates only, never text
    assert (ws.column_dimensions["A"].width or 0) >= 40


@pytest.mark.parametrize("granularity", ["day", "week", "month"])
def test_report_series_sheet_equals_series_json(api_owner, data, granularity):
    q = {"start": "2026-10-01", "end": "2026-11-01", "granularity": granularity}
    ws = book(api_owner.get("/api/export/report.xlsx", params=q), "Series")
    headers, rows, total = table(ws)
    series = api_owner.get("/api/reports/series", params=q).json()
    assert ws.freeze_panes == "A2"
    assert headers == ["Period start", "Period end (not included)", "Orders", "Billed", "Collected",
                       "Margin (scrap excluded)", "Scrap sold", "Profit"]
    assert len(rows) == len(series)
    for rec, s in zip(rows, series):
        v = vals(rec)
        assert as_date(rec["Period start"]) == date.fromisoformat(s["period_start"])
        assert as_date(rec["Period end (not included)"]) == date.fromisoformat(s["period_end"])
        assert v["Orders"] == s["orders"] and v["Billed"] == s["billed_paise"] / 100
        assert v["Collected"] == s["collected_paise"] / 100 and v["Margin (scrap excluded)"] == float(s["margin"])
        assert v["Scrap sold"] == s["scrap_sold_paise"] / 100 and v["Profit"] == float(s["profit"])
        assert all(rec[h].number_format == MONEY_FMT for h in ("Billed", "Collected", "Scrap sold", "Profit"))
    summary = api_owner.get("/api/reports/summary", params={"start": q["start"], "end": q["end"]}).json()
    assert evaluate(ws, total["Billed"].value) == pytest.approx(summary["billed_paise"] / 100)
    assert evaluate(ws, total["Collected"].value) == pytest.approx(summary["collected_paise"] / 100)
    assert evaluate(ws, total["Profit"].value) == pytest.approx(float(summary["profit"]))
    assert evaluate(ws, total["Orders"].value) == summary["orders"]


@pytest.mark.parametrize("params", [
    {"start": "2026-10-05", "end": "2026-10-05", "granularity": "day"},
    {"start": "2026-10-01", "end": "2026-11-01", "granularity": "year"},
    {"start": "2026-10-01", "end": "2026-11-01"}, {"start": "2026-10-01", "granularity": "day"}])
def test_report_export_rejects_bad_input(api_owner, params):
    assert api_owner.get("/api/export/report.xlsx", params=params).status_code == 422


# ---------- customer statement ----------
def test_statement_export(api_owner, data):
    cid = data["cid"]
    wb = load_workbook(io.BytesIO(api_owner.get(f"/api/export/customer/{cid}.xlsx").content))
    assert wb.sheetnames == ["Statement", "Orders", "Payments"]
    detail = api_owner.get(f"/api/customers/{cid}").json()
    head = wb["Statement"]
    labels = {head.cell(r, 1).value: head.cell(r, 2) for r in range(1, head.max_row + 1) if head.cell(r, 1).value}
    assert labels["Customer"].value == "Test Customer A"
    assert labels["Phone"].value is None or labels["Phone"].value == detail["phone"]
    assert as_date(labels["Statement date"]) == date.today()
    for label, key in {"Total billed": "invoiced_paise", "Total collected": "collected_paise",
                       "Outstanding": "outstanding_paise", "Credit held (not netted)": "credit_paise"}.items():
        assert labels[label].value == detail[key] / 100 and labels[label].number_format == MONEY_FMT, label
    assert detail["credit_paise"] > 0 and detail["outstanding_paise"] > 0
    # orders: every live order of this customer, oldest first, customer-facing columns only
    headers, rows, total = table(wb["Orders"])
    jobs = api_owner.get("/api/jobs", params={"customer_id": cid, "limit": 1000, "sort": "order_date", "order": "asc"}).json()["items"]
    assert headers == ["No.", "Date", "Kind", "Size H x W (in)", "Thickness (mm)", "Pieces", "Weight (kg)", "Price/kg",
                       "Amount", "Paid", "Due", "Status"]
    assert [r["No."].value for r in rows] == [j["order_no"] for j in jobs] and len(rows) == 2
    for rec, j in zip(rows, jobs):
        assert rec["Amount"].value == j["amount_rupees"] and rec["Paid"].value == j["paid_paise"] / 100
        assert rec["Due"].value == j["due_paise"] / 100 and rec["Status"].value == j["status"]
    assert evaluate(wb["Orders"], total["Due"].value) == pytest.approx(detail["outstanding_paise"] / 100)
    assert evaluate(wb["Orders"], total["Amount"].value) == pytest.approx(detail["invoiced_paise"] / 100)
    # payments: includes the voided one, marked, and left out of the total
    headers, rows, total = table(wb["Payments"])
    pays = api_owner.get("/api/payments", params={"customer_id": cid, "include_voided": True, "limit": 1000}).json()["items"]
    assert headers == ["Date", "Order No.", "Amount", "Mode", "Voided", "Void reason", "Note"]
    assert len(rows) == len(pays) == 4
    assert sorted(vals(r)["Amount"] for r in rows) == sorted(p["amount_paise"] / 100 for p in pays)
    assert [r["Void reason"].value for r in rows if r["Voided"].value == "Yes"] == ["typo +cmd"]
    assert [as_date(r["Date"]) for r in rows] == sorted(as_date(r["Date"]) for r in rows)      # oldest first
    assert evaluate(wb["Payments"], total["Amount"].value) == pytest.approx(detail["collected_paise"] / 100)
    for name in wb.sheetnames:                      # nothing owner-only leaks into a sheet that may be sent to a customer
        text = " ".join(str(c.value) for row in wb[name].iter_rows() for c in row if c.value is not None).lower()
        assert not any(w in text for w in ("margin", "sheet cost", "scrap", "rates source"))


def test_statement_for_customer_with_nothing(api_owner):
    cid = post(api_owner, "/api/customers", name="Test Customer Z")["id"]
    wb = load_workbook(io.BytesIO(api_owner.get(f"/api/export/customer/{cid}.xlsx").content))
    assert table(wb["Orders"])[1] == [] and table(wb["Payments"])[1] == []


def test_statement_unknown_or_merged_customer_is_404(api_owner, data):
    assert api_owner.get("/api/export/customer/99999.xlsx").status_code == 404
    post(api_owner, f"/api/customers/{data['bid']}/merge", into_id=data["cid"])
    assert api_owner.get(f"/api/export/customer/{data['bid']}.xlsx").status_code == 404


# ---------- formula injection ----------
ALLOWED_FORMULA = re.compile(r"=SUM(IF)?\([A-Z]+\d+:[A-Z]+\d+(,\"[A-Za-z]+\",[A-Z]+\d+:[A-Z]+\d+|,\">0\")?\)")


def all_cells(resp):
    wb = load_workbook(io.BytesIO(resp.content))
    return [c for ws in wb for row in ws.iter_rows() for c in row if c.value is not None]


def test_user_text_never_becomes_a_formula(api_owner, data):
    fetched = [api_owner.get(u) for u in URLS[:4]] + [api_owner.get(f"/api/export/customer/{i}.xlsx")
                                                      for i in (data["cid"], data["bid"], data["evil_id"])]
    found = set()
    for resp in fetched:
        for c in all_cells(resp):
            if c.data_type == "f":
                assert ALLOWED_FORMULA.fullmatch(c.value), c.value        # only our own totals are formulas
            elif isinstance(c.value, str) and c.value[:1] in "=+-@":
                found.add(c.value)
                assert c.data_type == "s" and c.quotePrefix, c.value      # stored as text, Excel shows it literally
    assert {EVIL, "-2+3", "@SUM(1,1)", "=1+1"} <= found


def test_formula_text_survives_unchanged_as_text(api_owner, data):
    ws = book(api_owner.get("/api/export/orders.xlsx", params={"customer_id": data["evil_id"]}))
    _, rows, _ = table(ws)
    assert rows[0]["Customer"].value == EVIL and rows[0]["Customer"].data_type == "s"
    assert rows[0]["Notes"].value == "@SUM(1,1)"


def test_error_literals_and_control_characters_stay_text(api_owner):
    post(api_owner, "/api/jobs/extra", customer_name="#N/A", amount_rupees=5, notes="line1\nline2\x07\x00 end")
    ws = book(api_owner.get("/api/export/orders.xlsx"))
    rec = table(ws)[1][0]
    assert rec["Customer"].value == "#N/A" and rec["Customer"].data_type == "s"
    assert rec["Notes"].value == "line1\nline2 end"


# ---------- headers, filenames, access ----------
@pytest.mark.parametrize("url,name", [
    ("/api/export/orders.xlsx", "orders"), ("/api/export/dues.xlsx", "dues"), ("/api/export/payments.xlsx", "payments"),
    ("/api/export/report.xlsx?start=2026-10-01&end=2026-11-01&granularity=month", "report")])
def test_headers_and_filename(api_owner, data, url, name):
    r = api_owner.get(url)
    assert r.status_code == 200 and r.headers["content-type"] == XLSX
    assert r.headers["content-disposition"] == f'attachment; filename="{name}-{date.today():%Y%m%d}.xlsx"'
    assert r.headers["cache-control"] == "no-store" and r.content[:2] == b"PK"


@pytest.mark.parametrize("who,expected", [("Test Customer A", "Test_Customer_A"), (EVIL, "HYPERLINK_http_example_invalid_x"),
                                          ("Zoë Müller", "Zo_M_ller"), ("நிலா", "customer"), ("  ", "customer"),
                                          ("../../etc/passwd", "etc_passwd"), ("x" * 100, "x" * 40)])
def test_statement_filename_is_ascii_and_sanitised(api_owner, who, expected):
    assert safe_filename_part(who) == expected
    cid = post(api_owner, "/api/customers", name=who)["id"] if who.strip() else None
    if cid:
        r = api_owner.get(f"/api/export/customer/{cid}.xlsx")
        disposition = r.headers["content-disposition"]
        assert disposition.isascii()
        assert re.fullmatch(rf'attachment; filename="statement-{re.escape(expected)}-{date.today():%Y%m%d}\.xlsx"', disposition)


@pytest.mark.parametrize("url", URLS)
def test_anonymous_gets_401_and_assistant_403(api_app, api_asst, data, url):
    assert TestClient(api_app).get(url).status_code == 401
    r = api_asst.get(url)
    assert r.status_code == 403 and r.json() == {"detail": "owner only"}
    assert "xlsx" not in r.headers.get("content-type", "") and b"PK" != r.content[:2]
