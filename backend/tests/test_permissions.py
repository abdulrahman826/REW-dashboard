"""Capability layer (spec C.13): every route declares who may call it, and the table says what a worker holds."""
import pytest
from fastapi.routing import APIRoute

from rinaaz import permissions
from rinaaz.api import (audit, auth, backups, customers, dashboard, estimates, exports, expenses, jobs, payments, reference,
                        reports, scrap, settings, suppliers, users, workers, inventory, jobmaterial, finance, attachments, system)

PUBLIC = {("POST", "/api/login"), ("GET", "/api/health")}
LOGOUT = ("POST", "/api/logout")        # clearing an absent session reveals nothing, so it declares nothing


def declared(route) -> set:
    """Every `capability` tag found in the route's dependency tree ('session', 'owner' or a named capability)."""
    found, todo = set(), [route.dependant]
    while todo:
        dep = todo.pop()
        cap = getattr(dep.call, "capability", None)
        if cap:
            found.add(cap)
        todo.extend(dep.dependencies)
    return found


MODULES = (auth, reference, customers, jobs, payments, estimates, reports, scrap, dashboard, settings, users, exports, audit,
           backups, suppliers, expenses, workers, inventory, jobmaterial, finance, attachments, system)


def api_routes(app):
    """Every APIRoute (this FastAPI nests included routers, so read them from the router modules, then prove the list is
    complete against the generated OpenAPI paths). Each route's `.path` is given with the /api prefix."""
    routes = []
    for module in MODULES:
        for r in module.router.routes:
            if isinstance(r, APIRoute):
                routes.append(type("R", (), {"path": "/api" + r.path, "methods": r.methods, "dependant": r.dependant})())
    spec = app.openapi()["paths"]
    assert sorted((m, r.path) for r in routes for m in r.methods if m != "HEAD") ==         sorted((m.upper(), p) for p, ops in spec.items() for m in ops if p.startswith("/api")), "module list is out of date"
    return routes


def test_every_api_route_declares_a_capability(api_app):
    routes = api_routes(api_app)
    assert len(routes) > 100
    bare = [(m, r.path) for r in routes for m in r.methods if not declared(r) and (m, r.path) not in PUBLIC | {LOGOUT}]
    assert bare == []


def test_every_declared_capability_is_known(api_app):
    known = permissions.ALL | {"session", "owner"}
    assert {c for r in api_routes(api_app) for c in declared(r)} <= known


def test_the_phase_4_routes_use_named_capabilities_not_a_bare_login(api_app):
    """A new ledger route must not fall back to 'any logged-in user' by accident."""
    ledger = ("/api/suppliers", "/api/purchases", "/api/supplier-", "/api/advance-", "/api/expense", "/api/workers",
              "/api/worker-", "/api/salary-", "/api/drawings")
    weak = [(sorted(r.methods), r.path) for r in api_routes(api_app) if r.path.startswith(ledger)
            and declared(r) <= {"session"}]
    assert weak == []


def test_a_worker_holds_expense_entry_and_nothing_financial():
    assert permissions.has("assistant", "expenses.write") and permissions.has("assistant", "payments.record")
    for cap in ("finance.view", "expenses.totals", "expenses.history", "expenses.void", "suppliers.manage",
                "workers.manage", "salary.manage", "drawings.manage", "payments.void", "expenses.manage_categories"):
        assert not permissions.has("assistant", cap), cap
        assert permissions.has("owner", cap), cap


def test_the_owner_holds_every_capability_and_an_unknown_one_fails_loudly():
    assert all(permissions.has("owner", c) for c in permissions.ALL)
    with pytest.raises(KeyError):
        permissions.has("owner", "finance.viewing")
    assert permissions.has("nobody", "expenses.write") is False


def test_expense_entry_does_not_grant_finance(api_asst):
    assert api_asst.get("/api/expenses").status_code == 200
    for path in ("/api/reports/summary?start=2026-11-01&end=2026-12-01", "/api/drawings", "/api/suppliers", "/api/workers",
                 "/api/expenses/payroll-lookalikes"):
        assert api_asst.get(path).status_code == 403, path


def test_a_deactivated_worker_loses_expense_entry(api_app, api_asst):
    from rinaaz.models import User
    assert api_asst.get("/api/expenses").status_code == 200
    with api_app.state.session_factory() as s:
        s.query(User).filter_by(username="asst").one().active = False
        s.commit()
    assert api_asst.get("/api/expenses").status_code == 401
