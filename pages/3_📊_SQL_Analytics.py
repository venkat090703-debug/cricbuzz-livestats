"""Page 3 - SQL Analytics: the 25 questions, a 'run all' summary and a SQL playground."""

import os

os.environ.setdefault("OPENBLAS_NUM_THREADS", "1")

import time  # noqa: E402

import pandas as pd  # noqa: E402
import streamlit as st  # noqa: E402

from utils.db_connection import (  # noqa: E402
    MAX_PLAYGROUND_ROWS,
    DatabaseError,
    get_schema,
    run_query,
    run_read_only_query,
    timed_query,
)
from utils.drilldowns import (  # noqa: E402
    chart_point_to_cell,
    drillable_columns,
    find_drill,
)
from utils.player_groups import TAG_COLUMN, apply_preference, tag_lookup  # noqa: E402
from utils.queries import (  # noqa: E402
    LEVELS,
    QUESTIONS,
    build_params,
    default_param_values,
    questions_by_level,
    validate_readonly_sql,
)
from utils.ui import (  # noqa: E402
    chart_from_config,
    download_csv,
    require_database,
    setup_page,
    show_error,
    show_popup,
)

LEVEL_ICONS = {"Beginner": "🟢", "Intermediate": "🟡", "Advanced": "🔴"}
TABLE_HEIGHT = 740  # about 20 rows visible; the rest scroll inside the table
DRILL_HELP = "🔍 Click a cell to see the records behind it"
EXAMPLE_SQL = """-- Example: wins per format for India
SELECT m.match_format, COUNT(*) AS wins
FROM matches m
JOIN teams t ON t.team_id = m.winner_id
WHERE t.team_name = 'India'
GROUP BY m.match_format
ORDER BY wins DESC;"""


def question_label(question: dict) -> str:
    """Menu label such as '🟢 Q1 - Find all Indian players'."""
    return f"{LEVEL_ICONS[question['level']]} Q{question['id']} - {question['title']}"


def run_question(question: dict, values: dict) -> None:
    """Execute a question and keep the result in session state."""
    try:
        with st.spinner("Running query..."):
            frame, seconds = timed_query(question["sql"], build_params(question, values))
            # ⭐ legends / 🇮🇳 World Cup players: tag column + first place among ties.
            frame = apply_preference(frame, tag_lookup())
        st.session_state[f"result_{question['id']}"] = {
            "frame": frame,
            "seconds": seconds,
            "values": values,
        }
    except DatabaseError as exc:
        st.session_state.pop(f"result_{question['id']}", None)
        show_error(exc, f"Q{question['id']} failed")


def render_question(question: dict) -> None:
    """Question text, SQL, parameters, run button, results, CSV and chart."""
    st.markdown(f"### Q{question['id']}. {question['title']}")
    st.markdown(
        f'<span class="badge badge-level">{LEVEL_ICONS[question["level"]]} '
        f"{question['level']}</span>",
        unsafe_allow_html=True,
    )
    st.write(question["question"])
    if question.get("note"):
        st.info(question["note"], icon="📝")

    values = default_param_values(question)
    if question.get("params"):
        cols = st.columns(len(question["params"]) + 2)
        for col, (name, spec) in zip(cols, question["params"].items()):
            values[name] = col.number_input(
                spec["label"],
                min_value=spec["min"],
                max_value=spec["max"],
                value=spec["default"],
                step=1,
                key=f"param_{question['id']}_{name}",
            )

    with st.expander("🧾 View SQL", expanded=False):
        st.code(question["sql"].strip(), language="sql")
        params = build_params(question, values)
        if params:
            st.caption(f"Parameters: {params}")

    if st.button("▶️ Run query", type="primary", key=f"run_{question['id']}"):
        run_question(question, values)

    result = st.session_state.get(f"result_{question['id']}")
    if not result:
        st.caption("Press **Run query** to see the results.")
        return
    frame: pd.DataFrame = result["frame"]
    c1, c2, c3 = st.columns([1, 1, 2])
    c1.metric("Rows returned", f"{len(frame):,}")
    c2.metric("Execution time", f"{result['seconds'] * 1000:.0f} ms")
    with c3:
        st.write("")
        download_csv(frame, f"q{question['id']}_results.csv", key=f"dl_{question['id']}")
    if frame.empty:
        st.warning("The query ran successfully but returned no rows.")
        return
    qid = question["id"]
    nonce = st.session_state.get("drill_nonce", 0)  # changes when a pop-up closes
    clickable = drillable_columns(qid, list(frame.columns))
    hint = "👆 **Click any cell** to open a pop-up with the records behind it"
    st.info(hint + (" - or click a bar / point in the chart." if question.get("chart") else "."))
    if TAG_COLUMN in frame.columns:
        st.caption(
            "🏷️ **tags**: ⭐ Legend (1st preference) · 🇮🇳 India 2011 / 2023 World Cup squad "
            "(2nd preference). Tagged players are listed first when values tie."
        )
    visible = (TABLE_HEIGHT - 38) // 35
    if len(frame) > visible:
        st.caption(
            f"📜 All **{len(frame):,}** rows are in the table below. Scroll inside it to see "
            "them all, use ⛶ (top-right of the table) for full screen, or download the CSV."
        )
    table_key = f"table_{qid}_{nonce}"
    st.dataframe(
        frame,
        hide_index=True,
        width="stretch",
        height=min(TABLE_HEIGHT, 38 + 35 * len(frame)),
        key=table_key,
        on_select=lambda: _table_clicked(qid, table_key),
        selection_mode="single-cell",
        column_config={c: st.column_config.Column(help=DRILL_HELP) for c in clickable},
    )
    fig = chart_from_config(frame, question.get("chart"))
    if fig is not None:
        st.markdown("**📈 Chart** - click a bar or point to drill down")
        chart_key = f"chart_{qid}_{nonce}"
        st.plotly_chart(
            fig,
            width="stretch",
            theme=None,
            key=chart_key,
            on_select=lambda: _chart_clicked(qid, chart_key, question.get("chart"), frame),
            selection_mode="points",
        )
    request = st.session_state.get("drill_request")
    if request and request["q"] == qid:
        open_drill(question, frame, request, result["values"])


# ---------------------------------------------------------------------------
# Drill-down pop-ups
# ---------------------------------------------------------------------------
def _table_clicked(qid: int, table_key: str) -> None:
    """Table selection callback: remember which cell was clicked."""
    event = st.session_state.get(table_key) or {}
    cells = (event.get("selection") or {}).get("cells") or []
    if cells:
        row, column = cells[0]
        st.session_state["drill_request"] = {"q": qid, "row": int(row), "column": column}


def _chart_clicked(qid: int, chart_key: str, config: dict, frame: pd.DataFrame) -> None:
    """Chart selection callback: turn the clicked point into a drill request."""
    event = st.session_state.get(chart_key) or {}
    points = (event.get("selection") or {}).get("points") or []
    if not points:
        return
    cell = chart_point_to_cell(points[0], config, frame.reset_index(drop=True))
    if cell:
        st.session_state["drill_request"] = {"q": qid, **cell}


def close_drill() -> None:
    """Forget the open pop-up and reset table/chart selections (new widget keys)."""
    st.session_state.pop("drill_request", None)
    st.session_state["drill_nonce"] = st.session_state.get("drill_nonce", 0) + 1


def open_drill(question: dict, frame: pd.DataFrame, request: dict, values: dict) -> None:
    """Run the drill-down query for the clicked cell and show it in a pop-up."""
    if "category" in request:  # pie slice of counts -> the result rows in that slice
        column, label = request["column"], request["category"]
        detail = frame[frame[column].astype(str) == str(label)]
        show_popup(f"🔎 {label}", detail, f"{column} = {label}", close_drill)
        return
    if request["row"] >= len(frame):
        close_drill()
        return
    column = request["column"]
    row = frame.iloc[request["row"]].to_dict()
    found = find_drill(question["id"], column, row)
    if not found:
        st.toast("There are no further details for this cell.", icon="ℹ️")
        close_drill()
        return
    drill, row = found
    params = drill.bind(row)
    if drill.question_params:
        params.update(build_params(question, values))
    try:
        detail = run_query(drill.sql, params)
    except DatabaseError as exc:
        show_error(exc, "Could not load the details")
        close_drill()
        return
    show_popup(
        drill.describe(row),
        detail,
        f"{column} = {row.get(column)}",
        close_drill,
        sql=drill.sql,
        params=params,
    )


def _summary_clicked(summary: pd.DataFrame) -> None:
    """Run-all row click: jump to that question (and keep its result ready)."""
    rows = ((st.session_state.get("summary_table") or {}).get("selection") or {}).get("rows")
    if not rows:
        return
    qid = int(summary.iloc[rows[0]]["Q"])
    question = next(q for q in QUESTIONS if q["id"] == qid)
    st.session_state["sql_level"] = "All"
    st.session_state["sql_question_All"] = question_label(question)
    close_drill()
    st.toast(f"Q{qid} is open in the ❓ Question tab", icon="👉")


def render_run_all() -> None:
    """Run every question and show a summary table."""
    st.write("Runs all 25 questions with their default parameters and reports the result.")
    if st.button("🚀 Run all 25 queries", type="primary", key="run_all"):
        rows = []
        progress = st.progress(0.0, text="Starting...")
        for index, question in enumerate(QUESTIONS, start=1):
            progress.progress(
                index / len(QUESTIONS), text=f"Q{question['id']}: {question['title']}"
            )
            try:
                frame, seconds = timed_query(question["sql"], build_params(question))
                status = "✅ OK" if len(frame) else "⚠️ No rows"
                rows.append(
                    {
                        "Q": question["id"],
                        "Level": question["level"],
                        "Question": question["title"],
                        "Rows returned": len(frame),
                        "Time (ms)": round(seconds * 1000, 1),
                        "Status": status,
                    }
                )
            except DatabaseError as exc:
                rows.append(
                    {
                        "Q": question["id"],
                        "Level": question["level"],
                        "Question": question["title"],
                        "Rows returned": 0,
                        "Time (ms)": None,
                        "Status": f"❌ {exc}",
                    }
                )
        progress.empty()
        st.session_state["run_all_summary"] = pd.DataFrame(rows)

    summary = st.session_state.get("run_all_summary")
    if summary is not None:
        passed = int(summary["Status"].str.startswith("✅").sum())
        c1, c2, c3 = st.columns(3)
        c1.metric("Passed", f"{passed}/{len(summary)}")
        c2.metric("Total rows", f"{int(summary['Rows returned'].sum()):,}")
        c3.metric("Total time", f"{summary['Time (ms)'].fillna(0).sum():.0f} ms")
        st.caption("👆 Click a row to open that question in the **❓ Question** tab.")
        st.dataframe(
            summary,
            hide_index=True,
            width="stretch",
            height=38 + 35 * len(summary),
            key="summary_table",
            on_select=lambda: _summary_clicked(summary),
            selection_mode="single-row",
        )
        download_csv(summary, "all_queries_summary.csv", key="dl_summary")


def render_playground() -> None:
    """Free-form read-only SQL with the database schema for reference."""
    st.write(
        "Write your own **SELECT** (or **WITH ... SELECT**) query. Anything that could "
        "change data is blocked, and the query runs in a read-only session."
    )
    with st.expander("🗂️ Database schema (tables & columns)"):
        try:
            schema = get_schema()
            cols = st.columns(2)
            for index, (table, columns) in enumerate(schema.items()):
                with cols[index % 2]:
                    st.markdown(f"**{table}**")
                    st.caption(", ".join(f"{name} ({ctype.lower()})" for name, ctype in columns))
        except DatabaseError as exc:
            show_error(exc)

    st.session_state.setdefault("playground_sql", EXAMPLE_SQL)
    sql = st.text_area("Your SQL", height=200, key="playground_sql")
    if st.button("▶️ Run my query", type="primary", key="run_playground"):
        ok, cleaned = validate_readonly_sql(sql)
        if not ok:
            st.error(f"🚫 {cleaned}")
            return
        try:
            start = time.perf_counter()
            with st.spinner("Running..."):
                frame = run_read_only_query(cleaned)
            seconds = time.perf_counter() - start
        except DatabaseError as exc:
            show_error(exc, "Your query failed")
            return
        st.success(
            f"{len(frame):,} row(s) in {seconds * 1000:.0f} ms"
            + (
                f" (limited to {MAX_PLAYGROUND_ROWS:,})"
                if len(frame) >= MAX_PLAYGROUND_ROWS
                else ""
            )
        )
        st.dataframe(frame, hide_index=True, width="stretch")
        if not frame.empty:
            download_csv(frame, "playground_results.csv", key="dl_playground")


def _go_to(select_key: str, label: str) -> None:
    """Button callback: point the question select box at another question."""
    st.session_state[select_key] = label
    close_drill()


def question_nav(labels: list[str], index: int, select_key: str) -> None:
    """Previous / jump-to / Next controls above the question."""
    prev_col, jump_col, next_col = st.columns([1, 3, 1], vertical_alignment="bottom")
    prev_col.button(
        "⬅️ Previous",
        key="q_prev",
        width="stretch",
        disabled=index == 0,
        on_click=_go_to,
        args=(select_key, labels[max(index - 1, 0)]),
    )
    jump_col.selectbox(
        f"Question {index + 1} of {len(labels)}",
        labels,
        key=select_key,
        on_change=close_drill,
    )
    next_col.button(
        "Next ➡️",
        key="q_next",
        width="stretch",
        disabled=index == len(labels) - 1,
        on_click=_go_to,
        args=(select_key, labels[min(index + 1, len(labels) - 1)]),
    )
    st.divider()


def main() -> None:
    """Render the SQL Analytics page."""
    setup_page(
        "SQL Analytics",
        "📊",
        "25 SQL questions from beginner to advanced - read the SQL, run it, chart it",
    )
    if not require_database():
        return

    with st.sidebar:
        st.markdown("### 🎚️ Question filters")
        level = st.radio("Difficulty", ["All", *LEVELS], key="sql_level")
        available = questions_by_level(level)
        labels = [question_label(q) for q in available]
        st.caption("Pick the question with the ⬅️ / ➡️ buttons or the list on the page.")
    select_key = f"sql_question_{level}"
    if st.session_state.get(select_key) not in labels:
        st.session_state[select_key] = labels[0]
    index = labels.index(st.session_state[select_key])
    question = available[index]

    tabs = st.tabs(["❓ Question", "🚀 Run all 25", "🧪 SQL playground"])
    with tabs[0]:
        question_nav(labels, index, select_key)
        try:
            render_question(question)
        except Exception as exc:  # never show a traceback
            show_error(exc, "Could not display this question")
    with tabs[1]:
        try:
            render_run_all()
        except Exception as exc:
            show_error(exc, "Could not run all queries")
    with tabs[2]:
        try:
            render_playground()
        except Exception as exc:
            show_error(exc, "Playground error")


main()
