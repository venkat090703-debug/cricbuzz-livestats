"""Streamlit page tests using streamlit.testing.v1.AppTest (headless, no browser)."""

import pytest
from streamlit.testing.v1 import AppTest

from tests import api_samples as s
from tests.conftest import ROOT
from utils.db_connection import execute, run_query

PAGES = {
    "home": "main.py",
    "live": "pages/1_🔴_Live_Matches.py",
    "top": "pages/2_🏆_Top_Player_Stats.py",
    "sql": "pages/3_📊_SQL_Analytics.py",
    "crud": "pages/4_🛠️_CRUD_Operations.py",
}


def open_page(name: str) -> AppTest:
    return AppTest.from_file(str(ROOT / PAGES[name]), default_timeout=120).run()


def assert_clean(at: AppTest):
    assert not at.exception, [e.value for e in at.exception]
    assert not at.error, [e.value for e in at.error]


def button(at: AppTest, key: str = None, label: str = None):
    for b in at.button:
        if (key and b.key == key) or (label and label in str(b.label)):
            return b
    raise AssertionError(f"button {key or label!r} not found")


def texts(elements) -> list[str]:
    return [e.value for e in elements]


# --------------------------------------------------------------------------
# Every page loads without an API key
# --------------------------------------------------------------------------
@pytest.mark.parametrize("name", list(PAGES))
def test_page_loads_cleanly(name):
    at = open_page(name)
    assert_clean(at)


def test_home_shows_database_counts():
    at = open_page("home")
    metrics = {m.label: m.value for m in at.metric}
    assert any("Players" in label for label in metrics)
    assert all(str(v).replace(",", "").isdigit() for v in metrics.values() if v)


# --------------------------------------------------------------------------
# Live Matches (fake cached API responses)
# --------------------------------------------------------------------------
def test_live_page_with_cached_api_data(api_cache):
    api_cache(s.LIVE_FIXTURES)
    at = open_page("live")
    assert_clean(at)
    page_text = " ".join(texts(at.markdown))
    assert "India" in page_text and "Sydney Sixers" in page_text
    assert "IST" in page_text
    assert any("cached API data" in i for i in texts(at.info))

    box = at.selectbox(key="selected_match")
    assert any("#9001" in o for o in box.options)
    metrics = {m.label: m.value for m in at.metric}
    assert any("Striker" in label and value == "66 (40)" for label, value in metrics.items())
    assert len(at.dataframe) >= 2  # batting + bowling tables

    at.selectbox(key="live_fmt").set_value("Test").run()
    assert_clean(at)
    assert all("Test" in o for o in at.selectbox(key="selected_match").options)

    at.toggle(key="live_auto").set_value(True).run()
    assert_clean(at)
    assert any("Auto-refreshing" in c for c in texts(at.caption))


# --------------------------------------------------------------------------
# SQL Analytics
# --------------------------------------------------------------------------
def test_sql_page_runs_questions_and_playground():
    at = open_page("sql")
    button(at, key="run_1").click().run()
    assert_clean(at)
    assert len(at.dataframe[0].value) > 0

    # Previous / Next buttons move through the questions.
    assert button(at, key="q_prev").disabled
    button(at, key="q_next").click().run()
    assert_clean(at)
    assert "Q2 " in at.selectbox(key="sql_question_All").value
    assert any("Q2." in m for m in texts(at.markdown))
    button(at, key="q_prev").click().run()
    assert "Q1 " in at.selectbox(key="sql_question_All").value

    # Q1 shows every row, with a hint to scroll when there are many.
    assert len(at.dataframe[0].value) == int(
        run_query("SELECT COUNT(*) AS n FROM players WHERE country = 'India'").n[0]
    )

    at.sidebar.radio(key="sql_level").set_value("Advanced").run()
    box = at.selectbox(key="sql_question_Advanced")
    box.set_value(next(o for o in box.options if "Q22" in o)).run()
    at.number_input(key="param_22_years").set_value(2).run()
    button(at, key="run_22").click().run()
    assert_clean(at)

    button(at, key="run_all").click().run()
    summary = at.session_state["run_all_summary"]
    assert len(summary) == 25
    assert set(summary["Status"]) == {"✅ OK"}

    at.text_area(key="playground_sql").set_value("DELETE FROM teams").run()
    button(at, key="run_playground").click().run()
    assert any("Only SELECT or WITH" in e for e in texts(at.error))

    at.text_area(key="playground_sql").set_value("SELECT team_name FROM teams").run()
    button(at, key="run_playground").click().run()
    assert not at.error
    assert any("row(s)" in m for m in texts(at.success))


# --------------------------------------------------------------------------
# CRUD page
# --------------------------------------------------------------------------
UI_PLAYER = 555_555
UI_MATCH = 777_777


@pytest.fixture
def ui_cleanup():
    yield
    execute("DELETE FROM players WHERE player_id = :p", {"p": UI_PLAYER})
    execute("DELETE FROM matches WHERE match_id = :m", {"m": UI_MATCH})


def test_crud_page_player_flow(ui_cleanup):
    at = open_page("crud")
    at.number_input(key="create_Players_player_id").set_value(UI_PLAYER)
    at.text_input(key="create_Players_full_name").set_value("UI Player")
    at.text_input(key="create_Players_country").set_value("India")
    at.selectbox(key="create_Players_playing_role").set_value("Bowler")
    button(at, label="Create player").click().run()
    assert_clean(at)
    assert any(f"Created player #{UI_PLAYER}" in m for m in texts(at.success))

    at.text_input(key="create_Players_full_name").set_value("Again")
    at.number_input(key="create_Players_player_id").set_value(UI_PLAYER)
    button(at, label="Create player").click().run()
    assert any("already exists" in e for e in texts(at.error))

    at.selectbox(key="upd_pick_Players").set_value(UI_PLAYER).run()
    at.text_input(key=f"update_Players_{UI_PLAYER}_full_name").set_value("UI Renamed")
    button(at, label="Save changes").click().run()
    assert_clean(at)
    assert (
        run_query("SELECT full_name FROM players WHERE player_id = :p", {"p": UI_PLAYER}).full_name[
            0
        ]
        == "UI Renamed"
    )

    at.text_input(key="search_Players").set_value("ui renamed").run()
    assert len(at.dataframe[0].value) == 1

    at.selectbox(key="del_pick_Players").set_value(UI_PLAYER).run()
    assert button(at, key="delete_Players").disabled  # needs the confirmation tick first
    at.checkbox(key=f"confirm_Players_{UI_PLAYER}").check().run()
    button(at, key="delete_Players").click().run()
    assert_clean(at)
    assert run_query("SELECT 1 FROM players WHERE player_id = :p", {"p": UI_PLAYER}).empty


def test_crud_page_match_flow(ui_cleanup):
    at = open_page("crud")
    at.radio(key="crud_entity").set_value("Matches").run()
    at.number_input(key="create_Matches_match_id").set_value(UI_MATCH)
    at.text_input(key="create_Matches_match_description").set_value("UI match")
    at.selectbox(key="create_Matches_team1_id").set_value(2)
    at.selectbox(key="create_Matches_team2_id").set_value(2)
    button(at, label="Create match").click().run()
    assert any("must be different" in e for e in texts(at.error))

    at.selectbox(key="create_Matches_team2_id").set_value(4)
    at.selectbox(key="create_Matches_status").set_value("Completed")
    at.selectbox(key="create_Matches_winner_id").set_value(4)
    at.selectbox(key="create_Matches_victory_type").set_value("runs")
    at.number_input(key="create_Matches_victory_margin").set_value(25)
    button(at, label="Create match").click().run()
    assert_clean(at)
    assert any(f"Created match #{UI_MATCH}" in m for m in texts(at.success))

    at.selectbox(key="del_pick_Matches").set_value(UI_MATCH).run()
    at.checkbox(key=f"confirm_Matches_{UI_MATCH}").check().run()
    button(at, key="delete_Matches").click().run()
    assert any(f"Deleted match #{UI_MATCH}" in m for m in texts(at.success))


def _real(name: str):
    import json

    return json.loads((ROOT / "tests" / "real_samples" / f"{name}.json").read_text("utf-8"))


def cricbuzz_table(at: AppTest):
    """The '🌐 Real players on Cricbuzz' table on the CRUD Read tab."""
    found = [d.value for d in at.dataframe if "In database" in d.value.columns]
    assert found, (
        [list(d.value.columns) for d in at.dataframe],
        texts(at.warning) + texts(at.info) + texts(at.error),
    )
    return found[0]


@pytest.fixture
def kohli_cleanup():
    yield
    execute("DELETE FROM player_career_stats WHERE player_id = 1413")
    execute("DELETE FROM players WHERE player_id = 1413")


def test_crud_page_finds_and_imports_real_cricbuzz_player(api_cache, kohli_cleanup):
    api_cache(
        {
            ("/stats/v1/player/search", (("plrN", "kohli"),)): _real("player_search"),
            "/stats/v1/player/1413": _real("player_profile"),
            "/stats/v1/player/1413/batting": _real("career_batting"),
            "/stats/v1/player/1413/bowling": _real("career_bowling"),
        }
    )
    at = open_page("crud")
    at.text_input(key="search_Players").set_value("kohli").run()
    assert_clean(at)
    cricbuzz = cricbuzz_table(at)
    assert "Virat Kohli" in set(cricbuzz["Name"])
    assert set(cricbuzz["In database"]) == {"➖ not yet"}

    at.selectbox(key="import_pick").set_value(1413)
    button(at, key="import_player").click().run()
    assert_clean(at)
    assert any("Imported Virat Kohli (#1413)" in m for m in texts(at.success))

    saved = run_query("SELECT * FROM players WHERE player_id = 1413").iloc[0]
    assert (saved.full_name, saved.country, saved.playing_role) == (
        "Virat Kohli",
        "India",
        "Batsman",
    )
    assert saved.data_source == "api"
    assert not run_query("SELECT 1 FROM player_career_stats WHERE player_id = 1413").empty
    # The local search now finds him, and Cricbuzz marks him as already saved.
    assert "Virat Kohli" in set(at.dataframe[0].value["full_name"])
    assert "✅ yes" in set(cricbuzz_table(at)["In database"])


def test_crud_page_blocks_team_delete():
    at = open_page("crud")
    at.radio(key="crud_entity").set_value("Teams").run()
    at.selectbox(key="del_pick_Teams").set_value(2).run()
    assert any("cannot be deleted" in e for e in texts(at.error))


# --------------------------------------------------------------------------
# Top Player Stats (database fallback without an API key)
# --------------------------------------------------------------------------
def test_top_stats_page_database_fallback():
    at = open_page("top")
    assert_clean(at)
    assert len(at.dataframe) >= 2
    at.radio(key="bat_stat").set_value("Most Sixes").run()
    assert_clean(at)
    sixes = at.dataframe[0].value["6s"].tolist()
    assert sixes == sorted(sixes, reverse=True)

    search = next(t for t in at.text_input if t.label == "Player name")
    search.set_value("an")  # the page needs at least 2 letters
    button(at, label="Search").click().run()
    assert_clean(at)
    assert len(at.selectbox(key="player_pick").options) >= 1
