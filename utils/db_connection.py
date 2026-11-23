"""All database connection handling for Cricbuzz LiveStats.

Every other module talks to the database **only** through the functions in
this file, so switching from SQLite to MySQL or PostgreSQL is just a matter
of changing ``DB_URL`` in ``.env``.

Key functions:
    get_engine()       - cached SQLAlchemy engine built from DB_URL
    run_query()        - SELECT queries -> pandas DataFrame
    execute()          - INSERT/UPDATE/DELETE inside a transaction
    execute_many()     - bulk insert of many rows in one transaction
    run_sql_script()   - run a multi-statement .sql file (schema.sql)

SQLite note:
    SQLite has no SQRT or standard-deviation aggregate out of the box. On every
    new SQLite connection we register a Python ``SQRT`` function and
    ``STDDEV_SAMP`` / ``STDEV`` aggregates (sample standard deviation) so the
    consistency questions (Q19, Q23) work. MySQL and PostgreSQL already have
    ``SQRT`` and ``STDDEV_SAMP`` built in, so the same SQL runs there too.
"""

import math
import re
import time
from pathlib import Path

import pandas as pd
from sqlalchemy import create_engine, event, inspect, text
from sqlalchemy.engine import Engine, make_url
from sqlalchemy.exc import SQLAlchemyError

from utils.config import PROJECT_ROOT, get_db_url, running_in_streamlit

# Safety limit for rows returned to the UI by ad-hoc (playground) queries.
MAX_PLAYGROUND_ROWS = 5000

_ENGINE: Engine | None = None  # module-level singleton used outside Streamlit


class DatabaseError(Exception):
    """Readable wrapper around low-level database errors."""


# --------------------------------------------------------------------------
# SQLite helper functions (registered on every new SQLite connection)
# --------------------------------------------------------------------------
def _sqlite_sqrt(value):
    """Square root that returns NULL for NULL or negative input."""
    if value is None:
        return None
    try:
        number = float(value)
    except (TypeError, ValueError):
        return None
    return math.sqrt(number) if number >= 0 else None


class _SampleStdDev:
    """SQLite aggregate computing the *sample* standard deviation.

    Uses Welford's online algorithm so it never stores all values. Returns
    NULL when fewer than two non-NULL values were seen, matching
    PostgreSQL's ``stddev_samp`` and MySQL's ``STDDEV_SAMP``.
    """

    def __init__(self):
        """Start with an empty running mean / variance."""
        self.count = 0
        self.mean = 0.0
        self.m2 = 0.0

    def step(self, value):
        """Add one value to the running statistics."""
        if value is None:
            return
        try:
            number = float(value)
        except (TypeError, ValueError):
            return
        self.count += 1
        delta = number - self.mean
        self.mean += delta / self.count
        self.m2 += delta * (number - self.mean)

    def finalize(self):
        """Return the sample standard deviation (or NULL)."""
        if self.count < 2:
            return None
        return math.sqrt(self.m2 / (self.count - 1))


def _on_sqlite_connect(dbapi_connection, _connection_record):
    """Configure each new SQLite connection.

    * enables foreign-key enforcement (off by default in SQLite)
    * registers SQRT, STDDEV_SAMP and STDEV for the analytics queries
    """
    dbapi_connection.create_function("SQRT", 1, _sqlite_sqrt)
    dbapi_connection.create_aggregate("STDDEV_SAMP", 1, _SampleStdDev)
    dbapi_connection.create_aggregate("STDEV", 1, _SampleStdDev)
    cursor = dbapi_connection.cursor()
    cursor.execute("PRAGMA foreign_keys = ON")
    cursor.close()


# --------------------------------------------------------------------------
# Engine creation
# --------------------------------------------------------------------------
def _resolve_db_url(raw_url: str):
    """Turn relative SQLite paths into absolute ones under the project root.

    ``sqlite:///database/cricbuzz.db`` would otherwise depend on the folder
    you start Streamlit from.
    """
    url = make_url(raw_url)
    if url.drivername.startswith("sqlite"):
        db_path = url.database
        if db_path and db_path != ":memory:" and not Path(db_path).is_absolute():
            absolute = PROJECT_ROOT / db_path
            absolute.parent.mkdir(parents=True, exist_ok=True)
            url = url.set(database=str(absolute))
    return url


def _build_engine() -> Engine:
    """Create a new SQLAlchemy engine from the configured DB_URL."""
    url = _resolve_db_url(get_db_url())
    if url.drivername.startswith("sqlite"):
        engine = create_engine(
            url,
            connect_args={"check_same_thread": False, "timeout": 15},
        )
        event.listen(engine, "connect", _on_sqlite_connect)
    else:
        engine = create_engine(url, pool_pre_ping=True)
    return engine


def _get_streamlit_cached_engine() -> Engine:
    """Return an engine cached with ``st.cache_resource`` (one per server)."""
    import streamlit as st

    @st.cache_resource(show_spinner=False)
    def _cached(db_url: str) -> Engine:
        """Build the engine once per distinct DB_URL."""
        return _build_engine()

    return _cached(get_db_url())


def get_engine() -> Engine:
    """Return the shared SQLAlchemy engine.

    Inside Streamlit the engine is cached with ``@st.cache_resource``;
    in plain Python scripts a module-level singleton is used instead.
    """
    global _ENGINE
    if running_in_streamlit():
        return _get_streamlit_cached_engine()
    if _ENGINE is None:
        _ENGINE = _build_engine()
    return _ENGINE


def get_dialect() -> str:
    """Return the database dialect name: 'sqlite', 'mysql' or 'postgresql'."""
    return get_engine().dialect.name


def describe_database() -> str:
    """Return a short, password-free description of the database in use."""
    url = get_engine().url
    if url.drivername.startswith("sqlite"):
        return f"SQLite ({Path(url.database or '').name})"
    return f"{url.get_backend_name()} @ {url.host or 'localhost'}/{url.database}"


# --------------------------------------------------------------------------
# Error handling
# --------------------------------------------------------------------------
def _friendly_error(exc: Exception) -> str:
    """Convert a SQLAlchemy / driver exception into a short readable message."""
    original = getattr(exc, "orig", None) or exc
    message = str(original).strip().splitlines()[0] if str(original).strip() else repr(original)
    lowered = message.lower()
    if "no such table" in lowered or "doesn't exist" in lowered or "does not exist" in lowered:
        hint = " - have you run `python scripts/init_db.py`?"
    elif "database is locked" in lowered:
        hint = " - another process is writing to the SQLite file; try again in a moment."
    elif "unique constraint" in lowered or "duplicate" in lowered:
        hint = " - a row with the same key already exists."
    elif "foreign key" in lowered:
        hint = " - the row is referenced by (or references) another table."
    else:
        hint = ""
    return f"Database error: {message}{hint}"


# --------------------------------------------------------------------------
# Query helpers
# --------------------------------------------------------------------------
def run_query(sql: str, params: dict | None = None, max_rows: int | None = None) -> pd.DataFrame:
    """Run a read (SELECT / WITH) query and return the result as a DataFrame.

    Args:
        sql: SQL text using ``:name`` placeholders for parameters.
        params: Values for the placeholders (never format user input into SQL).
        max_rows: Optional limit on the number of rows fetched.

    Raises:
        DatabaseError: with a readable message if the query fails.
    """
    try:
        with get_engine().connect() as conn:
            result = conn.execute(text(sql), params or {})
            rows = result.fetchmany(max_rows) if max_rows else result.fetchall()
            return pd.DataFrame(rows, columns=list(result.keys()))
    except SQLAlchemyError as exc:
        raise DatabaseError(_friendly_error(exc)) from exc


def run_read_only_query(sql: str, max_rows: int = MAX_PLAYGROUND_ROWS) -> pd.DataFrame:
    """Run an untrusted SELECT in a read-only session (used by the playground).

    Even if a write statement slipped past the keyword checks in the UI, the
    database itself refuses to modify anything in this session.
    """
    dialect = get_dialect()
    try:
        with get_engine().connect() as conn:
            if dialect == "sqlite":
                conn.exec_driver_sql("PRAGMA query_only = ON")
            elif dialect == "postgresql":
                conn.exec_driver_sql("SET TRANSACTION READ ONLY")
            elif dialect == "mysql":
                conn.exec_driver_sql("SET SESSION TRANSACTION READ ONLY")
            try:
                result = conn.execute(text(sql))
                rows = result.fetchmany(max_rows)
                frame = pd.DataFrame(rows, columns=list(result.keys()))
            finally:
                conn.rollback()
                if dialect == "sqlite":
                    conn.exec_driver_sql("PRAGMA query_only = OFF")
                elif dialect == "mysql":
                    conn.exec_driver_sql("SET SESSION TRANSACTION READ WRITE")
            return frame
    except SQLAlchemyError as exc:
        raise DatabaseError(_friendly_error(exc)) from exc


def timed_query(sql: str, params: dict | None = None) -> tuple[pd.DataFrame, float]:
    """Run ``run_query`` and also return the elapsed time in seconds."""
    start = time.perf_counter()
    frame = run_query(sql, params)
    return frame, time.perf_counter() - start


def execute(sql: str, params: dict | None = None) -> int:
    """Run one write statement inside a transaction.

    The transaction is committed on success and rolled back on any error.

    Returns:
        Number of rows affected.

    Raises:
        DatabaseError: with a readable message if the statement fails.
    """
    try:
        with get_engine().begin() as conn:  # begin() = commit or rollback
            result = conn.execute(text(sql), params or {})
            return result.rowcount if result.rowcount is not None else 0
    except SQLAlchemyError as exc:
        raise DatabaseError(_friendly_error(exc)) from exc


def execute_in_transaction(statements: list[tuple[str, dict]]) -> int:
    """Run several write statements atomically (all succeed or none do).

    Args:
        statements: list of ``(sql, params)`` pairs.

    Returns:
        Total number of rows affected.
    """
    total = 0
    try:
        with get_engine().begin() as conn:
            for sql, params in statements:
                result = conn.execute(text(sql), params or {})
                total += max(result.rowcount or 0, 0)
        return total
    except SQLAlchemyError as exc:
        raise DatabaseError(_friendly_error(exc)) from exc


def execute_many(sql: str, rows: list[dict]) -> int:
    """Insert/update many rows with one statement inside one transaction.

    Args:
        sql: Statement with ``:name`` placeholders.
        rows: One dict of parameter values per row.

    Returns:
        Number of rows sent to the database.
    """
    if not rows:
        return 0
    try:
        with get_engine().begin() as conn:
            conn.execute(text(sql), rows)
        return len(rows)
    except SQLAlchemyError as exc:
        raise DatabaseError(_friendly_error(exc)) from exc


# --------------------------------------------------------------------------
# Schema helpers
# --------------------------------------------------------------------------
_AUTO_PK_TOKEN = "AUTO_INCREMENT_PK"
_AUTO_PK_BY_DIALECT = {
    "sqlite": "INTEGER PRIMARY KEY AUTOINCREMENT",
    "mysql": "INTEGER PRIMARY KEY AUTO_INCREMENT",
    "postgresql": "SERIAL PRIMARY KEY",
}


def adapt_sql_for_dialect(sql: str, dialect: str) -> str:
    """Adapt portable schema SQL to the current database.

    * ``AUTO_INCREMENT_PK`` becomes the dialect's auto-increment primary key.
    * MySQL does not support ``CREATE INDEX IF NOT EXISTS``, so the clause is
      removed there (duplicate-index errors are ignored by run_sql_script).
    """
    adapted = sql.replace(_AUTO_PK_TOKEN, _AUTO_PK_BY_DIALECT.get(dialect, "INTEGER PRIMARY KEY"))
    if dialect == "mysql":
        adapted = re.sub(r"CREATE\s+INDEX\s+IF\s+NOT\s+EXISTS", "CREATE INDEX", adapted, flags=re.I)
    return adapted


def split_sql_statements(script: str) -> list[str]:
    """Split a .sql script on semicolons, dropping ``--`` comments and blanks."""
    without_comments = "\n".join(line.split("--", 1)[0] for line in script.splitlines())
    return [stmt.strip() for stmt in without_comments.split(";") if stmt.strip()]


def run_sql_script(path: Path) -> int:
    """Execute every statement in a .sql file inside one transaction.

    Returns:
        Number of statements executed.
    """
    try:
        script = Path(path).read_text(encoding="utf-8")
    except OSError as exc:
        raise DatabaseError(f"Cannot read SQL file {path}: {exc}") from exc

    dialect = get_dialect()
    statements = split_sql_statements(adapt_sql_for_dialect(script, dialect))
    try:
        with get_engine().begin() as conn:
            for statement in statements:
                try:
                    conn.exec_driver_sql(statement)
                except SQLAlchemyError as exc:
                    # MySQL: index already exists (no IF NOT EXISTS support)
                    if dialect == "mysql" and "Duplicate key name" in str(exc):
                        continue
                    raise
        return len(statements)
    except SQLAlchemyError as exc:
        raise DatabaseError(_friendly_error(exc)) from exc


def get_table_names() -> list[str]:
    """Return the names of all tables in the database."""
    try:
        return sorted(inspect(get_engine()).get_table_names())
    except SQLAlchemyError as exc:
        raise DatabaseError(_friendly_error(exc)) from exc


def get_schema() -> dict[str, list[tuple[str, str]]]:
    """Return ``{table: [(column_name, column_type), ...]}`` for every table."""
    try:
        inspector = inspect(get_engine())
        return {
            table: [(col["name"], str(col["type"])) for col in inspector.get_columns(table)]
            for table in sorted(inspector.get_table_names())
        }
    except SQLAlchemyError as exc:
        raise DatabaseError(_friendly_error(exc)) from exc


def test_connection() -> tuple[bool, str]:
    """Check that the database is reachable.

    Returns:
        ``(True, description)`` on success, ``(False, error message)`` otherwise.
    """
    try:
        with get_engine().connect() as conn:
            conn.execute(text("SELECT 1"))
        return True, describe_database()
    except Exception as exc:  # any driver / URL error should not crash the UI
        return False, _friendly_error(exc)
