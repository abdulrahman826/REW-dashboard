"""Login throttle (D-13): unit semantics with a fake clock, then the HTTP behaviour."""
import pytest
from fastapi.testclient import TestClient

from rinaaz.throttle import LoginThrottle

from conftest import FakeClock, build_app

KEY = ("owner", "10.0.0.1")


# ---- unit ----
def test_locks_on_fifth_failure_and_reports_retry_after():
    clock = FakeClock(1000.0)
    t = LoginThrottle(clock=clock)
    for _ in range(4):
        t.fail(KEY)
        assert t.retry_after(KEY) is None
        clock.now += 1
    t.fail(KEY)
    assert 595 <= t.retry_after(KEY) <= 600 and isinstance(t.retry_after(KEY), int)
    assert t.retry_after(("owner", "10.0.0.2")) is None and t.retry_after(("other", "10.0.0.1")) is None


def test_failures_expire_after_the_window():
    clock = FakeClock(1000.0)
    t = LoginThrottle(clock=clock)
    for _ in range(5):
        t.fail(KEY)
    clock.now += 599
    assert t.retry_after(KEY) == 1
    clock.now += 2
    assert t.retry_after(KEY) is None
    for _ in range(4):               # a fresh count starts: four more failures do not lock
        t.fail(KEY)
    assert t.retry_after(KEY) is None


def test_old_failures_stop_counting_one_by_one():
    clock = FakeClock(1000.0)
    t = LoginThrottle(clock=clock)
    for _ in range(4):
        t.fail(KEY)
        clock.now += 200
    t.fail(KEY)                      # failures at 0, 200, 400, 600 and 800: the first has expired by now
    assert t.retry_after(KEY) is None


def test_clear_resets_the_key():
    t = LoginThrottle(clock=FakeClock())
    for _ in range(5):
        t.fail(KEY)
    t.clear(KEY)
    assert t.retry_after(KEY) is None
    t.clear(KEY)                     # clearing an unknown key is fine


def test_memory_is_bounded():
    clock = FakeClock(1000.0)
    t = LoginThrottle(clock=clock, max_keys=50)
    for i in range(500):
        t.fail((f"user{i}", "ip"))
    assert t.size() <= 50
    clock.now += 601
    t.fail(("late", "ip"))
    assert t.size() == 1             # a full table is pruned of expired keys first


# ---- HTTP ----
def post(c, name, password):
    return c.post("/api/login", json={"username": name, "password": password})


@pytest.fixture()
def clock():
    return FakeClock()


@pytest.fixture()
def app(tmp_path, clock):
    return build_app(tmp_path, clock=clock, throttle=LoginThrottle(clock=clock))


def fail_times(c, name, n):
    return [post(c, name, "wrong-password").status_code for _ in range(n)]


def test_five_failures_then_429_even_with_the_right_password(app):
    c = TestClient(app)
    assert fail_times(c, "owner", 5) == [401] * 5
    r = post(c, "owner", "ownerpass1")
    assert r.status_code == 429
    assert 0 < int(r.headers["retry-after"]) <= 600
    assert c.get("/api/me").status_code == 401        # no session was created


def test_429_body_is_generic(app):
    c = TestClient(app)
    fail_times(c, "owner", 5)
    fail_times(c, "nobody", 5)
    a, b = post(c, "owner", "ownerpass1"), post(c, "nobody", "whatever1")
    assert a.status_code == b.status_code == 429 and a.json() == b.json()
    assert set(a.json()) == {"detail"} and "owner" not in a.text and "nobody" not in a.text
    assert "password" not in a.text.lower().replace("too many", "")


def test_unknown_usernames_are_throttled_the_same_way(app):
    c = TestClient(app)
    assert fail_times(c, "nobody", 5) == [401] * 5
    assert post(c, "nobody", "x" * 9).status_code == 429


def test_lock_ends_after_the_window(app, clock):
    c = TestClient(app)
    fail_times(c, "owner", 5)
    clock.now += 599
    assert post(c, "owner", "ownerpass1").status_code == 429
    clock.now += 2
    assert post(c, "owner", "ownerpass1").status_code == 200


def test_rejected_attempts_while_locked_do_not_extend_the_lock(app, clock):
    c = TestClient(app)
    fail_times(c, "owner", 5)
    for _ in range(10):
        clock.now += 50
        post(c, "owner", "wrong-password")            # 429, not recorded
    clock.now += 101                                   # 601 s after the burst
    assert post(c, "owner", "ownerpass1").status_code == 200


def test_success_clears_the_count(app):
    c = TestClient(app)
    fail_times(c, "owner", 4)
    assert post(c, "owner", "ownerpass1").status_code == 200
    assert fail_times(c, "owner", 4) == [401] * 4
    assert post(c, "owner", "ownerpass1").status_code == 200


def test_other_users_and_other_ips_are_unaffected(app):
    here = TestClient(app, client=("10.0.0.1", 1))
    fail_times(here, "owner", 5)
    assert post(here, "owner", "ownerpass1").status_code == 429
    assert post(here, "asst", "asstpass12").status_code == 200                       # other username, same IP
    assert post(TestClient(app, client=("10.0.0.2", 1)), "owner", "ownerpass1").status_code == 200  # same name, other IP


def test_one_address_cannot_guess_at_many_names_for_ever(app, clock):
    there = TestClient(app, client=("203.0.113.9", 1))
    assert [post(there, f"name{i}", "wrong-password").status_code for i in range(31)] == [401] * 30 + [429]
    assert post(there, "owner", "ownerpass1").status_code == 429
    assert post(TestClient(app, client=("10.0.0.2", 1)), "owner", "ownerpass1").status_code == 200
    clock.now += 601
    assert post(there, "owner", "ownerpass1").status_code == 200


def test_a_success_clears_the_count_of_its_address(app):
    shop = TestClient(app, client=("10.0.0.1", 1))
    for _ in range(12):                                     # a whole shop behind one address, mistyping now and then
        assert fail_times(shop, "owner", 4) == [401] * 4
        assert post(shop, "owner", "ownerpass1").status_code == 200


def test_the_addresses_of_one_ipv6_network_count_together(app):
    codes = [post(TestClient(app, client=(f"2001:db8:1:2::{i:x}", 1)), "owner", "wrong-password").status_code for i in range(1, 7)]
    assert codes == [401] * 5 + [429]
    assert post(TestClient(app, client=("2001:db8:1:3::1", 1)), "owner", "ownerpass1").status_code == 200


def test_username_case_does_not_dodge_the_lock(app):
    c = TestClient(app)
    for name in ("owner", "OWNER", "Owner", "oWNer", "owneR"):
        assert post(c, name, "wrong-password").status_code == 401
    assert post(c, "owner", "ownerpass1").status_code == 429


def test_deactivated_account_with_right_password_counts_as_a_failure(app):
    owner = TestClient(app)
    post(owner, "owner", "ownerpass1")
    uid = next(u["id"] for u in owner.get("/api/users").json() if u["username"] == "asst")
    owner.patch(f"/api/users/{uid}", json={"active": False})
    c = TestClient(app)
    assert [post(c, "asst", "asstpass12").status_code for _ in range(5)] == [401] * 5
    assert post(c, "asst", "asstpass12").status_code == 429


def test_unknown_and_known_usernames_both_run_one_password_verification(app, monkeypatch):
    import rinaaz.api.auth as auth
    calls = []
    real = auth.verify_password
    monkeypatch.setattr(auth, "verify_password", lambda p, h: calls.append(h) or real(p, h))
    c = TestClient(app)
    post(c, "nobody", "whatever1")
    post(c, "owner", "wrong-password")
    assert len(calls) == 2 and calls[0].startswith("scrypt$") and calls[0] != calls[1]


def test_wrong_current_password_attempts_are_throttled_too(app, clock):
    c = TestClient(app)
    post(c, "asst", "asstpass12")
    bad = {"current": "wrongwrong1", "new": "freshpass123"}
    assert [c.post("/api/me/password", json=bad).status_code for _ in range(5)] == [422] * 5
    r = c.post("/api/me/password", json={"current": "asstpass12", "new": "freshpass123"})
    assert r.status_code == 429 and int(r.headers["retry-after"]) > 0
    clock.now += 601
    assert c.post("/api/me/password", json={"current": "asstpass12", "new": "freshpass123"}).status_code == 200


def test_correct_password_change_clears_the_count(app):
    c = TestClient(app)
    post(c, "asst", "asstpass12")
    bad = {"current": "wrongwrong1", "new": "freshpass123"}
    assert [c.post("/api/me/password", json=bad).status_code for _ in range(4)] == [422] * 4
    assert c.post("/api/me/password", json={"current": "asstpass12", "new": "freshpass123"}).status_code == 200
    assert [c.post("/api/me/password", json={"current": "wrongwrong1", "new": "x" * 9}).status_code
            for _ in range(4)] == [422] * 4


def test_default_throttle_exists_without_the_option(tmp_path):
    app = build_app(tmp_path)
    c = TestClient(app)
    fail_times(c, "owner", 5)
    assert post(c, "owner", "ownerpass1").status_code == 429
