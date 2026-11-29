from datetime import timedelta

import jwt
import pytest
from fastapi.testclient import TestClient

import app.database as database_mod
from app import login_throttle
from app.config import settings
from app.main import app
from app.models import AuthSession
from app.services.session_service import now_utc, purge_old_sessions

COOKIE = settings.refresh_cookie_name


@pytest.fixture(autouse=True)
def _clear_throttle():
    login_throttle.reset_for_tests()
    yield
    login_throttle.reset_for_tests()


def _login(client, user="dr_rohtak", pw="doctor123"):
    res = client.post("/api/auth/login", json={"username": user, "password": pw})
    assert res.status_code == 200, res.text
    return res


def _bearer(res):
    return {"Authorization": f"Bearer {res.json()['access_token']}"}


def _sessions(user_id=None):
    db = database_mod.SessionLocal()
    try:
        q = db.query(AuthSession)
        return q.filter(AuthSession.user_id == user_id).all() if user_id else q.all()
    finally:
        db.close()


def _edit_session(session_id, **fields):
    db = database_mod.SessionLocal()
    try:
        row = db.query(AuthSession).filter(AuthSession.id == session_id).first()
        for k, v in fields.items():
            setattr(row, k, v)
        db.commit()
    finally:
        db.close()


def _sid(res):
    return jwt.decode(res.json()["access_token"], options={"verify_signature": False})["sid"]


def test_login_sets_a_short_lived_token_and_a_hidden_refresh_cookie():
    with TestClient(app) as client:
        res = _login(client)
        claims = jwt.decode(res.json()["access_token"], options={"verify_signature": False})
        assert claims["exp"] - claims["iat"] <= settings.access_token_minutes * 60
        assert claims["sid"]

        cookie = res.headers["set-cookie"].lower()
        assert f"{COOKIE}=" in cookie and "httponly" in cookie and "path=/api/auth" in cookie and "samesite=lax" in cookie
        assert COOKIE not in res.text  # the refresh token is never in the response body
        assert client.get("/api/auth/me", headers=_bearer(res)).status_code == 200


def test_signup_also_starts_a_session():
    with TestClient(app) as client:
        res = client.post(
            "/api/auth/signup",
            json={"username": "sess_new", "password": "a fine passphrase 1", "role": "user", "full_name": "Sess New"},
        )
        assert res.status_code == 200 and COOKIE in res.headers["set-cookie"]
        assert client.post("/api/auth/refresh").status_code == 200


def test_refresh_rotates_the_cookie_and_issues_a_working_token():
    with TestClient(app) as client:
        first = _login(client)
        old_cookie = client.cookies.get(COOKIE)
        res = client.post("/api/auth/refresh")
        assert res.status_code == 200
        assert client.cookies.get(COOKIE) != old_cookie
        assert res.json()["user"]["username"] == "dr_rohtak"
        assert client.get("/api/auth/me", headers=_bearer(res)).status_code == 200
        assert _sid(res) == _sid(first)  # same session, new tokens


def test_refresh_without_a_cookie_is_refused():
    with TestClient(app) as client:
        assert client.post("/api/auth/refresh").status_code == 401


def test_replaying_an_old_refresh_token_revokes_the_whole_session():
    with TestClient(app) as client:
        first = _login(client)
        stolen = client.cookies.get(COOKIE)
        newest = client.post("/api/auth/refresh")  # the real user moves on to a new token
        sid = _sid(first)
        _edit_session(sid, rotated_at=now_utc() - timedelta(seconds=settings.refresh_reuse_grace_seconds + 60))

        thief = TestClient(app)
        thief.cookies.set(COOKIE, stolen, path="/api/auth")
        assert thief.post("/api/auth/refresh").status_code == 401  # reuse detected

        # ... and the legitimate session is dead too, so the thief gains nothing and the user must sign in again
        assert client.get("/api/auth/me", headers=_bearer(newest)).status_code == 401
        assert client.post("/api/auth/refresh").status_code == 401
        assert [s.revoked_reason for s in _sessions() if s.id == sid] == ["refresh token reuse"]


def test_two_tabs_refreshing_together_do_not_kill_the_session():
    with TestClient(app) as client:
        _login(client)
        old = client.cookies.get(COOKIE)
        assert client.post("/api/auth/refresh").status_code == 200  # tab A
        current = client.cookies.get(COOKIE)

        tab_b = TestClient(app)
        tab_b.cookies.set(COOKIE, old, path="/api/auth")  # tab B still held the previous token
        res = tab_b.post("/api/auth/refresh")
        assert res.status_code == 200
        assert COOKIE not in res.headers.get("set-cookie", "")  # no second rotation, so no tab is stranded
        assert client.cookies.get(COOKIE) == current
        assert client.post("/api/auth/refresh").status_code == 200


def test_logout_ends_the_session_everywhere_it_matters():
    with TestClient(app) as client:
        res = _login(client)
        headers = _bearer(res)
        assert client.get("/api/auth/me", headers=headers).status_code == 200

        out = client.post("/api/auth/logout")
        assert out.status_code == 204
        assert COOKIE in out.headers["set-cookie"] and ("max-age=0" in out.headers["set-cookie"].lower() or "expires=" in out.headers["set-cookie"].lower())
        assert client.get("/api/auth/me", headers=headers).status_code == 401  # the token still has minutes left, but is dead
        assert client.post("/api/auth/refresh").status_code == 401


def test_logout_all_ends_every_device():
    with TestClient(app) as laptop, TestClient(app) as phone:
        a = _login(laptop, "asha_rohtak", "asha123")
        b = _login(phone, "asha_rohtak", "asha123")
        assert laptop.post("/api/auth/logout-all", headers=_bearer(a)).json()["sessions_ended"] >= 2
        for client, res in ((laptop, a), (phone, b)):
            assert client.get("/api/auth/me", headers=_bearer(res)).status_code == 401
        assert phone.post("/api/auth/refresh").status_code == 401


def test_idle_and_absolute_limits_end_a_session():
    with TestClient(app) as client:
        res = _login(client)
        _edit_session(_sid(res), last_used_at=now_utc() - timedelta(minutes=settings.session_idle_minutes + 5))
        assert client.post("/api/auth/refresh").status_code == 401  # idle too long
        assert client.get("/api/auth/me", headers=_bearer(res)).status_code == 401

        res2 = _login(client)
        _edit_session(_sid(res2), expires_at=now_utc() - timedelta(seconds=1))
        assert client.get("/api/auth/me", headers=_bearer(res2)).status_code == 401  # past the absolute limit
        assert client.post("/api/auth/refresh").status_code == 401


def test_tokens_without_a_live_session_are_rejected():
    with TestClient(app) as client:
        good = _login(client)
        claims = jwt.decode(good.json()["access_token"], options={"verify_signature": False})
        no_sid = {k: v for k, v in claims.items() if k != "sid"}
        for payload in (no_sid, {**claims, "sid": "not-a-real-session"}):
            token = jwt.encode(payload, settings.jwt_secret, algorithm="HS256")
            assert client.get("/api/auth/me", headers={"Authorization": f"Bearer {token}"}).status_code == 401
        other = _login(client, "asha_rohtak", "asha123")
        hijack = jwt.encode({**claims, "sid": _sid(other)}, settings.jwt_secret, algorithm="HS256")  # sid of another user's session
        assert client.get("/api/auth/me", headers={"Authorization": f"Bearer {hijack}"}).status_code == 401
        expired = jwt.encode({**claims, "exp": claims["iat"] - 10}, settings.jwt_secret, algorithm="HS256")
        assert client.get("/api/auth/me", headers={"Authorization": f"Bearer {expired}"}).status_code == 401


def test_cookie_endpoints_refuse_other_websites():
    with TestClient(app) as client:
        _login(client)
        assert client.post("/api/auth/refresh", headers={"Origin": "https://evil.example"}).status_code == 403
        assert client.post("/api/auth/logout", headers={"Origin": "https://evil.example"}).status_code == 403
        assert client.post("/api/auth/refresh", headers={"Origin": "http://localhost:3000"}).status_code == 200


def test_only_old_ended_sessions_are_purged():
    with TestClient(app) as client:
        live = _login(client)
        dead = _login(client)
        old_sid = _sid(dead)
        _edit_session(old_sid, revoked_at=now_utc() - timedelta(days=30), revoked_reason="test")
        db = database_mod.SessionLocal()
        try:
            assert purge_old_sessions(db) >= 1
        finally:
            db.close()
        ids = {s.id for s in _sessions()}
        assert old_sid not in ids and _sid(live) in ids
