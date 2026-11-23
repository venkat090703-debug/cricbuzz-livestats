"""Tests for the SQL Analytics drill-down pop-ups (utils/drilldowns.py)."""

import pandas as pd
import pytest
from streamlit.testing.v1 import AppTest

from tests.conftest import ROOT
from utils.db_connection import execute, run_query, timed_query
from utils.drilldowns import chart_point_to_cell, drillable_columns, find_drill
from utils.queries import QUESTIONS, build_params, get_question


def _result(qid: int) -> pd.DataFrame:
    question = get_question(qid)
    frame, _ = timed_query(question["sql"], build_params(question))
    return frame


def _drill_rows(qid: int, column: str, row: dict) -> pd.DataFrame:
    drill, row = find_drill(qid, column, row)
    params = drill.bind(row)
    if drill.question_params:
        params.update(build_params(get_question(qid)))
    return run_query(drill.sql, params)


@pytest.mark.parametrize("question", QUESTIONS, ids=lambda q: f"Q{q['id']}")
def test_every_cell_of_every_question_opens_a_working_drill(question):
    frame = _result(question["id"])
    if frame.empty:
        pytest.skip("no rows in the test database")
    row = frame.iloc[0].to_dict()
    assert drillable_columns(question["id"], list(frame.columns)) == set(frame.columns)
    for column in frame.columns:
        found = find_drill(question["id"], column, row)
        assert found, f"Q{question['id']} column {column} has no drill-down"
        drill, filled = found
        assert "{" not in drill.describe(filled), drill.describe(filled)
        detail = _drill_rows(question["id"], column, row)  # must run without SQL errors
        assert isinstance(detail, pd.DataFrame)
        assert not detail.empty, f"Q{question['id']} {column}: empty pop-up"


def test_q6_count_matches_the_popup_list():
    frame = _result(6)
    for row in frame.to_dict("records"):
        detail = _drill_rows(6, "player_count", row)
        assert len(detail) == row["player_count"], row["playing_role"]


def test_q5_wins_match_the_popup_list():
    for row in _result(5).head(5).to_dict("records"):
        detail = _drill_rows(5, "total_wins", row)
        assert len(detail) == row["total_wins"]
        assert set(detail.winner) == {row["team_name"]}


def test_q12_home_and_away_lists_add_up():
    row = _result(12).iloc[0].to_dict()
    assert len(_drill_rows(12, "home_wins", row)) == row["home_wins"]
    assert len(_drill_rows(12, "away_wins", row)) == row["away_wins"]


def test_q17_toss_lists_match_the_counts():
    for row in _result(17).to_dict("records"):
        assert len(_drill_rows(17, "matches", row)) == row["matches"]
        assert len(_drill_rows(17, "toss_winner_wins", row)) == row["toss_winner_wins"]


def test_player_name_opens_the_career_card():
    row = _result(3).iloc[0].to_dict()
    drill, filled = find_drill(3, "full_name", row)
    assert "career" in drill.describe(filled)
    # A player with no career rows still gets a profile row.
    execute(
        "INSERT INTO players (player_id, full_name, country, data_source) "
        "VALUES (888001, 'No Career Guy', 'India', 'manual')"
    )
    try:
        lone = _drill_rows(1, "full_name", {"full_name": "No Career Guy"})
        assert list(lone.format) == ["no career stats saved"]
    finally:
        execute("DELETE FROM players WHERE player_id = 888001")
    detail = _drill_rows(3, "full_name", row)
    assert row["full_name"] in set(detail.full_name)
    assert "ODI" in set(detail.format)


@pytest.mark.parametrize(
    "entity, expected_title",
    [
        ("Players", "career"),
        ("Matches", "scorecard"),
        ("Venues", "Matches at"),
        ("Teams", "Matches played by"),
    ],
)
def test_crud_read_rows_open_linked_records(entity, expected_title):
    from utils import crud

    frame, *_ = crud.read(entity, {}, "", limit=5, offset=0)
    if entity == "Matches":  # pick a completed match so it has a scorecard
        frame, *_ = crud.read(entity, {"status": "Completed"}, "", limit=5, offset=0)
    row = frame.iloc[0].to_dict()
    drill, filled = find_drill(0, "", row)
    assert expected_title in drill.describe(filled)
    assert isinstance(run_query(drill.sql, drill.bind(filled)), pd.DataFrame)


def test_chart_points_map_back_to_table_cells():
    frame = pd.DataFrame({"team_name": ["A", "B"], "home_wins": [3, 1], "away_wins": [2, 4]})
    q12 = {"type": "bar", "x": "team_name", "y": ["home_wins", "away_wins"]}
    assert chart_point_to_cell({"curve_number": 1, "point_index": 1}, q12, frame) == {
        "row": 1,
        "column": "away_wins",
    }
    barh = {"type": "barh", "x": "capacity", "y": "venue_name"}
    assert chart_point_to_cell({"point_index": 0}, barh, frame) == {"row": 0, "column": "capacity"}
    pie = {"type": "pie", "x": "role", "y": "n"}
    roles = pd.DataFrame({"role": ["Bowler", "Unknown"], "n": [5, 44]})
    assert chart_point_to_cell({"label": "Unknown"}, pie, roles) == {"row": 1, "column": "n"}
    counts = {"type": "pie", "x": "form_category", "y": None}
    assert chart_point_to_cell({"label": "Good Form"}, counts, roles) == {
        "category": "Good Form",
        "column": "form_category",
    }


# --------------------------------------------------------------------------
# The pop-up on the page
# --------------------------------------------------------------------------
def test_popup_opens_with_five_visible_rows_and_closes():
    at = AppTest.from_file(str(ROOT / "pages/3_📊_SQL_Analytics.py"), default_timeout=120).run()
    question_box = at.selectbox(key="sql_question_All")
    question_box.set_value(next(o for o in question_box.options if "Q6 " in o)).run()
    next(b for b in at.button if b.key == "run_6").click().run()
    assert not at.exception

    frame = at.session_state["result_6"]["frame"]
    biggest = int(frame.player_count.idxmax())
    at.session_state["drill_request"] = {"q": 6, "row": biggest, "column": "player_count"}
    at.run()
    assert not at.exception, [e.value for e in at.exception]
    tables_before = len(at.dataframe)
    assert tables_before == 2  # the result table + the pop-up table
    popup = at.dataframe[-1]
    assert len(popup.value) == frame.player_count.max()
    assert any("Scroll inside the table" in c.value for c in at.caption)

    next(b for b in at.button if b.key == "popup_close").click().run()
    assert "drill_request" not in at.session_state
    assert len(at.dataframe) == 1  # pop-up gone, result table still there
    assert not [b for b in at.button if b.key == "popup_close"]
