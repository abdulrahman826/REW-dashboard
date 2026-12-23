"""Excel exports (D-16): in-memory .xlsx builders. Pure: they take the same dicts the JSON endpoints return, so the
spreadsheet and the screen can never disagree.

Cells: rupees are numbers (paise / 100) formatted #,##0.00, kg are numbers formatted 0.000, dates are real dates, and
money columns end in a totals row of SUM formulas. Every text cell is forced to a string type, and text that starts
with = + - @ (or tab / CR) also gets Excel's quote prefix, so a name or note typed by a user can never run as a formula.
Excel computes the SUM formulas when the file opens (fullCalcOnLoad)."""
import io
import re
from datetime import date
from decimal import Decimal

from openpyxl import Workbook
from openpyxl.cell.cell import ILLEGAL_CHARACTERS_RE
from openpyxl.styles import Border, Font, Side

MONEY, KG, DATE, COUNT = "#,##0.00", "0.000", "DD-MMM-YYYY", "0"
FORMULA_STARTS = ("=", "+", "-", "@", "\t", "\r")
BOLD = Font(bold=True)


def safe_filename_part(name: str) -> str:
    """ASCII-only slug for a Content-Disposition filename: [A-Za-z0-9_-], at most 40 chars, else "customer"."""
    return re.sub(r"[^A-Za-z0-9_-]+", "_", name or "").strip("_")[:40] or "customer"


def _put(ws, row: int, col: int, value, fmt: str | None = None, bold: bool = False) -> None:
    cell = ws.cell(row=row, column=col)
    if value is None:
        return
    if isinstance(value, str):
        value = ILLEGAL_CHARACTERS_RE.sub("", value)[:32767]
        cell.value = value
        cell.data_type = "s"                 # never a formula, never an error literal such as "#N/A"
        if value.startswith(FORMULA_STARTS):
            cell.quotePrefix = True
    else:
        cell.value = float(value) if isinstance(value, Decimal) else value
    if fmt and fmt != "General":
        cell.number_format = fmt
    if bold:
        cell.font = BOLD


def _rupees(paise) -> float | None:
    return None if paise is None else paise / 100


def _num(value) -> float | None:
    return None if value is None else float(value)


def _table(ws, top: int, cols: list[tuple], rows: list[list], live_flag: int | None = None) -> int:
    """Header at row `top`, one row per item, then a totals row (SUM formulas for columns flagged True). cols are
    (header, width, number format, totalled), where totalled "positive" sums only values above 0. With `live_flag`
    (index of a Yes/No "Voided" column) the totals are SUMIFs that skip voided rows. Returns the totals row number."""
    for i, (header, width, _, _) in enumerate(cols, 1):
        _put(ws, top, i, header, bold=True)
        ws.column_dimensions[ws.cell(row=top, column=i).column_letter].width = width
    for r, values in enumerate(rows, top + 1):
        for i, ((_, _, fmt, _), value) in enumerate(zip(cols, values), 1):
            _put(ws, r, i, value, fmt)
    last = top + len(rows)
    total_row = last + 1
    _put(ws, total_row, 1, "Total", bold=True)
    for i, (_, _, fmt, totalled) in enumerate(cols, 1):
        if totalled:
            letter = ws.cell(row=top, column=i).column_letter
            if not rows:
                formula = 0
            elif totalled == "positive":      # an order measured over its sheet weight has no unsold scrap: count >= 0 only
                formula = f'=SUMIF({letter}{top + 1}:{letter}{last},">0")'
            elif live_flag is None:
                formula = f"=SUM({letter}{top + 1}:{letter}{last})"
            else:
                flag = ws.cell(row=top, column=live_flag + 1).column_letter
                formula = f'=SUMIF({flag}{top + 1}:{flag}{last},"No",{letter}{top + 1}:{letter}{last})'
            cell = ws.cell(row=total_row, column=i)
            cell.value = formula                 # the one place formulas are intended (openpyxl types "=..." as f)
            cell.number_format, cell.font = fmt, BOLD
    top_line = Border(top=Side(style="thin"))
    for i in range(1, len(cols) + 1):
        ws.cell(row=total_row, column=i).border = top_line
    return total_row


def _sheet(wb: Workbook, title: str, first: bool = False):
    ws = wb.active if first else wb.create_sheet()
    ws.title = title
    return ws


def _workbook() -> Workbook:
    wb = Workbook()
    wb.calculation.fullCalcOnLoad = True
    return wb


def _bytes(wb: Workbook) -> bytes:
    out = io.BytesIO()
    wb.save(out)
    return out.getvalue()


# ---------- orders ----------
ORDER_COLS = {                       # header: (width, number format, totalled)
    "No.": (8, COUNT, False), "Date": (13, DATE, False), "Customer": (26, None, False), "Kind": (14, None, False),
    "Size H x W (in)": (16, None, False), "Thickness (mm)": (14, "General", False), "Pieces": (9, COUNT, False),
    "Weight (kg)": (12, KG, False), "Price/kg": (11, MONEY, False), "Amount": (14, MONEY, True),
    "Paid": (14, MONEY, True), "Due": (14, MONEY, True), "Status": (9, None, False),
    "Sheet cost": (14, MONEY, True), "Margin": (14, MONEY, True),
    "Est. unrealized scrap value": (18, MONEY, "positive"), "Rates source": (13, None, False), "Notes": (36, None, False),
}
CUSTOMER_ORDER_COLS = ["No.", "Date", "Kind", "Size H x W (in)", "Thickness (mm)", "Pieces", "Weight (kg)", "Price/kg",
                       "Amount", "Paid", "Due", "Status"]


def _order_cells(j: dict) -> dict:
    """One job_out dict as {header: value}. Owner-only fields are read with .get so the customer statement (which
    never shows them) can reuse this."""
    cut = j["kind"] == "cut"
    return {
        "No.": j["order_no"], "Date": j["order_date"], "Customer": j["customer"],
        "Kind": "Cut" if cut else "Extra cutting",
        "Size H x W (in)": f"{float(j['height_in']):g} x {float(j['width_in']):g}" if cut else None,
        "Thickness (mm)": _num(j["thickness_mm"]), "Pieces": j["pieces"], "Weight (kg)": _num(j["weight_kg"]),
        "Price/kg": _num(j["price_per_kg"]), "Amount": j["amount_rupees"], "Paid": _rupees(j["paid_paise"]),
        "Due": _rupees(j["due_paise"]), "Status": j["status"], "Sheet cost": j.get("sheet_cost"),
        "Margin": j.get("margin"), "Est. unrealized scrap value": j.get("est_scrap_value"),
        "Rates source": (j.get("rates_source") or "").capitalize() or None, "Notes": j["notes"],
    }


def _orders_sheet(ws, jobs: list[dict], headers: list[str]) -> None:
    cols = [(h, *ORDER_COLS[h]) for h in headers]
    cells = [_order_cells(j) for j in jobs]
    _table(ws, 1, cols, [[c[h] for h in headers] for c in cells])
    ws.freeze_panes = "A2"


def orders_xlsx(jobs: list[dict]) -> bytes:
    """`jobs` = owner job_out dicts."""
    wb = _workbook()
    _orders_sheet(_sheet(wb, "Orders", True), jobs, list(ORDER_COLS))
    return _bytes(wb)


# ---------- dues ----------
def dues_xlsx(dues: dict) -> bytes:
    """`dues` = the /dues payload (all items)."""
    wb = _workbook()
    ws = _sheet(wb, "Dues", True)
    cols = [("Customer", 26, None, False), ("Phone", 16, None, False), ("Outstanding", 16, MONEY, True),
            ("Credit held", 16, MONEY, True), ("Oldest due date", 16, DATE, False), ("Open orders", 12, COUNT, False)]
    _table(ws, 1, cols, [[d["name"], d["phone"], _rupees(d["outstanding_paise"]), _rupees(d["credit_paise"]),
                          d["oldest_due_date"], d["open_orders"]] for d in dues["items"]])
    ws.freeze_panes = "A2"
    return _bytes(wb)


# ---------- payments ----------
def _payments_sheet(ws, payments: list[dict], with_customer: bool) -> None:
    cols = ([("Date", 13, DATE, False)] + ([("Customer", 26, None, False)] if with_customer else [])
            + [("Order No.", 10, COUNT, False), ("Amount", 14, MONEY, True), ("Mode", 14, None, False),
               ("Voided", 9, None, False), ("Void reason", 26, None, False), ("Note", 36, None, False)]
            + ([("Recorded by", 14, None, False)] if with_customer else []))
    rows = []
    for p in payments:
        row = [p["paid_on"]] + ([p["customer"]] if with_customer else []) + [
            p["order_no"], _rupees(p["amount_paise"]), p["mode"], "Yes" if p["voided"] else "No", p["void_reason"],
            p["note"]] + ([p["created_by"]] if with_customer else [])
        rows.append(row)
    _table(ws, 1, cols, rows, live_flag=[c[0] for c in cols].index("Voided"))   # voided money is not in the total
    ws.freeze_panes = "A2"


def payments_xlsx(payments: list[dict]) -> bytes:
    """`payments` = payment_out dicts (voided ones are marked and excluded from the total)."""
    wb = _workbook()
    _payments_sheet(_sheet(wb, "Payments", True), payments, True)
    return _bytes(wb)


# ---------- report ----------
SUMMARY_ROWS = [         # (label, getter, number format)
    ("Orders in the period", lambda s: s["orders"], COUNT),
    ("Billed (value of orders dated in the period)", lambda s: _rupees(s["billed_paise"]), MONEY),
    ("Collected (payments received in the period)", lambda s: _rupees(s["collected_paise"]), MONEY),
    ("Orders in the period: paid so far", lambda s: _rupees(s["paid_on_period_orders_paise"]), MONEY),
    ("Orders in the period: still unpaid", lambda s: _rupees(s["due_on_period_orders_paise"]), MONEY),
    ("Outstanding now (all customers, all time)", lambda s: _rupees(s["outstanding_now_paise"]), MONEY),
    ("Credit held now (all customers, all time)", lambda s: _rupees(s["credit_now_paise"]), MONEY),
    ("Margin on billed orders (scrap excluded)", lambda s: s["margin"], MONEY),
    ("Scrap sold (kg)", lambda s: s["scrap_sold"]["weight_kg"], KG),
    ("Scrap sold (realized, rupees)", lambda s: _rupees(s["scrap_sold"]["amount_paise"]), MONEY),
    ("Profit (margin plus scrap actually sold)", lambda s: s["profit"], MONEY),
    ("Estimated unsold scrap value (not counted as profit)", lambda s: s["est_unsold_scrap_value"], MONEY),
    ("Estimated scrap made (kg)", lambda s: s["est_scrap_weight_kg"], KG),
    ("Scrap on hand (kg)", lambda s: s["scrap_on_hand_kg"], KG),
    ("Sheet weight used (kg)", lambda s: s["sheet_weight_kg"], KG),
]


def report_xlsx(summary: dict, series: list[dict], start: date, end: date) -> bytes:
    """`summary` / `series` = the /reports/summary and /reports/series payloads for [start, end)."""
    wb = _workbook()
    ws = _sheet(wb, "Summary", True)
    _put(ws, 1, 1, "Figure", bold=True)
    _put(ws, 1, 2, "Value", bold=True)
    ws.column_dimensions["A"].width, ws.column_dimensions["B"].width = 52, 18
    _put(ws, 2, 1, "Period start")
    _put(ws, 2, 2, start, DATE)
    _put(ws, 3, 1, "Period end (not included)")
    _put(ws, 3, 2, end, DATE)
    for r, (label, get, fmt) in enumerate(SUMMARY_ROWS, 4):
        _put(ws, r, 1, label)
        _put(ws, r, 2, get(summary), fmt)
    ws.freeze_panes = "A2"
    cols = [("Period start", 14, DATE, False), ("Period end (not included)", 16, DATE, False),
            ("Orders", 9, COUNT, True), ("Billed", 15, MONEY, True), ("Collected", 15, MONEY, True),
            ("Margin (scrap excluded)", 18, MONEY, True), ("Scrap sold", 15, MONEY, True), ("Profit", 15, MONEY, True)]
    ws = _sheet(wb, "Series")
    _table(ws, 1, cols, [[x["period_start"], x["period_end"], x["orders"], _rupees(x["billed_paise"]),
                          _rupees(x["collected_paise"]), x["margin"], _rupees(x["scrap_sold_paise"]), x["profit"]]
                         for x in series])
    ws.freeze_panes = "A2"
    return _bytes(wb)


# ---------- customer statement ----------
def statement_xlsx(customer: dict, balance: dict, jobs: list[dict], payments: list[dict], on: date) -> bytes:
    """Statement for one customer, safe to hand to them: no cost, margin or scrap columns. `jobs` and `payments`
    should be oldest first; voided payments are listed, marked, and left out of the payments total."""
    wb = _workbook()
    ws = _sheet(wb, "Statement", True)
    ws.column_dimensions["A"].width, ws.column_dimensions["B"].width = 28, 32
    _put(ws, 1, 1, "Customer statement", bold=True)
    ws["A1"].font = Font(bold=True, size=14)
    for r, (label, value, fmt) in enumerate([
            ("Customer", customer["name"], None), ("Phone", customer["phone"], None),
            ("Place", customer["place"], None), ("Statement date", on, DATE)], 3):
        _put(ws, r, 1, label, bold=True)
        _put(ws, r, 2, value, fmt)
    _put(ws, 8, 1, "Balances", bold=True)
    rows = [("Total billed", "invoiced_paise"), ("Total collected", "collected_paise"), ("Outstanding", "outstanding_paise"),
            ("Credit held (not netted)", "credit_paise")]
    rows += [(label, key) for label, key in (("Refunded", "refunded_paise"), ("Credit kept", "forfeited_paise")) if balance[key]]
    for r, (label, key) in enumerate(rows, 9):
        _put(ws, r, 1, label, bold=True)
        _put(ws, r, 2, _rupees(balance[key]), MONEY)
    _orders_sheet(_sheet(wb, "Orders"), jobs, CUSTOMER_ORDER_COLS)
    ps = _sheet(wb, "Payments")
    _payments_sheet(ps, payments, False)
    return _bytes(wb)
