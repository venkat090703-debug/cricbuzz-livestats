"""Cricbuzz LiveStats - Home page (Streamlit entry point).

Run with:
    streamlit run main.py
"""

import os

os.environ.setdefault("OPENBLAS_NUM_THREADS", "1")

import streamlit as st  # noqa: E402

from utils.db_connection import run_query  # noqa: E402
from utils.ui import PAGES, safe_query, setup_page  # noqa: E402


def kpi_row() -> None:
    """Show database totals as metric cards."""
    sql = """
        SELECT (SELECT COUNT(*) FROM players) AS players,
               (SELECT COUNT(*) FROM matches) AS matches,
               (SELECT COUNT(*) FROM teams)   AS teams,
               (SELECT COUNT(*) FROM venues)  AS venues,
               (SELECT COUNT(*) FROM series)  AS series
    """
    counts = safe_query(run_query, sql, context="Could not load database totals")
    if counts is None or counts.empty:
        st.info(
            "Run `python scripts/init_db.py` and `python database/seed_data.py` to fill "
            "the database."
        )
        return
    row = counts.iloc[0]
    columns = st.columns(5)
    labels = [
        ("👤 Players", "players"),
        ("🏟️ Matches", "matches"),
        ("🏳️ Teams", "teams"),
        ("📍 Venues", "venues"),
        ("🏆 Series", "series"),
    ]
    for column, (label, key) in zip(columns, labels):
        column.metric(label, f"{int(row[key]):,}")

    sources = safe_query(
        run_query,
        """
        SELECT data_source, COUNT(*) AS n FROM matches GROUP BY data_source
    """,
        context="Could not load data sources",
        default=None,
    )
    if sources is not None and not sources.empty:
        parts = [f"**{int(r.n):,}** {r.data_source}" for r in sources.itertuples()]
        st.caption(
            "Matches by source: "
            + " · ".join(parts)
            + " (seed = generated sample data for SQL practice)"
        )


def main() -> None:
    """Render the Home page."""
    setup_page(
        "Cricbuzz LiveStats",
        "🏏",
        "Live cricket data from the Cricbuzz API + a SQL database with 25 analytics "
        "questions, interactive charts and full CRUD.",
    )
    kpi_row()

    st.subheader("🧭 Explore")
    nav = st.columns(4)
    for column, (path, label, icon) in zip(nav, PAGES[1:]):
        with column:
            st.page_link(path, label=label, icon=icon, width="stretch")

    st.subheader("📖 How to use each page")
    st.markdown(
        "- **🔴 Live Matches** - live, recent and upcoming matches as cards; pick a match "
        "to see the full scorecard and charts. Turn on auto-refresh for live games.\n"
        "- **🏆 Top Player Stats** - most runs, wickets, best averages and economy, ICC "
        "rankings, and a player search with career tables per format.\n"
        "- **📊 SQL Analytics** - choose a difficulty and question, read the SQL, run it, "
        "chart it and download the result. Try your own SELECT in the playground.\n"
        "- **🛠️ CRUD Operations** - add, view, edit and delete players, matches, venues "
        "and teams with validated forms; every executed SQL statement is shown."
    )


main()
