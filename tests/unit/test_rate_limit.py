from sa_app.api.rate_limit import RateLimiter


def _check(
    limiter: RateLimiter,
    client: str,
    now: float,
    limit: int = 10,
    window_seconds: float = 60.0,
    max_clients: int = 10_000,
) -> int | None:
    return limiter.check(
        client, now, limit=limit, window_seconds=window_seconds, max_clients=max_clients
    )


def test_allows_requests_under_the_limit_and_limits_the_next_one():
    limiter = RateLimiter()

    assert _check(limiter, "a", 100.0, limit=2) is None
    assert _check(limiter, "a", 101.0, limit=2) is None
    assert _check(limiter, "a", 102.0, limit=2) is not None


def test_timestamps_leave_the_window_as_it_slides():
    limiter = RateLimiter()

    assert _check(limiter, "a", 100.0, limit=1) is None
    assert _check(limiter, "a", 161.0, limit=1) is None


def test_limited_request_reports_retry_after_from_the_oldest_timestamp():
    limiter = RateLimiter()

    assert _check(limiter, "a", 100.0, limit=1) is None
    # Limited 10s into a 60s window: the oldest timestamp leaves the window
    # in 50s, so Retry-After is 50 — not 70 (window + age).
    assert _check(limiter, "a", 110.0, limit=1) == 50


def test_clients_are_tracked_independently():
    limiter = RateLimiter()

    assert _check(limiter, "a", 100.0, limit=1) is None
    assert _check(limiter, "b", 100.0, limit=1) is None


def test_tracked_clients_stay_bounded_under_address_churn():
    limiter = RateLimiter()

    for index in range(50):
        assert _check(limiter, f"ip-{index}", 100.0 + index, max_clients=5) is None

    assert limiter.tracked_clients() == 5


def test_least_recently_active_client_is_evicted_first():
    limiter = RateLimiter()

    _check(limiter, "old", 100.0, max_clients=2)
    _check(limiter, "mid", 101.0, max_clients=2)
    _check(limiter, "new", 102.0, max_clients=2)

    assert _check(limiter, "old", 103.0, limit=1, max_clients=2) is None
    assert _check(limiter, "new", 103.0, limit=1, max_clients=2) is not None


def test_active_client_survives_address_churn():
    limiter = RateLimiter()

    assert _check(limiter, "loyal", 100.0, limit=6, max_clients=2) is None
    for index in range(5):
        assert _check(limiter, f"churn-{index}", 100.0 + index, limit=6, max_clients=2) is None
        assert _check(limiter, "loyal", 100.0 + index, limit=6, max_clients=2) is None

    assert _check(limiter, "loyal", 106.0, limit=6, max_clients=2) is not None
