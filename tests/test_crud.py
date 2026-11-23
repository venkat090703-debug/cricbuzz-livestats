"""Tests for utils/crud.py (create / read / update / delete + validation)."""

from datetime import date, timedelta

import pytest

from utils import crud
from utils.db_connection import execute, run_query

PLAYER_ID = 123_456
MATCH_ID = 654_321


@pytest.fixture
def cleanup():
    """Remove the test player / match even when a test fails half-way."""
    yield
    for table in ("batting_scorecard", "bowling_scorecard"):
        execute(
            f"DELETE FROM {table} WHERE match_id = :m OR player_id = :p",
            {"m": MATCH_ID, "p": PLAYER_ID},
        )
    execute("DELETE FROM player_career_stats WHERE player_id = :p", {"p": PLAYER_ID})
    execute("DELETE FROM matches WHERE match_id = :m", {"m": MATCH_ID})
    execute("DELETE FROM players WHERE player_id = :p", {"p": PLAYER_ID})


def player(**overrides) -> dict:
    values = {
        "player_id": PLAYER_ID,
        "full_name": "Test Player",
        "country": "India",
        "team_id": 2,
        "playing_role": "Bowler",
        "batting_style": "Right-hand bat",
        "bowling_style": "Right-arm fast",
        "date_of_birth": date(1995, 5, 5),
    }
    return {**values, **overrides}


def match(**overrides) -> dict:
    values = {
        "match_id": MATCH_ID,
        "match_description": "Test match",
        "match_format": "ODI",
        "team1_id": 2,
        "team2_id": 4,
        "match_date": date(2025, 1, 1),
        "status": "Completed",
        "toss_winner_id": 2,
        "toss_decision": "bat",
        "winner_id": 4,
        "victory_type": "runs",
        "victory_margin": 25,
    }
    return {**values, **overrides}


# --------------------------------------------------------------------------
# Players
# --------------------------------------------------------------------------
def test_player_full_lifecycle(cleanup):
    created = crud.create_player(player())
    assert created.ok, created.message
    assert created.statements and created.statements[0][0].startswith("INSERT INTO players")

    record = crud.get_record("Players", PLAYER_ID)
    assert record["full_name"] == "Test Player"
    assert record["data_source"] == "manual"
    assert record["date_of_birth"] == date(1995, 5, 5)

    frame, total, _sql, _params = crud.get_players(search="test pla")
    assert total >= 1 and PLAYER_ID in frame.player_id.tolist()
    frame, total, _sql, _params = crud.get_players(filters={"data_source": "manual"})
    assert PLAYER_ID in frame.player_id.tolist()

    updated = crud.update_player(PLAYER_ID, player(full_name="  Renamed  "))
    assert updated.ok, updated.message
    assert crud.get_record("Players", PLAYER_ID)["full_name"] == "Renamed"

    deleted = crud.delete_player(PLAYER_ID)
    assert deleted.ok, deleted.message
    assert not crud.record_exists("Players", PLAYER_ID)


@pytest.mark.parametrize(
    "overrides, message",
    [
        ({"full_name": "   "}, "Full name is required"),
        ({"playing_role": None}, "Playing role is required"),
        ({"playing_role": "Captain"}, "Playing role must be one of"),
        ({"player_id": 0}, "at least 1"),
        ({"full_name": "x" * 151}, "at most 150 characters"),
        ({"date_of_birth": date.today() + timedelta(days=1)}, "cannot be in the future"),
        ({"date_of_birth": date(1850, 1, 1)}, "cannot be before"),
    ],
)
def test_player_validation(cleanup, overrides, message):
    result = crud.create_player(player(**overrides))
    assert not result.ok
    assert message in result.message


def test_duplicate_player_id_rejected(cleanup):
    assert crud.create_player(player()).ok
    again = crud.create_player(player(full_name="Someone else"))
    assert not again.ok
    assert "already exists" in again.message


def test_update_missing_record(cleanup):
    result = crud.update_player(PLAYER_ID, player())
    assert not result.ok
    assert "no longer exists" in result.message


def test_player_with_scorecards_needs_cascade(cleanup):
    seeded = int(run_query("SELECT player_id FROM batting_scorecard LIMIT 1").player_id[0])
    blocked = crud.delete_player(seeded)
    assert not blocked.ok
    assert "referenced by" in blocked.message
    assert crud.record_exists("Players", seeded)


# --------------------------------------------------------------------------
# Matches
# --------------------------------------------------------------------------
def test_match_create_update_and_cascade_delete(cleanup):
    created = crud.create_match(match())
    assert created.ok, created.message

    execute(
        "INSERT INTO batting_scorecard (match_id, innings_no, player_id, team_id, "
        "batting_position, runs, balls_faced, data_source) "
        "VALUES (:m, 1, :p, 2, 1, 10, 12, 'manual')",
        {"m": MATCH_ID, "p": int(run_query("SELECT MIN(player_id) AS p FROM players").p[0])},
    )
    assert crud.dependencies("Matches", MATCH_ID) == {"batting_scorecard.match_id": 1}

    updated = crud.update_match(MATCH_ID, match(victory_margin=30))
    assert updated.ok, updated.message
    assert crud.get_record("Matches", MATCH_ID)["victory_margin"] == 30

    blocked = crud.delete_match(MATCH_ID)
    assert not blocked.ok
    done = crud.delete_match(MATCH_ID, cascade=True)
    assert done.ok, done.message
    assert "1 dependent row" in done.message
    assert run_query("SELECT 1 FROM batting_scorecard WHERE match_id = :m", {"m": MATCH_ID}).empty


@pytest.mark.parametrize(
    "overrides, message",
    [
        (
            {"team2_id": 2, "winner_id": None, "toss_winner_id": None, "victory_type": None},
            "must be different",
        ),
        ({"winner_id": 9}, "Winner must be one of the two playing teams"),
        ({"toss_winner_id": 9}, "Toss winner must be one of the two playing teams"),
        ({"toss_decision": None}, "Choose the toss decision"),
        ({"status": "Live"}, "Only a Completed match can have a winner"),
        ({"victory_type": "tie"}, "cannot have a winner"),
        ({"victory_type": "wickets", "victory_margin": 11}, "more than 10 wickets"),
        ({"victory_margin": None}, "Enter the victory margin"),
        ({"victory_margin": 0}, "winning margin must be at least 1"),
        (
            {
                "status": "Upcoming",
                "winner_id": None,
                "victory_type": "draw",
                "victory_margin": None,
            },
            "Only a Completed match can have a result",
        ),
        ({"match_format": "T10"}, "Format must be one of"),
    ],
)
def test_match_validation(cleanup, overrides, message):
    result = crud.create_match(match(**overrides))
    assert not result.ok
    assert message in result.message


def test_match_read_filters_and_paging():
    frame, total, sql, params = crud.get_matches(
        filters={"match_format": "Test"}, limit=5, offset=5
    )
    assert total > 10
    assert len(frame) == 5
    assert set(frame.match_format) == {"Test"}
    assert "LIMIT :limit OFFSET :offset" in sql
    assert params["offset"] == 5


# --------------------------------------------------------------------------
# Teams & venues are protected
# --------------------------------------------------------------------------
def test_team_with_matches_cannot_be_deleted_even_with_cascade():
    result = crud.delete("Teams", 2, cascade=True)
    assert not result.ok
    assert crud.record_exists("Teams", 2)


def test_venue_and_team_create_delete():
    venue_id = crud.next_id("Venues")
    assert crud.create(
        "Venues", {"venue_id": venue_id, "venue_name": "Test Ground", "capacity": 5000}
    ).ok
    assert not crud.create(
        "Venues", {"venue_id": venue_id + 1, "venue_name": "Too big", "capacity": 999_999}
    ).ok
    assert crud.delete("Venues", venue_id).ok

    team_id = crud.next_id("Teams")
    assert crud.create(
        "Teams", {"team_id": team_id, "team_name": "Test XI", "team_type": "league"}
    ).ok
    assert crud.delete("Teams", team_id).ok


def test_unknown_record_delete():
    result = crud.delete("Players", 999_999_999)
    assert not result.ok
    assert "does not exist" in result.message


def test_fk_and_filter_options():
    teams = crud.get_fk_options(("teams", "team_id", "team_name"))
    assert (2, "India") in teams
    options = crud.get_filter_options("Players")
    assert "Bowler" in options["playing_role"]
    assert "India" in options["country"]
    assert crud.record_choices("Matches", limit=3)[0][1][:2] == "20"  # "2025-.. - description"
