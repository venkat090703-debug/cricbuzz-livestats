"""Page 2 - Top Player Stats: batting & bowling leaders, ICC rankings, player search.

Primary source: Cricbuzz RapidAPI (via utils/api_client.py), or cached API
responses. If neither is available, the same statistics are computed from
the database's player_career_stats table and labelled "Showing database data".
"""

import os

os.environ.setdefault("OPENBLAS_NUM_THREADS", "1")

import html  # noqa: E402

import pandas as pd  # noqa: E402
import streamlit as st  # noqa: E402

from utils import api_client as api  # noqa: E402
from utils import etl  # noqa: E402
from utils.db_connection import DatabaseError, run_query  # noqa: E402
from utils.drilldowns import PLAYER, TEAM  # noqa: E402
from utils.queries import get_question  # noqa: E402
from utils.ui import (  # noqa: E402
    bar_chart,
    download_csv,
    popup_nonce,
    reset_popup,
    setup_page,
    show_chart,
    show_error,
    show_popup,
    show_source_note,
)

POPUP_SCOPE = "top_stats"
NOT_SAVED = (
    "This {kind} is not saved in your database yet. To add a player, open "
    "**🛠️ CRUD Operations → Players → 📖 Read**, search the name and click **⬇️ Import**."
)


def _close_popup() -> None:
    reset_popup(POPUP_SCOPE)


def clickable_table(table: pd.DataFrame, name_col: str | None, key: str, kind: str = "player"):
    """Leaderboard table where clicking a row opens that player's (or team's) pop-up."""
    st.caption(f"👆 Click a row to see the {kind}'s details from the database.")
    event = st.dataframe(
        table,
        hide_index=True,
        width="stretch",
        height=420,
        key=f"{key}_{popup_nonce(POPUP_SCOPE)}",
        on_select="rerun",
        selection_mode="single-row",
    )
    rows = event.selection.rows if event else []
    if rows and name_col and name_col in table.columns:
        name = str(table.iloc[rows[0]][name_col])
        drill = TEAM if kind == "team" else PLAYER
        param = "team" if kind == "team" else "name"
        try:
            detail = run_query(drill.sql, {param: name})
        except DatabaseError as exc:
            show_error(exc)
            return
        show_popup(
            drill.describe({"_value": name}),
            detail,
            name,
            _close_popup,
            sql=drill.sql,
            params={param: name},
            empty_message=NOT_SAVED.format(kind=kind),
        )


# Which API column holds the headline number for each stat (first match wins).
VALUE_COLUMNS = {
    "mostRuns": ["Runs", "R"],
    "highestScore": ["HS", "Highest", "Score", "Runs"],
    "highestAvg": ["Avg", "Average"],
    "mostHundreds": ["100s", "100", "Hundreds"],
    "mostSixes": ["6s", "Sixes"],
    "mostWickets": ["Wkts", "W", "Wickets"],
    "bestBowlingInnings": ["Wkts", "W", "Wickets"],
    "lowestEcon": ["Eco", "Econ", "Economy"],
}
NAME_COLUMNS = ["Batter", "Batsman", "Bowler", "Player", "Name"]

# Database fallback queries (same statistics from player_career_stats).
CAREER_SELECT = """
    SELECT p.full_name AS Player, p.country AS Country, c.matches AS M, c.innings AS Inns,
           c.runs AS Runs, c.highest_score AS HS, c.batting_average AS Avg,
           c.strike_rate AS SR, c.hundreds AS "100s", c.fifties AS "50s", c.sixes AS "6s",
           c.wickets AS Wkts, c.bowling_average AS "Bowl Avg", c.economy AS Eco,
           c.best_bowling AS BBI, c.data_source AS Source
    FROM player_career_stats c
    JOIN players p ON p.player_id = c.player_id
    WHERE c.format = :fmt
"""
DB_FALLBACK = {
    "mostRuns": (CAREER_SELECT + " ORDER BY c.runs DESC LIMIT 25", "Runs"),
    "highestScore": (
        CAREER_SELECT + " AND c.highest_score IS NOT NULL ORDER BY c.highest_score DESC LIMIT 25",
        "HS",
    ),
    "highestAvg": (
        CAREER_SELECT + " AND c.innings >= 10 AND c.batting_average IS NOT NULL "
        "ORDER BY c.batting_average DESC LIMIT 25",
        "Avg",
    ),
    "mostHundreds": (CAREER_SELECT + " ORDER BY c.hundreds DESC, c.runs DESC LIMIT 25", "100s"),
    "mostSixes": (CAREER_SELECT + " ORDER BY c.sixes DESC LIMIT 25", "6s"),
    "mostWickets": (CAREER_SELECT + " ORDER BY c.wickets DESC LIMIT 25", "Wkts"),
    "lowestEcon": (
        CAREER_SELECT + " AND c.wickets >= 20 AND c.economy IS NOT NULL "
        "ORDER BY c.economy ASC LIMIT 25",
        "Eco",
    ),
    "bestBowlingInnings": (
        """
        SELECT p.full_name AS Player, p.country AS Country, bs.wickets AS Wkts,
               bs.runs_conceded AS Runs, bs.overs AS Overs, m.match_description AS "Match",
               m.match_date AS "Date", bs.data_source AS Source
        FROM bowling_scorecard bs
        JOIN players p ON p.player_id = bs.player_id
        JOIN matches m ON m.match_id = bs.match_id
        WHERE m.match_format = :fmt
        ORDER BY bs.wickets DESC, bs.runs_conceded ASC
        LIMIT 25
    """,
        "Wkts",
    ),
}


def pick_column(frame: pd.DataFrame, candidates: list[str]) -> str | None:
    """Return the first column of ``frame`` matching one of the candidate names."""
    lowered = {str(c).lower(): c for c in frame.columns}
    for name in candidates:
        if name.lower() in lowered:
            return lowered[name.lower()]
    return None


def stat_table(stat_key: str, fmt: str) -> tuple[pd.DataFrame, str, str | None]:
    """Get a stat table from the API, falling back to the database.

    Returns:
        (table, source label, value column for the chart)
    """
    try:
        data = api.get_top_stats(stat_key, fmt)
        show_source_note(data)
        table = etl.parse_top_stats(data)
        if not table.empty:
            table = table.drop(columns=["Player ID"], errors="ignore")
            value_col = pick_column(table, VALUE_COLUMNS.get(stat_key, []))
            if value_col is None:
                numeric = table.select_dtypes("number").columns
                value_col = numeric[-1] if len(numeric) else None
            return table, "Cricbuzz API", value_col
        st.info("The API returned no rows for this stat.", icon="ℹ️")
    except api.CricbuzzAPIError as exc:
        show_error(exc, "Live stats unavailable")

    sql, value_col = DB_FALLBACK[stat_key]
    try:
        table = run_query(sql, {"fmt": fmt})
        table = table.dropna(axis=1, how="all")
        return table, "Database", value_col
    except DatabaseError as exc:
        show_error(exc)
        return pd.DataFrame(), "Database", None


def render_stat(stat_label: str, stat_key: str, fmt: str, key: str) -> None:
    """Show one leaderboard: table + top-10 horizontal bar chart."""
    with st.spinner(f"Loading {stat_label.lower()}..."):
        table, source, value_col = stat_table(stat_key, fmt)
    if table.empty:
        st.warning("No data available for this statistic.")
        return
    if source == "Database":
        st.caption(
            "🗄️ **Showing database data** (API unavailable). Rows marked `seed` are "
            "generated sample data."
        )
    else:
        st.caption("🌐 Source: Cricbuzz Cricket API (RapidAPI)")

    name_col = pick_column(table, NAME_COLUMNS) or table.columns[0]
    left, right = st.columns([1.1, 1])
    with left:
        clickable_table(table, name_col, key=f"tbl_{key}")
        download_csv(table, f"{stat_key}_{fmt}.csv", key=f"dl_{key}")
    with right:
        if value_col and value_col in table.columns:
            chart_data = table[[name_col, value_col]].copy()
            chart_data[value_col] = pd.to_numeric(chart_data[value_col], errors="coerce")
            chart_data = chart_data.dropna().head(10)
            ascending = stat_key == "lowestEcon"
            fig = bar_chart(
                chart_data,
                x=value_col,
                y=name_col,
                horizontal=True,
                title=f"Top 10 - {stat_label} ({fmt})",
                height=420,
            )
            if ascending:
                fig.update_yaxes(categoryorder="total descending")
            show_chart(fig, key=f"chart_{key}")


def render_leaderboards(stats: dict, fmt: str, prefix: str) -> None:
    """Stat picker + leaderboard for the batting or bowling tab."""
    label = st.radio("Statistic", list(stats), horizontal=True, key=f"{prefix}_stat")
    render_stat(label, stats[label], fmt, key=f"{prefix}_{stats[label]}_{fmt}")


def render_rankings(fmt: str) -> None:
    """ICC rankings from the API; database-based performance ranking as fallback."""
    labels = {
        "Batting": "batsmen",
        "Bowling": "bowlers",
        "All-rounders": "allrounders",
        "Teams": "teams",
    }
    choice = st.radio("Ranking", list(labels), horizontal=True, key="rank_cat")
    try:
        with st.spinner("Loading ICC rankings..."):
            data = api.get_rankings(labels[choice], fmt)
        show_source_note(data)
        table = etl.parse_rankings(data)
        if table.empty:
            st.info("The API returned no rankings for this selection.")
            return
        st.caption(f"🌐 ICC {choice} rankings - {fmt} (Cricbuzz API)")
        left, right = st.columns([1.1, 1])
        with left:
            clickable_table(
                table,
                pick_column(table, ["Name", "Player", "Team"]),
                key=f"tbl_rank_{labels[choice]}_{fmt}",
                kind="team" if choice == "Teams" else "player",
            )
            download_csv(table, f"icc_{labels[choice]}_{fmt}.csv", key="dl_rank")
        with right:
            if "Rating" in table.columns:
                show_chart(
                    bar_chart(
                        table.head(10),
                        x="Rating",
                        y="Name",
                        horizontal=True,
                        title=f"Top 10 by rating ({fmt})",
                        height=420,
                    ),
                    key="rank_chart",
                )
    except api.CricbuzzAPIError as exc:
        show_error(exc, "ICC rankings unavailable")
        st.caption(
            "🗄️ **Showing database data** instead: the weighted performance ranking "
            "from SQL question 21 (not official ICC rankings)."
        )
        try:
            frame = run_query(get_question(21)["sql"])
            frame = frame[frame["format"] == fmt]
            clickable_table(frame, "full_name", key=f"tbl_rank_db_{fmt}")
        except DatabaseError as db_exc:
            show_error(db_exc)


def profile_card(profile: dict) -> None:
    """Show a player's profile as a card."""
    esc = html.escape
    dob = profile.get("date_of_birth")
    rows = [
        ("Country", profile.get("country")),
        ("Role", profile.get("role_text") or profile.get("playing_role")),
        ("Batting", profile.get("batting_style")),
        ("Bowling", profile.get("bowling_style")),
        ("Born", dob.strftime("%d %b %Y") if hasattr(dob, "strftime") else dob),
        ("Teams", profile.get("teams")),
    ]
    items = "".join(
        f"<tr><td><b>{esc(k)}</b></td><td>{esc(str(v))}</td></tr>" for k, v in rows if v
    )
    st.markdown(
        f'<div class="profile-card"><h3>👤 {esc(profile.get("full_name", ""))}</h3>'
        f"<table>{items}</table></div>",
        unsafe_allow_html=True,
    )


def runs_by_format_chart(batting: pd.DataFrame) -> None:
    """Bar chart comparing career runs across formats."""
    if batting.empty or "Runs" not in batting.index:
        return
    runs = batting.loc["Runs"]
    frame = pd.DataFrame({"Format": runs.index, "Runs": [etl.to_int(v) for v in runs.values]})
    frame = frame[frame["Format"].isin(["Test", "ODI", "T20I", "IPL"])]
    if frame["Runs"].sum() > 0:
        show_chart(
            bar_chart(frame, x="Format", y="Runs", title="Career runs by format", height=340),
            key="runs_by_format",
        )


def render_api_player(player_id: int) -> None:
    """Profile + career tables for a player from the API."""
    try:
        with st.spinner("Loading player profile..."):
            info = api.get_player_info(player_id)
            batting = etl.parse_career_table(api.get_player_batting(player_id))
            bowling = etl.parse_career_table(api.get_player_bowling(player_id))
        show_source_note(info)
    except api.CricbuzzAPIError as exc:
        show_error(exc, "Player details unavailable")
        return
    left, right = st.columns([1, 1.4])
    with left:
        profile_card(etl.parse_player_profile(info))
    with right:
        runs_by_format_chart(batting)
    for title, table in (("🏏 Career batting", batting), ("🎯 Career bowling", bowling)):
        st.markdown(f"**{title}**")
        if table.empty:
            st.caption("No data.")
        else:
            st.dataframe(table, width="stretch")


def render_db_player(player_id: int) -> None:
    """Profile + career rows for a player from the database."""
    profile = run_query(
        """
        SELECT p.full_name, p.country, p.playing_role, p.batting_style, p.bowling_style,
               p.date_of_birth, t.team_name AS teams, p.data_source
        FROM players p LEFT JOIN teams t ON t.team_id = p.team_id
        WHERE p.player_id = :pid
    """,
        {"pid": player_id},
    )
    career = run_query(
        """
        SELECT format AS Format, matches AS M, innings AS Inns, runs AS Runs,
               highest_score AS HS, batting_average AS Avg, strike_rate AS SR,
               hundreds AS "100s", fifties AS "50s", wickets AS Wkts,
               bowling_average AS "Bowl Avg", economy AS Eco, best_bowling AS BBI,
               catches AS Ct, stumpings AS St
        FROM player_career_stats WHERE player_id = :pid
        ORDER BY CASE format WHEN 'Test' THEN 1 WHEN 'ODI' THEN 2 ELSE 3 END
    """,
        {"pid": player_id},
    )
    if profile.empty:
        st.warning("Player not found.")
        return
    record = profile.iloc[0].to_dict()
    left, right = st.columns([1, 1.4])
    with left:
        profile_card(record)
        st.caption(f"Source: database (`{record['data_source']}`)")
    with right:
        if not career.empty:
            show_chart(
                bar_chart(career, x="Format", y="Runs", title="Career runs by format", height=340),
                key="db_runs_by_format",
            )
    st.markdown("**📊 Career statistics**")
    st.dataframe(career, hide_index=True, width="stretch")


def render_search() -> None:
    """Player search: API first, database as fallback."""
    with st.form("player_search"):
        name = st.text_input("Player name", placeholder="e.g. Kohli, Smith, Rashid")
        submitted = st.form_submit_button("🔎 Search")
    if submitted:
        st.session_state["player_query"] = name.strip()
    query = st.session_state.get("player_query", "")
    if not query:
        st.caption("Type at least 2 letters and press Search.")
        return
    if len(query) < 2:
        st.warning("Please type at least 2 letters.")
        return

    results, from_api = [], True
    try:
        data = api.search_player(query)
        show_source_note(data)
        results = etl.parse_player_search(data)
    except api.CricbuzzAPIError as exc:
        show_error(exc, "Player search unavailable from the API")
    if not results:
        from_api = False
        try:
            frame = run_query(
                """
                SELECT player_id AS id, full_name AS name, country AS team, data_source
                FROM players WHERE LOWER(full_name) LIKE :pattern
                ORDER BY full_name LIMIT 50
            """,
                {"pattern": f"%{query.lower()}%"},
            )
            results = frame.to_dict("records")
            if results:
                st.caption("🗄️ **Showing database data** - search results from the local database.")
        except DatabaseError as exc:
            show_error(exc)
    if not results:
        st.info(f"No players found for '{query}'.")
        return

    options = {
        f"{r['name']} ({r.get('team') or 'Unknown'})"
        + (f" - {r['data_source']}" if not from_api else ""): r["id"]
        for r in results
    }
    choice = st.selectbox(f"{len(results)} player(s) found", list(options), key="player_pick")
    if from_api:
        render_api_player(options[choice])
    else:
        render_db_player(options[choice])


def main() -> None:
    """Render the Top Player Stats page."""
    setup_page(
        "Top Player Stats", "🏆", "Batting and bowling leaders, ICC rankings and player profiles"
    )
    fmt = st.radio("Format", ["Test", "ODI", "T20I"], index=1, horizontal=True, key="stats_fmt")
    tabs = st.tabs(["🏏 Batting", "🎯 Bowling", "📈 Rankings", "🔎 Player Search"])
    sections = [
        lambda: render_leaderboards(api.BATTING_STATS, fmt, "bat"),
        lambda: render_leaderboards(api.BOWLING_STATS, fmt, "bowl"),
        lambda: render_rankings(fmt),
        render_search,
    ]
    for tab, section in zip(tabs, sections):
        with tab:
            try:
                section()
            except Exception as exc:  # never show a raw traceback
                show_error(exc, "Something went wrong")


main()
