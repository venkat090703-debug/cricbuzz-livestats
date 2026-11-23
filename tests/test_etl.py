"""Tests for the parsers in utils/etl.py and the scripts/load_from_api.py loader."""

from datetime import date

import pytest

from tests import api_samples as s
from utils import etl
from utils.db_connection import execute, run_query


# --------------------------------------------------------------------------
# Small helpers
# --------------------------------------------------------------------------
@pytest.mark.parametrize(
    "value, expected",
    [("45", 45), (45.9, 45), ("254*", 254), ("70,000", 70000), ("-", 0), (None, 0), ("", 0)],
)
def test_to_int(value, expected):
    assert etl.to_int(value) == expected


@pytest.mark.parametrize(
    "raw, expected",
    [("TEST", "Test"), ("odi", "ODI"), ("T20", "T20I"), ("T20I", "T20I"), ("Hundred", None)],
)
def test_normalize_format(raw, expected):
    assert etl.normalize_format(raw) == expected


def test_pick_is_case_insensitive():
    assert etl.pick({"StrkRate": 5}, "strikeRate", "strkrate") == 5
    assert etl.pick({"a": None, "b": 2}, "a", "b") == 2
    assert etl.pick("not a dict", "a", default="x") == "x"


@pytest.mark.parametrize(
    "text, expected",
    [
        ("December 12, 1990 (34 years)", date(1990, 12, 12)),
        ("1988-11-05", date(1988, 11, 5)),
        ("nonsense", None),
        (s.MS, date(2025, 11, 16)),
    ],
)
def test_parse_date_text(text, expected):
    assert etl.parse_date_text(text) == expected


@pytest.mark.parametrize(
    "status, winner, margin, kind",
    [
        ("India won by 7 wkts", "India", 7, "wickets"),
        ("Australia won by 12 runs", "Australia", 12, "runs"),
        ("England won by an innings and 12 runs", "England", 12, "innings"),
        ("Match tied (India won the Super Over)", None, None, "tie"),
        ("Match drawn", None, None, "draw"),
        ("No result due to rain", None, None, "no result"),
    ],
)
def test_parse_result_text(status, winner, margin, kind):
    assert etl.parse_result_text(status) == {
        "winner_name": winner,
        "victory_margin": margin,
        "victory_type": kind,
    }


@pytest.mark.parametrize(
    "text, team, decision",
    [
        ("India opt to bowl", "India", "bowl"),
        ("New Zealand won the toss and elected to field", "New Zealand", "bowl"),
        ("Pakistan opted to bat", "Pakistan", "bat"),
    ],
)
def test_parse_toss_text(text, team, decision):
    assert etl.parse_toss_text(text) == {"toss_winner_name": team, "toss_decision": decision}


@pytest.mark.parametrize(
    "state, expected",
    [
        ("Complete", "Completed"),
        ("Preview", "Upcoming"),
        ("In Progress", "Live"),
        ("Stumps", "Live"),
    ],
)
def test_map_state(state, expected):
    assert etl.map_state(state) == expected


# --------------------------------------------------------------------------
# Parsers
# --------------------------------------------------------------------------
def test_parse_match_list_skips_adverts_and_league_formats():
    matches = etl.parse_match_list(s.RECENT)
    assert [m["match_id"] for m in matches] == [111, 222]
    first = matches[0]
    assert first["format"] == "ODI"
    assert first["team1_score"] == "251/3 (45.2)"
    assert first["team2_score"] == "250 (49.5)"
    assert first["start_ist"].utcoffset().total_seconds() == 5.5 * 3600

    live = etl.parse_match_list(s.LIVE)
    league = [m for m in live if m["category"] == "League"][0]
    assert league["format"] is None  # a league T20 is not a T20 International


def test_parse_match_info_both_styles():
    nested = etl.parse_match_info(s.INFO_NESTED)
    assert nested["toss_winner_id"] == 4
    assert nested["toss_decision"] == "bat"
    assert (nested["winner_id"], nested["victory_margin"], nested["victory_type"]) == (
        2,
        7,
        "wickets",
    )
    assert nested["capacity"] == 33108

    flat = etl.parse_match_info(s.INFO_FLAT)
    assert flat["toss_winner_name"] == "India"
    assert flat["toss_decision"] == "bowl"
    assert (flat["winner_name"], flat["victory_margin"], flat["victory_type"]) == (
        "Australia",
        12,
        "runs",
    )


def test_parse_scorecard_flat_style():
    innings = etl.parse_scorecard(s.SCORECARD_FLAT)
    assert len(innings) == 1
    first = innings[0]
    assert (first["total"], first["wickets"], first["overs"]) == (250, 10, 49.5)
    assert [b["player_id"] for b in first["batting"]] == [501, 502]  # 503 did not bat
    assert first["batting"][1]["strike_rate"] == 75.0  # computed: 30 * 100 / 40
    assert first["batting"][1]["sixes"] == 0  # missing field means 0
    assert first["bowling"][0]["wickets"] == 3
    assert first["extras"]["wides"] == 8
    assert first["fow"][0]["batter"] == "Aus Two"


def test_parse_scorecard_nested_style():
    innings = etl.parse_scorecard(s.SCORECARD_NESTED)[0]
    assert innings["bat_team_id"] == 2
    assert innings["bowl_team_id"] == 4
    assert innings["total"] == 238
    assert innings["batting"][0]["dismissal"] == "not out"
    bowler = innings["bowling"][0]
    assert bowler["player_id"] == 501
    assert bowler["economy"] == 7.5  # 20 runs off 2.4 overs (16 balls)


def test_parse_miniscore():
    mini = etl.parse_miniscore(s.LIVE_COMMENTARY)
    assert mini["striker"] == {"name": "I Captain", "runs": 66, "balls": 40}
    assert mini["bowler"]["wickets"] == 1
    assert mini["non_striker"] is None
    assert etl.parse_miniscore({}) == {}


def test_parse_miniscore_skips_empty_striker_after_a_wicket():
    data = {
        "miniscore": {
            "batsmanstriker": {"id": 0, "name": "", "runs": 0, "balls": 0},
            "batsmannonstriker": {"id": 7, "name": "B", "runs": 0, "balls": 5},
            "bowlerstriker": {"id": 0, "name": ""},
        }
    }
    mini = etl.parse_miniscore(data)
    assert mini["striker"] is None
    assert mini["non_striker"]["name"] == "B"
    assert mini["bowler"] is None


def test_parse_miniscore_flat_lowercase_style():
    data = {
        "miniscore": {
            "batsmanstriker": {"name": "A", "runs": 10, "balls": 7},
            "batsmannonstriker": {"name": "B", "runs": 3, "balls": 2},
            "bowlerstriker": {"name": "C", "overs": 2.1, "runs": 15, "wickets": 0},
            "crr": 8.2,
        }
    }
    mini = etl.parse_miniscore(data)
    assert mini["non_striker"]["name"] == "B"
    assert mini["bowler"]["overs"] == 2.1
    assert mini["crr"] == 8.2


def test_parse_player_profile_and_career():
    profile = etl.parse_player_profile(s.PROFILE)
    assert profile["player_id"] == 501
    assert profile["playing_role"] == "Batsman"
    assert profile["date_of_birth"] == date(1990, 12, 12)

    batting = etl.parse_career_table(s.CAREER_BATTING)
    assert not batting.empty
    rows = {
        r["format"]: r
        for r in etl.career_rows(501, batting, etl.parse_career_table(s.CAREER_BOWLING))
    }
    assert set(rows) == {"Test", "ODI", "T20I"}  # IPL is not an international format
    assert rows["ODI"]["runs"] == 2000
    assert rows["ODI"]["wickets"] == 2


def test_parse_career_table_tolerates_missing_header_names():
    frame = etl.parse_career_table(
        {"headers": ["ROWHEADER", None, "T20"], "values": [{"values": ["Runs", "1", "2"]}]}
    )
    assert list(frame.columns) == ["col1", "T20I"]


def test_parse_team_players_skips_section_headers():
    players = etl.parse_team_players(s.SQUAD)
    assert [p["player_id"] for p in players] == [501, 701]


def test_parsers_survive_garbage():
    # parse_match_info always returns its keys; unknown input gives empty values.
    for garbage in (None, {"unexpected": [1, 2, 3]}, []):
        info = etl.parse_match_info(garbage)
        assert not info.get("match_id") and not info.get("winner_id")
    for parser in (
        etl.parse_match_list,
        etl.parse_scorecard,
        etl.parse_series_list,
        etl.parse_team_players,
        etl.parse_player_search,
    ):
        assert not parser(None)
        assert not parser({"unexpected": [1, 2, 3]})
        assert not parser([])


# --------------------------------------------------------------------------
# End-to-end loader (fake cached responses, no API key)
# --------------------------------------------------------------------------
API_TABLES = (
    "player_career_stats",
    "bowling_scorecard",
    "batting_scorecard",
    "matches",
    "series",
    "players",
    "venues",
)


def _api_row_counts() -> dict:
    return {
        t: int(run_query(f"SELECT COUNT(*) AS n FROM {t} WHERE data_source = 'api'").n[0])
        for t in API_TABLES
    }


@pytest.fixture
def loaded(api_cache, run_script):
    """Run load_from_api.py on the fake responses, then remove the API rows again."""
    api_cache(s.LOADER_FIXTURES)
    result = run_script("scripts/load_from_api.py", "--sleep", "0", "--players", "3")
    yield result
    for table in API_TABLES:
        execute(f"DELETE FROM {table} WHERE data_source = 'api'")
    execute("UPDATE teams SET data_source = 'seed' WHERE team_id IN (2, 4)")


def test_loader_end_to_end(loaded):
    assert "Load summary" in loaded.stdout

    matches = run_query(
        "SELECT * FROM matches WHERE data_source = 'api' ORDER BY match_id"
    ).set_index("match_id")
    assert list(matches.index) == [111, 222]
    m111, m222 = matches.loc[111], matches.loc[222]
    assert m111.match_format == "ODI"
    assert str(m111.match_date) == "2025-11-16"
    assert (m111.winner_id, m111.victory_margin, m111.victory_type) == (2, 7, "wickets")
    assert (m111.toss_winner_id, m111.toss_decision) == (4, "bat")
    assert (m222.winner_id, m222.victory_margin, m222.victory_type) == (4, 12, "runs")
    assert (m222.toss_winner_id, m222.toss_decision) == (2, "bowl")
    assert m111.venue_id == 31
    assert m111.series_id == 7777

    batting = run_query(
        "SELECT * FROM batting_scorecard WHERE data_source = 'api' AND match_id = 111"
    )
    assert sorted(batting.player_id) == [501, 502]
    opener = batting[batting.player_id == 501].iloc[0]
    assert (opener.runs, opener.balls_faced, opener.batting_position, opener.team_id) == (
        120,
        110,
        1,
        4,
    )
    # 222's scorecard only exists under the alternate /hscard path (fallback works).
    assert not run_query(
        "SELECT 1 FROM batting_scorecard WHERE match_id = 222 AND data_source = 'api'"
    ).empty

    bowling = run_query(
        "SELECT * FROM bowling_scorecard WHERE data_source = 'api' AND match_id = 111"
    )
    assert (bowling.player_id[0], bowling.wickets[0], bowling.team_id[0]) == (601, 3, 2)

    venue = run_query("SELECT * FROM venues WHERE venue_id = 31").iloc[0]
    assert (venue.city, venue.country, venue.capacity) == ("Mumbai", "India", 33108)

    player = run_query("SELECT * FROM players WHERE player_id = 501").iloc[0]
    assert (player.playing_role, player.country, player.team_id) == ("Batsman", "Australia", 4)
    assert str(player.date_of_birth) == "1990-12-12"

    career = run_query(
        "SELECT format, runs, wickets FROM player_career_stats WHERE player_id = 501"
    ).set_index("format")
    assert career.loc["ODI"].runs == 2000
    assert "IPL" not in career.index


def test_real_venue_replaces_seed_copy_with_same_name():
    seed = run_query(
        "SELECT venue_id, venue_name FROM venues WHERE data_source = 'seed' "
        "AND venue_id IN (SELECT venue_id FROM matches) ORDER BY venue_id LIMIT 1"
    ).iloc[0]
    seed_id, name = int(seed.venue_id), str(seed.venue_name)
    moved = run_query(
        "SELECT match_id FROM matches WHERE venue_id = :v ORDER BY match_id", {"v": seed_id}
    ).match_id.tolist()
    seed_row = run_query("SELECT * FROM venues WHERE venue_id = :v", {"v": seed_id}).iloc[0]
    try:
        etl.save_venue(999_001, {"venue_name": name.upper(), "city": "X", "capacity": 1})
        assert run_query("SELECT 1 FROM venues WHERE venue_id = :v", {"v": seed_id}).empty
        now = run_query(
            "SELECT match_id FROM matches WHERE venue_id = 999001 ORDER BY match_id"
        ).match_id.tolist()
        assert now == moved
        names = run_query("SELECT venue_name FROM venues").venue_name.str.lower()
        assert (names == name.lower()).sum() == 1
    finally:  # put the seed venue back for the other tests
        execute(
            "INSERT INTO venues (venue_id, venue_name, city, country, capacity, data_source) "
            "VALUES (:id, :n, :c, :co, :cap, 'seed')",
            {
                "id": seed_id,
                "n": seed_row.venue_name,
                "c": seed_row.city,
                "co": seed_row.country,
                "cap": int(seed_row.capacity) if seed_row.capacity == seed_row.capacity else None,
            },
        )
        execute("UPDATE matches SET venue_id = :s WHERE venue_id = 999001", {"s": seed_id})
        execute("DELETE FROM venues WHERE venue_id = 999001")


def test_loader_rerun_creates_no_duplicates(loaded, run_script):
    before = _api_row_counts()
    run_script("scripts/load_from_api.py", "--sleep", "0", "--players", "3")
    assert _api_row_counts() == before
