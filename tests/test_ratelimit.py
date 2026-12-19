from fastapi.testclient import TestClient

from api import ratelimit
from api.main import app


def test_sliding_window_limiter_enforces_cap_and_recovers():
    limiter = ratelimit.SlidingWindowLimiter(max_requests=2, window_seconds=60.0)
    assert limiter.allow("ip1") == (True, 1, 0)
    assert limiter.allow("ip1") == (True, 0, 0)
    allowed, remaining, retry_after = limiter.allow("ip1")
    assert allowed is False
    assert remaining == 0
    assert retry_after >= 1
    # Distinct key is unaffected.
    assert limiter.allow("ip2")[0] is True


def test_rate_limit_middleware_sets_headers_and_returns_429(monkeypatch):
    ratelimit.share_info_limiter.reset()
    monkeypatch.setattr(ratelimit.share_info_limiter, "max_requests", 2)
    client = TestClient(app)

    r1 = client.get("/api/v1/rooms/abc-defg-hij/share-info")
    r2 = client.get("/api/v1/rooms/abc-defg-hij/share-info")
    r3 = client.get("/api/v1/rooms/abc-defg-hij/share-info")

    assert r1.status_code == 200
    assert r1.headers["X-RateLimit-Remaining"] == "1"
    assert r2.status_code == 200
    assert r3.status_code == 429
    assert int(r3.headers["Retry-After"]) >= 1
    ratelimit.share_info_limiter.reset()
