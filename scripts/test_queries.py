"""Run all 25 SQL questions and report row counts, timings and errors.

Usage:
    python scripts/test_queries.py            # summary table
    python scripts/test_queries.py --show 3   # also print the first 3 rows of each

Exit code is 0 only if every query runs without error AND returns rows.
"""

import argparse
import os
import sys
from pathlib import Path

os.environ.setdefault("OPENBLAS_NUM_THREADS", "1")
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import pandas as pd  # noqa: E402

from utils.db_connection import DatabaseError, describe_database, timed_query  # noqa: E402
from utils.queries import QUESTIONS, build_params  # noqa: E402


def run_all(show_rows: int = 0) -> int:
    """Execute every question, print a report, and return the exit code."""
    print(f"Database: {describe_database()}\n")
    print(f"{'ID':>3}  {'Level':<12} {'Title':<40} {'Rows':>6} {'Time':>8}  Status")
    print("-" * 86)
    failures = 0
    for question in QUESTIONS:
        try:
            frame, seconds = timed_query(question["sql"], build_params(question))
            rows = len(frame)
            status = "OK" if rows else "NO ROWS"
            failures += 0 if rows else 1
        except DatabaseError as exc:
            frame, rows, seconds, status = pd.DataFrame(), 0, 0.0, f"ERROR: {exc}"
            failures += 1
        print(
            f"{question['id']:>3}  {question['level']:<12} {question['title'][:40]:<40} "
            f"{rows:>6} {seconds * 1000:>6.0f}ms  {status}"
        )
        if show_rows and rows:
            with pd.option_context("display.width", 160, "display.max_columns", 12):
                print(frame.head(show_rows).to_string(index=False), "\n")
    print("-" * 86)
    print(f"{len(QUESTIONS) - failures}/{len(QUESTIONS)} queries passed.")
    return 0 if failures == 0 else 1


def main() -> int:
    """Parse arguments and run the report."""
    parser = argparse.ArgumentParser(description="Run all 25 SQL analytics questions.")
    parser.add_argument("--show", type=int, default=0, help="print the first N rows of each result")
    return run_all(parser.parse_args().show)


if __name__ == "__main__":
    sys.exit(main())
