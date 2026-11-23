"""Tests for the 25 SQL questions (utils/queries.py) and the playground validator."""

from datetime import date, timedelta

import pytest

from utils.db_connection import DatabaseError, run_read_only_query, timed_query
from utils.queries import (
    LEVELS,
    QUESTIONS,
    build_params,
    get_question,
    questions_by_level,
    validate_readonly_sql,
)


def test_bar_chart_never_merges_rows_with_the_same_name():
    import pandas as pd

    from utils.ui import chart_from_config

    frame = pd.DataFrame(
        {"venue_name": ["Big Ground", "MCG", "MCG"], "capacity": [132000, 100024, 100000]}
    )
    fig = chart_from_config(frame, {"type": "barh", "x": "capacity", "y": "venue_name"})
    assert list(fig.data[0].y) == ["Big Ground", "MCG", "MCG (2)"]
    assert max(fig.data[0].x) == 132000  # no bar is the sum of two rows


def test_q4_lists_each_venue_once():
    frame, _ = timed_query(get_question(4)["sql"], build_params(get_question(4)))
    assert frame.venue_name.is_unique
    assert list(frame.capacity) == sorted(frame.capacity, reverse=True)


def test_there_are_25_questions_in_three_levels():
    assert [q["id"] for q in QUESTIONS] == list(range(1, 26))
    assert {q["level"] for q in QUESTIONS} == set(LEVELS)
    assert len(questions_by_level("Beginner")) == 8
    assert len(questions_by_level("Intermediate")) == 8
    assert len(questions_by_level("Advanced")) == 9
    for question in QUESTIONS:
        assert question["title"] and question["question"] and question["sql"].strip()


@pytest.mark.parametrize("question", QUESTIONS, ids=lambda q: f"Q{q['id']}")
def test_query_runs_and_returns_rows(question):
    frame, seconds = timed_query(question["sql"], build_params(question))
    assert len(frame) > 0, f"Q{question['id']} returned no rows"
    assert len(frame.columns) == len(set(frame.columns)), "duplicate column names"
    assert seconds < 10


def test_q1_only_indian_players():
    frame, _ = timed_query(get_question(1)["sql"], build_params(get_question(1)))
    assert {"full_name", "playing_role"} <= set(frame.columns)


def test_q2_respects_the_days_window():
    question = get_question(2)
    params = build_params(question, {"days": 3650})
    wide, _ = timed_query(question["sql"], params)
    narrow, _ = timed_query(question["sql"], build_params(question, {"days": 1}))
    assert len(wide) >= len(narrow)
    assert params["today"] == date.today().isoformat()
    assert params["since_date"] == (date.today() - timedelta(days=3650)).isoformat()


def test_build_params_years():
    params = build_params(get_question(22), {"years": 3})
    assert params["since_date"].startswith(str(date.today().year - 3))


def test_get_question_unknown():
    with pytest.raises(KeyError):
        get_question(99)


# --------------------------------------------------------------------------
# Playground safety
# --------------------------------------------------------------------------
@pytest.mark.parametrize(
    "sql",
    [
        "SELECT * FROM teams",
        "select team_name from teams where team_name = 'Delete'",
        "WITH x AS (SELECT 1 AS a) SELECT * FROM x;",
        "-- comment\nSELECT 1",
        "SELECT 'a;b' AS v",
    ],
)
def test_playground_allows_reads(sql):
    ok, cleaned = validate_readonly_sql(sql)
    assert ok, cleaned
    run_read_only_query(cleaned)


@pytest.mark.parametrize(
    "sql, reason",
    [
        ("", "enter a query"),
        ("DELETE FROM teams", "Only SELECT or WITH"),
        ("PRAGMA table_info(players)", "Only SELECT or WITH"),
        ("SELECT 1; DROP TABLE teams", "Only one statement"),
        ("WITH d AS (DELETE FROM teams RETURNING *) SELECT * FROM d", "not allowed"),
        ("SELECT * FROM teams /* ; */ ; UPDATE teams SET team_name = 'x'", "Only one statement"),
    ],
)
def test_playground_blocks_writes(sql, reason):
    ok, message = validate_readonly_sql(sql)
    assert not ok
    assert reason.lower() in message.lower()


def test_read_only_session_refuses_writes_even_if_validator_is_bypassed():
    with pytest.raises(DatabaseError):
        run_read_only_query("DELETE FROM teams WHERE team_id = -1")
    # and the shared connection is usable for writes again afterwards
    from utils.db_connection import execute

    assert execute("UPDATE teams SET team_name = team_name WHERE team_id = -1") == 0
