import pytest
from fastapi.testclient import TestClient

from app import login_throttle
from app.main import app
from app.password_policy import validate_password


@pytest.fixture(autouse=True)
def _clear_throttle():
    login_throttle.reset_for_tests()
    yield
    login_throttle.reset_for_tests()


@pytest.mark.parametrize(
    "password",
    [
        "short1", "1234567", "12345678", "11111111", "abcdefgh", "qwertyui", "87654321",
        "password", "Password1", "PASSWORD123", "Welcome123", "admin123", "asha123", "doctor123", "user123", "vajah123",
        "aaaaaaaa", " leadingspace1", "trailingspace1 ", "x" * 73,
    ],
)
def test_weak_passwords_are_rejected(password):
    assert validate_password(password, username="someone") is not None


@pytest.mark.parametrize(
    "password",
    ["correct horse battery", "longenough1", "Tamil-Nadu-2026-ok", "kaalai-vanakkam-77", "மழை பெய்கிறது 2026"],
)
def test_reasonable_passwords_are_accepted(password):
    assert validate_password(password, username="someone", other_words=["Kalaivani R"], email="x@example.com") is None


def test_password_must_not_contain_username_name_or_email():
    assert "username" in validate_password("kalaivani-2026-ok", username="kalaivani")
    assert "name" in validate_password("meena-sundaram-9", username="u123", other_words=["Meena Sundaram"])
    assert "email" in validate_password("balaji.p-secret", username="u123", email="balaji.p@example.com")
    # short name fragments (e.g. "R") are ignored rather than blocking everything
    assert validate_password("quiet-river-stone", username="u123", other_words=["Kalaivani R"]) is None


def test_signup_enforces_the_policy_with_a_clear_message():
    with TestClient(app) as client:
        def signup(user, pw, **extra):
            return client.post(
                "/api/auth/signup", json={"username": user, "password": pw, "role": "user", "full_name": "Pw Tester", **extra}
            )

        assert "at least 8" in signup("pw_user1", "abc123").json()["detail"]
        assert "too common" in signup("pw_user2", "Password1").json()["detail"]
        assert "username" in signup("pw_user3", "xx-pw_user3-xx").json()["detail"]
        assert signup("pw_user4", "123").status_code == 400
        assert signup("pw_user5", "a perfectly fine passphrase").status_code == 200


def test_login_is_case_insensitive_for_usernames():
    with TestClient(app) as client:
        assert client.post("/api/auth/login", json={"username": "DR_Rohtak", "password": "doctor123"}).status_code == 200


def test_repeated_failures_lock_the_account_temporarily():
    with TestClient(app) as client:
        def attempt(user, pw):
            return client.post("/api/auth/login", json={"username": user, "password": pw})

        for _ in range(login_throttle.MAX_FAILS_PER_CLIENT):
            assert attempt("asha_rohtak", "wrong-guess").status_code == 401
        locked = attempt("asha_rohtak", "asha123")  # even the right password is refused during the lock
        assert locked.status_code == 429
        assert int(locked.headers["Retry-After"]) > 0 and "try again" in locked.json()["detail"].lower()

        # other accounts are unaffected
        assert attempt("dr_rohtak", "doctor123").status_code == 200
        # unknown usernames are throttled the same way (no hint about which accounts exist)
        for _ in range(login_throttle.MAX_FAILS_PER_CLIENT):
            assert attempt("no_such_person", "whatever1").status_code == 401
        assert attempt("no_such_person", "whatever1").status_code == 429


def test_a_successful_login_clears_the_failure_count():
    with TestClient(app) as client:
        def attempt(pw):
            return client.post("/api/auth/login", json={"username": "user_family", "password": pw})

        for _ in range(login_throttle.MAX_FAILS_PER_CLIENT - 1):
            assert attempt("nope-nope").status_code == 401
        assert attempt("user123").status_code == 200
        for _ in range(login_throttle.MAX_FAILS_PER_CLIENT - 1):
            assert attempt("nope-nope").status_code == 401
        assert attempt("user123").status_code == 200  # still not locked


def test_throttle_window_and_address_rotation():
    now = 1_000_000.0
    for _ in range(login_throttle.MAX_FAILS_PER_CLIENT):
        login_throttle.record_failure("victim", "1.1.1.1", now=now)
    assert login_throttle.seconds_until_allowed("victim", "1.1.1.1", now=now + 1) > 0
    assert login_throttle.seconds_until_allowed("victim", "2.2.2.2", now=now + 1) == 0  # a stranger can't lock the owner out
    assert login_throttle.seconds_until_allowed("victim", "1.1.1.1", now=now + login_throttle.WINDOW_SECONDS + 1) == 0

    # an attacker rotating addresses still hits the per-account ceiling
    for i in range(login_throttle.MAX_FAILS_PER_USER):
        login_throttle.record_failure("victim2", f"10.0.0.{i}", now=now)
    assert login_throttle.seconds_until_allowed("victim2", "9.9.9.9", now=now + 1) > 0
