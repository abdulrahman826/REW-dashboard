"""Capability layer (spec C.13). One table maps a role to the capabilities it holds; one dependency (`api.deps.needs`) guards
a route with a capability. The owner holds every capability. Roles stay `owner` and `assistant` ("worker" on screen).

Entering expenses is a separate capability from seeing finance: a worker holds `expenses.write` but never a total, a
statement, a salary, a supplier or a drawing. Per-user switches are deferred (RD-9): every worker account is equal and
access is revoked by deactivating the account."""

SHARED = {
    "orders", "payments.record", "expenses.write", "inventory.view_qty", "inventory.issue", "inventory.closeout",       # what a worker may do
}
OWNER_ONLY = {
    "payments.void", "expenses.void", "expenses.manage_categories", "expenses.history", "expenses.totals",
    "suppliers.manage", "workers.manage", "salary.manage", "drawings.manage", "finance.view",
    "inventory.view_cost", "inventory.adjust", "shortage.resolve", "inventory.reclassify",
}
ALL = SHARED | OWNER_ONLY
ROLE_CAPS: dict[str, frozenset[str]] = {"owner": frozenset(ALL), "assistant": frozenset(SHARED)}


def has(role: str, capability: str) -> bool:
    if capability not in ALL:
        raise KeyError(f"unknown capability {capability!r}")      # a typo must fail loudly, never silently deny/allow
    return capability in ROLE_CAPS.get(role, frozenset())
