"""Tests for player preference groups (utils/player_groups.py) and scripts/load_legends.py."""

import json
import os
import subprocess
import sys

import pandas as pd
import pytest

from tests.conftest import ROOT
from utils.db_connection import execute, run_query
from utils.player_groups import (
    INDIA_WC2011,
    INDIA_WC2023,
    LEGENDS,
    OTHER_PLAYERS,
    TAG_COLUMN,
    apply_preference,
    pick_search_result,
    tag_lookup,
    wanted_players,
)


def test_wanted_players_puts_legends_first_and_merges_tags():
    players = wanted_players()
    names = [p["name"] for p in players]
    assert len(names) == len(set(names))  # Kohli, Dhoni, Ashwin... appear once
    first_india_only = next(i for i, p in enumerate(players) if "legend" not in p["tags"])
    assert all("legend" in p["tags"] for p in players[:first_india_only])
    assert all("legend" not in p["tags"] for p in players[first_india_only:])
    by_name = {p["name"]: p["tags"] for p in players}
    assert by_name["Virat Kohli"] == ["legend", "india_wc2011", "india_wc2023"]
    assert by_name["Ravichandran Ashwin"] == ["india_wc2011", "india_wc2023"]
    assert set(names) == (
        {n for n, _t in LEGENDS}
        | set(INDIA_WC2011)
        | set(INDIA_WC2023)
        | {n for n, _t in OTHER_PLAYERS}
    )
    assert by_name["Ruturaj Gaikwad"] == []  # loaded but untagged
    teams = {t for _n, t in LEGENDS}
    assert {"India", "Australia", "Pakistan", "Sri Lanka", "West Indies"} <= teams


@pytest.mark.parametrize(
    "target, team, results, expected",
    [
        ("MS Dhoni", "India", [{"id": 1, "name": "MS Dhoni", "team": "India"}], 1),
        (  # exact name in the right team wins over the same name elsewhere
            "Ian Botham",
            "England",
            [
                {"id": 1, "name": "Ian Botham", "team": "X"},
                {"id": 2, "name": "Ian Botham", "team": "England"},
            ],
            2,
        ),
        ("Sreesanth", "India", [{"id": 7, "name": "S Sreesanth", "team": "India"}], 7),
        (  # two possible Singhs -> not safe to guess
            "Yuvraj Singh",
            "India",
            [
                {"id": 1, "name": "Rinku Singh", "team": "India"},
                {"id": 2, "name": "RP Singh", "team": "India"},
            ],
            None,
        ),
        (
            "Inzamam-ul-Haq",
            "Pakistan",
            [{"id": 3, "name": "Inzamam ul Haq", "team": "Pakistan"}],
            3,
        ),
    ],
)
def test_pick_search_result(target, team, results, expected):
    chosen = pick_search_result(target, team, results)
    assert (chosen or {}).get("id") == expected


def test_apply_preference_tags_and_breaks_ties_only():
    frame = pd.DataFrame(
        {
            "full_name": ["Nobody", "Indian WC", "Legend", "Top Scorer"],
            "runs": [100, 100, 100, 50],
        }
    )
    lookup = {"Legend": ["legend"], "Indian WC": ["india_wc2023"], "Top Scorer": ["legend"]}
    out = apply_preference(frame, lookup)
    assert list(out.full_name) == ["Legend", "Indian WC", "Nobody", "Top Scorer"]
    assert list(out.columns) == ["full_name", TAG_COLUMN, "runs"]
    assert out[TAG_COLUMN].tolist() == ["⭐ Legend", "🇮🇳 2023 WC", "", "⭐ Legend"]
    # Different values: the query's order is never changed.
    ordered = pd.DataFrame({"full_name": ["Nobody", "Legend"], "runs": [200, 100]})
    assert list(apply_preference(ordered, lookup).full_name) == ["Nobody", "Legend"]
    # Empty numbers (NaN / None) must not break the tie check (Q11's overall average).
    gaps = pd.DataFrame(
        {"full_name": ["Nobody", "Legend"], "runs": [10, 10], "avg": [float("nan")] * 2}
    )
    assert list(apply_preference(gaps, lookup).full_name) == ["Legend", "Nobody"]
    # No tagged player -> frame unchanged (no tags column).
    assert TAG_COLUMN not in apply_preference(ordered, {"Someone": ["legend"]}).columns


# --------------------------------------------------------------------------
# scripts/load_legends.py
# --------------------------------------------------------------------------
@pytest.fixture
def dhoni():
    execute(
        "INSERT INTO players (player_id, full_name, country, data_source) "
        "VALUES (265, 'MS Dhoni', 'India', 'manual')"
    )
    yield 265
    execute("DELETE FROM player_tags WHERE player_id = 265")
    execute("DELETE FROM players WHERE player_id = 265")


def test_dry_run_and_tag_only_make_no_api_calls(run_script, dhoni):
    plan = run_script("scripts/load_legends.py", "--dry-run")
    assert "MS Dhoni" in plan.stdout and "saved, no career stats" in plan.stdout
    assert "estimated" in plan.stdout
    assert run_query("SELECT 1 FROM player_tags WHERE player_id = 265").empty

    run_script("scripts/load_legends.py", "--tag-only")
    tags = set(run_query("SELECT tag FROM player_tags WHERE player_id = 265").tag)
    assert tags == {"legend", "india_wc2011"}
    assert tag_lookup()["MS Dhoni"]


@pytest.fixture
def sachin_cleanup():
    yield
    execute("DELETE FROM player_tags WHERE player_id = 25")
    execute("DELETE FROM player_career_stats WHERE player_id = 25")
    execute("DELETE FROM players WHERE player_id = 25")


def test_loader_imports_and_tags_first_legend(api_cache, sachin_cleanup):
    samples = ROOT / "tests" / "real_samples"
    api_cache(
        {
            ("/stats/v1/player/search", (("plrN", "Sachin Tendulkar"),)): {
                "player": [
                    {
                        "id": "25",
                        "name": "Sachin Tendulkar",
                        "teamName": "India",
                        "dob": "1973-04-24",
                    }
                ]
            },
            "/stats/v1/player/25": {
                "id": "25",
                "name": "Sachin Tendulkar",
                "role": "Batsman",
                "bat": "Right Handed Bat",
                "intlTeam": "India",
            },
            "/stats/v1/player/25/batting": json.loads(
                (samples / "career_batting.json").read_text("utf-8")
            ),
            "/stats/v1/player/25/bowling": json.loads(
                (samples / "career_bowling.json").read_text("utf-8")
            ),
        }
    )
    # A fake key lets the client use the saved responses; --max-requests 4 stops
    # before the 2nd player, so nothing ever reaches the network.
    env = {**os.environ, "RAPIDAPI_KEY": "fake-key-for-tests"}
    result = subprocess.run(
        [sys.executable, "scripts/load_legends.py", "--group", "legends", "--max-requests", "4"],
        cwd=ROOT,
        env=env,
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
    )
    assert result.returncode == 0, result.stdout + result.stderr
    assert "Sachin Tendulkar" in result.stdout and "--max-requests 4 reached" in result.stdout
    player = run_query("SELECT * FROM players WHERE player_id = 25").iloc[0]
    assert (player.full_name, player.playing_role, player.country) == (
        "Sachin Tendulkar",
        "Batsman",
        "India",
    )
    tags = set(run_query("SELECT tag FROM player_tags WHERE player_id = 25").tag)
    assert tags == {"legend", "india_wc2011"}
    assert not run_query("SELECT 1 FROM player_career_stats WHERE player_id = 25").empty
