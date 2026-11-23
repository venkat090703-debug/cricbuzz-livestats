"""Page 1 - Live Matches: live / recent / upcoming matches and full scorecards.

All match data on this page comes from the Cricbuzz RapidAPI (through
utils/api_client.py) or from cached copies of earlier API responses. When
the API is unavailable, previously loaded API matches stored in the database
(data_source = 'api') are shown instead - seed sample data is never shown here.
"""

import os

os.environ.setdefault("OPENBLAS_NUM_THREADS", "1")

from datetime import timedelta  # noqa: E402

import pandas as pd  # noqa: E402
import streamlit as st  # noqa: E402

from utils import api_client as api  # noqa: E402
from utils import etl  # noqa: E402
from utils.db_connection import DatabaseError, run_query  # noqa: E402
from utils.ui import (  # noqa: E402
    bar_chart,
    match_card,
    setup_page,
    show_chart,
    show_error,
    show_source_note,
)

TAB_SOURCES = {
    "Live": (api.get_live_matches, "Live"),
    "Recent": (api.get_recent_matches, "Completed"),
    "Upcoming": (api.get_upcoming_matches, "Upcoming"),
}


# ---------------------------------------------------------------------------
# Data loading
# ---------------------------------------------------------------------------
def load_matches(kind: str) -> tuple[list[dict], dict | None, Exception | None]:
    """Fetch and parse one match list. Returns (matches, raw_response, error)."""
    fetch, _ = TAB_SOURCES[kind]
    try:
        data = fetch()
        return etl.parse_match_list(data), data, None
    except Exception as exc:  # API, network or parsing problems
        return [], None, exc


def db_api_matches(limit: int = 30) -> list[dict]:
    """Previously loaded API matches from the database (fallback for 'Recent')."""
    sql = """
        SELECT m.match_id, m.match_description AS match_desc, m.match_format AS format,
               m.match_date, m.status, s.series_name, t1.team_name AS team1,
               t1.short_name AS team1_short, t2.team_name AS team2, t2.short_name AS team2_short,
               w.team_name AS winner, m.victory_margin, m.victory_type,
               v.venue_name AS venue, v.city
        FROM matches m
        JOIN teams t1 ON t1.team_id = m.team1_id
        JOIN teams t2 ON t2.team_id = m.team2_id
        LEFT JOIN teams w ON w.team_id = m.winner_id
        LEFT JOIN series s ON s.series_id = m.series_id
        LEFT JOIN venues v ON v.venue_id = m.venue_id
        WHERE m.data_source = 'api'
        ORDER BY m.match_date DESC
        LIMIT :limit
    """
    frame = run_query(sql, {"limit": limit})
    matches = []
    for row in frame.to_dict("records"):
        if row["winner"]:
            status = f"{row['winner']} won by {row['victory_margin']} {row['victory_type']}"
        else:
            status = (row["victory_type"] or row["status"] or "").capitalize()
        matches.append(
            {
                **row,
                "status": status,
                "team1_score": "",
                "team2_score": "",
                "start_ist": None,
                "state": row["status"],
                "from_db": True,
            }
        )
    return matches


def db_scorecard(match_id: int) -> list[dict]:
    """Rebuild a scorecard from the database (for API matches loaded earlier)."""
    batting = run_query(
        """
        SELECT b.innings_no, b.team_id, t.team_name, t.short_name, p.full_name AS name,
               b.dismissal, b.runs, b.balls_faced AS balls, b.fours, b.sixes, b.strike_rate
        FROM batting_scorecard b
        JOIN players p ON p.player_id = b.player_id
        LEFT JOIN teams t ON t.team_id = b.team_id
        WHERE b.match_id = :mid
        ORDER BY b.innings_no, b.batting_position
    """,
        {"mid": match_id},
    )
    bowling = run_query(
        """
        SELECT bs.innings_no, p.full_name AS name, bs.overs, bs.maidens,
               bs.runs_conceded AS runs, bs.wickets, bs.economy
        FROM bowling_scorecard bs
        JOIN players p ON p.player_id = bs.player_id
        WHERE bs.match_id = :mid
        ORDER BY bs.innings_no, bs.id
    """,
        {"mid": match_id},
    )
    innings = []
    for number, group in batting.groupby("innings_no"):
        bowl = bowling[bowling["innings_no"] == number]
        innings.append(
            {
                "innings_no": int(number),
                "bat_team": group["team_name"].iloc[0] or "",
                "bat_team_short": group["short_name"].iloc[0] or "",
                "total": int(group["runs"].sum()),
                "wickets": int((group["dismissal"] != "not out").sum()),
                "overs": None,
                "run_rate": None,
                "extras": {},
                "batting": group.drop(
                    columns=["innings_no", "team_id", "team_name", "short_name"]
                ).to_dict("records"),
                "bowling": bowl.drop(columns=["innings_no"]).to_dict("records"),
                "fow": [],
            }
        )
    return innings


def filter_matches(matches: list[dict], fmt: str, search: str) -> list[dict]:
    """Apply the format filter and the series/team search box."""
    result = matches
    if fmt != "All":
        result = [m for m in result if m.get("format") == fmt]
    if search:
        needle = search.lower()
        result = [
            m
            for m in result
            if needle
            in " ".join(
                str(m.get(k, ""))
                for k in (
                    "series_name",
                    "team1",
                    "team2",
                    "team1_short",
                    "team2_short",
                    "match_desc",
                )
            ).lower()
        ]
    return result


# ---------------------------------------------------------------------------
# Rendering
# ---------------------------------------------------------------------------
def render_cards(matches: list[dict], status: str, empty_message: str) -> None:
    """Show matches as a two-column grid of cards."""
    if not matches:
        st.info(empty_message, icon="🏏")
        return
    columns = st.columns(2)
    for index, match in enumerate(matches):
        with columns[index % 2]:
            card_status = etl.map_state(match.get("state")) if match.get("state") else status
            match_card(match, card_status)


def render_innings(innings: dict) -> None:
    """Show one innings: summary metrics, batting, bowling, extras, fall of wickets."""
    overs = f" ({innings['overs']} ov)" if innings.get("overs") else ""
    cols = st.columns(4)
    cols[0].metric("Total", f"{innings['total']}/{innings['wickets']}{overs}")
    cols[1].metric("Run rate", f"{innings['run_rate']:.2f}" if innings.get("run_rate") else "-")
    extras = innings.get("extras") or {}
    cols[2].metric("Extras", extras.get("total", "-") if extras else "-")
    cols[3].metric("Batters used", len(innings["batting"]))

    batting = pd.DataFrame(innings["batting"])
    if not batting.empty:
        table = batting.rename(
            columns={
                "name": "Batter",
                "dismissal": "Dismissal",
                "runs": "R",
                "balls": "B",
                "fours": "4s",
                "sixes": "6s",
                "strike_rate": "SR",
            }
        )
        st.markdown("**🏏 Batting**")
        st.dataframe(
            table[["Batter", "Dismissal", "R", "B", "4s", "6s", "SR"]],
            hide_index=True,
            width="stretch",
        )
    bowling = pd.DataFrame(innings["bowling"])
    if not bowling.empty:
        table = bowling.rename(
            columns={
                "name": "Bowler",
                "overs": "O",
                "maidens": "M",
                "runs": "R",
                "wickets": "W",
                "economy": "Econ",
            }
        )
        st.markdown("**🎯 Bowling**")
        st.dataframe(
            table[["Bowler", "O", "M", "R", "W", "Econ"]], hide_index=True, width="stretch"
        )
    if extras:
        st.caption(
            f"Extras {extras.get('total', 0)} (b {extras.get('byes', 0)}, "
            f"lb {extras.get('leg_byes', 0)}, w {extras.get('wides', 0)}, "
            f"nb {extras.get('no_balls', 0)}, p {extras.get('penalty', 0)})"
        )
    if innings.get("fow"):
        fow = ", ".join(
            f"{w['score']}-{w['wicket']} ({w['batter']}, {w['over']} ov)" for w in innings["fow"]
        )
        st.caption(f"**Fall of wickets:** {fow}")


def render_match_charts(innings_list: list[dict]) -> None:
    """Charts: runs per innings and the match's top scorers."""
    totals = pd.DataFrame(
        [
            {
                "Innings": f"{i.get('bat_team_short') or i.get('bat_team') or 'Team'}"
                f" - inns {i['innings_no']}",
                "Runs": i["total"],
            }
            for i in innings_list
        ]
    )
    scorers = pd.DataFrame(
        [
            {
                "Batter": b["name"],
                "Runs": b["runs"],
                "Team": i.get("bat_team_short") or i.get("bat_team") or "Team",
            }
            for i in innings_list
            for b in i["batting"]
        ]
    )
    left, right = st.columns(2)
    with left:
        show_chart(
            bar_chart(totals, x="Innings", y="Runs", title="Runs per innings", height=360),
            key="runs_per_innings",
        )
    with right:
        if not scorers.empty:
            top = (
                scorers.groupby(["Batter", "Team"], as_index=False)["Runs"]
                .sum()
                .nlargest(8, "Runs")
            )
            show_chart(
                bar_chart(
                    top,
                    x="Runs",
                    y="Batter",
                    horizontal=True,
                    color="Team",
                    title="Top scorers in the match",
                    height=360,
                ),
                key="top_scorers",
            )


def render_live_now(match_id: int) -> None:
    """Current batters and bowler for a live match (from the commentary endpoint)."""
    try:
        mini = etl.parse_miniscore(api.get_commentary(match_id))
    except api.CricbuzzAPIError as exc:
        show_error(exc, "Live mini-score unavailable")
        return
    if not mini:
        return
    st.markdown("**⚡ At the crease**")
    cols = st.columns(3)
    for col, key, label in (
        (cols[0], "striker", "Striker"),
        (cols[1], "non_striker", "Non-striker"),
    ):
        player = mini.get(key)
        if player:
            col.metric(f"🏏 {label}: {player['name']}", f"{player['runs']} ({player['balls']})")
    bowler = mini.get("bowler")
    if bowler:
        cols[2].metric(
            f"🎯 Bowler: {bowler['name']}",
            f"{bowler['wickets']}/{bowler['runs']} ({bowler['overs']})",
        )
    extras = [
        f"CRR {mini['crr']}" if mini.get("crr") else "",
        f"RRR {mini['rrr']}" if mini.get("rrr") else "",
    ]
    if any(extras):
        st.caption(" · ".join(e for e in extras if e))


def render_scorecard(match: dict) -> None:
    """Detailed scorecard section for the selected match."""
    st.markdown(
        f"### 📋 {match.get('team1')} vs {match.get('team2')} - {match.get('match_desc', '')}"
    )
    if match.get("status"):
        st.caption(match["status"])

    innings_list, raw = [], None
    if not match.get("from_db"):
        with st.spinner("Loading scorecard from the Cricbuzz API..."):
            try:
                is_live = etl.map_state(match.get("state")) == "Live"
                raw = api.get_scorecard(match["match_id"], live=is_live)
                innings_list = etl.parse_scorecard(raw)
            except api.CricbuzzAPIError as exc:
                show_error(exc, "Scorecard unavailable from the API")
    if not innings_list:
        try:
            innings_list = db_scorecard(match["match_id"])
            if innings_list:
                st.info(
                    "Showing the scorecard stored in the database (loaded earlier from the API).",
                    icon="🗄️",
                )
        except DatabaseError as exc:
            show_error(exc)
    show_source_note(raw)

    if etl.map_state(match.get("state")) == "Live" and not match.get("from_db"):
        render_live_now(match["match_id"])

    if not innings_list:
        st.info("The scorecard is not available yet (the match may not have started).", icon="🕒")
        return
    tabs = st.tabs(
        [
            f"{i.get('bat_team_short') or i.get('bat_team') or 'Team'} - Innings {i['innings_no']}"
            for i in innings_list
        ]
    )
    for tab, innings in zip(tabs, innings_list):
        with tab:
            render_innings(innings)
    render_match_charts(innings_list)


def match_label(match: dict) -> str:
    """Label used in the match selectbox."""
    teams = (
        f"{match.get('team1_short') or match.get('team1')} vs "
        f"{match.get('team2_short') or match.get('team2')}"
    )
    fmt = match.get("format") or match.get("raw_format") or "Other"
    return f"{teams} - {match.get('match_desc', '')} ({fmt})"


# ---------------------------------------------------------------------------
# Page
# ---------------------------------------------------------------------------
def page_body(fmt: str, search: str) -> None:
    """Everything that should refresh together (tabs + scorecard)."""
    results = {kind: load_matches(kind) for kind in TAB_SOURCES}
    selectable: dict[str, dict] = {}

    tabs = st.tabs(["🔴 Live", "✅ Recent", "🕒 Upcoming"])
    for tab, kind in zip(tabs, TAB_SOURCES):
        matches, raw, error = results[kind]
        with tab:
            if error:
                show_error(error, f"Could not load {kind.lower()} matches")
            show_source_note(raw)
            filtered = filter_matches(matches, fmt, search)
            if kind == "Recent" and error:
                try:
                    filtered = filter_matches(db_api_matches(), fmt, search)
                    if filtered:
                        st.info("Showing matches loaded earlier from the API (database).", icon="🗄️")
                except DatabaseError as exc:
                    show_error(exc)
            if kind == "Live" and not filtered:
                st.info("No live matches right now - here are the most recent results.", icon="🏏")
                recent, _, _ = results["Recent"]
                render_cards(
                    filter_matches(recent, fmt, search)[:6],
                    "Completed",
                    "No recent matches either.",
                )
            else:
                render_cards(
                    filtered, TAB_SOURCES[kind][1], f"No {kind.lower()} matches match your filters."
                )
            for match in filtered:
                selectable.setdefault(match_label(match) + f" #{match['match_id']}", match)

    st.divider()
    st.subheader("🔍 Match details & scorecard")
    if not selectable:
        st.info(
            "No matches available to show a scorecard. Add your RapidAPI key or run "
            "`python scripts/load_from_api.py` to load matches.",
            icon="ℹ️",
        )
        return
    choice = st.selectbox("Select a match", list(selectable), key="selected_match")
    render_scorecard(selectable[choice])


def main() -> None:
    """Render the Live Matches page."""
    setup_page(
        "Live Matches",
        "🔴",
        "Live, recent and upcoming international and league matches from the Cricbuzz API",
    )

    c1, c2, c3, c4, c5 = st.columns([2, 3, 1.4, 1.4, 1.2])
    fmt = c1.selectbox("Format", ["All", "Test", "ODI", "T20I"], key="live_fmt")
    search = c2.text_input(
        "Search series or team", placeholder="e.g. India, Ashes, IPL", key="live_search"
    ).strip()
    auto = c3.toggle(
        "Auto-refresh",
        value=False,
        key="live_auto",
        help="Re-runs the page on a timer. Live data is re-fetched at most every "
        f"{api.LIVE_TTL // 60} minutes to protect the small monthly API quota.",
    )
    interval = c4.selectbox(
        "Every",
        [5, 10, 15],
        index=1,
        key="live_interval",
        format_func=lambda m: f"{m} min",
        disabled=not auto,
    )
    with c5:
        st.write("")
        if st.button(
            "🔄 Refresh",
            width="stretch",
            key="live_refresh",
            help=f"Redraw the page. API data younger than {api.LIVE_TTL // 60} minutes is "
            "reused, so this does not spend quota every time.",
        ):
            api.clear_streamlit_cache()
            st.rerun()
    if auto:
        st.caption(
            f"⏱️ Auto-refreshing every {interval} min (live API data is re-fetched at most "
            f"every {api.LIVE_TTL // 60} min to protect your quota)."
        )

    @st.fragment(run_every=timedelta(minutes=interval) if auto else None)
    def refreshing_section() -> None:
        """Fragment that re-runs on its own when auto-refresh is on."""
        try:
            page_body(fmt, search)
        except Exception as exc:  # never show a traceback
            show_error(exc, "Something went wrong while showing matches")

    refreshing_section()


main()
