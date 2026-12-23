"""Customers API (D-3, D-12): list with grouped balances, detail, edit, merge."""
from datetime import date

import pytest
from sqlalchemy import event, select

from rinaaz import customers as cust, services as svc
from rinaaz.models import AuditLog, Customer, Estimate, Job, Payment

T = dict(order_date=date(2026, 10, 21), width_in=12, height_in=48, thickness_mm=2, pieces=2, weight_kg=10,
         price_per_kg=145, sheet_cost_per_kg=70, scrap_per_kg=33, density="7.9")        # Rs 1450
D1 = date(2026, 10, 22)
ORDER = dict(width_in=12, height_in=48, thickness_mm=2, pieces=2, weight_kg=10, price_per_kg=145,
             sheet_cost_per_kg=70, scrap_per_kg=33, density=7.9, order_date="2026-10-21")
FORBIDDEN = {"profit", "margin", "sheet_cost", "sheet_cost_per_kg", "scrap_per_kg", "scrap_value", "rates_source",
             "excel_profit", "est_scrap_value"}


def job(s, u, name="Test Customer A", **kw):
    return svc.create_job(s, u, **{**T, "customer_name": name, **kw})


def pay(s, u, j, rupees, when=D1):
    return svc.add_payment(s, u, customer_id=j.customer_id, job_id=j.id, paid_on=when, amount_rupees=rupees)


def audits(s, customer_id):
    return list(s.scalars(select(AuditLog).where(AuditLog.entity == "customer", AuditLog.entity_id == customer_id)
                          .order_by(AuditLog.id)))


def by_name(items):
    return {i["name"]: i for i in items}


def keys(node):
    if isinstance(node, dict):
        return set(node) | set().union(*(keys(v) for v in node.values()), set())
    if isinstance(node, list):
        return set().union(*(keys(v) for v in node), set())
    return set()


# ---------- list ----------
def test_list_search_paging_sorting_and_total(session, user):
    for n in ("Test Customer C", "Test Customer A", "Test Customer B", "Other Name"):
        svc.get_or_create_customer(session, user, n)
    page = cust.list_customers(session, "", 50, 0)
    assert [c["name"] for c in page["items"]] == ["Other Name", "Test Customer A", "Test Customer B", "Test Customer C"]
    assert page["total"] == 4
    assert set(page["items"][0]) == {"id", "name", "phone", "place", "outstanding_paise", "credit_paise",
                                     "open_orders", "orders"}
    two = cust.list_customers(session, "", 2, 1)
    assert [c["name"] for c in two["items"]] == ["Test Customer A", "Test Customer B"] and two["total"] == 4
    found = cust.list_customers(session, "  CUSTOMER   b ", 50, 0)
    assert [c["name"] for c in found["items"]] == ["Test Customer B"] and found["total"] == 1
    assert cust.list_customers(session, "100%", 50, 0) == {"items": [], "total": 0}      # wildcards are literal


def test_list_balances_for_paid_partial_credit_and_untouched_customers(session, user):
    a = job(session, user, "Test Customer A")                                   # fully paid
    pay(session, user, a, 1450)
    b = job(session, user, "Test Customer B")                                   # partial, plus a second open order
    job(session, user, "Test Customer B", price_per_kg=100)                     # Rs 1000, nothing paid
    pay(session, user, b, 450)
    c = job(session, user, "Test Customer C")                                   # overpaid: credit and no dues
    pay(session, user, c, 2000)
    deleted = job(session, user, "Test Customer D")
    svc.soft_delete_job(session, user, deleted.id, "typo")                      # deleted orders count nowhere
    svc.get_or_create_customer(session, user, "Test Customer E")
    got = by_name(cust.list_customers(session, "", 50, 0)["items"])
    pick = lambda n: (got[n]["outstanding_paise"], got[n]["credit_paise"], got[n]["open_orders"], got[n]["orders"])  # noqa
    assert pick("Test Customer A") == (0, 0, 0, 1)
    assert pick("Test Customer B") == (100000 + 100000, 0, 2, 2)
    assert pick("Test Customer C") == (0, 55000, 0, 1)
    assert pick("Test Customer D") == (0, 0, 0, 0)
    assert pick("Test Customer E") == (0, 0, 0, 0)
    for c_ in got.values():                                                       # same figures as customer_balance
        bal = svc.customer_balance(session, c_["id"])
        assert (c_["outstanding_paise"], c_["credit_paise"]) == (bal["outstanding_paise"], bal["credit_paise"])


def test_list_voided_payment_is_ignored(session, user):
    j = job(session, user)
    p = pay(session, user, j, 1450)[0]
    svc.void_payment(session, user, p.id, "bounced")
    item = cust.list_customers(session, "", 50, 0)["items"][0]
    assert (item["outstanding_paise"], item["open_orders"]) == (145000, 1)


def test_list_query_count_does_not_grow_with_customers(session, user):
    def count_queries(n):
        for i in range(n):
            j = job(session, user, f"Test Customer {i:02d}")
            pay(session, user, j, 100)
        session.flush()
        seen = []
        eng = session.get_bind()
        listener = lambda conn, cur, stmt, *a: seen.append(stmt)  # noqa: E731
        event.listen(eng, "before_cursor_execute", listener)
        try:
            cust.list_customers(session, "", 1000, 0)
        finally:
            event.remove(eng, "before_cursor_execute", listener)
        return len(seen)
    small = count_queries(2)
    big = count_queries(8)
    assert big == small and small <= 5


# ---------- detail ----------
def test_detail_contents(session, user):
    jobs = [job(session, user, price_per_kg=100 + i) for i in range(12)]        # 12 orders, Rs 1000..1110, oldest first
    first = jobs[0]
    p1 = pay(session, user, first, 1000)[0]                                     # first order fully paid
    p2 = pay(session, user, jobs[1], 300)[0]                                    # second partly paid
    svc.void_payment(session, user, p2.id, "typo")
    svc.add_payment(session, user, customer_id=first.customer_id, paid_on=D1, amount_rupees=50)   # credit
    d = cust.get_customer_detail(session, user, first.customer_id)
    c = d["customer"]
    assert c.name == "Test Customer A"
    assert d["balance"] == svc.customer_balance(session, first.customer_id)
    assert d["balance"]["invoiced_paise"] == sum((100 + i) * 1000 for i in range(12))
    assert [j.id for j in d["open_orders"]] == [j.id for j in jobs[1:]]          # oldest first, paid one excluded
    assert len(d["recent_orders"]) == 10
    assert [j.id for j in d["recent_orders"]] == [j.id for j in reversed(jobs)][:10]
    ids = [p.id for p in d["payments"]]
    assert p1.id in ids and p2.id in ids and len(ids) == 3                      # voided one is included
    assert d["merged_into"] is None


def test_detail_api_shape_and_assistant_masking(api_owner, api_asst):
    j = api_owner.post("/api/jobs", json={**ORDER, "customer_name": "Test Customer A"}).json()
    api_owner.post("/api/payments", json={"customer_id": j["customer_id"], "job_id": j["id"], "amount_rupees": 500})
    pid = api_owner.post("/api/payments", json={"customer_id": j["customer_id"], "amount_rupees": 20}).json()
    api_owner.post(f"/api/payments/{pid['payments'][0]['id']}/void", json={"reason": "typo"})
    for client, owner in ((api_owner, True), (api_asst, False)):
        r = client.get(f"/api/customers/{j['customer_id']}")
        assert r.status_code == 200
        d = r.json()
        assert {"id", "name", "phone", "place", "notes", "invoiced_paise", "collected_paise", "outstanding_paise",
                "credit_paise", "open_orders", "recent_orders", "payments"} <= d.keys()
        assert (d["invoiced_paise"], d["collected_paise"], d["outstanding_paise"], d["credit_paise"]) == (
            145000, 50000, 95000, 0)
        assert [o["id"] for o in d["open_orders"]] == [j["id"]] == [o["id"] for o in d["recent_orders"]]
        assert d["open_orders"][0]["due_paise"] == 95000
        assert [p["voided"] for p in d["payments"]] == [True, False]            # newest first, voided flagged
        assert ("excel_profit" in d["open_orders"][0]) is owner and "profit" not in d["open_orders"][0]
        if not owner:
            assert keys(d) & FORBIDDEN == set()
    assert api_asst.get("/api/customers/99999").status_code == 404


# ---------- edit ----------
def test_update_contact_fields_audited_with_only_changed_fields(session, user):
    c = svc.save_customer(session, user, name="Test Customer A", phone="111")
    n = len(audits(session, c.id))
    cust.update_customer(session, user, c.id, phone="222", place="Town", notes="  likes cash ")
    assert (c.phone, c.place, c.notes) == ("222", "Town", "likes cash")
    row = audits(session, c.id)[-1]
    assert (row.action, len(audits(session, c.id))) == ("update", n + 1)
    assert row.before == {"phone": "111", "place": None, "notes": None}
    assert row.after == {"phone": "222", "place": "Town", "notes": "likes cash"}
    cust.update_customer(session, user, c.id, phone="222")                      # nothing changed -> no audit
    assert len(audits(session, c.id)) == n + 1
    cust.update_customer(session, user, c.id, place="")                         # empty string clears
    assert c.place is None and audits(session, c.id)[-1].before == {"place": "Town"}


def test_update_name_is_normalised_and_keeps_key_in_step(session, user):
    c = svc.get_or_create_customer(session, user, "Test Customer A")
    cust.update_customer(session, user, c.id, name="  Test   CUSTOMER   Z ")
    assert (c.name, c.name_key) == ("Test CUSTOMER Z", "test customer z")
    assert audits(session, c.id)[-1].after == {"name": "Test CUSTOMER Z"}
    cust.update_customer(session, user, c.id, name="TEST CUSTOMER Z")           # case-only change is not a duplicate
    assert c.name == "TEST CUSTOMER Z"


@pytest.mark.parametrize("bad", ["", "   ", "x" * 121])
def test_update_rejects_bad_names(session, user, bad):
    c = svc.get_or_create_customer(session, user, "Test Customer A")
    with pytest.raises(ValueError):
        cust.update_customer(session, user, c.id, name=bad)
    assert c.name == "Test Customer A"


def test_update_to_existing_name_conflicts_and_changes_nothing(session, user):
    a = svc.get_or_create_customer(session, user, "Test Customer A")
    svc.get_or_create_customer(session, user, "Test Customer B")
    n = len(audits(session, a.id))
    with pytest.raises(svc.Conflict, match="merge"):
        cust.update_customer(session, user, a.id, name="  test   customer b", phone="999")
    assert (a.name, a.phone, len(audits(session, a.id))) == ("Test Customer A", None, n)


def test_update_unknown_customer(session, user):
    with pytest.raises(svc.NotFound):
        cust.update_customer(session, user, 999, phone="1")


def test_patch_api_both_roles_and_409_message(api_owner, api_asst):
    a = api_owner.post("/api/customers", json={"name": "Test Customer A"}).json()["id"]
    api_owner.post("/api/customers", json={"name": "Test Customer B"})
    for client, ph in ((api_asst, "111"), (api_owner, "222")):
        r = client.patch(f"/api/customers/{a}", json={"phone": ph, "notes": "n"})
        assert r.status_code == 200 and r.json()["phone"] == ph
    r = api_asst.patch(f"/api/customers/{a}", json={"name": "test customer b", "phone": "333"})
    assert r.status_code == 409 and "merge" in r.json()["detail"]
    assert api_owner.get(f"/api/customers/{a}").json()["phone"] == "222"
    assert api_owner.patch(f"/api/customers/{a}", json={"name": " "}).status_code == 422
    assert api_owner.patch(f"/api/customers/{a}", json={"name": "x" * 121}).status_code == 422
    assert api_owner.patch(f"/api/customers/{a}", json={"phone": "9" * 33}).status_code == 422
    assert api_owner.patch("/api/customers/99999", json={"phone": "1"}).status_code == 404
    renamed = api_owner.patch(f"/api/customers/{a}", json={"name": "Test  Customer   A2"}).json()
    assert renamed["name"] == "Test Customer A2"


# ---------- merge ----------
def build_two(session, user):
    """A: 2 orders (one paid, one partly paid), credit, a voided payment, an estimate. B: 1 order, partial, credit."""
    a1, a2 = job(session, user, "Test Customer A"), job(session, user, "Test Customer A", price_per_kg=100)
    pay(session, user, a1, 1450)
    pay(session, user, a2, 400)
    svc.add_payment(session, user, customer_id=a1.customer_id, paid_on=D1, amount_rupees=70)         # credit
    voided = svc.add_payment(session, user, customer_id=a1.customer_id, paid_on=D1, amount_rupees=5)[0]
    svc.void_payment(session, user, voided.id, "typo")
    svc.save_estimate(session, user, customer_name="Test Customer A", pieces=2, height_in=9, width_in=88,
                      thickness_mm=3, density=8.2, sell_per_kg=200, sheet_cost_per_kg=86, scrap_per_kg=33,
                      loss_share=0.3)
    b1 = job(session, user, "Test Customer B", price_per_kg=120)                                       # Rs 1200
    pay(session, user, b1, 200)
    svc.add_payment(session, user, customer_id=b1.customer_id, paid_on=D1, amount_rupees=30)         # credit
    return a1.customer_id, b1.customer_id


def test_merge_moves_everything_and_conserves_balances(session, user):
    a, b = build_two(session, user)
    ba, bb = svc.customer_balance(session, a), svc.customer_balance(session, b)
    assert ba["credit_paise"] > 0 and bb["credit_paise"] > 0 and ba["outstanding_paise"] > 0
    n_pay_a = session.query(Payment).filter_by(customer_id=a).count()
    moved = cust.merge_customers(session, user, a, b)
    assert moved == {"orders": 2, "payments": n_pay_a, "estimates": 1, "refunds": 0, "kept_credit": 0} and n_pay_a == 4
    after = svc.customer_balance(session, b)
    assert after == {k: ba[k] + bb[k] for k in ba}                                # nothing netted, nothing lost
    assert svc.customer_balance(session, a) == {"invoiced_paise": 0, "collected_paise": 0, "outstanding_paise": 0,
                                                "credit_paise": 0, "refunded_paise": 0, "forfeited_paise": 0}
    assert session.query(Job).filter_by(customer_id=a).count() == 0
    assert session.query(Estimate).filter_by(customer_id=a).count() == 0
    assert session.query(Payment).filter_by(customer_id=b, voided_at=None).count() == 5          # voided one kept too
    assert session.query(Payment).filter(Payment.customer_id == b, Payment.voided_at.is_not(None)).count() == 1


def test_merge_hides_source_frees_its_name_and_audits_both(session, user):
    a, b = build_two(session, user)
    src = session.get(Customer, a)
    cust.merge_customers(session, user, a, b)
    assert src.merged_into_id == b and src.name_key == f"test customer a#merged{a}"
    assert [c["name"] for c in cust.list_customers(session, "", 50, 0)["items"]] == ["Test Customer B"]
    assert cust.list_customers(session, "customer a", 50, 0)["total"] == 0
    row_b, row_a = audits(session, b)[-1], audits(session, a)[-1]
    assert (row_b.action, row_a.action) == ("merge", "merge")
    assert row_b.after["moved"] == row_a.after["moved"] == {"orders": 2, "payments": 4, "estimates": 1, "refunds": 0,
                                                            "kept_credit": 0}
    assert row_b.after["merged_from"] == a and row_a.after["merged_into"] == b
    again = svc.get_or_create_customer(session, user, "Test Customer A")               # name is free again
    assert again.id not in (a, b)


@pytest.mark.parametrize("case", ["self", "missing_target", "missing_source", "merged_source", "merged_target"])
def test_merge_rejections_change_nothing(session, user, case):
    a, b = build_two(session, user)
    c = svc.get_or_create_customer(session, user, "Test Customer C").id
    cust.merge_customers(session, user, c, b)                                         # c is now merged away into b
    before = (svc.customer_balance(session, a), svc.customer_balance(session, b), len(session.query(AuditLog).all()))
    call = {"self": (a, a), "missing_target": (a, 999), "missing_source": (999, b), "merged_source": (c, a),
            "merged_target": (a, c)}[case]
    with pytest.raises((ValueError, svc.NotFound)):
        cust.merge_customers(session, user, *call)
    assert before == (svc.customer_balance(session, a), svc.customer_balance(session, b),
                      len(session.query(AuditLog).all()))
    assert session.get(Customer, a).merged_into_id is None


def test_merge_api_owner_only_detail_visibility_and_counts(api_owner, api_asst):
    a = api_owner.post("/api/jobs", json={**ORDER, "customer_name": "Test Customer A"}).json()
    b = api_owner.post("/api/jobs", json={**ORDER, "customer_name": "Test Customer B"}).json()
    api_owner.post("/api/payments", json={"customer_id": a["customer_id"], "job_id": a["id"], "amount_rupees": 2000})
    r = api_asst.post(f"/api/customers/{a['customer_id']}/merge", json={"into_id": b["customer_id"]})
    assert r.status_code == 403
    assert api_owner.get("/api/customers").json()["total"] == 2
    r = api_owner.post(f"/api/customers/{a['customer_id']}/merge", json={"into_id": b["customer_id"]})
    assert r.status_code == 200 and r.json() == {"moved": {"orders": 1, "payments": 2, "estimates": 0, "refunds": 0,
                                                             "kept_credit": 0}}
    listed = api_owner.get("/api/customers").json()
    assert listed["total"] == 1 and listed["items"][0]["id"] == b["customer_id"]
    assert listed["items"][0]["credit_paise"] == 55000 and listed["items"][0]["outstanding_paise"] == 145000
    assert api_owner.get("/api/customers", params={"q": "customer a"}).json() == {"items": [], "total": 0}
    d = api_owner.get(f"/api/customers/{a['customer_id']}")                         # owner can still resolve it
    assert d.status_code == 200 and d.json()["merged_into"] == b["customer_id"]
    assert api_asst.get(f"/api/customers/{a['customer_id']}").status_code == 404
    assert api_owner.get(f"/api/customers/{b['customer_id']}").json()["merged_into"] is None
    # rejected: twice, into self, into a merged customer, missing, bad body, edit of a merged-away record
    ids = (a["customer_id"], b["customer_id"])
    assert api_owner.post(f"/api/customers/{ids[0]}/merge", json={"into_id": ids[1]}).status_code == 422
    assert api_owner.post(f"/api/customers/{ids[1]}/merge", json={"into_id": ids[1]}).status_code == 422
    assert api_owner.post(f"/api/customers/{ids[1]}/merge", json={"into_id": ids[0]}).status_code == 422
    assert api_owner.post(f"/api/customers/{ids[1]}/merge", json={"into_id": 99999}).status_code == 422
    assert api_owner.post("/api/customers/99999/merge", json={"into_id": ids[1]}).status_code == 404
    assert api_owner.post(f"/api/customers/{ids[1]}/merge", json={}).status_code == 422
    assert api_owner.patch(f"/api/customers/{ids[0]}", json={"phone": "1"}).status_code == 404
    # the freed name can be used again
    again = api_owner.post("/api/customers", json={"name": "Test Customer A"}).json()
    assert again["id"] not in ids
    assert api_owner.get("/api/customers").json()["total"] == 2
