"""Skip a speech provider for a while after it says it cannot serve us, so a call does not wait on it each turn."""
import time
from typing import Dict

COOL_DOWN_SECONDS = 600
_blocked_until: Dict[str, float] = {}
# bad request / auth / no credits / forbidden / rate limited: retrying on the next sentence will not help
BLOCKING_STATUSES = {400, 401, 402, 403, 429}


def is_blocked(name: str) -> bool:
    return time.monotonic() < _blocked_until.get(name, 0.0)


def block(name: str, seconds: float = COOL_DOWN_SECONDS) -> None:
    _blocked_until[name] = time.monotonic() + seconds


def reset() -> None:
    _blocked_until.clear()
