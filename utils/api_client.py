"""Client for the Cricbuzz Cricket API on RapidAPI.

STRICT API RULE: this is the ONLY file in the project that makes external
HTTP calls, and the ONLY host it talks to is ``cricbuzz-cricket.p.rapidapi.com``
(with the ``x-rapidapi-key`` / ``x-rapidapi-host`` headers). No other
cricket API, library or web scraping is used anywhere.

Features:
    * one private ``_get`` helper with a 10 s timeout and retry + exponential
      backoff (max 3 attempts) on HTTP 429 / 5xx / network errors
    * clear exceptions for a bad key (401/403) and an exhausted quota
    * every successful response is saved under ``data/api_cache/``; if the
      API fails (or no key is configured) the last cached copy is returned
      instead, tagged with ``"_source": "cache"`` so the UI can say so
    * inside Streamlit, results are cached with ``st.cache_data``
      (ttl=60 s for live data, ttl=3600 s for stats)
"""

import functools
import hashlib
import json
import re
import time
from datetime import datetime
from pathlib import Path

import requests

from utils.config import API_CACHE_DIR, get_api_key, running_in_streamlit

# ---------------------------------------------------------------------------
# Constants
# ---------------------------------------------------------------------------
RAPIDAPI_HOST = "cricbuzz-cricket.p.rapidapi.com"
BASE_URL = f"https://{RAPIDAPI_HOST}"
REQUEST_TIMEOUT = 10  # seconds
MAX_RETRIES = 3  # attempts per request
BACKOFF_SECONDS = 1.5  # first wait; doubles after every failed attempt
LIVE_TTL = 60  # st.cache_data ttl for live / recent / upcoming
STATS_TTL = 3600  # st.cache_data ttl for stats / players / series

# Our format names -> values used by the API.
RANKING_FORMATS = {"Test": "test", "ODI": "odi", "T20I": "t20"}
DEFAULT_TOPSTATS_MATCH_TYPES = {"Test": 1, "ODI": 2, "T20I": 3}
RANKING_CATEGORIES = ("batsmen", "bowlers", "allrounders", "teams")

BATTING_STATS = {
    "Most Runs": "mostRuns",
    "Highest Score": "highestScore",
    "Best Batting Average": "highestAvg",
    "Most Hundreds": "mostHundreds",
    "Most Sixes": "mostSixes",
}
BOWLING_STATS = {
    "Most Wickets": "mostWickets",
    "Best Bowling (innings)": "bestBowlingInnings",
    "Best Economy": "lowestEcon",
}


# ---------------------------------------------------------------------------
# Exceptions
# ---------------------------------------------------------------------------
class CricbuzzAPIError(Exception):
    """Base error for anything that goes wrong talking to the API."""


class APIKeyError(CricbuzzAPIError):
    """The API key is missing, invalid, or not subscribed to the API (401/403)."""


class QuotaExceededError(CricbuzzAPIError):
    """The RapidAPI plan's request quota has been used up."""


# ---------------------------------------------------------------------------
# Cache helpers (data/api_cache/*.json)
# ---------------------------------------------------------------------------
def _cache_file(path: str, params: dict | None) -> Path:
    """Return the cache file path for one endpoint + parameter combination."""
    slug = re.sub(r"[^A-Za-z0-9]+", "_", path).strip("_") or "root"
    if params:
        param_text = json.dumps(params, sort_keys=True)
        slug += "__" + hashlib.md5(param_text.encode("utf-8")).hexdigest()[:10]
    return API_CACHE_DIR / f"{slug}.json"


def _save_cache(path: str, params: dict | None, data) -> None:
    """Save a successful API response to disk (errors are ignored)."""
    try:
        API_CACHE_DIR.mkdir(parents=True, exist_ok=True)
        payload = {
            "saved_at": datetime.now().isoformat(timespec="seconds"),
            "path": path,
            "params": params or {},
            "data": data,
        }
        _cache_file(path, params).write_text(json.dumps(payload), encoding="utf-8")
    except OSError:
        pass  # caching is best-effort; never break the app because of it


def _load_cache(path: str, params: dict | None):
    """Load a cached response.

    Returns:
        ``(data, saved_at)`` or ``(None, None)`` when there is no usable cache.
    """
    file = _cache_file(path, params)
    if not file.is_file():
        return None, None
    try:
        payload = json.loads(file.read_text(encoding="utf-8"))
        return payload.get("data"), payload.get("saved_at")
    except (OSError, ValueError):
        return None, None


def _tag(data, source: str, saved_at: str | None = None, error: str | None = None):
    """Attach metadata (``_source``, ``_cached_at``, ``_error``) to a dict response."""
    if isinstance(data, dict):
        data = dict(data)
        data["_source"] = source
        if saved_at:
            data["_cached_at"] = saved_at
        if error:
            data["_error"] = error
    return data


def cache_file_count() -> int:
    """Return how many cached API responses exist on disk."""
    try:
        return len(list(API_CACHE_DIR.glob("*.json")))
    except OSError:
        return 0


# ---------------------------------------------------------------------------
# Core HTTP helper
# ---------------------------------------------------------------------------
def _is_quota_message(text: str) -> bool:
    """Return True if a RapidAPI error body says the quota is exhausted."""
    lowered = text.lower()
    return "quota" in lowered or "exceeded the" in lowered


def _request(path: str, params: dict | None) -> dict:
    """Call the API with retries. Raises a CricbuzzAPIError subclass on failure."""
    api_key = get_api_key()
    if not api_key:
        raise APIKeyError(
            "No RapidAPI key configured. Add RAPIDAPI_KEY to your .env file (see .env.example)."
        )

    headers = {"x-rapidapi-key": api_key, "x-rapidapi-host": RAPIDAPI_HOST}
    url = f"{BASE_URL}{path}"
    wait = BACKOFF_SECONDS
    last_error: CricbuzzAPIError = CricbuzzAPIError("Unknown API error")

    for attempt in range(1, MAX_RETRIES + 1):
        try:
            response = requests.get(url, headers=headers, params=params, timeout=REQUEST_TIMEOUT)
        except requests.Timeout:
            last_error = CricbuzzAPIError(f"Request timed out after {REQUEST_TIMEOUT}s ({path}).")
        except requests.RequestException as exc:
            last_error = CricbuzzAPIError(f"Network error while calling the API: {exc}")
        else:
            status = response.status_code
            if status == 200:
                if not response.content.strip():
                    return {}  # the API sends an empty body when there is no data
                try:
                    return response.json()
                except ValueError as exc:
                    raise CricbuzzAPIError(f"API returned invalid JSON for {path}.") from exc
            if status == 204 or not response.content:
                return {}
            if status in (401, 403):
                if _is_quota_message(response.text):
                    raise QuotaExceededError("RapidAPI quota exceeded for this month/plan.")
                raise APIKeyError(
                    f"The API rejected the key (HTTP {status}). Check RAPIDAPI_KEY and that "
                    "you are subscribed to the Cricbuzz Cricket API on RapidAPI."
                )
            if status == 429:
                if _is_quota_message(response.text):
                    raise QuotaExceededError(
                        "RapidAPI quota exceeded - the free plan has a small monthly limit."
                    )
                last_error = CricbuzzAPIError("Rate limited by RapidAPI (HTTP 429).")
            elif status >= 500:
                last_error = CricbuzzAPIError(f"Cricbuzz API server error (HTTP {status}).")
            elif status == 404:
                raise CricbuzzAPIError(f"Not found on the API (HTTP 404): {path}")
            else:
                raise CricbuzzAPIError(f"Unexpected API response (HTTP {status}) for {path}.")

        if attempt < MAX_RETRIES:
            time.sleep(wait)
            wait *= 2
    raise last_error


def _get(path: str, params: dict | None = None):
    """GET an endpoint, saving the response and falling back to the cache.

    Args:
        path: API path starting with ``/``, e.g. ``/matches/v1/live``.
        params: Optional query-string parameters.

    Returns:
        Parsed JSON. Dict responses carry ``"_source": "api"`` or ``"cache"``.

    Raises:
        CricbuzzAPIError (or a subclass) if the API fails AND no cache exists.
    """
    try:
        data = _request(path, params)
    except CricbuzzAPIError as exc:
        cached, saved_at = _load_cache(path, params)
        if cached is not None:
            return _tag(cached, "cache", saved_at, str(exc))
        raise
    _save_cache(path, params, data)
    return _tag(data, "api")


# ---------------------------------------------------------------------------
# Streamlit caching decorator
# ---------------------------------------------------------------------------
def _st_cached(ttl: int):
    """Decorator: wrap a function with ``st.cache_data(ttl)`` inside Streamlit.

    Outside Streamlit (scripts) the original function is called directly.
    Exceptions are never cached by Streamlit, so a failed call is retried on
    the next rerun.
    """

    def decorator(func):
        """Build the cached and plain variants of ``func``."""
        cached_func = None

        @functools.wraps(func)
        def wrapper(*args, **kwargs):
            """Dispatch to the cached variant only when Streamlit is running."""
            nonlocal cached_func
            if not running_in_streamlit():
                return func(*args, **kwargs)
            if cached_func is None:
                import streamlit as st

                cached_func = st.cache_data(ttl=ttl, show_spinner=False)(func)
            return cached_func(*args, **kwargs)

        return wrapper

    return decorator


# ---------------------------------------------------------------------------
# Matches
# ---------------------------------------------------------------------------
@_st_cached(LIVE_TTL)
def get_live_matches() -> dict:
    """Live matches: ``GET /matches/v1/live``."""
    return _get("/matches/v1/live")


@_st_cached(LIVE_TTL)
def get_recent_matches() -> dict:
    """Recently completed matches: ``GET /matches/v1/recent``."""
    return _get("/matches/v1/recent")


@_st_cached(LIVE_TTL)
def get_upcoming_matches() -> dict:
    """Upcoming matches: ``GET /matches/v1/upcoming``."""
    return _get("/matches/v1/upcoming")


@_st_cached(LIVE_TTL)
def get_match_info(match_id: int) -> dict:
    """Match centre info (teams, venue, toss, result): ``GET /mcenter/v1/{id}``."""
    return _get(f"/mcenter/v1/{int(match_id)}")


def _get_with_fallback(primary: str, alternate: str):
    """GET ``primary``; if that endpoint fails, try ``alternate`` once.

    A bad key or exhausted quota would fail for both paths, so in that case
    only the alternate path's cached copy is checked (no extra request).
    """
    try:
        return _get(primary)
    except CricbuzzAPIError as exc:
        if isinstance(exc, (APIKeyError, QuotaExceededError)):
            cached, saved_at = _load_cache(alternate, None)
            if cached is not None:
                return _tag(cached, "cache", saved_at, str(exc))
            raise
        return _get(alternate)


@_st_cached(LIVE_TTL)
def get_scorecard(match_id: int) -> dict:
    """Full scorecard: ``GET /mcenter/v1/{id}/scard`` (falls back to ``/hscard``)."""
    mid = int(match_id)
    return _get_with_fallback(f"/mcenter/v1/{mid}/scard", f"/mcenter/v1/{mid}/hscard")


@_st_cached(LIVE_TTL)
def get_commentary(match_id: int) -> dict:
    """Commentary + mini score (current batters/bowler): ``/mcenter/v1/{id}/hcomm``.

    Falls back to the older ``/comm`` path.
    """
    mid = int(match_id)
    return _get_with_fallback(f"/mcenter/v1/{mid}/hcomm", f"/mcenter/v1/{mid}/comm")


# ---------------------------------------------------------------------------
# Stats & rankings
# ---------------------------------------------------------------------------
@_st_cached(STATS_TTL)
def get_top_stats_filters() -> dict:
    """Available top-stat filters (match types, years...): ``/stats/v1/topstats``."""
    return _get("/stats/v1/topstats")


def resolve_match_type_id(format_type: str) -> int:
    """Map 'Test' / 'ODI' / 'T20I' to the API's numeric ``matchType`` filter.

    The id is looked up in the filter list returned by the API when available
    (it is cached), otherwise the commonly used defaults 1/2/3 are used.
    """
    default = DEFAULT_TOPSTATS_MATCH_TYPES.get(format_type, 1)
    try:
        filters = get_top_stats_filters()
    except CricbuzzAPIError:
        return default
    block = filters.get("filter", filters) if isinstance(filters, dict) else {}
    options = block.get("matchtype") or block.get("matchType") or block.get("matchTypes") or []
    wanted = {"Test": "test", "ODI": "odi", "T20I": "t20"}.get(format_type, "")
    for option in options if isinstance(options, list) else []:
        if not isinstance(option, dict):
            continue
        label = str(option.get("matchTypeDesc") or option.get("matchtypedesc") or "").lower()
        value = option.get("id") or option.get("matchTypeId") or option.get("matchtypeid")
        if wanted and label.startswith(wanted) and str(value).isdigit():
            return int(value)
    return default


@_st_cached(STATS_TTL)
def get_top_stats(stats_type: str, format_type: str = "ODI") -> dict:
    """Top player records, e.g. most runs: ``/stats/v1/topstats/0?statsType=...``.

    Args:
        stats_type: API stat key such as ``mostRuns``, ``mostWickets``,
            ``highestScore``, ``highestAvg``, ``mostHundreds``, ``mostSixes``,
            ``bestBowlingInnings`` or ``lowestEcon``.
        format_type: 'Test', 'ODI' or 'T20I'.
    """
    params = {"statsType": stats_type, "matchType": resolve_match_type_id(format_type)}
    return _get("/stats/v1/topstats/0", params)


@_st_cached(STATS_TTL)
def get_rankings(category: str = "batsmen", format_type: str = "ODI") -> dict:
    """ICC rankings: ``/stats/v1/rankings/{category}?formatType=odi``.

    Args:
        category: 'batsmen', 'bowlers', 'allrounders' or 'teams'.
        format_type: 'Test', 'ODI' or 'T20I'.
    """
    if category not in RANKING_CATEGORIES:
        raise ValueError(f"Unknown ranking category: {category}")
    params = {"formatType": RANKING_FORMATS.get(format_type, "odi")}
    return _get(f"/stats/v1/rankings/{category}", params)


# ---------------------------------------------------------------------------
# Players
# ---------------------------------------------------------------------------
@_st_cached(STATS_TTL)
def search_player(name: str) -> dict:
    """Search players by name: ``/stats/v1/player/search?plrN={name}``."""
    return _get("/stats/v1/player/search", {"plrN": name.strip()})


@_st_cached(STATS_TTL)
def get_player_info(player_id: int) -> dict:
    """Player profile (role, styles, DOB, team): ``/stats/v1/player/{id}``."""
    return _get(f"/stats/v1/player/{int(player_id)}")


@_st_cached(STATS_TTL)
def get_player_batting(player_id: int) -> dict:
    """Career batting table per format: ``/stats/v1/player/{id}/batting``."""
    return _get(f"/stats/v1/player/{int(player_id)}/batting")


@_st_cached(STATS_TTL)
def get_player_bowling(player_id: int) -> dict:
    """Career bowling table per format: ``/stats/v1/player/{id}/bowling``."""
    return _get(f"/stats/v1/player/{int(player_id)}/bowling")


# ---------------------------------------------------------------------------
# Series, venues, teams
# ---------------------------------------------------------------------------
@_st_cached(STATS_TTL)
def get_series_list() -> dict:
    """International series list: ``/series/v1/international``."""
    return _get("/series/v1/international")


@_st_cached(STATS_TTL)
def get_venue(venue_id: int) -> dict:
    """Venue details (city, country, capacity): ``/venues/v1/{id}``."""
    return _get(f"/venues/v1/{int(venue_id)}")


@_st_cached(STATS_TTL)
def get_team_players(team_id: int) -> dict:
    """Squad / player list of a team: ``/teams/v1/{team_id}/players``."""
    return _get(f"/teams/v1/{int(team_id)}/players")


def clear_streamlit_cache() -> None:
    """Clear every ``st.cache_data`` entry (used by the 'Refresh data' button)."""
    if running_in_streamlit():
        import streamlit as st

        st.cache_data.clear()
