"""Slow down password guessing: shared lockout across multi-replica workers (Redis or DB-backed)."""
import logging
import threading
import time
import uuid
from typing import Dict, List, Optional, Tuple

import app.database as db_mod
from app.config import settings

logger = logging.getLogger(__name__)

# Per (username, client address): stops one machine hammering an account without letting a stranger
# lock the real owner out from elsewhere. Per username (any address): a higher ceiling against
# attackers who rotate addresses.
MAX_FAILS_PER_CLIENT = 5
MAX_FAILS_PER_USER = 20
WINDOW_SECONDS = 15 * 60

_lock = threading.Lock()
_memory_fails: Dict[Tuple[str, str], List[float]] = {}


def _recent(stamps: List[float], now: float) -> List[float]:
    return [t for t in stamps if now - t < WINDOW_SECONDS]


def _get_redis():
    url = settings.redis_url.strip()
    if not url:
        return None
    try:
        import redis

        return redis.Redis.from_url(url, socket_timeout=1.5, decode_responses=True)
    except Exception as exc:
        logger.warning("Redis unavailable for login_throttle, falling back to DB: %s", exc)
        return None


def _compute_waits(mine: List[float], theirs: List[float], now: float) -> int:
    waits = []
    if len(mine) >= MAX_FAILS_PER_CLIENT:
        waits.append(WINDOW_SECONDS - (now - min(mine)))
    if len(theirs) >= MAX_FAILS_PER_USER:
        waits.append(WINDOW_SECONDS - (now - min(theirs)))
    return int(max(waits)) + 1 if waits else 0


def seconds_until_allowed(username: str, client: str, now: Optional[float] = None) -> int:
    """0 if a login attempt may proceed, otherwise how many seconds remain on the lock."""
    now = now if now is not None else time.time()
    uname = username.strip().lower()
    cutoff = now - WINDOW_SECONDS

    r = _get_redis()
    if r is not None:
        try:
            ckey = f"vajah:fail:c:{uname}:{client}"
            ukey = f"vajah:fail:u:{uname}"
            r.zremrangebyscore(ckey, "-inf", cutoff)
            r.zremrangebyscore(ukey, "-inf", cutoff)
            mine = [float(score) for _, score in r.zrange(ckey, 0, -1, withscores=True)]
            theirs = [float(score) for _, score in r.zrange(ukey, 0, -1, withscores=True)]
            return _compute_waits(mine, theirs, now)
        except Exception as exc:
            logger.warning("Redis check failed, falling back to DB: %s", exc)

    try:
        from app.models import LoginFailEvent

        db = db_mod.SessionLocal()
        try:
            rows = (
                db.query(LoginFailEvent.client_ip, LoginFailEvent.failed_at)
                .filter(LoginFailEvent.username == uname, LoginFailEvent.failed_at > cutoff)
                .all()
            )
            mine = [t for ip, t in rows if ip == client]
            theirs = [t for _, t in rows]
            return _compute_waits(mine, theirs, now)
        finally:
            db.close()
    except Exception:
        with _lock:
            mine = _recent(_memory_fails.get((uname, client), []), now)
            theirs = _recent([t for (u, _), ts in _memory_fails.items() if u == uname for t in ts], now)
        return _compute_waits(mine, theirs, now)


def record_failure(username: str, client: str, now: Optional[float] = None) -> None:
    now = now if now is not None else time.time()
    uname = username.strip().lower()
    cutoff = now - WINDOW_SECONDS

    r = _get_redis()
    if r is not None:
        try:
            member = f"{now}:{uuid.uuid4()}"
            for key in (f"vajah:fail:c:{uname}:{client}", f"vajah:fail:u:{uname}"):
                r.zadd(key, {member: now})
                r.zremrangebyscore(key, "-inf", cutoff)
                r.expire(key, WINDOW_SECONDS + 60)
            return
        except Exception as exc:
            logger.warning("Redis record_failure failed, falling back to DB: %s", exc)

    try:
        from app.models import LoginFailEvent

        db = db_mod.SessionLocal()
        try:
            db.query(LoginFailEvent).filter(LoginFailEvent.failed_at <= cutoff).delete()
            db.add(LoginFailEvent(username=uname, client_ip=client, failed_at=now))
            db.commit()
            return
        finally:
            db.close()
    except Exception:
        key = (uname, client)
        with _lock:
            _memory_fails[key] = _recent(_memory_fails.get(key, []), now) + [now]


def record_success(username: str, client: str) -> None:
    uname = username.strip().lower()
    r = _get_redis()
    if r is not None:
        try:
            r.delete(f"vajah:fail:c:{uname}:{client}")
        except Exception:
            pass
    try:
        from app.models import LoginFailEvent

        db = db_mod.SessionLocal()
        try:
            db.query(LoginFailEvent).filter(
                LoginFailEvent.username == uname,
                LoginFailEvent.client_ip == client,
            ).delete()
            db.commit()
        finally:
            db.close()
    except Exception:
        pass
    with _lock:
        _memory_fails.pop((uname, client), None)


def reset_for_tests() -> None:
    r = _get_redis()
    if r is not None:
        try:
            for key in r.scan_iter("vajah:fail:*"):
                r.delete(key)
        except Exception:
            pass
    try:
        from app.models import LoginFailEvent

        db = db_mod.SessionLocal()
        try:
            db.query(LoginFailEvent).delete()
            db.commit()
        finally:
            db.close()
    except Exception:
        pass
    with _lock:
        _memory_fails.clear()
