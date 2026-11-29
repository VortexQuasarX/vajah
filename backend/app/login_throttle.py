"""Slow down password guessing: lock a username after repeated failed logins for a cool-down period."""
import threading
import time
from typing import Dict, List, Tuple

# Per (username, client address): stops one machine hammering an account without letting a stranger
# lock the real owner out from elsewhere. Per username (any address): a higher ceiling against
# attackers who rotate addresses.
MAX_FAILS_PER_CLIENT = 5
MAX_FAILS_PER_USER = 20
WINDOW_SECONDS = 15 * 60

_lock = threading.Lock()
_fails: Dict[Tuple[str, str], List[float]] = {}


def _recent(stamps: List[float], now: float) -> List[float]:
    return [t for t in stamps if now - t < WINDOW_SECONDS]


def seconds_until_allowed(username: str, client: str, now: float | None = None) -> int:
    """0 if a login attempt may proceed, otherwise how many seconds remain on the lock."""
    now = now if now is not None else time.time()
    uname = username.strip().lower()
    with _lock:
        mine = _recent(_fails.get((uname, client), []), now)
        theirs = _recent([t for (u, _), ts in _fails.items() if u == uname for t in ts], now)
    waits = []
    if len(mine) >= MAX_FAILS_PER_CLIENT:
        waits.append(WINDOW_SECONDS - (now - min(mine)))
    if len(theirs) >= MAX_FAILS_PER_USER:
        waits.append(WINDOW_SECONDS - (now - min(theirs)))
    return int(max(waits)) + 1 if waits else 0


def record_failure(username: str, client: str, now: float | None = None) -> None:
    now = now if now is not None else time.time()
    key = (username.strip().lower(), client)
    with _lock:
        _fails[key] = _recent(_fails.get(key, []), now) + [now]


def record_success(username: str, client: str) -> None:
    with _lock:
        _fails.pop((username.strip().lower(), client), None)


def reset_for_tests() -> None:
    with _lock:
        _fails.clear()
