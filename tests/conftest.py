"""Shared pytest setup.

The tests never touch the real database or the real API:

* ``DB_URL`` points at ``.test_data/test.db``, built once per test session with
  ``scripts/init_db.py`` + ``database/seed_data.py``.
* ``API_CACHE_DIR`` points at ``.test_data/api_cache`` (fake API responses).
* ``RAPIDAPI_KEY`` is blanked, so no request ever leaves the machine.

These variables are set before any ``utils`` module is imported, because the
modules read them at import time.
"""

import os
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
TEST_DATA = ROOT / ".test_data"
TEST_DB = TEST_DATA / "test.db"
TEST_CACHE = TEST_DATA / "api_cache"

os.environ["DB_URL"] = f"sqlite:///{TEST_DB.as_posix()}"
os.environ["API_CACHE_DIR"] = str(TEST_CACHE)
os.environ["RAPIDAPI_KEY"] = ""  # empty value is not overridden by .env
os.environ.setdefault("OPENBLAS_NUM_THREADS", "1")
sys.path.insert(0, str(ROOT))


def _run_script(*args: str) -> subprocess.CompletedProcess:
    """Run a project script with the test environment and fail loudly on errors."""
    result = subprocess.run(
        [sys.executable, *args],
        cwd=ROOT,
        env=os.environ.copy(),
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
    )
    assert result.returncode == 0, (
        f"{args} failed:\n{result.stdout[-2000:]}\n{result.stderr[-2000:]}"
    )
    return result


def pytest_sessionstart(session):
    """Build a fresh seeded test database before any test module is imported."""
    # Only remove our own files: run_tests.ps1 keeps its temp folder in .test_data too.
    shutil.rmtree(TEST_CACHE, ignore_errors=True)
    TEST_DB.unlink(missing_ok=True)
    TEST_CACHE.mkdir(parents=True, exist_ok=True)
    _run_script("scripts/init_db.py")
    _run_script("database/seed_data.py")


@pytest.fixture
def run_script():
    """Give tests access to the script runner."""
    return _run_script


@pytest.fixture
def api_cache():
    """Write fake API responses into the test cache; remove them afterwards.

    Usage: ``api_cache({"/matches/v1/live": {...}, ("/path", (("q", 1),)): {...}})``
    (query parameters are given as ``(name, value)`` pairs so the key is hashable).
    """
    from utils import api_client as api

    written = []

    def write(fixtures: dict):
        for key, data in fixtures.items():
            path, params = key if isinstance(key, tuple) else (key, None)
            params = dict(params) if params else None
            api._save_cache(path, params, data)
            written.append((path, params))

    yield write
    for path, params in written:
        api._cache_file(path, params).unlink(missing_ok=True)


@pytest.fixture(autouse=True)
def clear_streamlit_caches():
    """Stop cached API results leaking from one test into the next."""
    import streamlit as st

    st.cache_data.clear()
    yield
    st.cache_data.clear()
