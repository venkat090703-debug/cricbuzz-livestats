"""Shared Streamlit UI helpers: page setup, CSS, sidebar, cards, charts, errors.

Every page starts with ``setup_page(title, icon)`` so they all look the same
and all show the same sidebar (DB status, API status, refresh button).
"""

import html
from datetime import datetime

import pandas as pd
import plotly.express as px
import plotly.graph_objects as go
import streamlit as st

from utils import api_client
from utils.config import get_api_key
from utils.db_connection import DatabaseError, test_connection

APP_TITLE = "Cricbuzz LiveStats"
APP_TAGLINE = "Real-time cricket insights & SQL-based analytics"

# Chart colours. Multi-series charts use a colour-blind-checked categorical
# palette in a FIXED order (series 1 is always blue, 2 orange, ...).
# Single-series charts use the app's cricket green.
CATEGORICAL = [
    "#4a94ec",
    "#f07b4a",
    "#2cc78f",
    "#f5b324",
    "#ee8fb3",
    "#6fd46f",
    "#8f82f2",
    "#f0605f",
]
SINGLE_SERIES = "#22C55E"
INK_PRIMARY, INK_SECONDARY, INK_MUTED = "#EEF3EF", "#B4BEB7", "#7E8A82"
GRID, AXIS, SURFACE = "#26302A", "#3A463E", "#121814"

STATUS_BADGES = {
    "Live": ("🔴", "Live", "badge-live"),
    "Completed": ("✅", "Completed", "badge-done"),
    "Upcoming": ("🕒", "Upcoming", "badge-upcoming"),
}

PAGES = [
    ("main.py", "Home", "🏠"),
    ("pages/1_🔴_Live_Matches.py", "Live Matches", "🔴"),
    ("pages/2_🏆_Top_Player_Stats.py", "Top Player Stats", "🏆"),
    ("pages/3_📊_SQL_Analytics.py", "SQL Analytics", "📊"),
    ("pages/4_🛠️_CRUD_Operations.py", "CRUD Operations", "🛠️"),
]

_CSS = """
<style>
/* Metric cards */
[data-testid="stMetric"] {
    background: #161D19;
    border: 1px solid #26302A;
    border-left: 5px solid #22C55E;
    border-radius: 12px;
    padding: 12px 16px;
    box-shadow: 0 0 14px rgba(34, 197, 94, 0.10);
}
[data-testid="stMetricLabel"] p { font-weight: 600; color: #B4BEB7; }

/* Page header: floodlit pitch */
.app-header {
    background: radial-gradient(ellipse at top left, #2f9e55 0%, #14532D 45%, #0B2716 100%);
    color: #ffffff; border-radius: 14px; padding: 18px 24px; margin-bottom: 18px;
    border: 1px solid #1f6b3a; box-shadow: 0 0 24px rgba(34, 197, 94, 0.18);
}
.app-header h1 { color: #ffffff; margin: 0; font-size: 1.9rem; }
.app-header p  { color: #C9F2D6; margin: 4px 0 0 0; }

/* Status badges: icon + label, never colour alone */
.badge { display: inline-block; padding: 2px 10px; border-radius: 999px; font-size: 0.78rem;
         font-weight: 600; white-space: nowrap; }
.badge-live     { background: #3b1416; color: #ff9b9b; border: 1px solid #7a2a2e; }
.badge-done     { background: #12301d; color: #86efac; border: 1px solid #23633b; }
.badge-upcoming { background: #142640; color: #9cc4ff; border: 1px solid #2c4f80; }
.badge-format   { background: #222925; color: #d4dbd6; border: 1px solid #3a463e; }
.badge-level    { background: #3a2c0c; color: #fcd77a; border: 1px solid #6e5418; }

/* Match cards */
.match-card { background: #161D19; border: 1px solid #26302A; border-radius: 14px;
              padding: 14px 16px; margin-bottom: 12px; box-shadow: 0 2px 8px rgba(0,0,0,0.35); }
.match-card .series { color: #B4BEB7; font-size: 0.8rem; margin-bottom: 4px; }
.match-card .teams  { display: flex; justify-content: space-between; font-size: 1.02rem;
                      font-weight: 600; margin: 2px 0; color: #EEF3EF; }
.match-card .score  { font-variant-numeric: tabular-nums; font-weight: 500; }
.match-card .status { color: #4ADE80; font-size: 0.88rem; margin-top: 6px; }
.match-card .meta   { color: #8f9a93; font-size: 0.8rem; margin-top: 4px; }

/* Profile card */
.profile-card { background: #161D19; border: 1px solid #26302A; border-radius: 14px;
                padding: 16px 20px; }
.profile-card h3 { margin-top: 0; color: #4ADE80; }
.source-pill { font-size: 0.75rem; color: #B4BEB7; }
</style>
"""


# ---------------------------------------------------------------------------
# Page setup & sidebar
# ---------------------------------------------------------------------------
def setup_page(title: str, icon: str, subtitle: str | None = None) -> None:
    """Configure the page, inject CSS, draw the header and the shared sidebar."""
    st.set_page_config(page_title=f"{title} | {APP_TITLE}", page_icon=icon, layout="wide")
    st.markdown(_CSS, unsafe_allow_html=True)
    sub = html.escape(subtitle or APP_TAGLINE)
    st.markdown(
        f'<div class="app-header"><h1>{icon} {html.escape(title)}</h1><p>{sub}</p></div>',
        unsafe_allow_html=True,
    )
    render_sidebar()


def render_sidebar() -> None:
    """Sidebar shown on every page: title, DB/API status, data note, refresh."""
    with st.sidebar:
        st.markdown(f"## 🏏 {APP_TITLE}")
        st.caption(APP_TAGLINE)

        db_ok, db_message = test_connection()
        if db_ok:
            st.success(f"Database connected  \n{db_message}", icon="✅")
        else:
            st.error(f"Database unavailable  \n{db_message}", icon="❌")

        if get_api_key():
            st.success("RapidAPI key loaded", icon="🔑")
        else:
            st.warning("No RapidAPI key - showing cached / database data.", icon="⚠️")
            with st.expander("How to add your key"):
                st.markdown(
                    "1. Subscribe to **Cricbuzz Cricket** on RapidAPI.\n"
                    "2. Copy `.env.example` to `.env`.\n"
                    "3. Set `RAPIDAPI_KEY=your_key` and restart Streamlit."
                )
        quota = api_client.get_quota_status()
        if quota:
            limit = f" / {quota['limit']}" if quota.get("limit") else ""
            reset = (
                f" · resets {datetime.fromtimestamp(quota['reset_at']):%d %b}"
                if quota.get("reset_at")
                else ""
            )
            text = f"📊 API requests left this month: **{quota['remaining']}{limit}**{reset}"
            if quota["remaining"] <= api_client.QUOTA_RESERVE:
                st.warning(text + "  \nReserve reached - showing saved data.", icon="⏳")
            else:
                st.caption(text)
        st.caption(f"📦 {api_client.cache_file_count()} cached API responses on disk")

        st.info(
            "**Data sources**  \n"
            "• Live pages: Cricbuzz Cricket API (RapidAPI) or its cached responses.  \n"
            "• SQL Analytics: database - API rows plus clearly labelled *seed* sample data.",
            icon="ℹ️",
        )
        if st.button(
            "🔄 Refresh data", width="stretch", help="Clear cached API/database results and reload"
        ):
            api_client.clear_streamlit_cache()
            st.toast("Caches cleared - reloading data")
            st.rerun()


def require_database() -> bool:
    """Show a friendly message and return False if the DB is unreachable."""
    ok, message = test_connection()
    if not ok:
        st.error(f"Cannot connect to the database. {message}")
        st.code("python scripts/init_db.py\npython database/seed_data.py", language="bash")
    return ok


# ---------------------------------------------------------------------------
# Errors & notes
# ---------------------------------------------------------------------------
def show_error(exc: Exception, context: str = "") -> None:
    """Show a readable error (never a raw traceback)."""
    prefix = f"{context}: " if context else ""
    if isinstance(exc, api_client.APIKeyError):
        st.warning(f"{prefix}{exc}", icon="🔑")
    elif isinstance(exc, api_client.QuotaExceededError):
        st.warning(f"{prefix}{exc} Cached data is shown where available.", icon="⏳")
    elif isinstance(exc, (api_client.CricbuzzAPIError, DatabaseError)):
        st.error(f"{prefix}{exc}", icon="⚠️")
    else:
        st.error(f"{prefix}Unexpected error ({type(exc).__name__}): {exc}", icon="⚠️")


def show_source_note(data) -> None:
    """If an API response came from the disk cache, say so (and why)."""
    if not isinstance(data, dict):
        return
    if data.get("_source") == "cache":
        reason = data.get("_error", "")
        st.info(
            f"Showing cached API data saved at {data.get('_cached_at', 'an earlier time')}. "
            f"{reason}",
            icon="📦",
        )
    elif data.get("_cached_at"):
        fetched = str(data["_cached_at"]).replace("T", " ")[:16]
        st.caption(f"🕒 Cricbuzz API data fetched at {fetched} (reused to save API quota).")


def safe_query(func, *args, context: str = "", default=None, **kwargs):
    """Call a DB/API function and show a friendly error instead of crashing."""
    try:
        return func(*args, **kwargs)
    except Exception as exc:  # the UI must never show a traceback
        show_error(exc, context)
        return default


# ---------------------------------------------------------------------------
# Badges & cards
# ---------------------------------------------------------------------------
def status_badge(status: str) -> str:
    """Return HTML for a coloured status badge with icon + label."""
    icon, label, css = STATUS_BADGES.get(status, ("•", status or "Unknown", "badge-format"))
    return f'<span class="badge {css}">{icon} {html.escape(label)}</span>'


def format_badge(fmt: str | None) -> str:
    """Return HTML for a small grey format badge (Test / ODI / T20I)."""
    return f'<span class="badge badge-format">{html.escape(fmt or "Other")}</span>' if fmt else ""


def match_card(match: dict, status: str) -> None:
    """Render one match as a card (teams, scores, status, venue, IST time)."""
    esc = html.escape
    start = match.get("start_ist")
    when = start.strftime("%d %b %Y, %I:%M %p IST") if start else "Time TBC"
    venue = ", ".join(x for x in (match.get("venue"), match.get("city")) if x) or "Venue TBC"
    st.markdown(
        f"""<div class="match-card">
  <div class="series">{esc(str(match.get("series_name") or ""))}</div>
  <div>{status_badge(status)} {format_badge(match.get("format") or match.get("raw_format"))}
       <b>{esc(str(match.get("match_desc") or ""))}</b></div>
  <div class="teams"><span>{esc(str(match.get("team1", "")))}</span>
       <span class="score">{esc(match.get("team1_score") or "")}</span></div>
  <div class="teams"><span>{esc(str(match.get("team2", "")))}</span>
       <span class="score">{esc(match.get("team2_score") or "")}</span></div>
  <div class="status">{esc(str(match.get("status") or ""))}</div>
  <div class="meta">📍 {esc(venue)} &nbsp;•&nbsp; 🗓️ {esc(when)}</div>
</div>""",
        unsafe_allow_html=True,
    )


# ---------------------------------------------------------------------------
# Charts
# ---------------------------------------------------------------------------
def style_figure(fig: go.Figure, height: int = 420, title: str | None = None) -> go.Figure:
    """Apply the shared chart look: dark surface, recessive grid, readable ink."""
    fig.update_layout(
        title=title,
        height=height,
        template="plotly_dark",
        paper_bgcolor=SURFACE,
        plot_bgcolor=SURFACE,
        font={"family": "system-ui, -apple-system, Segoe UI, sans-serif", "color": INK_PRIMARY},
        margin={"l": 10, "r": 10, "t": 50 if title else 20, "b": 10},
        legend={"orientation": "h", "yanchor": "bottom", "y": 1.02, "x": 0, "title": None},
        bargap=0.25,
        barcornerradius=4,
        hoverlabel={"bgcolor": "#1E2722", "font_color": INK_PRIMARY},
    )
    fig.update_xaxes(
        gridcolor=GRID,
        linecolor=AXIS,
        tickfont={"color": INK_SECONDARY},
        title_font={"color": INK_SECONDARY},
    )
    fig.update_yaxes(
        gridcolor=GRID,
        linecolor=AXIS,
        tickfont={"color": INK_SECONDARY},
        title_font={"color": INK_SECONDARY},
    )
    fig.update_traces(marker_line_color=SURFACE, marker_line_width=1, selector={"type": "bar"})
    return fig


def bar_chart(
    frame: pd.DataFrame,
    x: str,
    y,
    horizontal: bool = False,
    color: str | None = None,
    title: str | None = None,
    height: int = 420,
) -> go.Figure:
    """Build a styled bar chart. ``horizontal=True`` puts categories on the y axis."""
    if horizontal:
        fig = px.bar(
            frame,
            x=x,
            y=y,
            orientation="h",
            color=color,
            text_auto=False,
            color_discrete_sequence=CATEGORICAL if color else [SINGLE_SERIES],
        )
        fig.update_yaxes(categoryorder="total ascending", title=None)
    else:
        multi = color is not None or isinstance(y, list)
        fig = px.bar(
            frame,
            x=x,
            y=y,
            color=color,
            barmode="group",
            color_discrete_sequence=CATEGORICAL if multi else [SINGLE_SERIES],
        )
        fig.update_xaxes(title=None)
    return style_figure(fig, height, title)


def unique_labels(labels: pd.Series) -> pd.Series:
    """Make bar labels unique so two rows never merge into one (summed) bar.

    Plotly adds up bars that share a category name, so a repeated name such as
    'Melbourne Cricket Ground' would show the total of both rows. Repeats get a
    ' (2)', ' (3)' ... suffix instead.
    """
    text = labels.astype(str)
    count = text.groupby(text).cumcount()
    return text.where(count == 0, text + " (" + (count + 1).astype(str) + ")")


def chart_from_config(frame: pd.DataFrame, config: dict | None) -> go.Figure | None:
    """Build a chart for a SQL question from its ``chart`` config (or None)."""
    if not config or frame is None or frame.empty:
        return None
    kind, x, y, color = config.get("type"), config.get("x"), config.get("y"), config.get("color")
    needed = [c for c in [x, color] + (y if isinstance(y, list) else [y]) if c]
    if any(col not in frame.columns for col in needed):
        return None
    data = frame.copy()
    if kind == "barh":
        data = data.head(15)
        if not color:
            data[y] = unique_labels(data[y])
        return bar_chart(data, x=x, y=y, horizontal=True, color=color)
    if kind == "bar":
        data = data.head(30)
        if not color and not isinstance(y, list):
            data[x] = unique_labels(data[x])
        return bar_chart(data, x=x, y=y, color=color)
    if kind == "pie":
        if y is None:
            data = data[x].value_counts().rename_axis(x).reset_index(name="count")
            y = "count"
        fig = px.pie(data, names=x, values=y, hole=0.45, color_discrete_sequence=CATEGORICAL)
        fig.update_traces(textinfo="label+percent", marker_line_color=SURFACE, marker_line_width=2)
        return style_figure(fig)
    if kind == "scatter":
        fig = px.scatter(
            data,
            x=x,
            y=y,
            color=color,
            hover_data=[c for c in data.columns[:2]],
            color_discrete_sequence=CATEGORICAL if color else [SINGLE_SERIES],
        )
        fig.update_traces(marker={"size": 10, "line": {"color": SURFACE, "width": 2}})
        return style_figure(fig)
    if kind == "line":
        if color and config.get("max_series"):
            keep = data[color].drop_duplicates().head(config["max_series"])
            data = data[data[color].isin(keep)]
        fig = px.line(
            data, x=x, y=y, color=color, markers=True, color_discrete_sequence=CATEGORICAL
        )
        fig.update_traces(line={"width": 2}, marker={"size": 8})
        return style_figure(fig)
    return None


def show_chart(fig: go.Figure | None, key: str | None = None) -> None:
    """Render a Plotly figure full-width (does nothing for None)."""
    if fig is not None:
        st.plotly_chart(fig, width="stretch", theme=None, key=key)


# ---------------------------------------------------------------------------
# Pop-ups (drill-down dialogs)
# ---------------------------------------------------------------------------
POPUP_ROWS = 5  # rows visible in a pop-up table (plus the header); the rest scroll
POPUP_HEIGHT = 38 + 35 * POPUP_ROWS


def popup_nonce(scope: str) -> int:
    """Counter used in table/chart keys; bumping it clears their click selection."""
    return st.session_state.get(f"_popup_nonce_{scope}", 0)


def reset_popup(scope: str) -> None:
    """Close callback: new widget keys, so the clicked row/cell is unselected."""
    st.session_state[f"_popup_nonce_{scope}"] = popup_nonce(scope) + 1


def show_popup(
    title: str,
    detail: pd.DataFrame,
    clicked: str,
    on_close,
    sql: str | None = None,
    params: dict | None = None,
    empty_message: str = "No matching records.",
) -> None:
    """Modal pop-up listing records: 5 rows visible (scroll for more), SQL, CSV, Close.

    Args:
        title: Dialog title.
        detail: Records to list.
        clicked: What the user clicked (shown as a caption).
        on_close: Callback run when the pop-up is closed or dismissed.
        sql, params: Optional query shown in a "SQL behind this pop-up" expander.
        empty_message: Shown when ``detail`` is empty.
    """

    @st.dialog(title, width="large", on_dismiss=on_close)
    def popup() -> None:
        st.caption(f"You clicked **{clicked}** → **{len(detail):,}** record(s)")
        if detail.empty:
            st.info(empty_message, icon="ℹ️")
        else:
            st.dataframe(
                detail,
                hide_index=True,
                width="stretch",
                height=POPUP_HEIGHT if len(detail) > POPUP_ROWS else "auto",
            )
            if len(detail) > POPUP_ROWS:
                st.caption(f"⬇️ Scroll inside the table to see all {len(detail):,} records.")
        if sql:
            with st.expander("🧾 SQL behind this pop-up"):
                st.code(sql.strip(), language="sql")
                st.caption(f"Parameters: {params}")
        left, right = st.columns(2)
        with left:
            if not detail.empty:
                download_csv(detail, "details.csv", key="popup_csv")
        with right:
            if st.button("✖ Close", type="primary", width="stretch", key="popup_close"):
                on_close()
                st.rerun()

    popup()


def download_csv(frame: pd.DataFrame, file_name: str, key: str | None = None) -> None:
    """Show a 'Download CSV' button for a DataFrame."""
    st.download_button(
        "⬇️ Download CSV",
        frame.to_csv(index=False).encode("utf-8"),
        file_name=file_name,
        mime="text/csv",
        key=key,
    )
