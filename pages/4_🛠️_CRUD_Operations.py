"""Page 4 - CRUD Operations on players, matches, venues and teams.

The forms here are built from the field descriptions in ``utils.crud.ENTITIES``;
all validation and SQL lives in utils/crud.py.
"""

import os

os.environ.setdefault("OPENBLAS_NUM_THREADS", "1")

import math  # noqa: E402
from datetime import date  # noqa: E402

import pandas as pd  # noqa: E402
import streamlit as st  # noqa: E402

from utils import api_client as api  # noqa: E402
from utils import crud, etl  # noqa: E402
from utils.db_connection import DatabaseError, run_query  # noqa: E402
from utils.drilldowns import find_drill  # noqa: E402
from utils.ui import (  # noqa: E402
    popup_nonce,
    require_database,
    reset_popup,
    setup_page,
    show_error,
    show_popup,
)

NONE_LABEL = "- None -"


# ---------------------------------------------------------------------------
# Messages that survive a rerun (so tables refresh after every action)
# ---------------------------------------------------------------------------
def flash(tab: str, result: crud.CrudResult) -> None:
    """Remember an action's result and rerun so every table shows fresh data."""
    st.session_state["crud_flash"] = {
        "tab": tab,
        "ok": result.ok,
        "message": result.message,
        "statements": result.statements,
    }
    st.rerun()


def show_flash(tab: str) -> None:
    """Show (once) the result of the last action performed on this tab."""
    message = st.session_state.get("crud_flash")
    if not message or message["tab"] != tab:
        return
    st.session_state.pop("crud_flash")
    (st.success if message["ok"] else st.error)(
        message["message"], icon="✅" if message["ok"] else "❌"
    )
    show_statements(message["statements"])


def show_statements(statements: list[tuple[str, dict]]) -> None:
    """'SQL executed' expander so learners can see the actual statements."""
    if not statements:
        return
    with st.expander("🧾 SQL executed", expanded=False):
        for sql, params in statements:
            st.code(sql.strip(), language="sql")
            if params:
                st.caption(f"Parameters: {params}")


def show_result(tab: str, result: crud.CrudResult) -> None:
    """Show a failed result now, or flash + rerun on success."""
    if result.ok:
        flash(tab, result)
    else:
        st.error(result.message, icon="❌")
        show_statements(result.statements)


# ---------------------------------------------------------------------------
# Form widgets generated from field specs
# ---------------------------------------------------------------------------
def fk_options(spec: dict) -> list[tuple[int, str]]:
    """Cached (per run) options for a foreign-key select box."""
    cache = st.session_state.setdefault("_fk_cache_run", {})
    key = spec["fk"]
    if key not in cache:
        cache[key] = crud.get_fk_options(key)
    return cache[key]


def field_widget(spec: dict, current, key: str, disabled: bool = False):
    """Render the right input widget for one field and return its value."""
    required = spec.get("required", False)
    label = spec["label"] + (" *" if required else "")
    kind = spec["type"]

    if kind == "int":
        return st.number_input(
            label,
            min_value=spec.get("min"),
            max_value=spec.get("max"),
            value=current if current is not None else (spec.get("min", 0) if required else None),
            step=1,
            key=key,
            disabled=disabled,
        )
    if kind == "text":
        return st.text_input(
            label, value=current or "", max_chars=spec.get("max_len"), key=key, disabled=disabled
        )
    if kind == "date":
        upper = date.today() if spec.get("max") == "today" else date(2100, 12, 31)
        default = current if current is not None else (date.today() if required else None)
        return st.date_input(
            label,
            value=default,
            min_value=spec.get("min", date(1900, 1, 1)),
            max_value=upper,
            key=key,
            disabled=disabled,
            format="YYYY-MM-DD",
        )
    if kind == "choice":
        options = list(spec["choices"]) if required else [NONE_LABEL, *spec["choices"]]
        index = options.index(current) if current in options else 0
        value = st.selectbox(label, options, index=index, key=key, disabled=disabled)
        return None if value == NONE_LABEL else value
    if kind == "fk":
        pairs = fk_options(spec)
        ids = [p[0] for p in pairs] if required else [None, *[p[0] for p in pairs]]
        names = dict(pairs)
        index = ids.index(current) if current in ids else 0
        return st.selectbox(
            label,
            ids,
            index=index,
            key=key,
            disabled=disabled,
            format_func=lambda i: NONE_LABEL if i is None else f"{names[i]} (#{i})",
        )
    raise ValueError(f"Unknown field type {kind}")


def entity_form(
    entity: str, form_key: str, current: dict | None, submit_label: str, pk_value: int | None = None
) -> dict | None:
    """Draw a two-column form for an entity; return the values when submitted."""
    config = crud.ENTITIES[entity]
    values = {}
    with st.form(form_key, clear_on_submit=False):
        columns = st.columns(2)
        for index, spec in enumerate(config["fields"]):
            with columns[index % 2]:
                if spec["name"] == config["pk"]:
                    values[spec["name"]] = field_widget(
                        spec,
                        pk_value,
                        key=f"{form_key}_{spec['name']}",
                        disabled=current is not None,
                    )
                else:
                    values[spec["name"]] = field_widget(
                        spec, (current or {}).get(spec["name"]), key=f"{form_key}_{spec['name']}"
                    )
        st.caption("* required field")
        submitted = st.form_submit_button(submit_label, type="primary")
    return values if submitted else None


# ---------------------------------------------------------------------------
# Tabs
# ---------------------------------------------------------------------------
def create_tab(entity: str) -> None:
    """➕ Create: blank form with a suggested free ID."""
    show_flash("create")
    config = crud.ENTITIES[entity]
    st.write(
        f"Add a new {config['singular']}. Rows created here are marked `data_source = 'manual'`."
    )
    values = entity_form(
        entity,
        f"create_{entity}",
        None,
        f"➕ Create {config['singular']}",
        pk_value=crud.next_id(entity),
    )
    if values is not None:
        show_result("create", crud.create(entity, values))


def read_tab(entity: str) -> None:
    """📖 Read: searchable, filterable, paginated table."""
    config = crud.ENTITIES[entity]
    options = crud.get_filter_options(entity)
    filter_names = list(config["filters"])
    columns = st.columns(len(filter_names) + 1)
    search = columns[0].text_input(
        "Search", placeholder="name / description", key=f"search_{entity}"
    )
    filters = {}
    for column, name in zip(columns[1:], filter_names):
        label = config["filters"][name][0]
        filters[name] = column.selectbox(label, ["All", *options[name]], key=f"f_{entity}_{name}")

    size_col, page_col, info_col = st.columns([1, 1, 3])
    page_size = size_col.selectbox(
        "Rows per page", [10, 25, 50, 100], index=1, key=f"size_{entity}"
    )
    _, total, _, _ = crud.read(entity, filters, search, limit=1, offset=0)
    pages = max(1, math.ceil(total / page_size))
    page = page_col.number_input(
        f"Page (of {pages})",
        min_value=1,
        max_value=pages,
        value=1,
        step=1,
        key=f"page_{entity}_{page_size}_{pages}",
    )
    frame, total, sql, params = crud.read(
        entity, filters, search, limit=page_size, offset=(page - 1) * page_size
    )
    first = (page - 1) * page_size + 1 if total else 0
    info_col.write("")
    info_col.caption(
        f"Showing {first}-{first + len(frame) - 1 if total else 0} of "
        f"**{total:,}** {entity.lower()}"
    )
    st.caption(f"👆 Click a row to see the records linked to that {config['singular']}.")
    event = st.dataframe(
        frame,
        hide_index=True,
        width="stretch",
        height=min(600, 38 + 35 * max(len(frame), 1)),
        key=f"read_{entity}_{popup_nonce('crud')}",
        on_select="rerun",
        selection_mode="single-row",
    )
    with st.expander("🧾 SQL executed"):
        st.code(sql, language="sql")
        st.caption(f"Parameters: {params}")
    rows = event.selection.rows if event else []
    if rows:
        linked_records_popup(frame.iloc[rows[0]].to_dict())

    if entity == "Players":
        cricbuzz_search(search)


def linked_records_popup(row: dict) -> None:
    """Pop-up for a clicked Read row: career, matches or scorecard linked to it."""
    found = find_drill(0, "", row)  # generic rules: player / team / venue / match
    if not found:
        reset_popup("crud")
        return
    drill, row = found
    params = drill.bind(row)
    try:
        detail = run_query(drill.sql, params)
    except DatabaseError as exc:
        show_error(exc)
        return
    show_popup(
        drill.describe(row),
        detail,
        str(row["_value"]),
        lambda: reset_popup("crud"),
        sql=drill.sql,
        params=params,
        empty_message="No linked records yet (e.g. no matches or career stats saved).",
    )


def cricbuzz_search(search: str) -> None:
    """Search ALL real players on Cricbuzz and import the ones not yet saved."""
    show_flash("import")
    term = (search or "").strip()
    st.markdown("#### 🌐 Real players on Cricbuzz")
    if len(term) < 2:
        st.caption(
            "Type at least 2 letters in **Search** to also look up every real player on "
            "Cricbuzz (e.g. *sachin*, *dhoni*). Each new name uses 1 API request; repeat "
            "searches reuse the saved result."
        )
        return
    try:
        data = api.search_player(term)
    except Exception as exc:  # no key, quota reserve reached, network down...
        show_error(exc, "Cricbuzz player search")
        return
    found = etl.parse_player_search(data)
    if not found:
        st.info(f"Cricbuzz has no player matching '{term}'.")
        return

    ids = [p["id"] for p in found]
    in_db = set(
        run_query(
            f"SELECT player_id FROM players WHERE player_id IN ({','.join(map(str, ids))})"
        ).player_id
    )
    st.dataframe(
        pd.DataFrame(
            {
                "Cricbuzz ID": ids,
                "Name": [p["name"] for p in found],
                "Team": [p["team"] for p in found],
                "Born": [p["dob"] for p in found],
                "In database": ["✅ yes" if i in in_db else "➖ not yet" for i in ids],
            }
        ),
        hide_index=True,
        width="stretch",
    )
    missing = [p for p in found if p["id"] not in in_db]
    if not missing:
        st.caption("All of these players are already in the database (see the table above).")
        return

    by_id = {p["id"]: p for p in missing}
    pick_col, career_col = st.columns([3, 2])
    chosen = pick_col.selectbox(
        "Player to import",
        list(by_id),
        format_func=lambda i: f"{by_id[i]['name']} - {by_id[i]['team'] or '?'} (#{i})",
        key="import_pick",
    )
    with_career = career_col.checkbox(
        "Include career stats (+2 API requests)", value=True, key="import_career"
    )
    cost = 3 if with_career else 1
    if st.button(
        f"⬇️ Import into database (up to {cost} API request{'s' if cost > 1 else ''})",
        type="primary",
        key="import_player",
    ):
        try:
            result = etl.import_player(chosen, by_id[chosen], with_career=with_career)
        except Exception as exc:
            show_error(exc, "Import failed")
            return
        name = result["player"].get("full_name") or by_id[chosen]["name"]
        extra = f" with {result['career_rows']} career-format row(s)" if with_career else ""
        flash(
            "import",
            crud.CrudResult(
                True, f"Imported {name} (#{chosen}) from Cricbuzz{extra}.", statements=[]
            ),
        )


def pick_record(entity: str, key: str) -> int | None:
    """Select box to choose an existing record by name/description."""
    choices = crud.record_choices(entity)
    if not choices:
        st.info(f"There are no {entity.lower()} yet.")
        return None
    labels = dict(choices)
    return st.selectbox(
        f"Choose a {crud.ENTITIES[entity]['singular']}",
        [c[0] for c in choices],
        format_func=lambda i: f"{labels[i]} (#{i})",
        key=key,
    )


def update_tab(entity: str) -> None:
    """✏️ Update: pick a record, edit the pre-filled form, save."""
    show_flash("update")
    record_id = pick_record(entity, f"upd_pick_{entity}")
    if record_id is None:
        return
    record = crud.get_record(entity, record_id)
    if record is None:
        st.warning("That record no longer exists.")
        return
    if record.get("data_source") == "seed":
        st.caption("ℹ️ This is generated sample (seed) data - editing it is fine for practice.")
    values = entity_form(
        entity, f"update_{entity}_{record_id}", record, "💾 Save changes", pk_value=record_id
    )
    if values is not None:
        show_result("update", crud.update(entity, record_id, values))


def delete_tab(entity: str) -> None:
    """🗑️ Delete: pick a record, review it and its dependencies, confirm, delete."""
    show_flash("delete")
    config = crud.ENTITIES[entity]
    record_id = pick_record(entity, f"del_pick_{entity}")
    if record_id is None:
        return
    record = crud.get_record(entity, record_id)
    if record is None:
        st.warning("That record no longer exists.")
        return
    st.markdown("**Record to delete**")
    st.dataframe(pd.DataFrame([record]), hide_index=True, width="stretch")

    deps = crud.dependencies(entity, record_id)
    cascade = False
    if deps:
        detail = "\n".join(f"- **{n:,}** row(s) in `{name}`" for name, n in deps.items())
        if crud.can_cascade(entity):
            st.warning(
                f"This {config['singular']} is referenced by other rows:\n\n{detail}", icon="⚠️"
            )
            cascade = st.checkbox("Also delete these dependent rows", key=f"cascade_{entity}")
        else:
            st.error(
                f"This {config['singular']} cannot be deleted because other data depends "
                f"on it:\n\n{detail}\n\nDelete or reassign those rows first.",
                icon="⛔",
            )
            return
    confirm = st.checkbox(
        f"I understand that deleting {config['singular']} #{record_id} cannot be undone",
        key=f"confirm_{entity}_{record_id}",
    )
    disabled = not confirm or (bool(deps) and not cascade)
    if st.button("🗑️ Delete permanently", type="primary", disabled=disabled, key=f"delete_{entity}"):
        show_result("delete", crud.delete(entity, record_id, cascade=cascade))


def main() -> None:
    """Render the CRUD Operations page."""
    setup_page(
        "CRUD Operations", "🛠️", "Create, read, update and delete records with validated forms"
    )
    if not require_database():
        return
    st.session_state["_fk_cache_run"] = {}  # refresh dropdown options every run

    entity = st.radio("Entity", list(crud.ENTITIES), horizontal=True, key="crud_entity")
    tabs = st.tabs(["➕ Create", "📖 Read", "✏️ Update", "🗑️ Delete"])
    for tab, render in zip(tabs, (create_tab, read_tab, update_tab, delete_tab)):
        with tab:
            try:
                render(entity)
            except DatabaseError as exc:
                show_error(exc)
            except Exception as exc:  # never show a raw traceback
                show_error(exc, "Something went wrong")


main()
