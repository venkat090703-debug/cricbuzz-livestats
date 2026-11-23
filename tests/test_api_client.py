"""Tests for utils/api_client.py with a fake ``requests.get`` (no network)."""

import json

import pytest
import requests

from utils import api_client as api


class FakeResponse:
    """Minimal stand-in for ``requests.Response``."""

    def __init__(self, status_code: int, body=None, text: str | None = None, headers=None):
        self.status_code = status_code
        if text is None:
            text = "" if body is None else json.dumps(body)
        self.text = text
        self.content = text.encode("utf-8")
        self.headers = headers or {}

    def json(self):
        return json.loads(self.text)


@pytest.fixture
def fake_http(monkeypatch):
    """Replace requests.get with a queue of responses; record each call."""
    calls = []
    queue = []

    def fake_get(url, headers=None, params=None, timeout=None):
        calls.append({"url": url, "headers": headers, "params": params, "timeout": timeout})
        item = queue.pop(0) if queue else FakeResponse(500, text="no response queued")
        if isinstance(item, Exception):
            raise item
        return item

    monkeypatch.setenv("RAPIDAPI_KEY", "test-key-123")
    monkeypatch.setattr(api.requests, "get", fake_get)
    monkeypatch.setattr(api, "BACKOFF_SECONDS", 0)
    monkeypatch.setattr(api.time, "sleep", lambda _s: None)
    yield queue, calls
    (api.API_CACHE_DIR / api._QUOTA_FILE).unlink(missing_ok=True)


def quota_headers(remaining: int, limit: int = 200, reset: int = 86_400) -> dict:
    return {
        "X-RateLimit-Requests-Remaining": str(remaining),
        "X-RateLimit-Requests-Limit": str(limit),
        "X-RateLimit-Requests-Reset": str(reset),
    }


def test_success_sends_rapidapi_headers_and_saves_cache(fake_http):
    queue, calls = fake_http
    queue.append(FakeResponse(200, {"typeMatches": []}))
    data = api._get("/matches/v1/live")
    assert data["_source"] == "api"
    assert calls[0]["url"] == "https://cricbuzz-cricket.p.rapidapi.com/matches/v1/live"
    assert calls[0]["headers"] == {
        "x-rapidapi-key": "test-key-123",
        "x-rapidapi-host": "cricbuzz-cricket.p.rapidapi.com",
    }
    assert calls[0]["timeout"] == api.REQUEST_TIMEOUT
    cached, _ = api._load_cache("/matches/v1/live", None)
    assert cached == {"typeMatches": []}
    api._cache_file("/matches/v1/live", None).unlink()


def test_empty_200_body_means_no_data(fake_http):
    queue, _ = fake_http
    queue.append(FakeResponse(200, text=""))
    assert api._request("/matches/v1/live", None) == {}


def test_invalid_json_is_reported(fake_http):
    queue, _ = fake_http
    queue.append(FakeResponse(200, text="<html>oops</html>"))
    with pytest.raises(api.CricbuzzAPIError, match="invalid JSON"):
        api._request("/x", None)


def test_bad_key_is_not_retried(fake_http):
    queue, calls = fake_http
    queue.append(FakeResponse(403, {"message": "You are not subscribed to this API."}))
    with pytest.raises(api.APIKeyError):
        api._request("/x", None)
    assert len(calls) == 1


@pytest.mark.parametrize("status", [403, 429])
def test_quota_exceeded(fake_http, status):
    queue, calls = fake_http
    queue.append(FakeResponse(status, {"message": "You have exceeded the MONTHLY quota"}))
    with pytest.raises(api.QuotaExceededError):
        api._request("/x", None)
    assert len(calls) == 1


def test_retries_then_succeeds(fake_http):
    queue, calls = fake_http
    queue.extend(
        [
            FakeResponse(429, {"message": "Too many requests"}),
            requests.ConnectionError("boom"),
            FakeResponse(200, {"ok": True}),
        ]
    )
    assert api._request("/x", None) == {"ok": True}
    assert len(calls) == 3


def test_gives_up_after_max_retries(fake_http):
    queue, calls = fake_http
    queue.extend([FakeResponse(503, text="down")] * 5)
    with pytest.raises(api.CricbuzzAPIError, match="503"):
        api._request("/x", None)
    assert len(calls) == api.MAX_RETRIES


def test_timeout_message(fake_http):
    queue, _ = fake_http
    queue.extend([requests.Timeout()] * 3)
    with pytest.raises(api.CricbuzzAPIError, match="timed out"):
        api._request("/x", None)


def test_404_is_not_retried(fake_http):
    queue, calls = fake_http
    queue.append(FakeResponse(404, text="not found"))
    with pytest.raises(api.CricbuzzAPIError, match="404"):
        api._request("/x", None)
    assert len(calls) == 1


def test_failure_falls_back_to_cache(fake_http, api_cache):
    queue, _ = fake_http
    api_cache({"/matches/v1/recent": {"typeMatches": [1]}})
    queue.extend([FakeResponse(500, text="err")] * 3)
    data = api._get("/matches/v1/recent")
    assert data["_source"] == "cache"
    assert data["typeMatches"] == [1]
    assert "500" in data["_error"]


def test_no_key_uses_cache_or_raises(monkeypatch, api_cache):
    monkeypatch.setenv("RAPIDAPI_KEY", "")
    with pytest.raises(api.APIKeyError, match="No RapidAPI key"):
        api._get("/matches/v1/upcoming")
    api_cache({"/matches/v1/upcoming": {"typeMatches": []}})
    assert api._get("/matches/v1/upcoming")["_source"] == "cache"


def test_placeholder_key_counts_as_missing(monkeypatch):
    monkeypatch.setenv("RAPIDAPI_KEY", "your_rapidapi_key_here")
    from utils.config import get_api_key

    assert get_api_key() is None


def test_scorecard_uses_scard_first_then_hscard(fake_http):
    queue, calls = fake_http
    queue.append(FakeResponse(200, {"scorecard": []}))
    api.get_scorecard(5)
    assert calls[-1]["url"].endswith("/mcenter/v1/5/scard")

    queue.extend([FakeResponse(404, text="nope"), FakeResponse(200, {"scorecard": []})])
    api.get_scorecard(6)
    assert [c["url"].rsplit("/", 1)[1] for c in calls[-2:]] == ["scard", "hscard"]
    for mid, part in ((5, "scard"), (6, "hscard")):
        api._cache_file(f"/mcenter/v1/{mid}/{part}", None).unlink(missing_ok=True)


def test_commentary_uses_leanback(fake_http):
    queue, calls = fake_http
    queue.append(FakeResponse(200, {"miniscore": {}}))
    api.get_commentary(7)
    assert calls[-1]["url"].endswith("/mcenter/v1/7/leanback")
    api._cache_file("/mcenter/v1/7/leanback", None).unlink(missing_ok=True)


def test_rate_limit_per_second_is_retried_not_quota(fake_http):
    queue, calls = fake_http
    msg = {"message": "You have exceeded the rate limit per second for your plan, BASIC"}
    queue.extend([FakeResponse(429, msg), FakeResponse(200, {"ok": 1})])
    assert api._request("/x", None) == {"ok": 1}
    assert len(calls) == 2


def test_quota_is_recorded_and_reserve_blocks_requests(fake_http, monkeypatch):
    queue, calls = fake_http
    monkeypatch.setattr(api, "QUOTA_RESERVE", 10)
    queue.append(FakeResponse(200, {"ok": 1}, headers=quota_headers(150)))
    api._request("/x", None)
    status = api.get_quota_status()
    assert (status["remaining"], status["limit"]) == (150, 200)

    queue.append(FakeResponse(200, {"ok": 1}, headers=quota_headers(10)))
    api._request("/x", None)
    with pytest.raises(api.QuotaExceededError, match="kept in reserve"):
        api._request("/x", None)
    assert len(calls) == 2  # the third request was never sent


def test_old_quota_status_expires_after_reset(fake_http):
    queue, _ = fake_http
    queue.append(FakeResponse(200, {"ok": 1}, headers=quota_headers(5, reset=0)))
    api._request("/x", None)
    import time

    time.sleep(0.01)
    assert api.get_quota_status() is None


def test_fresh_saved_response_is_reused_without_a_request(fake_http):
    queue, calls = fake_http
    queue.append(FakeResponse(200, {"typeMatches": ["first"]}))
    first = api._get("/matches/v1/live", max_age=600)
    assert first["_source"] == "api" and "_cached_at" not in first
    again = api._get("/matches/v1/live", max_age=600)
    assert again["typeMatches"] == ["first"]
    assert again["_cached_at"]  # reused copy says when it was fetched
    assert len(calls) == 1
    queue.append(FakeResponse(200, {"typeMatches": ["second"]}))
    assert api._get("/matches/v1/live", max_age=0)["typeMatches"] == ["second"]
    api._cache_file("/matches/v1/live", None).unlink()


def test_top_stats_and_rankings_parameters(fake_http, monkeypatch):
    queue, calls = fake_http
    monkeypatch.setattr(api, "resolve_match_type_id", lambda fmt: {"ODI": 2}[fmt])
    queue.extend([FakeResponse(200, {"values": []}), FakeResponse(200, {"rank": []})])
    api.get_top_stats("mostRuns", "ODI")
    assert calls[-1]["url"].endswith("/stats/v1/topstats/0")
    assert calls[-1]["params"]["statsType"] == "mostRuns"
    assert str(calls[-1]["params"]["matchType"]) == "2"
    api.get_rankings("bowlers", "Test")
    assert calls[-1]["url"].endswith("/stats/v1/rankings/bowlers")
    assert calls[-1]["params"]["formatType"] == "test"
    for f in api.API_CACHE_DIR.glob("stats_v1_*.json"):
        f.unlink()


def test_player_search_strips_name(fake_http):
    queue, calls = fake_http
    queue.append(FakeResponse(200, {"player": []}))
    api.search_player("  Kohli ")
    assert calls[-1]["params"] == {"plrN": "Kohli"}
    for f in api.API_CACHE_DIR.glob("stats_v1_player_search*.json"):
        f.unlink()
