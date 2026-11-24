"""Authorization matrix, assistant leak scan, docs and session hardening (API level)."""
import itertools

import pytest
from fastapi.testclient import TestClient

from rinaaz.models import User

ORDER = dict(width_in=12, height_in=48, thickness_mm=2, pieces=2, weight_kg=10, price_per_kg=145,
             sheet_cost_per_kg=70, scrap_per_kg=33, density=7.9)
JOB = {**ORDER, "customer_name": "Test Customer A", "order_date": "2026-10-21"}
EST = dict(pieces=2, height_in=9, width_in=88, thickness_mm=3, density=8.2, sell_per_kg=200,
           sheet_cost_per_kg=86, scrap_per_kg=33, loss_share=0.3)
# Responses to an assistant must never contain any of these keys (D-6/D-8/D-9). Assistants never send rates or
# density, on orders or estimates (the owner's defaults apply); sending them is a 403.
FORBIDDEN = {"profit", "margin", "sheet_cost", "sheet_cost_per_kg", "scrap_per_kg", "scrap_value", "material_cost",
             "margin_incl_scrap", "rates_source", "excel_profit", "est_scrap_value", "margin_incl_est_scrap",
             # phase 4 (spec C.13): finance, supplier, salary and drawing data never reaches a worker
             "operating_profit", "unit_cost", "landed_cost", "valuation", "inventory_value", "salary", "base_paise",
             "worker_advance", "supplier_advance", "drawing", "supplier", "bill_total", "purchase_rate",
             "material_cost_paise", "cash_flow"}
OWNER_ONLY_ROUTES = {("POST", "/api/payments/{payment_id}/void"), ("POST", "/api/customers/{customer_id}/merge"),
                     ("GET", "/api/reports/summary"), ("GET", "/api/reports/weekly"),
                     ("GET", "/api/reports/monthly"), ("POST", "/api/jobs/{job_id}/delete"),
                     ("GET", "/api/settings"), ("PUT", "/api/settings"), ("POST", "/api/settings/thickness"),
                     ("DELETE", "/api/settings/thickness/{thickness_id}"), ("POST", "/api/settings/payment-modes"),
                     ("PATCH", "/api/settings/payment-modes/{mode_id}"), ("GET", "/api/users"), ("POST", "/api/users"),
                     ("PATCH", "/api/users/{user_id}"), ("GET", "/api/jobs/prefill"),
                     ("GET", "/api/jobs/{job_id}/history"), ("GET", "/api/reports/series"),
                     ("GET", "/api/reports/daily"), ("POST", "/api/scrap-sales"), ("GET", "/api/scrap-sales"),
                     ("POST", "/api/scrap-sales/{scrap_id}/void"), ("GET", "/api/export/orders.xlsx"),
                     ("GET", "/api/export/dues.xlsx"), ("GET", "/api/export/payments.xlsx"),
                     ("GET", "/api/export/report.xlsx"), ("GET", "/api/export/customer/{customer_id}.xlsx"),
                     ("GET", "/api/audit"), ("GET", "/api/backups"), ("POST", "/api/backups"),
                     ("GET", "/api/backups/{backup_name}/download"),
                     ("POST", "/api/jobs/{job_id}/cancel"), ("POST", "/api/jobs/{job_id}/mark-completed"),
                     ("POST", "/api/jobs/{job_id}/adjust-bill"),
                     ("GET", "/api/customers/{customer_id}/credit-moves"), ("POST", "/api/customers/{customer_id}/refunds"),
                     ("POST", "/api/customers/{customer_id}/forfeitures"), ("POST", "/api/refunds/{refund_id}/void"),
                     ("POST", "/api/forfeitures/{forfeiture_id}/void")} | {
    # phase 4: suppliers, bills and advances; categories and voids; the salary ledger; owner drawings
    (m, f"/api{p}") for m, p in [
        ("GET", "/suppliers"), ("POST", "/suppliers"), ("GET", "/suppliers/{supplier_id}"),
        ("PATCH", "/suppliers/{supplier_id}"), ("GET", "/purchases"), ("POST", "/purchases"),
        ("POST", "/purchases/{purchase_id}/void"), ("POST", "/purchases/{purchase_id}/payments"),
        ("POST", "/supplier-payments/{payment_id}/void"), ("POST", "/suppliers/{supplier_id}/advances"),
        ("POST", "/supplier-advances/{advance_id}/void"), ("POST", "/supplier-advances/{advance_id}/allocations"),
        ("POST", "/advance-allocations/{allocation_id}/void"), ("POST", "/expense-categories"),
        ("PATCH", "/expense-categories/{category_id}"), ("GET", "/expenses/payroll-lookalikes"),
        ("POST", "/expenses/{expense_id}/void"), ("POST", "/expense-payments/{payment_id}/void"),
        ("GET", "/workers"), ("POST", "/workers"), ("GET", "/workers/{worker_id}"), ("PATCH", "/workers/{worker_id}"),
        ("POST", "/workers/{worker_id}/salary"), ("POST", "/workers/{worker_id}/advances"),
        ("POST", "/worker-advances/{advance_id}/void"), ("POST", "/salary-periods/generate"), ("GET", "/salary-periods"),
        ("GET", "/salary-periods/{period_id}"), ("POST", "/salary-periods/{period_id}/close"),
        ("POST", "/salary-periods/{period_id}/adjustments"), ("POST", "/salary-adjustments/{adjustment_id}/void"),
        ("POST", "/salary-periods/{period_id}/recoveries"), ("POST", "/advance-recoveries/{recovery_id}/void"),
        ("POST", "/salary-periods/{period_id}/payments"), ("POST", "/salary-payments/{payment_id}/void"),
        ("GET", "/drawings"), ("POST", "/drawings"), ("POST", "/drawings/{drawing_id}/void"),
        # phase 5: inventory (a worker may read item quantities: GET /inventory/items and GET /inventory/items/{item_id})
        ("GET", "/inventory/materials"), ("POST", "/inventory/materials"), ("POST", "/inventory/materials/{material_id}/density"),
        ("PATCH", "/inventory/materials/{material_id}"), ("POST", "/inventory/items"), ("PATCH", "/inventory/items/{item_id}"),
        ("GET", "/inventory/movements"), ("POST", "/inventory/adjustments"), ("POST", "/inventory/counts"),
        ("GET", "/inventory/counts"), ("GET", "/inventory/counts/{count_id}"), ("GET", "/inventory/opening"),
        ("POST", "/inventory/opening"), ("PUT", "/inventory/opening/{session_id}/lines"),
        ("POST", "/inventory/opening/{session_id}/finalize"), ("GET", "/purchases/{purchase_id}/lines"),
        ("POST", "/purchases/{purchase_id}/lines"),
        # phase 6: shortages, offcuts and reclassification are the owner's (a worker may read, issue, damage and close out)
        ("GET", "/inventory/shortages"), ("POST", "/inventory/shortages/{shortage_id}/resolve"), ("GET", "/inventory/offcuts"),
        ("POST", "/inventory/offcuts/{offcut_id}/weigh"), ("POST", "/inventory/offcuts/{offcut_id}/to-scrap"),
        ("POST", "/jobs/{job_id}/scrap-to-offcut"), ("GET", "/inventory/needs-review"),
        # phase 7: finance
        ("GET", "/finance/statement"), ("GET", "/finance/cash-flow"), ("GET", "/finance/balances"),
        # phase 8: purchase scans, removing an attachment, recurring expense templates (expense receipts are open to a worker)
        ("GET", "/purchases/{purchase_id}/attachments"), ("POST", "/purchases/{purchase_id}/attachments"),
        ("POST", "/attachments/{attachment_id}/void"), ("GET", "/recurring-expenses"), ("POST", "/recurring-expenses"),
        ("POST", "/recurring-expenses/generate"), ("PATCH", "/recurring-expenses/{template_id}"),
        # removing what was entered by mistake (an estimate may be removed by a worker too)
        ("POST", "/customers/{customer_id}/delete"), ("POST", "/salary-periods/{period_id}/delete"),
        ("POST", "/expenses/{expense_id}/restore"), ("GET", "/system/health")]}
H = lambda key: {"Idempotency-Key": key}                                                       # noqa: E731
# placeholders whose meaning differs per route: template -> {placeholder: ids key}
ALIAS = {
    "/api/purchases/{purchase_id}/void": {"purchase_id": "void_purchase_id"},
    "/api/supplier-payments/{payment_id}/void": {"payment_id": "supplier_payment_id"},
    "/api/supplier-advances/{advance_id}/void": {"advance_id": "void_advance_id"},
    "/api/expenses/{expense_id}/void": {"expense_id": "void_expense_id"},
    "/api/expense-payments/{payment_id}/void": {"payment_id": "expense_payment_id"},
    "/api/worker-advances/{advance_id}/void": {"advance_id": "worker_advance_id"},
    "/api/salary-periods/{period_id}/close": {"period_id": "closable_period_id"},
    "/api/salary-payments/{payment_id}/void": {"payment_id": "salary_payment_id"},
    **{f"/api/jobs/{{job_id}}/{tail}": {"job_id": "mat_job_a"} for tail in ("material", "issue", "damage", "closeout")},
    "/api/jobs/{job_id}/scrap-to-offcut": {"job_id": "mat_job_b"},
    "/api/estimates/{estimate_id}/delete": {"estimate_id": "spare_estimate_id"},
    "/api/customers/{customer_id}/delete": {"customer_id": "spare_customer_id"},
    "/api/salary-periods/{period_id}/delete": {"period_id": "empty_period_id"},
    "/api/expenses/{expense_id}/restore": {"expense_id": "void_expense_id"},
    "/api/inventory/offcuts/{offcut_id}/weigh": {"offcut_id": "offcut_irregular_id"},
    "/api/inventory/offcuts/{offcut_id}/to-scrap": {"offcut_id": "offcut_regular_id"},
}
LEDGER_PLAIN = ("attachment_id", "template_id", "shortage_id", "material_id", "item_id", "count_id", "session_id", "supplier_id", "purchase_id", "advance_id", "allocation_id", "expense_id", "category_id", "worker_id",
                "period_id", "adjustment_id", "recovery_id", "drawing_id")


def _ledger_ids(owner):
    """Phase 4 fixtures made by the owner: a supplier with bills, a payment, advances and an allocation; expenses and a
    category; workers with a generated period, an adjustment, an advance, a recovery and a payment; a drawing."""
    n = itertools.count(1)
    post = lambda path, body: owner.post(path, json=body, headers=H(f"fx-led-{next(n)}")).json()       # noqa: E731
    sup = owner.post("/api/suppliers", json={"name": "Test Supplier A"}).json()
    bill = lambda inv, total=10000: post("/api/purchases", {"supplier_id": sup["id"], "invoice_no": inv,
                                                           "purchase_date": "2026-10-21", "bill_total_rupees": total})  # noqa: E731
    main, doomed = bill("FX-1"), bill("FX-2")
    spay = post(f"/api/purchases/{main['id']}/payments", {"amount_rupees": 100})
    adv = post(f"/api/suppliers/{sup['id']}/advances", {"amount_rupees": 5000})
    adv_void = post(f"/api/suppliers/{sup['id']}/advances", {"amount_rupees": 100})
    alloc = owner.post(f"/api/supplier-advances/{adv['id']}/allocations", json={"purchase_id": main["id"], "amount_rupees": 200}).json()
    elec = next(c for c in owner.get("/api/expense-categories").json()["items"] if c["name"] == "Electricity")["id"]
    entry = {"category_id": elec, "description": "Test fixture", "amount_rupees": 500, "expense_date": "2026-10-21"}
    exp, exp_void = post("/api/expenses", entry), post("/api/expenses", entry)
    epay = post(f"/api/expenses/{exp['id']}/payments", {"amount_rupees": 100})
    cat = owner.post("/api/expense-categories", json={"name": "Test Fixture Category"}).json()
    worker = owner.post("/api/workers", json={"name": "Test Worker A", "joined_on": "2026-01-01", "monthly_salary_rupees": 20000}).json()
    zero = owner.post("/api/workers", json={"name": "Test Worker Z", "joined_on": "2026-01-01", "monthly_salary_rupees": 0}).json()
    made = owner.post("/api/salary-periods/generate", json={"period": "2026-10"}).json()["created"]
    period = next(x for x in made if x["worker_id"] == worker["id"])["id"]
    closable = next(x for x in made if x["worker_id"] == zero["id"])["id"]
    adj = owner.post(f"/api/salary-periods/{period}/adjustments", json={"kind": "bonus", "amount_rupees": 100, "reason": "fixture"}).json()
    wadv = post(f"/api/workers/{worker['id']}/advances", {"amount_rupees": 5000})
    wadv_void = post(f"/api/workers/{worker['id']}/advances", {"amount_rupees": 100})
    rec = owner.post(f"/api/salary-periods/{period}/recoveries", json={"amount_rupees": 1000}).json()
    salpay = post(f"/api/salary-periods/{period}/payments", {"amount_rupees": 500})
    draw = post("/api/drawings", {"amount_rupees": 100})
    spare_est = owner.post("/api/estimates", json={**EST, "customer_name": "Test Customer Spare"}).json()
    spare_cust = owner.post("/api/customers", json={"name": "Test Customer Unused"}).json()
    empty = owner.post("/api/salary-periods/generate", json={"period": "2026-07"}).json()["created"]
    empty_id = next(x for x in empty if x["worker_id"] == worker["id"])["id"]
    import base64
    pdf = base64.b64encode(b"%PDF-1.4\nfixture\n%%EOF\n").decode()
    att = post(f"/api/expenses/{exp['id']}/attachments", {"filename": "fixture.pdf", "data_base64": pdf})
    tmpl = owner.post("/api/recurring-expenses", json={"category_id": elec, "description": "Test recurring", "amount_rupees": 100,
                                                       "day_of_month": 5}).json()
    mat = owner.post("/api/inventory/materials", json={"name": "Test Fixture Alloy", "density": 7.85}).json()
    item = owner.post("/api/inventory/items", json={"material_id": mat["id"], "thickness_mm": 2, "length_in": 96, "width_in": 48}).json()
    small = bill("FX-3", 6000)
    post(f"/api/purchases/{small['id']}/lines", {"lines": [{"item_id": item["id"], "billing_unit": "sheet", "billed_qty": 3,
                                                          "unit_price": 2000, "received_sheets": 3}]})
    count = post("/api/inventory/counts", {"lines": [{"item_id": item["id"], "counted_qty": 3}]})

    def running_order():
        est = owner.post("/api/estimates", json={**EST, "customer_name": "Test Customer A"}).json()
        oid = post(f"/api/estimates/{est['id']}/confirm", {})["order"]["id"]
        owner.post(f"/api/jobs/{oid}/start")
        return oid
    job_b = running_order()                      # one sheet issued and closed out: two offcuts (one unweighed) and scrap
    post(f"/api/jobs/{job_b}/issue", {"item_id": item["id"], "qty": 1})
    closed = post(f"/api/jobs/{job_b}/closeout", {"finished_weight_kg": 10, "leftovers": [
        {"kind": "offcut", "source_item_id": item["id"], "length_in": 10, "width_in": 10, "weight_measured_kg": 1},
        {"kind": "offcut", "source_item_id": item["id"], "length_in": 20, "width_in": 20, "irregular": True},
        {"kind": "scrap", "weight_kg": 1}]})
    job_a = running_order()                      # attempts 3 sheets with 2 recorded: one shortage
    post(f"/api/jobs/{job_a}/issue", {"item_id": item["id"], "qty": 3})
    shortage = owner.get(f"/api/jobs/{job_a}/material").json()["shortages"][0]
    restock = bill("FX-4", 10000)                # five sheets back in stock, so a worker's damage or issue is covered
    post(f"/api/purchases/{restock['id']}/lines", {"lines": [{"item_id": item["id"], "billing_unit": "sheet", "billed_qty": 5,
                                                            "unit_price": 2000, "received_sheets": 5}]})
    return dict(supplier_id=sup["id"], purchase_id=main["id"], void_purchase_id=doomed["id"], supplier_payment_id=spay["id"],
                advance_id=adv["id"], void_advance_id=adv_void["id"], allocation_id=alloc["id"], elec_id=elec,
                expense_id=exp["id"], void_expense_id=exp_void["id"], expense_payment_id=epay["id"], category_id=cat["id"],
                worker_id=worker["id"], period_id=period, closable_period_id=closable, adjustment_id=adj["id"],
                worker_advance_id=wadv_void["id"], recovery_id=rec["id"], salary_payment_id=salpay["id"], drawing_id=draw["id"],
                spare_estimate_id=spare_est["id"], spare_customer_id=spare_cust["id"], empty_period_id=empty_id,
                attachment_id=att["id"], template_id=tmpl["id"], material_id=mat["id"], item_id=item["id"], count_id=count["id"], session_id=1, mat_job_a=job_a, mat_job_b=job_b,
                shortage_id=shortage["id"], offcut_regular_id=next(o["id"] for o in closed["offcuts"] if not o["irregular"]),
                offcut_irregular_id=next(o["id"] for o in closed["offcuts"] if o["irregular"]))   # the route table makes opening stock 1

SCRAP = {"sold_on": "2026-10-21", "weight_kg": 1.5, "amount_rupees": 90, "buyer": "Test Buyer"}
PASSWORDS = {"owner": "ownerpass1", "assistant": "asstpass12"}


def no_owner_fields(body):
    """Assistants may not send density or the rates (owner defaults apply), on orders and estimates alike."""
    return {k: v for k, v in body.items() if k not in {"density", "sheet_cost_per_kg", "scrap_per_kg"}}


def leaked_keys(node) -> set:
    """Every forbidden key found anywhere in a JSON value (dicts and lists, any depth)."""
    if isinstance(node, dict):
        return (FORBIDDEN & node.keys()) | set().union(*(leaked_keys(v) for v in node.values()), set())
    if isinstance(node, list):
        return set().union(*(leaked_keys(v) for v in node), set())
    return set()


def test_leak_scanner_finds_nested_keys():
    assert leaked_keys({"a": [{"b": {"profit": 1}}], "c": [[{"scrap_per_kg": 1}]]}) == {"profit", "scrap_per_kg"}
    assert leaked_keys([{"x": 1}, "profit", {"y": [2]}]) == set()


def _confirm(owner, estimate_id, key, **body):
    r = owner.post(f"/api/estimates/{estimate_id}/confirm", json=body, headers={"Idempotency-Key": key})
    assert r.status_code == 201, r.text
    return r.json()["order"]["id"]


@pytest.fixture()
def ids(api_owner, api_app):
    """Data created by the owner: a job, a second job (to delete), a customer, an estimate. Default rates are set so
    assistants can create orders."""
    api_owner.put("/api/settings", json={"default_sheet_cost_per_kg": 70, "default_scrap_per_kg": 33})
    job = api_owner.post("/api/jobs", json=JOB).json()
    doomed = api_owner.post("/api/jobs", json=JOB).json()
    est = api_owner.post("/api/estimates", json={**EST, "customer_name": "Test Customer A"}).json()
    thickness = api_owner.post("/api/settings/thickness", json={"mm": 7}).json()
    payment = api_owner.post("/api/payments", json={"customer_id": job["customer_id"], "job_id": job["id"],
                                                    "amount_rupees": 10}).json()
    asst = next(u for u in api_owner.get("/api/users").json() if u["username"] == "asst")
    merge = api_owner.post("/api/customers", json={"name": "Test Customer M"}).json()
    scrap = api_owner.post("/api/scrap-sales", json=SCRAP).json()
    backup_name = api_owner.post("/api/backups").json()["name"]
    # lifecycle: two confirmed (pending) orders, an order recorded before tracking, plenty of credit, a refund, a forfeiture
    new_est = lambda: api_owner.post("/api/estimates", json={**EST, "customer_name": "Test Customer A"}).json()["id"]  # noqa: E731
    pending_id, cancel_id = _confirm(api_owner, new_est(), "fx-pending"), _confirm(api_owner, new_est(), "fx-cancel")
    legacy = api_owner.post("/api/jobs", json=JOB).json()
    from rinaaz.models import Job
    with api_app.state.session_factory() as s:
        s.get(Job, legacy["id"]).status = "legacy"
        s.commit()
    api_owner.post("/api/payments", json={"customer_id": job["customer_id"], "amount_rupees": 9000})
    refund = api_owner.post(f"/api/customers/{job['customer_id']}/refunds", headers={"Idempotency-Key": "fx-refund"},
                            json={"amount_rupees": 10, "reason": "fixture"}).json()
    forfeit = api_owner.post(f"/api/customers/{job['customer_id']}/forfeitures", headers={"Idempotency-Key": "fx-forfeit"},
                             json={"amount_rupees": 10, "reason": "fixture"}).json()
    return dict(**_ledger_ids(api_owner), pending_id=pending_id, cancel_id=cancel_id, legacy_id=legacy["id"], refund_id=refund["id"],
                forfeiture_id=forfeit["id"], backup_name=backup_name, scrap_id=scrap["id"], merge_id=merge["id"], job_id=job["id"], doomed_id=doomed["id"], customer_id=job["customer_id"], estimate_id=est["id"],
                thickness_id=thickness["id"], mode_id=1, user_id=asst["id"], payment_id=payment["payments"][0]["id"])


def routes(ids, role="owner"):
    """(method, template, path, request kwargs) for every /api route except login and health. Logout is last."""
    c, e = ids["customer_id"], ids["estimate_id"]
    table = [
        ("GET", "/api/me", {}),
        ("GET", "/api/reference", {}),
        ("POST", "/api/me/password", {"json": {"current": PASSWORDS[role], "new": "changed-pass1"}}),
        ("GET", "/api/settings", {}),
        ("PUT", "/api/settings", {"json": {"business": {"name": "Test Works"}, "default_scrap_per_kg": 30}}),
        ("POST", "/api/settings/thickness", {"json": {"mm": 9}}),
        ("DELETE", "/api/settings/thickness/{thickness_id}", {}),
        ("POST", "/api/settings/payment-modes", {"json": {"name": "Card"}}),
        ("PATCH", "/api/settings/payment-modes/{mode_id}", {"json": {"name": "Phone Pay 2"}}),
        ("GET", "/api/users", {}),
        ("POST", "/api/users", {"json": {"username": "helper", "password": "helperpass1", "role": "assistant"}}),
        ("PATCH", "/api/users/{user_id}", {"json": {"active": True}}),
        ("POST", "/api/calc/order", {"json": ORDER}),
        ("POST", "/api/calc/estimate", {"json": EST}),
        ("GET", "/api/customers", {}),
        ("POST", "/api/customers", {"json": {"name": "Test Customer B"}}),
        ("GET", "/api/customers/{customer_id}", {}),
        ("PATCH", "/api/customers/{customer_id}", {"json": {"phone": "000"}}),
        ("POST", "/api/customers/{customer_id}/merge", {"json": {"into_id": c}}),
        ("POST", "/api/jobs", {"json": JOB}),
        ("POST", "/api/jobs/extra", {"json": {"customer_name": "Test Customer A", "amount_rupees": 300}}),
        ("GET", "/api/jobs", {}),
        ("GET", "/api/jobs/{job_id}", {}),
        ("GET", "/api/jobs/prefill", {}),
        ("GET", "/api/jobs/{job_id}/history", {}),
        ("PATCH", "/api/jobs/{job_id}", {"json": {"weight_kg": 9.5}}),
        ("POST", "/api/payments", {"json": {"customer_id": c, "amount_rupees": 100}}),
        ("GET", "/api/payments", {}),
        ("POST", "/api/payments/{payment_id}/void", {"json": {"reason": "typo"}}),
        ("POST", "/api/customers/{customer_id}/apply-credit", {}),
        ("GET", "/api/customers/{customer_id}/credit-moves", {}),
        ("POST", "/api/customers/{customer_id}/refunds",
         {"json": {"amount_rupees": 100, "reason": "customer asked"}, "headers": {"Idempotency-Key": "route-refund"}}),
        ("POST", "/api/customers/{customer_id}/forfeitures",
         {"json": {"amount_rupees": 100, "reason": "kept"}, "headers": {"Idempotency-Key": "route-forfeit"}}),
        ("POST", "/api/refunds/{refund_id}/void", {"json": {"reason": "typo"}}),
        ("POST", "/api/forfeitures/{forfeiture_id}/void", {"json": {"reason": "typo"}}),
        ("GET", "/api/dues", {}),
        ("POST", "/api/estimates", {"json": EST}),
        ("GET", "/api/estimates", {"params": {"q": "Test"}}),
        ("GET", "/api/estimates/{estimate_id}", {}),
        ("GET", "/api/estimates/{estimate_id}/order-draft", {}),
        ("POST", "/api/estimates/{estimate_id}/confirm",
         {"json": {"advance": {"amount_rupees": 200, "reference": "UTR1"}}, "headers": {"Idempotency-Key": "route-confirm"}}),
        ("GET", "/api/jobs/{job_id}/events", {}),
        ("POST", "/api/jobs/{job_id}/start", {}),
        ("POST", "/api/jobs/{job_id}/complete", {"json": {"final_weight_kg": 9.5}}),
        ("POST", "/api/jobs/{job_id}/cancel", {"json": {"reason": "customer changed mind"}}),
        ("POST", "/api/jobs/{job_id}/mark-completed", {"json": {}}),
        ("POST", "/api/jobs/{job_id}/adjust-bill", {"json": {"adjustment_rupees": 0}}),
        ("GET", "/api/reports/summary", {"params": {"start": "2026-10-01", "end": "2026-11-01"}}),
        ("GET", "/api/reports/weekly", {"params": {"start": "2026-10-01"}}),
        ("GET", "/api/reports/monthly", {"params": {"year": 2026}}),
        ("GET", "/api/reports/series", {"params": {"start": "2026-10-01", "end": "2026-11-01", "granularity": "week"}}),
        ("GET", "/api/reports/daily", {"params": {"date": "2026-10-21"}}),
        ("GET", "/api/dashboard", {}),
        ("GET", "/api/audit", {}),
        ("GET", "/api/backups", {}),
        ("GET", "/api/backups/{backup_name}/download", {}),
        ("POST", "/api/backups", {}),      # after the download: a new backup prunes older ones of the same day
        ("GET", "/api/export/orders.xlsx", {}),
        ("GET", "/api/export/dues.xlsx", {}),
        ("GET", "/api/export/payments.xlsx", {}),
        ("GET", "/api/export/report.xlsx", {"params": {"start": "2026-10-01", "end": "2026-11-01", "granularity": "week"}}),
        ("GET", "/api/export/customer/{customer_id}.xlsx", {}),
        ("POST", "/api/scrap-sales", {"json": SCRAP}),
        ("GET", "/api/scrap-sales", {"params": {"start": "2026-10-01", "end": "2026-11-01"}}),
        ("POST", "/api/scrap-sales/{scrap_id}/void", {"json": {"reason": "typo"}}),
        ("POST", "/api/jobs/{job_id}/delete", {"json": {"reason": "duplicate"}}),
        ("GET", "/api/suppliers", {}),
        ("POST", "/api/suppliers", {"json": {"name": "Test Supplier Route"}}),
        ("GET", "/api/suppliers/{supplier_id}", {}),
        ("PATCH", "/api/suppliers/{supplier_id}", {"json": {"phone": "111"}}),
        ("GET", "/api/purchases", {}),
        ("POST", "/api/purchases", {"json": {"supplier_id": ids["supplier_id"], "invoice_no": "ROUTE-1", "bill_total_rupees": 500,
                                             "purchase_date": "2026-10-21"}, "headers": H("route-bill")}),
        ("POST", "/api/purchases/{purchase_id}/payments", {"json": {"amount_rupees": 50}, "headers": H("route-spay")}),
        ("POST", "/api/supplier-payments/{payment_id}/void", {"json": {"reason": "typo"}}),
        ("POST", "/api/purchases/{purchase_id}/void", {"json": {"reason": "typo"}}),
        ("POST", "/api/suppliers/{supplier_id}/advances", {"json": {"amount_rupees": 100}, "headers": H("route-sadv")}),
        ("POST", "/api/supplier-advances/{advance_id}/allocations",
         {"json": {"purchase_id": ids["purchase_id"], "amount_rupees": 10}}),
        ("POST", "/api/advance-allocations/{allocation_id}/void", {"json": {"reason": "typo"}}),
        ("POST", "/api/supplier-advances/{advance_id}/void", {"json": {"reason": "typo"}}),
        ("GET", "/api/expense-categories", {}),
        ("POST", "/api/expense-categories", {"json": {"name": "Test Route Category"}}),
        ("PATCH", "/api/expense-categories/{category_id}", {"json": {"name": "Test Route Renamed"}}),
        ("GET", "/api/expenses", {}),
        ("POST", "/api/expenses", {"json": {"category_id": ids["elec_id"], "description": "Test route entry",
                                            "amount_rupees": 20}, "headers": H("route-exp")}),
        ("GET", "/api/expenses/payroll-lookalikes", {}),
        ("GET", "/api/expenses/{expense_id}", {}),
        ("PATCH", "/api/expenses/{expense_id}", {"json": {"description": "Test route edit"}}),
        ("POST", "/api/expenses/{expense_id}/payments", {"json": {"amount_rupees": 10}, "headers": H("route-epay")}),
        ("POST", "/api/expense-payments/{payment_id}/void", {"json": {"reason": "typo"}}),
        ("POST", "/api/expenses/{expense_id}/void", {"json": {"reason": "typo"}}),
        ("GET", "/api/workers", {}),
        ("POST", "/api/workers", {"json": {"name": "Test Worker Route", "joined_on": "2026-01-01", "monthly_salary_rupees": 1000}}),
        ("GET", "/api/workers/{worker_id}", {}),
        ("PATCH", "/api/workers/{worker_id}", {"json": {"phone": "222"}}),
        ("POST", "/api/workers/{worker_id}/salary", {"json": {"effective_from": "2026-12-01", "monthly_salary_rupees": 21000}}),
        ("POST", "/api/workers/{worker_id}/advances", {"json": {"amount_rupees": 100}, "headers": H("route-wadv")}),
        ("POST", "/api/worker-advances/{advance_id}/void", {"json": {"reason": "typo"}}),
        ("POST", "/api/salary-periods/generate", {"json": {"period": "2026-09"}}),
        ("GET", "/api/salary-periods", {"params": {"period": "2026-10"}}),
        ("GET", "/api/salary-periods/{period_id}", {}),
        ("POST", "/api/salary-periods/{period_id}/adjustments", {"json": {"kind": "bonus", "amount_rupees": 50, "reason": "route"}}),
        ("POST", "/api/salary-adjustments/{adjustment_id}/void", {"json": {"reason": "typo"}}),
        ("POST", "/api/salary-periods/{period_id}/recoveries", {"json": {"amount_rupees": 10}}),
        ("POST", "/api/advance-recoveries/{recovery_id}/void", {"json": {"reason": "typo"}}),
        ("POST", "/api/salary-periods/{period_id}/payments", {"json": {"amount_rupees": 10}, "headers": H("route-spay2")}),
        ("POST", "/api/salary-payments/{payment_id}/void", {"json": {"reason": "typo"}}),
        ("POST", "/api/salary-periods/{period_id}/close", {}),
        ("GET", "/api/drawings", {}),
        ("POST", "/api/drawings", {"json": {"amount_rupees": 100}, "headers": H("route-draw")}),
        ("POST", "/api/drawings/{drawing_id}/void", {"json": {"reason": "typo"}}),
        ("POST", "/api/purchases/{purchase_id}/lines", {"json": {"lines": [{
            "item_id": ids["item_id"], "billing_unit": "sheet", "billed_qty": 5, "unit_price": 2000, "received_sheets": 5}]},
            "headers": H("route-lines")}),
        ("GET", "/api/purchases/{purchase_id}/lines", {}),
        ("GET", "/api/inventory/materials", {}),
        ("POST", "/api/inventory/materials", {"json": {"name": "Test Route Alloy", "density": 2.7}}),
        ("POST", "/api/inventory/materials/{material_id}/density", {"json": {"density": 7.9}}),
        ("PATCH", "/api/inventory/materials/{material_id}", {"json": {"active": True}}),
        ("GET", "/api/inventory/items", {}),
        ("POST", "/api/inventory/items", {"json": {"material_id": ids["material_id"], "thickness_mm": 3, "length_in": 96, "width_in": 48}}),
        ("GET", "/api/inventory/items/{item_id}", {}),
        ("PATCH", "/api/inventory/items/{item_id}", {"json": {"min_stock_qty": 2}}),
        ("GET", "/api/inventory/movements", {}),
        ("POST", "/api/inventory/adjustments", {"json": {"item_id": ids["item_id"], "kind": "plus", "qty": 1, "reason": "found"},
                                               "headers": H("route-adjust")}),
        ("POST", "/api/inventory/counts", {"json": {"lines": [{"item_id": ids["item_id"], "counted_qty": 11}]},
                                          "headers": H("route-count")}),
        ("GET", "/api/inventory/counts", {}),
        ("GET", "/api/inventory/counts/{count_id}", {}),
        ("GET", "/api/inventory/opening", {}),
        ("POST", "/api/inventory/opening", {"json": {"count_date": "2026-10-21"}}),
        ("PUT", "/api/inventory/opening/{session_id}/lines", {"json": {"lines": [{"item_id": ids["item_id"], "qty": 3}]}}),
        ("POST", "/api/inventory/opening/{session_id}/finalize", {}),
        ("GET", "/api/jobs/{job_id}/material", {}),
        ("POST", "/api/jobs/{job_id}/issue", {"json": {"item_id": ids["item_id"], "qty": 1}, "headers": H("route-issue")}),
        ("POST", "/api/jobs/{job_id}/damage", {"json": {"item_id": ids["item_id"], "qty": 1, "reason": "dropped"},
                                               "headers": H("route-damage")}),
        ("POST", "/api/jobs/{job_id}/closeout", {"json": {"finished_weight_kg": 10, "leftovers": []}, "headers": H("route-closeout")}),
        ("GET", "/api/inventory/shortages", {}),
        ("POST", "/api/inventory/shortages/{shortage_id}/resolve",
         {"json": {"action": "no_cost_material", "qty": 1, "reason": "customer supplied"}, "headers": H("route-resolve")}),
        ("GET", "/api/inventory/offcuts", {}),
        ("POST", "/api/inventory/offcuts/{offcut_id}/weigh", {"json": {"weight_kg": 2, "reason": "weighed"}}),
        ("POST", "/api/inventory/offcuts/{offcut_id}/to-scrap", {"json": {"reason": "too small"}}),
        ("POST", "/api/jobs/{job_id}/scrap-to-offcut", {"json": {"source_item_id": ids["item_id"], "length_in": 5, "width_in": 5,
                                                                "weight_measured_kg": 0.2, "reason": "usable"}}),
        ("GET", "/api/inventory/needs-review", {}),
        ("GET", "/api/finance/statement", {"params": {"start": "2026-10-01", "end": "2026-11-01"}}),
        ("GET", "/api/finance/cash-flow", {"params": {"start": "2026-10-01", "end": "2026-11-01"}}),
        ("GET", "/api/finance/balances", {}),
        ("GET", "/api/expenses/{expense_id}/attachments", {}),
        ("POST", "/api/expenses/{expense_id}/attachments", {"json": {"filename": "route.png", "data_base64": "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR4nGP4z8DwHwAFAAH/q842iQAAAABJRU5ErkJggg=="},
                                                           "headers": H("route-attach")}),
        ("GET", "/api/attachments/{attachment_id}/download", {}),
        ("GET", "/api/purchases/{purchase_id}/attachments", {}),
        ("POST", "/api/purchases/{purchase_id}/attachments", {"json": {"filename": "scan.png", "data_base64": "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR4nGP4z8DwHwAFAAH/q842iQAAAABJRU5ErkJggg=="},
                                                             "headers": H("route-scan")}),
        ("POST", "/api/attachments/{attachment_id}/void", {"json": {"reason": "wrong file"}}),
        ("GET", "/api/recurring-expenses", {}),
        ("POST", "/api/recurring-expenses", {"json": {"category_id": ids["elec_id"], "description": "Test route recurring",
                                                      "amount_rupees": 50, "day_of_month": 6}}),
        ("POST", "/api/recurring-expenses/generate", {"json": {"month": "2026-10"}}),
        ("PATCH", "/api/recurring-expenses/{template_id}", {"json": {"active": True}}),
        ("POST", "/api/estimates/{estimate_id}/delete", {"json": {"reason": "made by mistake"}}),
        ("POST", "/api/customers/{customer_id}/delete", {"json": {"reason": "added by mistake"}}),
        ("POST", "/api/salary-periods/{period_id}/delete", {"json": {"reason": "wrong month"}}),
        ("POST", "/api/expenses/{expense_id}/restore", {}),
        ("GET", "/api/system/health", {}),
        ("POST", "/api/logout", {}),
    ]
    out = []
    for method, template, kw in table:
        which = {"delete": "doomed_id", "start": "pending_id", "complete": "pending_id", "cancel": "cancel_id",
                 "mark-completed": "legacy_id"}.get(template.rsplit("/", 1)[-1], "job_id")
        job_id = ids[which]
        cid = ids["merge_id"] if template.endswith("/merge") else c      # the merge route merges M into the main customer
        plain = {k: ids[k] for k in LEDGER_PLAIN}
        alias = {k: ids[v] for k, v in ALIAS.get(template, {}).items()}
        out.append((method, template, template.format(**{
            **dict(job_id=job_id, estimate_id=e, thickness_id=ids["thickness_id"], mode_id=ids["mode_id"], user_id=ids["user_id"],
                   payment_id=ids["payment_id"], customer_id=cid, scrap_id=ids["scrap_id"], backup_name=ids["backup_name"],
                   refund_id=ids["refund_id"], forfeiture_id=ids["forfeiture_id"]), **plain, **alias}), kw))
    return out


def test_route_table_covers_every_api_route(api_app, ids):
    spec = api_app.openapi()["paths"]  # the schema is generated on demand even though /openapi.json is disabled
    actual = {(m.upper(), path) for path, ops in spec.items() for m in ops if path.startswith("/api")}
    table = {(m, tpl) for m, tpl, _, _ in routes(ids)} | {("POST", "/api/login"), ("GET", "/api/health")}
    assert actual == table


def test_anonymous_gets_401_on_every_route_but_login(api_app, ids):
    anon = TestClient(api_app)
    bad = []
    for method, tpl, path, kw in routes(ids):
        if tpl == "/api/logout":
            continue  # idempotent: clearing an absent session reveals and changes nothing
        r = anon.request(method, path, **kw)
        if r.status_code != 401:
            bad.append((method, path, r.status_code))
    assert bad == []


def test_assistant_matrix(api_asst, api_owner, ids):
    bad, ok = [], 0
    for method, tpl, path, kw in routes(ids, "assistant"):
        r = api_asst.request(method, path, **({**kw, "json": no_owner_fields(kw["json"])} if "json" in kw else kw))
        if (method, tpl) in OWNER_ONLY_ROUTES:
            if r.status_code != 403:
                bad.append((method, path, r.status_code))
        elif r.status_code >= 400:
            bad.append((method, path, r.status_code))
        else:
            ok += 1
            if r.headers.get("content-type", "").startswith("application/json") and leaked_keys(r.json()):
                bad.append((method, path, "leaks", leaked_keys(r.json())))
    assert bad == []
    assert ok == 44      # +1 dashboard; +4 lifecycle; +6 expenses; +2 item quantities; +4 material: view, issue, damage, closeout; +3 receipts: expense list, add, download; +1 estimate removal
    assert api_owner.get(f"/api/jobs/{ids['doomed_id']}").status_code == 200  # forbidden delete did nothing


@pytest.mark.parametrize("field", ["density", "sheet_cost_per_kg", "scrap_per_kg"])
def test_assistant_cannot_patch_owner_fields(api_asst, api_owner, ids, field):
    before = api_owner.get(f"/api/jobs/{ids['job_id']}").json()
    assert api_asst.patch(f"/api/jobs/{ids['job_id']}", json={field: 9}).status_code == 403
    assert api_owner.get(f"/api/jobs/{ids['job_id']}").json() == before


def test_owner_can_use_every_route(api_owner, ids):
    bad = []
    for method, tpl, path, kw in routes(ids):
        r = api_owner.request(method, path, **kw)
        if r.status_code >= 400:
            bad.append((method, path, r.status_code))
    assert bad == []


def test_owner_still_sees_costs(api_owner, ids):
    job = api_owner.get(f"/api/jobs/{ids['job_id']}").json()
    est = api_owner.get(f"/api/estimates/{ids['estimate_id']}").json()
    assert {"excel_profit", "margin", "sheet_cost", "est_scrap_value", "rates_source"} <= job.keys()
    assert "profit" not in job and "scrap_value" not in job
    assert {"sheet_cost_per_kg", "scrap_per_kg"} <= est["inputs"].keys()
    assert {"material_cost", "margin", "est_scrap_value", "margin_incl_est_scrap"} <= est["results"].keys()
    assert {"material_cost", "margin"} <= api_owner.post("/api/calc/estimate", json=EST).json().keys()


def test_assistant_responses_never_leak_costs(api_asst, ids):
    """Brief list: jobs list/get/post/patch/extra, calc order/estimate, estimate post/get, dues, customers."""
    j, e = ids["job_id"], ids["estimate_id"]
    calls = [
        api_asst.get("/api/jobs"), api_asst.get(f"/api/jobs/{j}"), api_asst.post("/api/jobs", json=no_owner_fields(JOB)),
        api_asst.patch(f"/api/jobs/{j}", json={"weight_kg": 9.5}),
        api_asst.post("/api/jobs/extra", json={"customer_name": "Test Customer A", "amount_rupees": 300}),
        api_asst.post("/api/calc/order", json=no_owner_fields(ORDER)),
        api_asst.post("/api/calc/estimate", json=no_owner_fields(EST)),
        api_asst.post("/api/estimates", json=no_owner_fields(EST)), api_asst.get(f"/api/estimates/{e}"),
        api_asst.get("/api/estimates"), api_asst.get(f"/api/estimates/{e}/order-draft"),
        api_asst.get("/api/dues"), api_asst.get("/api/customers"),
    ]
    for r in calls:
        assert r.status_code < 300, r.request.url
        assert leaked_keys(r.json()) == set(), (r.request.method, str(r.request.url), leaked_keys(r.json()))


def test_assistant_estimate_responses_have_no_density_either(api_asst, ids):
    """Orders show their own density to everyone; estimates (D-9) never show it to an assistant."""
    e = ids["estimate_id"]
    for r in (api_asst.post("/api/estimates", json=no_owner_fields(EST)), api_asst.get(f"/api/estimates/{e}"),
              api_asst.get("/api/estimates"), api_asst.get(f"/api/estimates/{e}/order-draft"),
              api_asst.post("/api/calc/estimate", json=no_owner_fields(EST))):
        assert r.status_code < 300 and "density" not in r.text


def test_assistant_estimate_masking_keeps_non_cost_fields(api_asst, ids):
    r = api_asst.post("/api/calc/estimate", json=no_owner_fields(EST)).json()
    assert {"total_weight_kg", "usable_weight_kg", "loss_weight_kg", "sell_value"} <= r.keys()
    saved = api_asst.get(f"/api/estimates/{ids['estimate_id']}").json()
    assert saved["inputs"]["sell_per_kg"] and saved["results"]["sell_value"]


def test_assistant_403_and_404_bodies_carry_no_data(api_asst, ids):
    report = {"start": "2026-10-01", "end": "2026-11-01"}
    cases = [
        (403, api_asst.post(f"/api/jobs/{ids['doomed_id']}/delete", json={"reason": "x"})),
        (403, api_asst.patch(f"/api/jobs/{ids['job_id']}", json={"density": 8})),
        (403, api_asst.get("/api/reports/summary", params=report)),
        (403, api_asst.get("/api/reports/series", params={**report, "granularity": "day"})),
        (403, api_asst.get("/api/reports/daily", params={"date": "2026-10-21"})),
        (403, api_asst.get("/api/scrap-sales")),
        (403, api_asst.post("/api/scrap-sales", json=SCRAP)),
        (404, api_asst.get("/api/jobs/99999")),
        (404, api_asst.get("/api/estimates/99999")),
    ]
    for code, r in cases:
        assert r.status_code == code
        body = r.json()
        assert set(body) == {"detail"} and isinstance(body["detail"], str)
        assert "Test Customer A" not in r.text and "amount" not in r.text and leaked_keys(body) == set()


@pytest.mark.parametrize("path", ["/docs", "/redoc", "/openapi.json"])
def test_api_docs_are_not_served(api_app, path):
    assert TestClient(api_app).get(path).status_code == 404


def test_wrong_password_and_unknown_user_are_indistinguishable(api_app):
    c = TestClient(api_app)
    a = c.post("/api/login", json={"username": "owner", "password": "wrong-password"})
    b = c.post("/api/login", json={"username": "nobody", "password": "wrong-password"})
    assert a.status_code == b.status_code == 401
    assert a.json() == b.json()


def test_deactivated_user_loses_existing_session(api_app, api_asst):
    assert api_asst.get("/api/me").status_code == 200
    with api_app.state.session_factory() as s:
        s.query(User).filter_by(username="asst").one().active = False
        s.commit()
    assert api_asst.get("/api/me").status_code == 401
    assert api_asst.get("/api/jobs").status_code == 401
    assert TestClient(api_app).post("/api/login", json={"username": "asst", "password": "asstpass12"}).status_code == 401


def test_tampered_session_cookie_is_rejected(api_app, api_owner):
    good = api_owner.cookies.get("session")
    assert good
    for bad in (good[:-2] + ("AA" if not good.endswith("AA") else "BB"), "x" + good, "garbage", good.split(".")[0]):
        c = TestClient(api_app)
        c.cookies.set("session", bad)
        assert c.get("/api/me").status_code == 401, bad


@pytest.mark.parametrize("patch", [{"pieces": 0}, {"price_per_kg": -145}, {"customer_name": "   "}])
def test_invalid_order_returns_422_and_creates_nothing(api_owner, patch):
    assert api_owner.post("/api/jobs", json={**JOB, **patch}).status_code == 422
    assert api_owner.get("/api/jobs").json() == {"items": [], "total": 0}
    assert api_owner.get("/api/customers").json() == {"items": [], "total": 0}
