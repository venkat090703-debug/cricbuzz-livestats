"""Cricbuzz LiveStats - Home page (Streamlit entry point).

Run with:
    streamlit run main.py
"""

import os

os.environ.setdefault("OPENBLAS_NUM_THREADS", "1")

import streamlit as st  # noqa: E402

from utils.config import get_setting  # noqa: E402
from utils.db_connection import run_query  # noqa: E402
from utils.ui import PAGES, safe_query, setup_page  # noqa: E402

# Optional: set GITHUB_REPO_URL in .env after pushing the project to GitHub.
GITHUB_URL = get_setting("GITHUB_REPO_URL")

FOLDER_TREE = """cricbuzz_livestats/
├── main.py                    # Home page (streamlit run main.py)
├── pages/                     # Live Matches, Top Player Stats, SQL Analytics, CRUD
├── utils/
│   ├── config.py              # reads .env / st.secrets
│   ├── db_connection.py       # ALL database access
│   ├── api_client.py          # ALL Cricbuzz RapidAPI calls (+ cache, retries)
│   ├── etl.py                 # API JSON -> rows -> database
│   ├── queries.py             # the 25 SQL questions
│   ├── crud.py                # create / read / update / delete
│   └── ui.py                  # shared UI helpers
├── database/                  # schema.sql, seed_data.py, cricbuzz.db
├── data/api_cache/            # saved API responses
├── scripts/                   # init_db.py, load_from_api.py, test_queries.py
└── README.md"""

USE_CASES = [
    (
        "📺 Sports media & broadcasting",
        "Live scorecards and instant player/team statistics for commentary, graphics and "
        "real-time audience engagement.",
    ),
    (
        "🎮 Fantasy cricket platforms",
        "Recent form (last 5 / 10 innings), consistency and venue records help users pick "
        "their fantasy XI.",
    ),
    (
        "📈 Cricket analytics firms",
        "Head-to-head records, toss impact, partnerships and quarterly career trajectories "
        "power deeper performance analysis.",
    ),
    (
        "🎓 Education & training",
        "25 graded SQL questions (beginner to advanced) on a realistic relational schema - a "
        "hands-on way to practise JOINs, CTEs and window functions.",
    ),
    (
        "🎲 Sports betting & prediction",
        "Home/away splits, close-match performance and form indicators feed probability models "
        "and pre-match insights.",
    ),
]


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

    left, right = st.columns([3, 2], gap="large")
    with left:
        st.subheader("🎯 Problem statement")
        st.write(
            "Cricket fans, analysts and media teams need live match information **and** deep "
            "historical analysis in one place. Cricbuzz LiveStats pulls live scores, "
            "scorecards and player statistics from the Cricbuzz Cricket API (RapidAPI), "
            "stores structured data in a SQL database, and answers 25 analytical questions "
            "with interactive tables and charts. A CRUD module lets you manage the data "
            "through simple forms."
        )

        st.subheader("💼 Business use cases")
        for title, text in USE_CASES:
            with st.expander(title):
                st.write(text)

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

    with right:
        st.subheader("🧰 Tools used")
        tools = [
            "🐍 Python",
            "🗄️ SQL (SQLite / MySQL / PostgreSQL)",
            "📺 Streamlit",
            "🌐 REST API (Cricbuzz on RapidAPI)",
            "🐼 pandas",
            "📈 Plotly",
            "🧱 SQLAlchemy",
        ]
        st.markdown("\n".join(f"- {tool}" for tool in tools))

        st.subheader("🗂️ Folder structure")
        st.code(FOLDER_TREE, language="text")

        st.subheader("⚙️ Setup summary")
        st.code(
            "python -m venv .venv && .venv\\Scripts\\activate\n"
            "pip install -r requirements.txt\n"
            "copy .env.example .env        # add RAPIDAPI_KEY\n"
            "python scripts/init_db.py\n"
            "python database/seed_data.py\n"
            "python scripts/load_from_api.py --limit 20   # optional\n"
            "streamlit run main.py",
            language="bash",
        )
        repo_link = f" · [GitHub repository]({GITHUB_URL})" if GITHUB_URL else ""
        st.markdown(f"📘 Full instructions are in **README.md**{repo_link}")
        if not GITHUB_URL:
            st.caption("Tip: set `GITHUB_REPO_URL` in `.env` to show a link to your repository.")


main()
