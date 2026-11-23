# Cricbuzz LiveStats: Real-Time Cricket Insights & SQL-Based Analytics

A multi-page Streamlit dashboard that combines live data from the Cricbuzz
Cricket API (RapidAPI) with a SQL database and 25 analytics questions.

Full documentation is added as the project is built (see the final README).

## Quick setup

```bash
python -m venv .venv
.venv\Scripts\activate          # Windows  (source .venv/bin/activate on macOS/Linux)
pip install -r requirements.txt
copy .env.example .env          # then put your RapidAPI key in .env
streamlit run main.py
```
