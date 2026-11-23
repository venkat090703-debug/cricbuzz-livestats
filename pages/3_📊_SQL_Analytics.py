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
    run_read_only_query,
    timed_query,
)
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
    show_chart,
    show_error,
)

LEVEL_ICONS = {"Beginner": "🟢", "Intermediate": "🟡", "Advanced": "🔴"}
TABLE_HEIGHT = 740  # about 20 rows visible; the rest scroll inside the table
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
    visible = (TABLE_HEIGHT - 38) // 35
    if len(frame) > visible:
        st.caption(
            f"📜 All **{len(frame):,}** rows are in the table below. Scroll inside it to see "
            "them all, use ⛶ (top-right of the table) for full screen, or download the CSV."
        )
    st.dataframe(
        frame, hide_index=True, width="stretch", height=min(TABLE_HEIGHT, 38 + 35 * len(frame))
    )
    fig = chart_from_config(frame, question.get("chart"))
    if fig is not None:
        st.markdown("**📈 Chart**")
        show_chart(fig, key=f"chart_{question['id']}")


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
        st.dataframe(summary, hide_index=True, width="stretch", height=38 + 35 * len(summary))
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
