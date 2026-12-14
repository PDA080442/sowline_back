"""Per-connection Jira request budget. Tests patch `acquire`."""
import time

from django.core.cache import cache

DEFAULT_LIMIT = 20
WINDOW_SECONDS = 1.0


def _sleep(seconds: float) -> None:
    time.sleep(seconds)


def acquire(*, connection_id, limit: int = DEFAULT_LIMIT, window: float = WINDOW_SECONDS) -> None:
    """Block until a token is available for this connection."""
    key = f"jira-rate:{connection_id}"
    while True:
        count = cache.get(key, 0)
        if count < limit:
            cache.set(key, count + 1, timeout=window)
            return
        _sleep(window)
