"""Server-side sessions: create, rotate the refresh token, detect token theft, revoke."""
import hashlib
import secrets
from datetime import datetime, timedelta, timezone
from typing import Optional, Tuple

from fastapi import HTTPException, Request, status
from sqlalchemy.orm import Session

from app.config import settings
from app.models import AuthSession, User


def now_utc() -> datetime:
    """Naive UTC (SQLite stores naive datetimes)."""
    return datetime.now(timezone.utc).replace(tzinfo=None)


def hash_token(token: str) -> str:
    # Refresh tokens are 48 random bytes, so a plain SHA-256 is enough (nothing to brute-force).
    return hashlib.sha256(token.encode("utf-8")).hexdigest()


def _new_refresh_token() -> str:
    return secrets.token_urlsafe(48)


def _client_info(request: Optional[Request]) -> Tuple[Optional[str], Optional[str]]:
    if request is None:
        return None, None
    ip = request.client.host if request.client else None
    ua = (request.headers.get("user-agent") or "")[:200] or None
    return ip, ua


def create_session(db: Session, user: User, request: Optional[Request] = None) -> Tuple[AuthSession, str]:
    """Start a session for a freshly authenticated user. Returns (session, refresh_token)."""
    now = now_utc()
    token = _new_refresh_token()
    ip, ua = _client_info(request)
    session = AuthSession(
        user_id=user.id,
        refresh_hash=hash_token(token),
        created_at=now,
        last_used_at=now,
        expires_at=now + timedelta(hours=settings.session_max_hours),
        ip=ip,
        user_agent=ua,
    )
    db.add(session)
    db.commit()
    db.refresh(session)
    return session, token


def revoke_session(db: Session, session: AuthSession, reason: str) -> None:
    if session.revoked_at is None:
        session.revoked_at = now_utc()
        session.revoked_reason = reason
        db.commit()


def revoke_all_for_user(db: Session, user_id: str, reason: str = "logout everywhere") -> int:
    now = now_utc()
    rows = db.query(AuthSession).filter(AuthSession.user_id == user_id, AuthSession.revoked_at.is_(None)).all()
    for row in rows:
        row.revoked_at = now
        row.revoked_reason = reason
    db.commit()
    return len(rows)


def session_is_active(session: Optional[AuthSession], now: Optional[datetime] = None) -> bool:
    now = now or now_utc()
    return session is not None and session.revoked_at is None and session.expires_at > now


def _invalid(detail: str = "Session expired. Please sign in again.") -> HTTPException:
    return HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail=detail)


def rotate_refresh_token(db: Session, token: str) -> Tuple[AuthSession, Optional[str]]:
    """
    Exchange a refresh token for a new one. Returns (session, new_token).

    new_token is None only when the presented token is the previous one, used again within the grace
    window (two tabs refreshing together): the session stays valid and the cookie is left as it is.
    Any other reuse of an old token is treated as theft and revokes the whole session.
    """
    now = now_utc()
    h = hash_token(token)
    session = db.query(AuthSession).filter(AuthSession.refresh_hash == h).first()

    if session is None:
        stale = db.query(AuthSession).filter(AuthSession.prev_refresh_hash == h).first()
        if stale is None:
            raise _invalid()
        recent = stale.rotated_at is not None and (now - stale.rotated_at).total_seconds() <= settings.refresh_reuse_grace_seconds
        if recent and session_is_active(stale, now):
            stale.last_used_at = now
            db.commit()
            return stale, None
        revoke_session(db, stale, "refresh token reuse")
        raise _invalid()

    if not session_is_active(session, now):
        raise _invalid()
    if (now - session.last_used_at) > timedelta(minutes=settings.session_idle_minutes):
        revoke_session(db, session, "idle timeout")
        raise _invalid()

    new_token = _new_refresh_token()
    session.prev_refresh_hash = h
    session.refresh_hash = hash_token(new_token)
    session.rotated_at = now
    session.last_used_at = now
    db.commit()
    return session, new_token


def cookie_max_age(session: AuthSession) -> int:
    """The refresh cookie lives for the idle window, but never past the session's absolute end."""
    remaining = (session.expires_at - now_utc()).total_seconds()
    return max(0, int(min(settings.session_idle_minutes * 60, remaining)))


def purge_old_sessions(db: Session, keep_days: int = 7) -> int:
    """Delete sessions that ended (expired or revoked) more than keep_days ago."""
    cutoff = now_utc() - timedelta(days=keep_days)
    rows = (
        db.query(AuthSession)
        .filter((AuthSession.expires_at < cutoff) | (AuthSession.revoked_at < cutoff))
        .all()
    )
    for row in rows:
        db.delete(row)
    db.commit()
    return len(rows)
