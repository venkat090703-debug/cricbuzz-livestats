"""Import legends of every team and India's 2011 / 2023 World Cup players, then tag them.

Usage:
    python scripts/load_legends.py --dry-run          # plan + cost, no API requests
    python scripts/load_legends.py --tag-only         # tag players already saved, no API
    python scripts/load_legends.py                    # import (stops at the quota reserve)
    python scripts/load_legends.py --max-requests 60  # spend at most ~60 requests
    python scripts/load_legends.py --group india      # only the India World Cup players

Order follows the app's preference: ⭐ legends first, then 🇮🇳 India's World Cup
squads (see utils/player_groups.py). For each player:

    * not in the database yet -> 1 search + profile + career batting + bowling (~4 requests)
    * already saved, no career stats -> career batting + bowling (2 requests)
    * already has career stats -> nothing to fetch (0 requests), just tagged

Re-running is safe and resumes where it stopped: finished players cost nothing.
The free RapidAPI plan allows ~200 requests a month, so the full list may need
two months - run it again after the monthly reset.
"""

import argparse
import os
import sys
from pathlib import Path

os.environ.setdefault("OPENBLAS_NUM_THREADS", "1")
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from utils import api_client as api  # noqa: E402
from utils import etl  # noqa: E402
from utils.config import get_api_key  # noqa: E402
from utils.db_connection import DatabaseError, execute, run_query  # noqa: E402
from utils.player_groups import (  # noqa: E402
    TAG_LABELS,
    normalize,
    pick_search_result,
    wanted_players,
)


def find_saved(name: str) -> dict | None:
    """The saved real player with exactly this name (case-insensitive), if any."""
    frame = run_query(
        "SELECT p.player_id, p.full_name, "
        "(SELECT COUNT(*) FROM player_career_stats c WHERE c.player_id = p.player_id "
        " AND c.data_source = 'api') AS careers "
        "FROM players p WHERE LOWER(p.full_name) = :n AND p.data_source <> 'seed' "
        "ORDER BY p.player_id LIMIT 1",
        {"n": name.strip().lower()},
    )
    return None if frame.empty else frame.iloc[0].to_dict()


def tag(player_id: int, tags: list[str]) -> None:
    """Store the player's tags (ignores tags already stored)."""
    for value in tags:
        exists = run_query(
            "SELECT 1 FROM player_tags WHERE player_id = :p AND tag = :t",
            {"p": int(player_id), "t": value},
        )
        if exists.empty:
            execute(
                "INSERT INTO player_tags (player_id, tag) VALUES (:p, :t)",
                {"p": int(player_id), "t": value},
            )


def cost(saved: dict | None) -> int:
    """Estimated API requests needed for one player."""
    if saved is None:
        return 4
    return 0 if saved["careers"] else 2


def parse_args() -> argparse.Namespace:
    """Read the command-line options."""
    parser = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    parser.add_argument("--dry-run", action="store_true", help="show the plan, no API calls")
    parser.add_argument("--tag-only", action="store_true", help="tag saved players, no API")
    parser.add_argument(
        "--group", choices=["all", "legends", "india"], default="all", help="which players"
    )
    parser.add_argument(
        "--max-requests", type=int, default=None, help="stop before spending more than this"
    )
    parser.add_argument(
        "--only",
        default="",
        help='comma-separated names from the list, e.g. "MS Dhoni, Brian Lara"',
    )
    return parser.parse_args()


def main() -> int:
    """Plan, then import and tag the players. Returns the process exit code."""
    args = parse_args()
    players = wanted_players()
    if args.group == "legends":
        players = [p for p in players if "legend" in p["tags"]]
    elif args.group == "india":
        players = [p for p in players if p["team"] == "India" and set(p["tags"]) - {"legend"}]
    if args.only:
        wanted = {normalize(n) for n in args.only.split(",") if n.strip()}
        players = [p for p in players if normalize(p["name"]) in wanted]
        unknown = wanted - {normalize(p["name"]) for p in players}
        if unknown:
            print(f"[ERROR] Not in utils/player_groups.py: {', '.join(sorted(unknown))}")
            return 1

    try:
        plan = [(p, find_saved(p["name"])) for p in players]
    except DatabaseError as exc:
        print(f"[ERROR] {exc}\nRun: python scripts/init_db.py")
        return 1

    total = sum(cost(saved) for _p, saved in plan)
    quota = api.get_quota_status()
    left = f"{quota['remaining']} left" if quota else "unknown (no recent API call)"
    print(f"{len(plan)} players, estimated {total} API requests. Quota: {left}, ")
    print(f"reserve kept: {api.QUOTA_RESERVE}.\n")

    if args.dry_run or args.tag_only:
        tagged = 0
        for player, saved in plan:
            labels = ", ".join(TAG_LABELS[t] for t in player["tags"])
            if saved is None:
                state = "not in database"
            elif saved["careers"]:
                state = "saved with career stats"
            else:
                state = "saved, no career stats"
            print(f"  {player['name']:<22} {labels:<32} {state:<26} ~{cost(saved)} req")
            if args.tag_only and saved is not None:
                tag(saved["player_id"], player["tags"])
                tagged += 1
        if args.tag_only:
            print(f"\nTagged {tagged} saved player(s). No API requests were made.")
        return 0

    if not get_api_key():
        print("[ERROR] RAPIDAPI_KEY is not set (see .env).")
        return 1

    spent = imported = 0
    skipped: list[str] = []
    for player, saved in plan:
        need = cost(saved)
        if need and args.max_requests is not None and spent + need > args.max_requests:
            print(f"Stopping: --max-requests {args.max_requests} reached.")
            break
        name = player["name"]
        try:
            if saved is None:
                results = etl.parse_player_search(api.search_player(name))
                chosen = pick_search_result(name, player["team"], results)
                spent += 1
                if not chosen:
                    skipped.append(f"{name} (no clear match in Cricbuzz search)")
                    continue
                result = etl.import_player(chosen["id"], chosen)
                spent += 3
                player_id = chosen["id"]
            elif not saved["careers"]:
                result = etl.import_player(saved["player_id"], with_profile=False)
                spent += 2
                player_id = saved["player_id"]
            else:
                tag(saved["player_id"], player["tags"])
                continue
        except api.QuotaExceededError as exc:
            print(f"Stopping: {exc}")
            break
        except api.APIKeyError as exc:
            print(f"[ERROR] {exc}")
            return 1
        except (api.CricbuzzAPIError, DatabaseError) as exc:
            skipped.append(f"{name} ({exc})")
            continue
        tag(player_id, player["tags"])
        imported += 1
        print(f"  ✓ {name:<22} #{player_id}  {result['career_rows']} career row(s)")

    quota = api.get_quota_status()
    print(f"\nImported {imported} player(s), about {spent} API request(s).")
    if skipped:
        print("Skipped:\n  - " + "\n  - ".join(skipped))
    if quota:
        print(f"API requests left this month: {quota['remaining']}")
    left_over = [p["name"] for p, _s in plan if find_saved(p["name"]) is None]
    if left_over:
        print(f"Still to load ({len(left_over)}): run this script again after the monthly reset.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
