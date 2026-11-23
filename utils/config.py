"""Central configuration for Cricbuzz LiveStats.

Secrets are read from the ``.env`` file first (via python-dotenv) and fall
back to Streamlit's ``st.secrets`` when a ``secrets.toml`` file exists.
Nothing secret is ever hard-coded in the source code.
"""

import os
from pathlib import Path

from dotenv import load_dotenv

# Absolute path of the project folder (the parent of utils/).
PROJECT_ROOT = Path(__file__).resolve().parent.parent

# Load variables from <project>/.env into os.environ (does not override
# variables that are already set in the shell).
load_dotenv(PROJECT_ROOT / ".env")

DEFAULT_DB_URL = "sqlite:///database/cricbuzz.db"
# Folder for saved API responses. Tests point API_CACHE_DIR at a temp folder.
API_CACHE_DIR = Path(os.getenv("API_CACHE_DIR") or PROJECT_ROOT / "data" / "api_cache")

# Placeholder value shipped in .env.example - treated as "no key".
_PLACEHOLDER_KEYS = {"", "your_rapidapi_key_here"}


def running_in_streamlit() -> bool:
    """Return True when the code is executing inside a Streamlit app run.

    Scripts such as ``scripts/load_from_api.py`` import the same modules,
    so caching decorators must only be used when a Streamlit runtime exists.
    """
    try:
        from streamlit import runtime

        return runtime.exists()
    except Exception:  # pragma: no cover - streamlit missing or very old
        return False


def _secrets_file_exists() -> bool:
    """Check whether a Streamlit secrets.toml file exists.

    Accessing ``st.secrets`` without a secrets file raises an error, so we
    check the two standard locations before touching it.
    """
    candidates = [
        PROJECT_ROOT / ".streamlit" / "secrets.toml",
        Path.home() / ".streamlit" / "secrets.toml",
    ]
    return any(path.is_file() for path in candidates)


def get_setting(name: str, default: str | None = None) -> str | None:
    """Read a configuration value from .env / environment, then st.secrets.

    Args:
        name: Variable name, e.g. ``"RAPIDAPI_KEY"`` or ``"DB_URL"``.
        default: Value returned when the setting is not found anywhere.

    Returns:
        The stripped string value, or ``default``.
    """
    value = os.getenv(name)
    if value and value.strip():
        return value.strip()

    if _secrets_file_exists():
        try:
            import streamlit as st

            if name in st.secrets:
                return str(st.secrets[name]).strip()
        except Exception:
            pass
    return default


def get_api_key() -> str | None:
    """Return the RapidAPI key, or None when it is missing or a placeholder."""
    key = get_setting("RAPIDAPI_KEY")
    if key is None or key in _PLACEHOLDER_KEYS:
        return None
    return key


def get_db_url() -> str:
    """Return the SQLAlchemy database URL (SQLite by default)."""
    return get_setting("DB_URL", DEFAULT_DB_URL) or DEFAULT_DB_URL
