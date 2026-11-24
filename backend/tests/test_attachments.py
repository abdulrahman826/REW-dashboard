"""Receipts and bill scans stored in the database, and recurring expenses created only by an explicit button (RD-10, RD-11)."""
import base64
import itertools
import sqlite3

import pytest

_n = itertools.count(1)
PDF = b"%PDF-1.4\n1 0 obj<<>>endobj\ntrailer<<>>\n%%EOF\n"
PNG = b"\x89PNG\r\n\x1a\n" + b"\x00" * 40
JPG = b"\xff\xd8\xff\xe0" + b"\x00" * 40


def b64(data: bytes) -> str:
    return base64.b64encode(data).decode()


def post(c, path, body):
    return c.post(path, json=body, headers={"Idempotency-Key": f"att-{next(_n)}"})


def db(app):
    return sqlite3.connect(str(app.state.engine.url.database))


@pytest.fixture()
def expense(api_owner):
    cats = {c["name"]: c["id"] for c in api_owner.get("/api/expense-categories").json()["items"]}
    r = post(api_owner, "/api/expenses", {"expense_date": "2026-11-10", "category_id": cats["Electricity"], "description": "Test power bill",
                                          "amount_rupees": 1200})
    return r.json()


def attach(c, expense_id, data=PDF, name="bill.pdf"):
    return post(c, f"/api/expenses/{expense_id}/attachments", {"filename": name, "data_base64": b64(data)})


# ---------------------------------------------------------------- attachments
def test_a_worker_attaches_a_receipt_and_both_roles_can_download_it(api_owner, api_asst, expense):
    r = attach(api_asst, expense["id"])
    assert r.status_code == 201 and r.json()["mime"] == "application/pdf" and r.json()["added_by"] == "asst"
    dl = api_owner.get(f"/api/attachments/{r.json()['id']}/download")
    assert dl.status_code == 200 and dl.content == PDF and dl.headers["content-type"] == "application/pdf"
    assert "attachment" in dl.headers["content-disposition"] and dl.headers["x-content-type-options"] == "nosniff"
    assert api_asst.get(f"/api/attachments/{r.json()['id']}/download").content == PDF
    listed = api_asst.get(f"/api/expenses/{expense['id']}/attachments").json()["items"]
    assert [x["filename"] for x in listed] == ["bill.pdf"] and "data" not in listed[0]


def test_the_type_comes_from_the_bytes_not_the_name_or_the_declaration(api_owner, expense):
    for name, data, mime in (("a.png", PNG, "image/png"), ("b.jpeg", JPG, "image/jpeg"), ("scan", PDF, "application/pdf")):
        r = attach(api_owner, expense["id"], data, name)
        assert r.status_code == 201 and r.json()["mime"] == mime, name
    fake = attach(api_owner, expense["id"], b"MZ this is a program", "invoice.pdf")
    assert fake.status_code == 422 and "PDF, JPEG and PNG" in fake.json()["detail"]
    assert attach(api_owner, expense["id"], b"<html>x</html>", "x.png").status_code == 422
    assert [x["filename"] for x in api_owner.get(f"/api/expenses/{expense['id']}/attachments").json()["items"]] == ["a.png", "b.jpeg", "scan.pdf"]


def test_size_and_encoding_limits_and_duplicates(api_owner, expense):
    assert attach(api_owner, expense["id"], PDF + b"\x00" * (3 * 1024 * 1024)).status_code == 422                    # over 3 MB
    assert attach(api_owner, expense["id"], PDF + b"\x00" * (3 * 1024 * 1024 - len(PDF))).status_code == 201         # exactly 3 MB
    assert post(api_owner, f"/api/expenses/{expense['id']}/attachments", {"data_base64": "not base64 !!"}).status_code == 422
    assert post(api_owner, f"/api/expenses/{expense['id']}/attachments", {"data_base64": b64(b"")}).status_code == 422
    assert attach(api_owner, expense["id"], PDF, "again.pdf").status_code == 201
    assert attach(api_owner, expense["id"], PDF, "copy.pdf").status_code == 409                                       # the same file twice


def test_a_filename_is_never_a_path(api_owner, expense):
    r = attach(api_owner, expense["id"], PDF, "../../etc/pass wd<script>.pdf")
    assert r.json()["filename"] == "pass wd_script_.pdf"
    assert attach(api_owner, expense["id"], PNG, "C:\\Users\\x\\secret").json()["filename"] == "secret.png"


def test_bytes_are_immutable_and_removal_is_owner_only_soft_and_reasoned(api_owner, api_asst, api_app, expense):
    att = attach(api_asst, expense["id"]).json()
    url = f"/api/attachments/{att['id']}/void"
    assert api_asst.post(url, json={"reason": "wrong file"}).status_code == 403
    assert api_owner.post(url, json={"reason": " "}).status_code == 422
    con = db(api_app)
    with pytest.raises(sqlite3.DatabaseError, match="cannot be changed"):
        con.execute("UPDATE attachments SET data=x'00'")
    with pytest.raises(sqlite3.DatabaseError, match="cannot be deleted"):
        con.execute("DELETE FROM attachments")
    con.close()
    assert api_owner.post(url, json={"reason": "wrong file"}).status_code == 200
    assert api_owner.get(f"/api/attachments/{att['id']}/download").status_code == 404
    assert api_owner.get(f"/api/expenses/{expense['id']}/attachments").json()["items"] == []
    assert attach(api_owner, expense["id"]).status_code == 201                                                       # the same file may return


def test_purchase_scans_are_owner_only_and_a_worker_cannot_download_them(api_owner, api_asst):
    sup = api_owner.post("/api/suppliers", json={"name": "Test Supplier A"}).json()
    bill = post(api_owner, "/api/purchases", {"supplier_id": sup["id"], "invoice_no": "A-1", "purchase_date": "2026-11-01", "bill_total_rupees": 100}).json()
    att = post(api_owner, f"/api/purchases/{bill['id']}/attachments", {"filename": "scan.pdf", "data_base64": b64(PDF)})
    assert att.status_code == 201
    assert api_asst.get(f"/api/attachments/{att.json()['id']}/download").status_code == 403
    assert api_asst.get(f"/api/purchases/{bill['id']}/attachments").status_code == 403
    assert post(api_asst, f"/api/purchases/{bill['id']}/attachments", {"data_base64": b64(PDF)}).status_code == 403
    assert api_owner.get(f"/api/purchases/{bill['id']}/attachments").json()["items"][0]["filename"] == "scan.pdf"


def test_a_voided_expense_takes_no_more_attachments(api_owner, expense):
    api_owner.post(f"/api/expenses/{expense['id']}/void", json={"reason": "duplicate"})
    assert attach(api_owner, expense["id"]).status_code == 422
    assert attach(api_owner, 9999).status_code == 404


def test_an_attachment_survives_backup_and_the_backup_restores_it(api_owner, api_app, expense, tmp_path):
    att = attach(api_owner, expense["id"], PNG, "receipt.png").json()
    name = api_owner.post("/api/backups").json()["name"]
    backup = tmp_path / "backups" / name
    con = sqlite3.connect(backup)
    row = con.execute("SELECT filename, sha256, length(data) FROM attachments").fetchone()
    con.close()
    assert row == ("receipt.png", att["sha256"], len(PNG))


def test_attaching_is_audited(api_owner, expense):
    attach(api_owner, expense["id"])
    assert "attachment" in {r["entity"] for r in api_owner.get("/api/audit", params={"limit": 50}).json()["items"]}


# ---------------------------------------------------------------- recurring expenses
@pytest.fixture()
def template(api_owner):
    cats = {c["name"]: c["id"] for c in api_owner.get("/api/expense-categories").json()["items"]}
    r = api_owner.post("/api/recurring-expenses", json={"category_id": cats["Rent"], "description": "Test workshop rent",
                                                        "amount_rupees": "8000.50", "day_of_month": 5})
    assert r.status_code == 201, r.text
    return r.json()


def test_the_button_creates_each_months_entry_once_and_nothing_happens_without_it(api_owner, template):
    assert api_owner.get("/api/expenses").json()["total"] == 0                                  # no hidden background job
    first = api_owner.post("/api/recurring-expenses/generate", json={"month": "2026-11"}).json()
    assert len(first["created"]) == 1 and first["created"][0]["expense_date"] == "2026-11-05" and first["created"][0]["amount_paise"] == 800050
    again = api_owner.post("/api/recurring-expenses/generate", json={"month": "2026-11"}).json()
    assert again["created"] == [] and again["existing"] == 1
    assert len(api_owner.post("/api/recurring-expenses/generate", json={"month": "2026-12"}).json()["created"]) == 1
    assert api_owner.get("/api/expenses").json()["total"] == 2


def test_a_voided_entry_is_not_resurrected_and_the_database_agrees(api_owner, api_app, template):
    made = api_owner.post("/api/recurring-expenses/generate", json={"month": "2026-11"}).json()["created"][0]
    api_owner.post(f"/api/expenses/{made['id']}/void", json={"reason": "paid in cash elsewhere"})
    assert api_owner.post("/api/recurring-expenses/generate", json={"month": "2026-11"}).json() == {"created": [], "existing": 1}
    con = db(api_app)
    with pytest.raises(sqlite3.IntegrityError):
        con.execute("INSERT INTO expenses (expense_date, category_id, description, amount_paise, recurring_id, version, created_by, created_at) "
                    "VALUES ('2026-11-20', 1, 'dup', 100, ?, 1, 1, '2026-11-20 00:00:00')", (template["id"],))
    con.close()


def test_an_inactive_template_or_a_changed_amount_affects_only_future_entries(api_owner, template):
    api_owner.post("/api/recurring-expenses/generate", json={"month": "2026-11"})
    api_owner.patch(f"/api/recurring-expenses/{template['id']}", json={"amount_rupees": 9000})
    nov = api_owner.get("/api/expenses", params={"start": "2026-11-01", "end": "2026-12-01"}).json()["items"][0]
    assert nov["amount_paise"] == 800050                                                         # an existing entry never changes
    assert api_owner.post("/api/recurring-expenses/generate", json={"month": "2026-12"}).json()["created"][0]["amount_paise"] == 900000
    api_owner.patch(f"/api/recurring-expenses/{template['id']}", json={"active": False})
    assert api_owner.post("/api/recurring-expenses/generate", json={"month": "2027-01"}).json() == {"created": [], "existing": 0}


def test_template_validation_and_access(api_owner, api_asst, template):
    cats = {c["name"]: c["id"] for c in api_owner.get("/api/expense-categories").json()["items"]}
    payroll = next(c["id"] for c in api_owner.get("/api/expense-categories").json()["items"] if c["kind"] == "payroll")
    base = {"category_id": cats["Rent"], "description": "x", "amount_rupees": 10, "day_of_month": 5}
    for bad in ({"day_of_month": 29}, {"day_of_month": 0}, {"amount_rupees": 0}, {"amount_rupees": "1.234"}, {"category_id": payroll},
                {"category_id": 9999}, {"description": " "}):
        assert api_owner.post("/api/recurring-expenses", json={**base, **bad}).status_code == 422, bad
    assert api_owner.post("/api/recurring-expenses/generate", json={"month": "2026-13"}).status_code == 422
    for method, path in (("GET", "/api/recurring-expenses"), ("POST", "/api/recurring-expenses"), ("POST", "/api/recurring-expenses/generate"),
                         ("PATCH", f"/api/recurring-expenses/{template['id']}")):
        assert api_asst.request(method, path, json=base).status_code == 403, path
