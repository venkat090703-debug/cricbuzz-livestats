"""Fetch data from the Cricbuzz RapidAPI and load it into the database.

Usage:
    python scripts/load_from_api.py --limit 20
    python scripts/load_from_api.py --limit 5 --players 10 --sleep 1

What it does (every call goes through utils/api_client.py):
    1. international series list           -> series
    2. recent matches (international only)  -> teams, venues, matches
    3. match info + scorecard per match     -> toss/result, batting & bowling
    4. squads of the teams seen             -> players (roles, styles)
    5. profile + career stats per player    -> players, player_career_stats

Re-running is safe: every row is upserted (no duplicates). The free RapidAPI
plan allows only ~200 requests a month, so use --limit / --players to control
how many calls are made. Responses saved recently are reused without a
request, and loading stops (keeping what was loaded) when the monthly
reserve is reached. Each real call is followed by a short sleep (--sleep).

Rough cost: 2 + 2 per match + 1 per new venue/team + 3 per player.
The defaults (--limit 5 --players 5) use about 30 requests.
"""

import argparse
import os
import sys
import time
from pathlib import Path

os.environ.setdefault("OPENBLAS_NUM_THREADS", "1")
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from utils import api_client as api  # noqa: E402
from utils import etl  # noqa: E402
from utils.config import get_api_key  # noqa: E402
from utils.db_connection import DatabaseError, get_table_names  # noqa: E402


class StopLoading(Exception):
    """Raised when the monthly API quota (or its reserve) is reached."""


class Loader:
    """Runs the ETL steps and keeps track of API calls and errors."""

    def __init__(self, sleep_seconds: float):
        """Create a loader that pauses ``sleep_seconds`` after every API call."""
        self.sleep_seconds = sleep_seconds
        self.summary = etl.LoadSummary()
        self.api_calls = 0
        self.reused = 0
        self.errors: list[str] = []
        self.known_series: set[int] = set()
        self.known_venues: set[int] = set()
        self.team_names: dict[int, str] = {}

    def call(self, func, *args):
        """Call one api_client function, sleep, and record failures.

        Returns:
            The JSON response, or None if the call failed.
        """
        try:
            data = func(*args)
        except api.QuotaExceededError as exc:
            raise StopLoading(str(exc)) from exc
        except api.CricbuzzAPIError as exc:
            self.errors.append(f"{func.__name__}{args}: {exc}")
            time.sleep(self.sleep_seconds)
            return None
        if isinstance(data, dict) and data.get("_source") == "cache":
            # The API failed but an older saved copy exists.
            if "quota" in str(data.get("_error", "")).lower():
                raise StopLoading(data["_error"])
            print(f"    (using cached response for {func.__name__}{args})")
            self.reused += 1
        elif isinstance(data, dict) and data.get("_cached_at"):
            self.reused += 1  # fresh saved response reused - no request made
        else:
            self.api_calls += 1
            time.sleep(self.sleep_seconds)
        return data

    def load_series(self) -> None:
        """Step 1: international series."""
        print("[1/5] Series ...")
        data = self.call(api.get_series_list)
        for series in etl.parse_series_list(data or {}):
            etl.save_series(series, self.summary)
            self.known_series.add(series["series_id"])

    def load_venue(self, venue_id: int, fallback: dict) -> int | None:
        """Fetch and upsert a venue once per run. Returns the venue id or None."""
        if not venue_id:
            return None
        if venue_id not in self.known_venues:
            venue = etl.parse_venue(self.call(api.get_venue, venue_id) or {})
            if not venue.get("venue_name"):
                venue = {
                    "venue_name": fallback.get("venue"),
                    "city": fallback.get("city"),
                    "country": fallback.get("country"),
                    "capacity": fallback.get("capacity"),
                }
            etl.save_venue(venue_id, venue, self.summary)
            self.known_venues.add(venue_id)
        return venue_id

    def load_matches(self, limit: int) -> set[int]:
        """Steps 2-3: recent international matches with info + scorecards.

        Returns:
            The set of team ids seen (used to load squads).
        """
        print(f"[2/5] Recent matches (limit {limit}) ...")
        recent = etl.parse_match_list(self.call(api.get_recent_matches) or {})
        international = [
            m
            for m in recent
            if str(m["category"]).lower().startswith("international") and m["format"]
        ]
        print(
            f"      {len(recent)} recent matches, {len(international)} international with a "
            f"supported format"
        )
        teams_seen: set[int] = set()

        print("[3/5] Match info + scorecards ...")
        for match in international[:limit]:
            info = etl.parse_match_info(self.call(api.get_match_info, match["match_id"]) or {})
            merged = {**match, **{k: v for k, v in info.items() if v not in (None, "")}}
            merged["format"] = match["format"]

            etl.save_team(
                merged["team1_id"], merged["team1"], merged.get("team1_short"), self.summary
            )
            etl.save_team(
                merged["team2_id"], merged["team2"], merged.get("team2_short"), self.summary
            )
            teams_seen.update(t for t in (merged["team1_id"], merged["team2_id"]) if t)
            self.team_names[merged["team1_id"]] = merged["team1"]
            self.team_names[merged["team2_id"]] = merged["team2"]

            if merged.get("series_id") and merged["series_id"] not in self.known_series:
                etl.save_series(
                    {
                        "series_id": merged["series_id"],
                        "series_name": merged.get("series_name") or "Unknown series",
                    },
                    self.summary,
                )
                self.known_series.add(merged["series_id"])
            merged["series_id_db"] = merged.get("series_id")
            merged["venue_id_db"] = self.load_venue(merged.get("venue_id"), merged)

            if not etl.save_match(merged, self.summary):
                self.errors.append(f"match {match['match_id']}: skipped (missing teams/format)")
                continue
            scorecard = etl.parse_scorecard(self.call(api.get_scorecard, match["match_id"]) or {})
            etl.save_scorecard(merged, scorecard, self.summary)
            print(
                f"      - {merged['team1']} vs {merged['team2']} ({merged['format']}): "
                f"{len(scorecard)} innings"
            )
        return teams_seen

    def load_squads(self, team_ids: set[int]) -> list[int]:
        """Step 4: team squads. Returns player ids found in the squads."""
        print(f"[4/5] Squads for {len(team_ids)} teams ...")
        player_ids = []
        for team_id in sorted(team_ids):
            for player in etl.parse_team_players(self.call(api.get_team_players, team_id) or {}):
                player["team_id"] = team_id
                player["country"] = self.team_names.get(team_id)
                etl.save_player(player, self.summary)
                player_ids.append(player["player_id"])
        return player_ids

    def load_players(self, player_ids: list[int], max_players: int) -> None:
        """Step 5: player profiles and career stats."""
        chosen = list(dict.fromkeys(player_ids))[:max_players]
        print(f"[5/5] Profiles + career stats for {len(chosen)} players ...")
        for player_id in chosen:
            profile = etl.parse_player_profile(self.call(api.get_player_info, player_id) or {})
            if profile.get("player_id"):
                etl.save_player(profile, self.summary)
            batting = etl.parse_career_table(self.call(api.get_player_batting, player_id) or {})
            bowling = etl.parse_career_table(self.call(api.get_player_bowling, player_id) or {})
            etl.save_career_stats(player_id, batting, bowling, self.summary)


def parse_args() -> argparse.Namespace:
    """Read command-line options."""
    parser = argparse.ArgumentParser(description="Load Cricbuzz RapidAPI data into the database.")
    parser.add_argument(
        "--limit",
        type=int,
        default=5,
        help="maximum number of recent matches to load (default 5, ~2 requests each)",
    )
    parser.add_argument(
        "--players",
        type=int,
        default=5,
        help="maximum number of player profiles/career stats to load (default 5, 3 requests each)",
    )
    parser.add_argument(
        "--sleep", type=float, default=0.6, help="seconds to wait after each API call (default 0.6)"
    )
    parser.add_argument("--skip-series", action="store_true", help="do not load the series list")
    return parser.parse_args()


def main() -> int:
    """Run the full ETL and print a summary. Returns the process exit code."""
    args = parse_args()
    if not get_api_key():
        print("[INFO] RAPIDAPI_KEY is not set - only previously cached responses can be used.")
    loader = Loader(args.sleep)
    try:
        if "matches" not in get_table_names():
            print("[ERROR] Tables not found. Run `python scripts/init_db.py` first.")
            return 1
        if not args.skip_series:
            loader.load_series()
        teams = loader.load_matches(max(args.limit, 0))
        squad_players = loader.load_squads(teams)
        loader.load_players(squad_players, max(args.players, 0))
    except DatabaseError as exc:
        print(f"[ERROR] {exc}")
        return 1
    except StopLoading as exc:
        print(f"\n[STOP] {exc}\n       Everything loaded before this point has been saved.")

    print("\n===== Load summary =====")
    frame = loader.summary.as_frame()
    print(frame.to_string(index=False) if not frame.empty else "No rows loaded.")
    print(f"API requests made: {loader.api_calls} (saved responses reused: {loader.reused})")
    quota = api.get_quota_status()
    if quota:
        limit = f" of {quota['limit']}" if quota.get("limit") else ""
        print(f"API requests left this month: {quota['remaining']}{limit}")
    if loader.errors:
        print(f"\n{len(loader.errors)} problem(s):")
        for message in loader.errors[:20]:
            print(f"  - {message}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
