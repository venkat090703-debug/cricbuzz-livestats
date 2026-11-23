"""Parser tests on trimmed copies of REAL Cricbuzz API responses (tests/real_samples/).

These samples were captured from the live API in November 2026, so they pin
down the exact JSON shapes the app has to handle (flat lowercase keys, numbers
sent as strings, "True"/"False" strings, toss text in ``status`` ...).
"""

import json
from datetime import date
from pathlib import Path

import pytest

from utils import etl
from utils.db_connection import execute, run_query

SAMPLES = Path(__file__).parent / "real_samples"


def sample(name: str):
    return json.loads((SAMPLES / f"{name}.json").read_text(encoding="utf-8"))


def test_recent_match_list():
    matches = etl.parse_match_list(sample("recent"))
    first = matches[0]
    assert first["match_id"] == 161285
    assert first["format"] == "Test"
    assert first["status"] == "Match drawn"
    assert first["team1_score"] == "368 (120.6) & 239/5 (119.6)"
    assert first["venue"] == "Basin Reserve"
    # league / domestic matches are listed but never get an international format
    assert all(m["format"] is None for m in matches if m["category"] in ("League", "Domestic"))


def test_flat_match_info_ignores_toss_text_in_status():
    info = etl.parse_match_info(sample("match_info_flat"))
    assert info["status"] == ""  # the API put "India opt to bowl" there
    assert info["toss_winner_name"] == "India"
    assert info["toss_decision"] == "bowl"
    assert (info["team1_id"], info["team2_id"]) == (13, 2)
    assert info["format"] == "Test"
    assert (info["venue"], info["capacity"]) == ("Basin Reserve", 11600)


def test_flat_scorecard_with_string_values():
    innings = etl.parse_scorecard(sample("scorecard_flat"))
    assert len(innings) == 3
    first = innings[0]
    assert (first["bat_team"], first["total"], first["wickets"]) == ("New Zealand", 368, 10)
    assert first["bat_team_id"] is None  # resolved from the team name when saving
    latham, conway = first["batting"][:2]
    assert latham["is_captain"] is True
    assert conway["is_captain"] is False  # the API sends the string "False"
    assert conway["strike_rate"] == 30.77
    assert first["bowling"][0]["name"] == "Jasprit Bumrah"
    assert first["extras"]["total"] == 20
    assert len(first["fow"]) == 10


def test_leanback_miniscore():
    mini = etl.parse_miniscore(sample("leanback"))
    assert mini["striker"]["name"]
    assert isinstance(mini["striker"]["runs"], int)
    assert mini["bowler"]["name"] == "Kagiso Rabada"
    assert mini["bowler"]["wickets"] == 2


def test_top_stats_first_value_is_player_id():
    frame = etl.parse_top_stats(sample("topstats"))
    assert list(frame.columns) == ["Player ID", "Batter", "M", "I", "R", "SR"]
    assert frame.iloc[0]["Batter"] == "Tendulkar"
    assert frame.iloc[0]["R"] == 18426


def test_rankings():
    frame = etl.parse_rankings(sample("rankings"))
    assert frame.iloc[0]["Rank"] == 1
    assert frame.iloc[0]["Name"] == "Shubman Gill"
    assert frame.iloc[0]["Rating"] == 806


def test_player_profile_and_career():
    profile = etl.parse_player_profile(sample("player_profile"))
    assert profile["player_id"] == 1413
    assert profile["playing_role"] == "Batsman"
    assert profile["country"] == "India"
    assert profile["date_of_birth"] == date(1988, 11, 5)

    rows = {
        r["format"]: r
        for r in etl.career_rows(
            1413,
            etl.parse_career_table(sample("career_batting")),
            etl.parse_career_table(sample("career_bowling")),
        )
    }
    assert set(rows) == {"Test", "ODI", "T20I"}
    assert (rows["ODI"]["runs"], rows["ODI"]["hundreds"], rows["ODI"]["highest_score"]) == (
        15195,
        55,
        183,
    )
    assert rows["ODI"]["wickets"] == 5
    assert rows["ODI"]["best_bowling"] == "1/13"
    test = rows["Test"]  # 0 wickets: "0.0" and "0/0" are not real bowling records
    assert (test["bowling_average"], test["best_bowling"]) == (None, None)
    assert test["economy"] == 2.88  # he did bowl a few Test overs


def test_team_players_venue_series_search():
    players = etl.parse_team_players(sample("team_players"))
    assert players[0]["full_name"] == "Shubman Gill"
    assert players[0]["playing_role"] == "Batsman"
    assert etl.parse_venue(sample("venue"))["capacity"] == 11600
    series = etl.parse_series_list(sample("series"))
    assert series[0]["series_id"] == 7572
    found = etl.parse_player_search(sample("player_search"))
    assert found[0] == {"id": 1413, "name": "Virat Kohli", "team": "India", "dob": "1988-11-05"}


@pytest.fixture
def real_match_saved():
    """Save match 161285 the way the loader does; remove it afterwards."""
    listed = etl.parse_match_list(sample("recent"))[0]
    info = etl.parse_match_info(sample("match_info_flat"))
    merged = {**listed, **{k: v for k, v in info.items() if v not in (None, "")}}
    merged["format"] = listed["format"]
    for side in ("team1", "team2"):
        etl.save_team(merged[f"{side}_id"], merged[side], merged.get(f"{side}_short"))
    merged["venue_id_db"] = None
    yield merged
    execute("DELETE FROM batting_scorecard WHERE match_id = 161285")
    execute("DELETE FROM bowling_scorecard WHERE match_id = 161285")
    execute("DELETE FROM matches WHERE match_id = 161285")
    execute("DELETE FROM players WHERE data_source = 'api'")
    execute("UPDATE teams SET data_source = 'seed' WHERE team_id IN (2, 13)")


def test_real_match_saves_result_toss_and_scorecard_teams(real_match_saved):
    merged = real_match_saved
    assert etl.save_match(merged)
    row = run_query("SELECT * FROM matches WHERE match_id = 161285").iloc[0]
    assert row.status == "Completed"
    assert row.victory_type == "draw"
    assert row.winner_id is None or row.winner_id != row.winner_id  # NULL / NaN
    assert (row.toss_winner_id, row.toss_decision) == (2, "bowl")

    etl.save_scorecard(merged, etl.parse_scorecard(sample("scorecard_flat")))
    teams = run_query(
        "SELECT innings_no, MIN(team_id) AS t FROM batting_scorecard "
        "WHERE match_id = 161285 GROUP BY innings_no ORDER BY innings_no"
    )
    assert teams.t.tolist() == [13, 2, 13]  # NZ, India, NZ - resolved from team names
    bowling_teams = run_query(
        "SELECT DISTINCT team_id FROM bowling_scorecard WHERE match_id = 161285 AND innings_no = 1"
    )
    assert bowling_teams.team_id.tolist() == [2]


def test_winner_read_from_status_text(real_match_saved):
    merged = {**real_match_saved, "status": "India won by an innings and 5 runs"}
    assert etl.save_match(merged)
    row = run_query(
        "SELECT winner_id, victory_type, victory_margin FROM matches WHERE match_id = 161285"
    )
    assert row.iloc[0].tolist() == [2, "innings", 5]
