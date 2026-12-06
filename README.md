# 🏏 Cricbuzz LiveStats: Real-Time Cricket Insights & SQL-Based Analytics

A multi-page **Streamlit** dashboard that combines live cricket data from the
**Cricbuzz Cricket API (RapidAPI)** with a **SQL database**, **25 SQL analytics
questions** (beginner → advanced), interactive **Plotly** charts and full
**CRUD** operations.

### 🔗 Live app: **https://cricbuzz-livestats-edeqq4nbl6vlgnutqw9jaz.streamlit.app/**

Hosted free on Streamlit Community Cloud. If it says the app is asleep, click
**"Yes, get this app back up!"** and wait about 30 seconds.

---

## 📑 Contents

1. [Features](#-features)
2. [Screenshots](#-screenshots)
3. [Tech stack](#-tech-stack)
4. [Folder structure](#-folder-structure)
5. [Setup (step by step)](#-setup-step-by-step)
6. [Switching to MySQL / PostgreSQL](#-switching-to-mysql--postgresql)
7. [Data sources & the strict API rule](#-data-sources--the-strict-api-rule)
8. [The 25 SQL questions](#-the-25-sql-questions)
9. [Assumptions](#-assumptions)
10. [Troubleshooting](#-troubleshooting)

---

## ✨ Features

### 🏠 Home (`main.py`)
- KPI cards from the database: players, matches, teams, venues, series (and matches per data source).
- Navigation buttons to every page and a short guide to what each page does.

### 🔴 Live Matches
- Tabs **Live | Recent | Upcoming** with match cards: series, description, teams + scores,
  status text, venue + city and start time in **IST**, plus coloured status badges
  (🔴 Live, ✅ Completed, 🕒 Upcoming).
- Filters: format (All / Test / ODI / T20I) and a series/team search box.
- Pick a match to see the **full scorecard** per innings: batting (R, B, 4s, 6s, SR, dismissal),
  bowling (O, M, R, W, Econ), extras, total and fall of wickets; for live games the current
  striker / non-striker / bowler.
- Charts: runs per innings and the match's top scorers.
- **Auto-refresh** toggle (30 / 45 / 60 s) and a manual refresh button.
- No live matches → a friendly message and the most recent results instead.

### 🏆 Top Player Stats
- Format selector (Test / ODI / T20I).
- **Batting**: most runs, highest score, best average, most hundreds, most sixes.
- **Bowling**: most wickets, best bowling (innings), best economy.
- Each stat: sortable table, CSV download and a horizontal top-10 bar chart.
- **Rankings**: ICC batting / bowling / all-rounder / team rankings.
- Click a row in any leaderboard or ranking to open a pop-up with that player's (or team's)
  details from the database.
- **Player search**: profile card (country, role, styles, DOB, teams), career batting and
  bowling tables per format and a runs-by-format chart.
- API unavailable → the same stats are computed from the database and labelled
  **"Showing database data"**.

### 📊 SQL Analytics
- Difficulty filter in the sidebar; **⬅️ Previous / Next ➡️** buttons and a question list on
  the page.
- For each question: full question text, the SQL (expandable), adjustable parameters
  (e.g. look-back days for Q2), **Run** button, results table with row count and execution
  time, **CSV download** and an automatic chart.
- **Drill-down pop-ups**: click any cell (or a bar / point in the chart) to see the records
  behind it. Example: Q6 *Unknown = 44* lists those 44 players, Q5 *India = 78* lists the
  78 wins, Q12 *home_wins* lists only home wins, a player name opens their profile and
  career. The pop-up shows 5 rows (scroll for the rest), the SQL it ran, a CSV download and a
  **✖ Close** button. Rules live in `utils/drilldowns.py`.
- **Run all 25** button with a pass/fail summary table (click a row to open that question).
- **SQL playground**: run your own `SELECT` / `WITH` query (anything else is rejected and the
  query runs in a read-only session) with the database schema shown for reference.

### 🛠️ CRUD Operations
- Entities: **Players, Matches, Venues, Teams**.
- Tabs **➕ Create | 📖 Read | ✏️ Update | 🗑️ Delete**.
- Forms with proper widgets (drop-downs filled from the database, date pickers, number inputs)
  and validation (required fields, ranges, duplicate IDs, both teams different, winner must
  be one of the teams, etc.).
- Read: search, filters (country, role, team, format, status, source) and pagination. Click a
  row for a pop-up of linked records (a player's career, a team's or venue's matches, a
  match's scorecard).
- Players → Read also searches **every real player on Cricbuzz** (`/stats/v1/player/search`,
  1 API request per new name, then reused). Players not yet in the database can be imported
  with one click (profile + career stats, up to 3 requests); they are saved with
  `data_source = 'api'` and then appear in the search, Update and Delete lists.
- Update: pick a record → pre-filled form → save.
- Delete: pick a record → see its details and dependent rows → confirmation checkbox →
  delete (players/matches can optionally delete their scorecard rows; teams/venues that are
  still referenced are protected).
- Every action shows success/error and a **"SQL executed"** expander with the real statement.

---

## 🖼️ Screenshots

> Add your own screenshots to `docs/screenshots/` after running the app.

| Page | Screenshot |
|------|-----------|
| Home | `docs/screenshots/home.png` |
| Live Matches | `docs/screenshots/live_matches.png` |
| Top Player Stats | `docs/screenshots/top_player_stats.png` |
| SQL Analytics | `docs/screenshots/sql_analytics.png` |
| CRUD Operations | `docs/screenshots/crud.png` |

---

## 🧰 Tech stack

| Tool | Used for |
|------|----------|
| Python 3.10+ | everything |
| Streamlit | multi-page web app (`pages/` folder) |
| requests | calls to the Cricbuzz Cricket API on RapidAPI |
| pandas | data frames |
| Plotly | interactive charts |
| SQLAlchemy | one connection layer for SQLite / MySQL / PostgreSQL |
| python-dotenv | reads secrets from `.env` |
| SQLite (default) | database file `database/cricbuzz.db` |
| Optional: `pymysql`, `psycopg2-binary` | MySQL / PostgreSQL drivers |
| Optional: `ruff` | PEP 8 linting (`ruff check .`) |
| Optional: `pytest` | automated tests (`pytest`) |

---

## 🗂️ Folder structure

```
cricbuzz_livestats/
├── main.py                    # Streamlit entry point = Home page
├── pages/
│   ├── 1_🔴_Live_Matches.py
│   ├── 2_🏆_Top_Player_Stats.py
│   ├── 3_📊_SQL_Analytics.py
│   └── 4_🛠️_CRUD_Operations.py
├── utils/
│   ├── __init__.py
│   ├── config.py              # reads RAPIDAPI_KEY / DB_URL from .env (or st.secrets)
│   ├── db_connection.py       # ALL database connection handling
│   ├── api_client.py          # ALL Cricbuzz API calls, retries, caching, error handling
│   ├── etl.py                 # API JSON -> rows -> database (upserts)
│   ├── queries.py             # the 25 SQL questions (+ playground validator)
│   ├── crud.py                # create / read / update / delete logic
│   └── ui.py                  # shared UI: page setup, CSS, sidebar, cards, charts
├── database/
│   ├── schema.sql             # CREATE TABLE + CREATE INDEX
│   ├── seed_data.py           # realistic sample data for the SQL questions
│   └── cricbuzz.db            # SQLite file (git-ignored)
├── data/api_cache/            # saved raw API responses (git-ignored)
├── scripts/
│   ├── init_db.py             # creates tables + indexes
│   ├── load_from_api.py       # fetches from the API and loads the DB
│   └── test_queries.py        # runs all 25 queries and reports rows / time / errors
├── tests/                     # pytest suite (see "Quality checks and tests")
├── .streamlit/config.toml     # cricket-green theme
├── .env.example               # template for your secrets
├── .gitignore
├── pyproject.toml             # ruff (lint) settings
├── run_app.ps1                # Windows launcher (uses .venv, sets OPENBLAS_NUM_THREADS=1)
├── run_tests.ps1              # Windows: ruff + pytest in one command
├── requirements.txt
└── README.md
```

`utils/config.py` was added to the required structure so that secrets are read in exactly
one place.

---

## 🚀 Setup (step by step)

### 1. Create a virtual environment and install packages

```bash
cd cricbuzz_livestats
python -m venv .venv
# Windows:
.venv\Scripts\activate
# macOS / Linux:
source .venv/bin/activate

pip install -r requirements.txt
```

### 2. Get a RapidAPI key for the Cricbuzz Cricket API

1. Create a free account at <https://rapidapi.com>.
2. Search for **"Cricbuzz Cricket"** (host `cricbuzz-cricket.p.rapidapi.com`) and subscribe to
   the free **Basic** plan.
3. Copy your **X-RapidAPI-Key** from the endpoint test page.

### 3. Create your `.env` file

```bash
copy .env.example .env      # Windows
cp .env.example .env        # macOS / Linux
```

Edit `.env`:

```
RAPIDAPI_KEY=paste_your_key_here
DB_URL=sqlite:///database/cricbuzz.db
```

`.env` is git-ignored, so your key is never committed. (You can instead put the same keys in
`.streamlit/secrets.toml`; it is also git-ignored.) **Without a key the app still runs**, using
cached API responses and the database.

### 4. Create the database and load data

```bash
python scripts/init_db.py                    # create tables + indexes
python database/seed_data.py                 # sample data so every SQL question has rows
python scripts/load_from_api.py --limit 20   # optional: real data from the API
python scripts/load_legends.py --dry-run     # optional: plan for legends + India WC players
python scripts/load_legends.py               # optional: import them (stops at the API reserve)
python scripts/test_queries.py               # optional: check all 25 queries (expect 25/25)
```

**Preferred players.** `utils/player_groups.py` lists ⭐ legends of every team (1st
preference) and 🇮🇳 India's 2011 and 2023 ODI World Cup squads (2nd preference).
`scripts/load_legends.py` imports their real profiles and career stats from Cricbuzz and
stores the groups in the `player_tags` table; `--tag-only` tags players already saved
without any API request. The full list needs about 220 requests, more than one month of the
free plan, so run it again after the monthly reset (it resumes where it stopped). On the SQL
Analytics page results get a **tags** column, and tagged players are listed first when values
tie; the questions' own ordering (e.g. by runs) is never changed.

`load_from_api.py` options: `--limit` (matches, default 10), `--players` (player profiles,
default 20), `--sleep` (seconds between calls, default 0.6), `--skip-series`. Re-running is
safe (rows are upserted, no duplicates).

### 5. Run the app

```bash
streamlit run main.py
```

Open <http://localhost:8501>. On Windows you can also run `.\run_app.ps1`.

---

## 🔁 Switching to MySQL / PostgreSQL

All database access goes through `utils/db_connection.py`, so only `DB_URL` changes:

```bash
# MySQL
pip install pymysql
DB_URL=mysql+pymysql://user:password@localhost:3306/cricbuzz

# PostgreSQL
pip install psycopg2-binary
DB_URL=postgresql+psycopg2://user:password@localhost:5432/cricbuzz
```

Create the empty database first (`CREATE DATABASE cricbuzz;`), then run `init_db.py` and
`seed_data.py` as above.

What is portable and what is not:
- **Schema, CRUD, ETL, seed data**: portable. `schema.sql` uses only `INTEGER`, `VARCHAR`,
  `REAL`, `DATE`. The placeholder `AUTO_INCREMENT_PK` is turned into the right auto-increment
  key for each database, and `IF NOT EXISTS` is removed from `CREATE INDEX` on MySQL.
- **Analytics SQL** (`utils/queries.py`): written for **SQLite 3.25+** (as the brief asks).
  Most queries are standard SQL. The comments in each query mark the few dialect differences:
  - year/quarter: SQLite `strftime('%Y', d)` → MySQL `YEAR(d)` / `QUARTER(d)`,
    PostgreSQL `EXTRACT(YEAR FROM d)` (Q16, Q25)
  - string concat: `a || b` → MySQL `CONCAT(a, b)` (Q2, Q13, Q25)
  - `CAST(x AS INTEGER)` → MySQL `CAST(x AS SIGNED)` (Q18)
  - PostgreSQL's `ROUND(x, 2)` needs a `NUMERIC` argument
  - the Top Player Stats fallback uses double-quoted column aliases such as `"100s"`;
    MySQL needs `ANSI_QUOTES` mode or backticks for these.

### SQLite extras: `SQRT` and `STDDEV_SAMP`

SQLite has no square-root or standard-deviation aggregate by default. `db_connection.py`
registers them on every new SQLite connection (via SQLAlchemy
`event.listen(engine, "connect", ...)` + `create_function` / `create_aggregate`):

- `SQRT(x)`
- `STDDEV_SAMP(x)` and `STDEV(x)`: sample standard deviation

MySQL and PostgreSQL already have `SQRT` and `STDDEV_SAMP`, so Q19 and Q23 run unchanged.
Foreign-key enforcement (`PRAGMA foreign_keys = ON`) is switched on in the same hook.

---

## 🌐 Data sources & the strict API rule

- The **only** external source is the Cricbuzz Cricket API on RapidAPI
  (`https://cricbuzz-cricket.p.rapidapi.com`, headers `x-rapidapi-key` / `x-rapidapi-host`).
  No other cricket API, library or web scraping is used.
- **Only `utils/api_client.py` makes HTTP calls.** It has one `_get()` helper with a 10 s timeout,
  up to 3 attempts with exponential backoff on 429/5xx/network errors (including RapidAPI's
  "rate limit per second"), and clear errors for a bad key (401/403) or an exhausted monthly quota.
- Every successful response is saved to `data/api_cache/`. If the API fails (or there is no
  key) the cached copy is used and the UI says so.
- **Quota protection.** The free Basic plan allows only **about 200 requests a month**, so:
  - a saved response is reused, without any request, while it is fresh: live data 10 min,
    recent/upcoming lists 30 min, stats/rankings/finished scorecards 1 day, player profiles,
    careers, venues, squads and series 7 days;
  - the "requests remaining" count that RapidAPI sends with every response is shown in the
    sidebar, and when only `API_QUOTA_RESERVE` (default 10) are left the app stops calling the
    API and shows saved data instead;
  - auto-refresh on the Live page runs every 5–15 minutes (off by default);
  - `load_from_api.py` defaults to `--limit 5 --players 5` (about 30 requests) and stops
    cleanly, keeping what it loaded, when the reserve is reached.
- The Live Matches page shows only API data (live, cached, or matches loaded earlier from the
  API). It never shows seed data.
- **Seed data**: because the free plan cannot provide years of history, `seed_data.py` generates
  sample data for the SQL practice questions. Every seeded row has `data_source = 'seed'` and the
  UI labels it. Rows from the API have `'api'`; rows created on the CRUD page have `'manual'`.

Endpoints used (one function each in `api_client.py`):

| Function | Endpoint |
|---|---|
| `get_live_matches()` | `/matches/v1/live` |
| `get_recent_matches()` | `/matches/v1/recent` |
| `get_upcoming_matches()` | `/matches/v1/upcoming` |
| `get_match_info(id)` | `/mcenter/v1/{id}` |
| `get_scorecard(id)` | `/mcenter/v1/{id}/scard` (falls back to `/hscard`) |
| `get_commentary(id)` | `/mcenter/v1/{id}/leanback` (live mini-score; falls back to `/comm`) |
| `get_top_stats(type, format)` | `/stats/v1/topstats/0?statsType=...&matchType=1\|2\|3` (Test/ODI/T20I) |
| `get_rankings(category, format)` | `/stats/v1/rankings/{batsmen\|bowlers\|allrounders\|teams}?formatType=...` |
| `search_player(name)` | `/stats/v1/player/search?plrN=...` |
| `get_player_info(id)` | `/stats/v1/player/{id}` |
| `get_player_batting(id)` / `get_player_bowling(id)` | `/stats/v1/player/{id}/batting`, `/bowling` |
| `get_series_list()` | `/series/v1/international` |
| `get_venue(id)` | `/venues/v1/{id}` |
| `get_team_players(id)` | `/teams/v1/{id}/players` |

The Cricbuzz API has used two JSON styles over time (nested camelCase, e.g. `batTeamDetails`,
and flat lowercase, e.g. `batteamname`), and it leaves out fields whose value is 0. The parsers
in `utils/etl.py` accept both styles and treat missing numbers as 0.

Things learned from the real API (Nov 2026) and handled in the code:
- numbers and flags arrive as strings (`"368"`, `"True"` / `"False"`);
- match info (`/mcenter/v1/{id}`) puts the **toss** text in `status` even after the match, so
  the result is read from the match list's status instead ("India won by 7 wkts");
- scorecards have team **names** but no team ids, so ids are matched from the two teams;
- `/hcomm` has no live mini-score; `/leanback` and `/comm` do;
- top-stats rows start with the player id, one value more than the headers.

Trimmed copies of these real responses are kept in `tests/real_samples/` and tested.

---

## ❓ The 25 SQL questions

**Beginner** (SELECT / WHERE / GROUP BY / ORDER BY)
1. All players who represent India: name, role, batting and bowling style.
2. Matches in the last N days (default 30): description, teams, venue + city, date.
3. Top 10 ODI run scorers: runs, batting average, centuries.
4. Venues with capacity above 25,000 (top 10).
5. Matches won by each team.
6. Player count per playing role.
7. Highest individual score in each format.
8. Series that started in 2024.

**Intermediate** (JOINs, subqueries, aggregates)

9. All-rounders with more than 1000 runs and more than 50 wickets.
10. Last 20 completed matches with winner, margin, victory type and venue.
11. Players in 2+ formats: Test / ODI / T20I runs (CASE WHEN pivot) and overall average.
12. Home vs away wins per team.
13. Partnerships of 100+ runs by consecutive batters.
14. Bowlers with 3+ matches (of 4+ overs) at the same venue: economy, wickets.
15. Close matches (< 50 runs or < 5 wickets): average runs and close matches won.
16. Since 2020, per player per year: average runs per match and strike rate (5+ matches).

**Advanced** (CTEs, window functions)

17. Toss advantage: win % for the toss winner by decision (bat / bowl).
18. Most economical bowlers in ODI + T20I (10+ matches, 2+ overs per match).
19. Most consistent batsmen since 2022 (average and standard deviation, 10+ balls per innings).
20. Match counts and batting averages per format (20+ total matches).
21. Weighted performance ranking per format (batting + bowling + fielding points, `RANK()`).
22. Head-to-head for team pairs with 5+ matches in the last 3 years (wins, margins,
    batting first vs bowling first by venue, win %).
23. Recent form from the last 10 innings (`ROW_NUMBER()`), categorised Excellent / Good /
    Average / Poor.
24. Best batting partnerships (5+ partnerships): average, 50+ count, highest, success rate.
25. Quarterly career trajectory with `LAG()`: Improving / Declining / Stable and
    Career Ascending / Declining / Stable.

---

## 📝 Assumptions

- **Fielding points (Q21)**: the brief names fielding but gives no formula. We use
  `catches × 3 + stumpings × 3 + run_outs × 2`. Batting and bowling use the brief's formulas;
  NULL parts count as 0. (Because keepers take many catches, they rank highly in this scheme.)
- **Form thresholds (Q23)**, applied in order:
  Excellent = average of last 5 ≥ 50, or (average of last 10 ≥ 40 and 3+ fifties);
  Good = average of last 10 ≥ 30 or 2+ fifties; Average = average of last 10 ≥ 15;
  Poor = everything else. Players need 5+ innings.
- **Quarterly trend (Q25)**: Improving = more than 10% above the previous quarter's average,
  Declining = more than 10% below, otherwise Stable. Trajectory compares the counts of
  Improving and Declining quarters.
- **Partnerships (Q13, Q24)**: derived by self-joining `batting_scorecard` on the same match and
  innings where `b2.batting_position = b1.batting_position + 1`, adding both batters' runs
  (the brief's definition).
- **Minimum samples**: Q15 lists players with 3+ close-match innings, and Q19 needs 10+
  qualifying innings, so averages and standard deviations are meaningful.
- **Home team (Q12)**: home means the venue's country equals the team's country (Afghanistan's
  home games are in the UAE, so they count as away).
- **Seed data**: 12 international teams (Cricbuzz team ids), 43 real grounds with approximate
  capacities, 204 **fictional** players (generated names, so no real person's record is
  misrepresented), about 110 bilateral tours and about 500 matches from January 2020 to today
  (plus a few upcoming). Scorecards are simulated innings by innings, so totals, results,
  margins and bowling figures agree. Career stats = a simulated pre-2020 career + the
  2020-today scorecard totals. Fixed random seed 42.

---

## 🛠️ Troubleshooting

| Problem | Fix |
|---|---|
| **"No RapidAPI key configured"** | Create `.env` from `.env.example` and set `RAPIDAPI_KEY`. Restart Streamlit. |
| **"The API rejected the key (HTTP 401/403)"** | The key is wrong, or you have not subscribed to the *Cricbuzz Cricket* API on RapidAPI. Check the key on RapidAPI. |
| **"RapidAPI quota exceeded"** | The free plan's monthly limit is used up. The app keeps working with cached responses (`data/api_cache/`) and the database. Wait for the reset or upgrade the plan. Keep auto-refresh off and use small `--limit` values. |
| **"database is locked"** (SQLite) | Another process (for example a running `seed_data.py` or a DB browser) is writing. Close it and try again. |
| **"no such table"** | Run `python scripts/init_db.py`, then `python database/seed_data.py`. |
| **Empty SQL results** | Run `python database/seed_data.py`, then `python scripts/test_queries.py` (expect 25/25). Q2 depends on today's date; widen the "days" window if the data is old. |
| **`OpenBLAS error: Memory allocation still failed`** (Windows, low memory) | Set `OPENBLAS_NUM_THREADS=1` before starting, e.g. `$env:OPENBLAS_NUM_THREADS="1"` in PowerShell, or use `run_app.ps1`. |
| **MySQL/PostgreSQL driver errors** | `pip install pymysql` or `pip install psycopg2-binary`, and check `DB_URL`. |

### Quality checks and tests

On Windows, run everything with one command:

```powershell
.\run_tests.ps1
```

Or step by step:

```bash
ruff check .                    # PEP 8 + docstrings (settings in pyproject.toml)
pytest                          # 141 automated tests
python scripts/test_queries.py  # 25/25 queries against your real database
```

The pytest suite (`tests/`) builds its own throwaway database in `.test_data/`, uses fake
API responses and blanks `RAPIDAPI_KEY`, so it never changes your data or spends API quota.
It covers:

| File | What it checks |
|---|---|
| `test_api_client.py` | headers, retries/backoff, bad key, quota, 404, timeouts, cache fallback, endpoint paths |
| `test_etl.py` | every parser (both Cricbuzz JSON styles), plus a full `load_from_api.py` run and re-run (no duplicates) |
| `test_queries.py` | all 25 questions return rows; playground blocks writes; read-only session |
| `test_crud.py` | create/read/update/delete, every validation rule, cascade and protected deletes |
| `test_pages.py` | every Streamlit page loads; Live, SQL, CRUD and Top Stats interactions |
| `test_drilldowns.py` | every cell of all 25 questions opens a working pop-up; counts match the lists |
