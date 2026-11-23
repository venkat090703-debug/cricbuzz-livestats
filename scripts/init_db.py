"""Create all tables and indexes defined in database/schema.sql.

Usage:
    python scripts/init_db.py

Safe to run more than once: every statement uses IF NOT EXISTS.
"""

import os
import sys
from pathlib import Path

os.environ.setdefault("OPENBLAS_NUM_THREADS", "1")
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from utils.config import PROJECT_ROOT  # noqa: E402
from utils.db_connection import (  # noqa: E402
    DatabaseError,
    describe_database,
    get_schema,
    run_sql_script,
)

SCHEMA_FILE = PROJECT_ROOT / "database" / "schema.sql"


def main() -> int:
    """Run schema.sql and print the tables that now exist.

    Returns:
        Process exit code (0 = success, 1 = failure).
    """
    print(f"Database : {describe_database()}")
    print(f"Schema   : {SCHEMA_FILE}")
    try:
        count = run_sql_script(SCHEMA_FILE)
        schema = get_schema()
    except DatabaseError as exc:
        print(f"[ERROR] {exc}")
        return 1

    print(f"Executed {count} statements.\n")
    print("Tables:")
    for table, columns in schema.items():
        print(f"  - {table:<22} ({len(columns)} columns)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
