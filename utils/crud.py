"""Create / Read / Update / Delete logic for players, matches, venues and teams.

The CRUD page only builds forms; every database operation, validation rule
and SQL statement lives here. Each entity is described once in ``ENTITIES``
(table, primary key, fields, filters) and generic functions use that
description. Table and column names always come from ``ENTITIES`` - never
from user input - and every value is passed as a bound parameter.

Named helpers such as ``create_player`` / ``get_players`` / ``update_player``
/ ``delete_player`` (and the same for matches) are provided for readability.
"""

from dataclasses import dataclass, field
from datetime import date

import pandas as pd

from utils.db_connection import DatabaseError, execute, execute_in_transaction, run_query

ROLES = ["Batsman", "Bowler", "All-rounder", "Wicket-keeper"]
FORMATS = ["Test", "ODI", "T20I"]
STATUSES = ["Upcoming", "Live", "Completed"]
TOSS_DECISIONS = ["bat", "bowl"]
VICTORY_TYPES = ["runs", "wickets", "innings", "tie", "draw", "no result"]
BATTING_STYLES = ["Right-hand bat", "Left-hand bat"]
TEAM_TYPES = ["international", "league"]


@dataclass
class CrudResult:
    """Outcome of a write operation, including the SQL that was executed."""

    ok: bool
    message: str
    statements: list[tuple[str, dict]] = field(default_factory=list)


# ---------------------------------------------------------------------------
# Entity descriptions
# ---------------------------------------------------------------------------
# Field types: int, float, text, date, choice (fixed list), fk (other table)
ENTITIES: dict[str, dict] = {
    "Players": {
        "table": "players",
        "pk": "player_id",
        "label": "full_name",
        "singular": "player",
        "fields": [
            {"name": "player_id", "label": "Player ID", "type": "int", "required": True, "min": 1},
            {
                "name": "full_name",
                "label": "Full name",
                "type": "text",
                "required": True,
                "max_len": 150,
            },
            {"name": "country", "label": "Country", "type": "text", "max_len": 100},
            {
                "name": "team_id",
                "label": "Team",
                "type": "fk",
                "fk": ("teams", "team_id", "team_name"),
            },
            {
                "name": "playing_role",
                "label": "Playing role",
                "type": "choice",
                "required": True,
                "choices": ROLES,
            },
            {
                "name": "batting_style",
                "label": "Batting style",
                "type": "choice",
                "choices": BATTING_STYLES,
            },
            {"name": "bowling_style", "label": "Bowling style", "type": "text", "max_len": 80},
            {
                "name": "date_of_birth",
                "label": "Date of birth",
                "type": "date",
                "min": date(1900, 1, 1),
                "max": "today",
            },
        ],
        "read_sql": """
            SELECT p.player_id, p.full_name, p.country, t.team_name AS team, p.playing_role,
                   p.batting_style, p.bowling_style, p.date_of_birth, p.data_source
            FROM players p
            LEFT JOIN teams t ON t.team_id = p.team_id
        """,
        "search": ["p.full_name"],
        "filters": {
            "country": (
                "Country",
                "SELECT DISTINCT country AS v FROM players WHERE country IS NOT NULL ORDER BY 1",
                "p.country = :country",
            ),
            "playing_role": ("Role", None, "p.playing_role = :playing_role"),
            "team": (
                "Team",
                "SELECT DISTINCT team_name AS v FROM teams ORDER BY 1",
                "t.team_name = :team",
            ),
            "data_source": ("Source", None, "p.data_source = :data_source"),
        },
        "order": "p.full_name",
    },
    "Matches": {
        "table": "matches",
        "pk": "match_id",
        "label": "match_description",
        "singular": "match",
        "fields": [
            {"name": "match_id", "label": "Match ID", "type": "int", "required": True, "min": 1},
            {
                "name": "series_id",
                "label": "Series",
                "type": "fk",
                "fk": ("series", "series_id", "series_name"),
            },
            {
                "name": "match_description",
                "label": "Description",
                "type": "text",
                "required": True,
                "max_len": 200,
            },
            {
                "name": "match_format",
                "label": "Format",
                "type": "choice",
                "required": True,
                "choices": FORMATS,
            },
            {
                "name": "team1_id",
                "label": "Team 1",
                "type": "fk",
                "required": True,
                "fk": ("teams", "team_id", "team_name"),
            },
            {
                "name": "team2_id",
                "label": "Team 2",
                "type": "fk",
                "required": True,
                "fk": ("teams", "team_id", "team_name"),
            },
            {
                "name": "venue_id",
                "label": "Venue",
                "type": "fk",
                "fk": ("venues", "venue_id", "venue_name"),
            },
            {
                "name": "match_date",
                "label": "Match date",
                "type": "date",
                "required": True,
                "min": date(1877, 1, 1),
            },
            {
                "name": "status",
                "label": "Status",
                "type": "choice",
                "required": True,
                "choices": STATUSES,
            },
            {
                "name": "toss_winner_id",
                "label": "Toss winner",
                "type": "fk",
                "fk": ("teams", "team_id", "team_name"),
            },
            {
                "name": "toss_decision",
                "label": "Toss decision",
                "type": "choice",
                "choices": TOSS_DECISIONS,
            },
            {
                "name": "winner_id",
                "label": "Winner",
                "type": "fk",
                "fk": ("teams", "team_id", "team_name"),
            },
            {
                "name": "victory_margin",
                "label": "Victory margin",
                "type": "int",
                "min": 0,
                "max": 1000,
            },
            {
                "name": "victory_type",
                "label": "Victory type",
                "type": "choice",
                "choices": VICTORY_TYPES,
            },
        ],
        "read_sql": """
            SELECT m.match_id, m.match_date, m.match_format, m.match_description,
                   t1.team_name AS team1, t2.team_name AS team2, v.venue_name AS venue,
                   m.status, w.team_name AS winner, m.victory_margin, m.victory_type,
                   m.data_source
            FROM matches m
            JOIN teams t1 ON t1.team_id = m.team1_id
            JOIN teams t2 ON t2.team_id = m.team2_id
            LEFT JOIN teams w ON w.team_id = m.winner_id
            LEFT JOIN venues v ON v.venue_id = m.venue_id
        """,
        "search": ["m.match_description", "t1.team_name", "t2.team_name"],
        "filters": {
            "match_format": ("Format", None, "m.match_format = :match_format"),
            "status": ("Status", None, "m.status = :status"),
            "team": (
                "Team",
                "SELECT DISTINCT team_name AS v FROM teams ORDER BY 1",
                "(t1.team_name = :team OR t2.team_name = :team)",
            ),
            "data_source": ("Source", None, "m.data_source = :data_source"),
        },
        "order": "m.match_date DESC, m.match_id DESC",
    },
    "Venues": {
        "table": "venues",
        "pk": "venue_id",
        "label": "venue_name",
        "singular": "venue",
        "fields": [
            {"name": "venue_id", "label": "Venue ID", "type": "int", "required": True, "min": 1},
            {
                "name": "venue_name",
                "label": "Venue name",
                "type": "text",
                "required": True,
                "max_len": 150,
            },
            {"name": "city", "label": "City", "type": "text", "max_len": 100},
            {"name": "country", "label": "Country", "type": "text", "max_len": 100},
            {"name": "capacity", "label": "Capacity", "type": "int", "min": 0, "max": 250000},
        ],
        "read_sql": "SELECT v.venue_id, v.venue_name, v.city, v.country, v.capacity, "
        "v.data_source FROM venues v",
        "search": ["v.venue_name", "v.city"],
        "filters": {
            "country": (
                "Country",
                "SELECT DISTINCT country AS v FROM venues WHERE country IS NOT NULL ORDER BY 1",
                "v.country = :country",
            ),
            "data_source": ("Source", None, "v.data_source = :data_source"),
        },
        "order": "v.venue_name",
    },
    "Teams": {
        "table": "teams",
        "pk": "team_id",
        "label": "team_name",
        "singular": "team",
        "fields": [
            {"name": "team_id", "label": "Team ID", "type": "int", "required": True, "min": 1},
            {
                "name": "team_name",
                "label": "Team name",
                "type": "text",
                "required": True,
                "max_len": 100,
            },
            {"name": "short_name", "label": "Short name", "type": "text", "max_len": 20},
            {"name": "country", "label": "Country", "type": "text", "max_len": 100},
            {
                "name": "team_type",
                "label": "Team type",
                "type": "choice",
                "required": True,
                "choices": TEAM_TYPES,
            },
        ],
        "read_sql": "SELECT t.team_id, t.team_name, t.short_name, t.country, t.team_type, "
        "t.data_source FROM teams t",
        "search": ["t.team_name", "t.short_name"],
        "filters": {
            "team_type": ("Type", None, "t.team_type = :team_type"),
            "data_source": ("Source", None, "t.data_source = :data_source"),
        },
        "order": "t.team_name",
    },
}

# Fixed filter option lists (filters with no SQL above).
_STATIC_FILTER_OPTIONS = {
    "playing_role": ROLES,
    "match_format": FORMATS,
    "status": STATUSES,
    "team_type": TEAM_TYPES,
    "data_source": ["api", "seed", "manual"],
}

# Rows in other tables that point at a record: (table, column, can_cascade)
DEPENDENCIES = {
    "Players": [
        ("batting_scorecard", "player_id", True),
        ("bowling_scorecard", "player_id", True),
        ("player_career_stats", "player_id", True),
        ("player_tags", "player_id", True),
    ],
    "Matches": [("batting_scorecard", "match_id", True), ("bowling_scorecard", "match_id", True)],
    "Venues": [("matches", "venue_id", False)],
    "Teams": [
        ("players", "team_id", False),
        ("matches", "team1_id", False),
        ("matches", "team2_id", False),
        ("matches", "winner_id", False),
        ("matches", "toss_winner_id", False),
        ("batting_scorecard", "team_id", False),
        ("bowling_scorecard", "team_id", False),
    ],
}


# ---------------------------------------------------------------------------
# Helpers for the form widgets
# ---------------------------------------------------------------------------
def get_fk_options(fk: tuple[str, str, str]) -> list[tuple[int, str]]:
    """Return ``[(id, label), ...]`` for a foreign-key select box."""
    table, id_col, label_col = fk
    frame = run_query(
        f"SELECT {id_col} AS id, {label_col} AS label FROM {table} ORDER BY {label_col}"
    )
    return [(int(r.id), str(r.label)) for r in frame.itertuples()]


def get_filter_options(entity: str) -> dict[str, list]:
    """Return the selectable values for each filter of an entity."""
    options = {}
    for name, (_label, sql, _condition) in ENTITIES[entity]["filters"].items():
        if sql:
            options[name] = run_query(sql)["v"].dropna().astype(str).tolist()
        else:
            options[name] = _STATIC_FILTER_OPTIONS.get(name, [])
    return options


def next_id(entity: str) -> int:
    """Suggest the next free primary-key value (MAX + 1)."""
    config = ENTITIES[entity]
    frame = run_query(
        f"SELECT COALESCE(MAX({config['pk']}), 0) + 1 AS next_id FROM {config['table']}"
    )
    return int(frame["next_id"].iloc[0])


def record_exists(entity: str, record_id: int) -> bool:
    """Return True if a record with this primary key exists."""
    config = ENTITIES[entity]
    frame = run_query(
        f"SELECT 1 FROM {config['table']} WHERE {config['pk']} = :id", {"id": int(record_id)}
    )
    return not frame.empty


# ---------------------------------------------------------------------------
# Validation
# ---------------------------------------------------------------------------
def validate(entity: str, values: dict, is_update: bool = False) -> list[str]:
    """Check required fields, ranges, lengths, duplicates and cross-field rules.

    Returns:
        A list of error messages (empty when everything is valid).
    """
    errors = []
    config = ENTITIES[entity]
    for spec in config["fields"]:
        name, label = spec["name"], spec["label"]
        value = values.get(name)
        if isinstance(value, str):
            value = value.strip()
            values[name] = value or None
            value = values[name]
        if value is None:
            if spec.get("required"):
                errors.append(f"{label} is required.")
            continue
        if spec["type"] in ("int", "float"):
            if "min" in spec and value < spec["min"]:
                errors.append(f"{label} must be at least {spec['min']}.")
            if "max" in spec and value > spec["max"]:
                errors.append(f"{label} must be at most {spec['max']}.")
        if spec["type"] == "text" and len(value) > spec.get("max_len", 10_000):
            errors.append(f"{label} must be at most {spec['max_len']} characters.")
        if spec["type"] == "choice" and value not in spec["choices"]:
            errors.append(f"{label} must be one of: {', '.join(spec['choices'])}.")
        if spec["type"] == "date":
            upper = date.today() if spec.get("max") == "today" else spec.get("max")
            if spec.get("min") and value < spec["min"]:
                errors.append(f"{label} cannot be before {spec['min']:%d %b %Y}.")
            if upper and value > upper:
                errors.append(f"{label} cannot be in the future.")

    if not is_update and values.get(config["pk"]) is not None:
        if record_exists(entity, values[config["pk"]]):
            errors.append(
                f"A {config['singular']} with ID {values[config['pk']]} already exists "
                f"- choose another ID."
            )

    if entity == "Matches":
        teams = {values.get("team1_id"), values.get("team2_id")}
        if values.get("team1_id") and values.get("team1_id") == values.get("team2_id"):
            errors.append("Team 1 and Team 2 must be different teams.")
        for key, label in (("winner_id", "Winner"), ("toss_winner_id", "Toss winner")):
            if values.get(key) and values[key] not in teams:
                errors.append(f"{label} must be one of the two playing teams.")
        if values.get("toss_winner_id") and not values.get("toss_decision"):
            errors.append("Choose the toss decision (bat/bowl) for the toss winner.")
        if values.get("winner_id") and values.get("status") != "Completed":
            errors.append("Only a Completed match can have a winner.")
        if values.get("winner_id") and values.get("victory_type") not in (
            "runs",
            "wickets",
            "innings",
        ):
            errors.append("A match with a winner needs victory type runs, wickets or innings.")
        if values.get("victory_type") in ("tie", "draw", "no result") and values.get("winner_id"):
            errors.append("Tied / drawn / no-result matches cannot have a winner.")
        if (
            values.get("victory_type") in ("runs", "wickets", "innings")
            and values.get("victory_margin") is None
        ):
            errors.append("Enter the victory margin.")
        if (
            values.get("victory_type") in ("runs", "wickets", "innings")
            and values.get("victory_margin") is not None
            and values["victory_margin"] < 1
        ):
            errors.append("A winning margin must be at least 1.")
        if values.get("victory_type") and values.get("status") != "Completed":
            errors.append("Only a Completed match can have a result (victory type).")
        if values.get("victory_type") == "wickets" and (values.get("victory_margin") or 0) > 10:
            errors.append("A win by wickets cannot be by more than 10 wickets.")
        if values.get("status") == "Upcoming" and values.get("winner_id"):
            errors.append("An upcoming match cannot have a winner.")
    return errors


# ---------------------------------------------------------------------------
# Create / Read / Update / Delete (generic)
# ---------------------------------------------------------------------------
def _field_names(entity: str) -> list[str]:
    """Column names that the forms can write."""
    return [spec["name"] for spec in ENTITIES[entity]["fields"]]


def create(entity: str, values: dict) -> CrudResult:
    """Validate and insert a new record (data_source = 'manual')."""
    values = {k: values.get(k) for k in _field_names(entity)}
    errors = validate(entity, values)
    if errors:
        return CrudResult(False, "Please fix: " + " ".join(errors))
    config = ENTITIES[entity]
    row = {**values, "data_source": "manual"}
    sql = (
        f"INSERT INTO {config['table']} ({', '.join(row)}) "
        f"VALUES ({', '.join(':' + c for c in row)})"
    )
    try:
        execute(sql, row)
    except DatabaseError as exc:
        return CrudResult(False, str(exc), [(sql, row)])
    return CrudResult(True, f"Created {config['singular']} #{values[config['pk']]}.", [(sql, row)])


def read(
    entity: str, filters: dict | None = None, search: str = "", limit: int = 25, offset: int = 0
) -> tuple[pd.DataFrame, int, str, dict]:
    """Return one page of records plus the total count.

    Returns:
        ``(page_frame, total_rows, sql, params)`` - SQL is shown to learners.
    """
    config = ENTITIES[entity]
    conditions, params = [], {}
    for name, value in (filters or {}).items():
        if value not in (None, "", "All"):
            conditions.append(config["filters"][name][2])
            params[name] = value
    if search.strip():
        likes = " OR ".join(f"LOWER({col}) LIKE :search" for col in config["search"])
        conditions.append(f"({likes})")
        params["search"] = f"%{search.strip().lower()}%"
    where = f" WHERE {' AND '.join(conditions)}" if conditions else ""
    base = f"{config['read_sql'].strip()}{where}"
    total = int(run_query(f"SELECT COUNT(*) AS n FROM ({base}) counted", params)["n"].iloc[0])
    sql = f"{base}\nORDER BY {config['order']}\nLIMIT :limit OFFSET :offset"
    page_params = {**params, "limit": int(limit), "offset": int(offset)}
    return run_query(sql, page_params), total, sql, page_params


def get_record(entity: str, record_id: int) -> dict | None:
    """Return one record as a dict (raw table columns), or None."""
    config = ENTITIES[entity]
    frame = run_query(
        f"SELECT * FROM {config['table']} WHERE {config['pk']} = :id", {"id": int(record_id)}
    )
    if frame.empty:
        return None
    record = frame.iloc[0].to_dict()
    for spec in config["fields"]:  # normalise types for the form widgets
        value = record.get(spec["name"])
        if value is None or pd.isna(value):
            record[spec["name"]] = None
        elif spec["type"] in ("int", "fk"):
            record[spec["name"]] = int(value)
        elif spec["type"] == "date" and isinstance(value, str):
            record[spec["name"]] = date.fromisoformat(value[:10])
    return record


def record_choices(entity: str, limit: int = 2000) -> list[tuple[int, str]]:
    """Return ``[(id, label)]`` for the record picker on Update / Delete tabs."""
    config = ENTITIES[entity]
    order = "match_date DESC" if entity == "Matches" else config["label"]
    extra = ", match_date" if entity == "Matches" else ""
    frame = run_query(
        f"SELECT {config['pk']} AS id, {config['label']} AS label{extra} "
        f"FROM {config['table']} ORDER BY {order} LIMIT :limit",
        {"limit": limit},
    )
    if entity == "Matches":
        return [(int(r.id), f"{r.match_date} - {r.label}") for r in frame.itertuples()]
    return [(int(r.id), str(r.label)) for r in frame.itertuples()]


def update(entity: str, record_id: int, values: dict) -> CrudResult:
    """Validate and update an existing record (the primary key cannot change)."""
    config = ENTITIES[entity]
    values = {k: values.get(k) for k in _field_names(entity)}
    values[config["pk"]] = int(record_id)
    errors = validate(entity, values, is_update=True)
    if errors:
        return CrudResult(False, "Please fix: " + " ".join(errors))
    if not record_exists(entity, record_id):
        return CrudResult(False, f"{config['singular'].title()} #{record_id} no longer exists.")
    columns = [c for c in values if c != config["pk"]]
    sql = (
        f"UPDATE {config['table']} SET {', '.join(f'{c} = :{c}' for c in columns)} "
        f"WHERE {config['pk']} = :{config['pk']}"
    )
    try:
        execute(sql, values)
    except DatabaseError as exc:
        return CrudResult(False, str(exc), [(sql, values)])
    return CrudResult(True, f"Updated {config['singular']} #{record_id}.", [(sql, values)])


def dependencies(entity: str, record_id: int) -> dict[str, int]:
    """Count rows in other tables that reference this record."""
    counts: dict[str, int] = {}
    for table, column, _cascade in DEPENDENCIES[entity]:
        frame = run_query(
            f"SELECT COUNT(*) AS n FROM {table} WHERE {column} = :id", {"id": int(record_id)}
        )
        number = int(frame["n"].iloc[0])
        if number:
            label = f"{table}.{column}"
            counts[label] = counts.get(label, 0) + number
    return counts


def can_cascade(entity: str) -> bool:
    """True if dependent rows may be deleted together with the record."""
    return all(cascade for _t, _c, cascade in DEPENDENCIES[entity])


def delete(entity: str, record_id: int, cascade: bool = False) -> CrudResult:
    """Delete a record. With ``cascade=True`` dependent rows are deleted first.

    Teams and venues are never cascaded: matches and players depend on them,
    so they can only be deleted when nothing references them.
    """
    config = ENTITIES[entity]
    if not record_exists(entity, record_id):
        return CrudResult(False, f"{config['singular'].title()} #{record_id} does not exist.")
    deps = dependencies(entity, record_id)
    if deps and not (cascade and can_cascade(entity)):
        detail = ", ".join(f"{n} row(s) in {name}" for name, n in deps.items())
        return CrudResult(False, f"Cannot delete: it is referenced by {detail}.")

    statements = []
    if deps:
        for table, column, _cascade in DEPENDENCIES[entity]:
            statements.append((f"DELETE FROM {table} WHERE {column} = :id", {"id": int(record_id)}))
    statements.append(
        (f"DELETE FROM {config['table']} WHERE {config['pk']} = :id", {"id": int(record_id)})
    )
    try:
        execute_in_transaction(statements)
    except DatabaseError as exc:
        return CrudResult(False, str(exc), statements)
    extra = f" (and {sum(deps.values())} dependent row(s))" if deps else ""
    return CrudResult(True, f"Deleted {config['singular']} #{record_id}{extra}.", statements)


# ---------------------------------------------------------------------------
# Named helpers (players & matches)
# ---------------------------------------------------------------------------
def create_player(values: dict) -> CrudResult:
    """Insert a player."""
    return create("Players", values)


def get_players(filters: dict | None = None, search: str = "", limit: int = 25, offset: int = 0):
    """Read a page of players (see ``read``)."""
    return read("Players", filters, search, limit, offset)


def update_player(player_id: int, values: dict) -> CrudResult:
    """Update a player."""
    return update("Players", player_id, values)


def delete_player(player_id: int, cascade: bool = False) -> CrudResult:
    """Delete a player (optionally with their scorecard and career rows)."""
    return delete("Players", player_id, cascade)


def create_match(values: dict) -> CrudResult:
    """Insert a match."""
    return create("Matches", values)


def get_matches(filters: dict | None = None, search: str = "", limit: int = 25, offset: int = 0):
    """Read a page of matches (see ``read``)."""
    return read("Matches", filters, search, limit, offset)


def update_match(match_id: int, values: dict) -> CrudResult:
    """Update a match."""
    return update("Matches", match_id, values)


def delete_match(match_id: int, cascade: bool = False) -> CrudResult:
    """Delete a match (optionally with its scorecard rows)."""
    return delete("Matches", match_id, cascade)
