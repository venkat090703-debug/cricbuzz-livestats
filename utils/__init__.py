"""Utility package for Cricbuzz LiveStats.

Modules:
    config         - reads secrets / settings (.env, st.secrets)
    db_connection  - every database connection and query goes through here
    api_client     - every Cricbuzz RapidAPI call goes through here
    etl            - converts API JSON into rows and loads them into the DB
    queries        - the 25 SQL analytics questions
    crud           - Create / Read / Update / Delete helpers
    ui             - shared Streamlit UI helpers
"""

import os

# NumPy's OpenBLAS can fail to allocate memory on low-memory machines when it
# starts one thread per CPU core. One thread is plenty for this app.
os.environ.setdefault("OPENBLAS_NUM_THREADS", "1")
