"""Bounded per-client request tracking for the API rate limiter."""

from threading import RLock


class RateLimiter:
    """Sliding-window limiter with a hard cap on tracked clients.

    The window parameters arrive with every call so runtime configuration
    changes apply without a restart; only the per-client timestamp windows are
    state here. The client map doubles as a least-recently-active queue: every
    accepted request re-inserts its client, so the first entry is always the
    client that has been silent the longest, and it is the one dropped when the
    map outgrows ``max_clients``. A dropped client restarts with an empty
    window on its next request, which is the price of a hard memory bound
    under address churn.
    """

    def __init__(self) -> None:
        self._windows: dict[str, list[float]] = {}
        self._lock = RLock()

    def check(
        self,
        client: str,
        now: float,
        *,
        limit: int,
        window_seconds: float,
        max_clients: int,
    ) -> int | None:
        """Record one request and return the ``Retry-After`` seconds when limited."""
        with self._lock:
            timestamps = [
                item for item in self._windows.get(client, []) if item > now - window_seconds
            ]
            if len(timestamps) >= limit:
                self._windows.pop(client, None)
                self._windows[client] = timestamps
                # Remaining time until the oldest in-window request expires,
                # so a client limited `age` seconds into the window waits
                # `window - age`, not `window + age`.
                return max(1, int(window_seconds - (now - timestamps[0])))
            timestamps.append(now)
            self._windows.pop(client, None)
            self._windows[client] = timestamps
            while len(self._windows) > max_clients:
                self._windows.pop(next(iter(self._windows)))
        return None

    def tracked_clients(self) -> int:
        """Return how many clients currently hold a window."""
        with self._lock:
            return len(self._windows)
