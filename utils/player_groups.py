"""Player groups that get preference in the app: legends and India's World Cup squads.

Preference order (as asked for the SQL Analytics page):
    1. ⭐ Legends of every team
    2. 🇮🇳 Indian players from the 2011 and 2023 ODI World Cup squads

The groups are stored in the ``player_tags`` table (tag = 'legend',
'india_wc2011', 'india_wc2023') once the players are in the database.
``scripts/load_legends.py`` imports the real players from Cricbuzz and tags them.

Every entry is ``(name as Cricbuzz writes it, international team)``. The team
is used to pick the right person from Cricbuzz search results.
"""

import pandas as pd

from utils.db_connection import DatabaseError, run_query

# 1st preference - legends of all teams (most important first within each team).
LEGENDS: list[tuple[str, str]] = [
    # India
    ("Sachin Tendulkar", "India"),
    ("MS Dhoni", "India"),
    ("Virat Kohli", "India"),
    ("Rohit Sharma", "India"),
    ("Jasprit Bumrah", "India"),
    ("Bhuvneshwar Kumar", "India"),
    ("Rahul Dravid", "India"),
    ("Sourav Ganguly", "India"),
    ("Anil Kumble", "India"),
    ("Kapil Dev", "India"),
    ("Sunil Gavaskar", "India"),
    ("Virender Sehwag", "India"),
    ("VVS Laxman", "India"),
    # Australia
    ("Ricky Ponting", "Australia"),
    ("Shane Warne", "Australia"),
    ("Glenn McGrath", "Australia"),
    ("Adam Gilchrist", "Australia"),
    ("Steve Waugh", "Australia"),
    ("Matthew Hayden", "Australia"),
    ("Brett Lee", "Australia"),
    ("Steven Smith", "Australia"),  # Cricbuzz's spelling of Steve Smith
    # South Africa
    ("Jacques Kallis", "South Africa"),
    ("AB de Villiers", "South Africa"),
    ("Dale Steyn", "South Africa"),
    ("Graeme Smith", "South Africa"),
    # West Indies
    ("Brian Lara", "West Indies"),
    ("Viv Richards", "West Indies"),
    ("Chris Gayle", "West Indies"),
    ("Curtly Ambrose", "West Indies"),
    # Sri Lanka
    ("Kumar Sangakkara", "Sri Lanka"),
    ("Muthiah Muralidaran", "Sri Lanka"),  # Cricbuzz's spelling (also "Muralitharan")
    ("Mahela Jayawardene", "Sri Lanka"),
    ("Sanath Jayasuriya", "Sri Lanka"),
    # Pakistan
    ("Wasim Akram", "Pakistan"),
    ("Waqar Younis", "Pakistan"),
    ("Inzamam-ul-Haq", "Pakistan"),
    ("Shoaib Akhtar", "Pakistan"),
    # England
    ("Alastair Cook", "England"),
    ("James Anderson", "England"),
    ("Ian Botham", "England"),
    # New Zealand
    ("Richard Hadlee", "New Zealand"),
    ("Brendon McCullum", "New Zealand"),
    ("Daniel Vettori", "New Zealand"),
    ("Kane Williamson", "New Zealand"),
    # Bangladesh / Zimbabwe
    ("Shakib Al Hasan", "Bangladesh"),
    ("Andy Flower", "Zimbabwe"),
]

# 2nd preference - India's ODI World Cup squads.
INDIA_WC2011: list[str] = [
    "MS Dhoni",
    "Virender Sehwag",
    "Sachin Tendulkar",
    "Gautam Gambhir",
    "Virat Kohli",
    "Yuvraj Singh",
    "Suresh Raina",
    "Yusuf Pathan",
    "Harbhajan Singh",
    "Zaheer Khan",
    "Munaf Patel",
    "Ashish Nehra",
    "Sreesanth",
    "Piyush Chawla",
    "Ravichandran Ashwin",
]
INDIA_WC2023: list[str] = [
    "Rohit Sharma",
    "Shubman Gill",
    "Virat Kohli",
    "Shreyas Iyer",
    "KL Rahul",
    "Ishan Kishan",
    "Suryakumar Yadav",
    "Hardik Pandya",
    "Ravindra Jadeja",
    "Shardul Thakur",
    "Jasprit Bumrah",
    "Mohammed Siraj",
    "Mohammed Shami",
    "Kuldeep Yadav",
    "Ravichandran Ashwin",
    "Prasidh Krishna",
    "Axar Patel",
]

# Players the user asked for who are in neither group: loaded, but not tagged.
OTHER_PLAYERS: list[tuple[str, str]] = [
    ("Ruturaj Gaikwad", "India"),
]

TAG_LABELS = {
    "legend": "⭐ Legend",
    "india_wc2011": "🇮🇳 2011 WC",
    "india_wc2023": "🇮🇳 2023 WC",
}
# Lower number = higher preference.
TAG_PRIORITY = {"legend": 0, "india_wc2011": 1, "india_wc2023": 1}
NAME_COLUMNS = ("full_name", "bowler", "batter_1", "batter_2", "Player", "Name")
TAG_COLUMN = "tags"


def wanted_players() -> list[dict]:
    """Every player to load, in preference order, with all their tags.

    Returns:
        ``[{"name", "team", "tags": [...]}]`` - legends first, then the
        remaining India World Cup players (2011 squad, then 2023 squad).
    """
    players: dict[str, dict] = {}
    for name, team in LEGENDS:
        players.setdefault(name, {"name": name, "team": team, "tags": []})["tags"].append("legend")
    for tag, squad in (("india_wc2011", INDIA_WC2011), ("india_wc2023", INDIA_WC2023)):
        for name in squad:
            entry = players.setdefault(name, {"name": name, "team": "India", "tags": []})
            entry["tags"].append(tag)
    for name, team in OTHER_PLAYERS:
        players.setdefault(name, {"name": name, "team": team, "tags": []})
    return list(players.values())


def normalize(name: str) -> str:
    """Lower-case name without dots, hyphens or extra spaces (for matching)."""
    return " ".join(str(name).lower().replace(".", " ").replace("-", " ").split())


def pick_search_result(target: str, team: str, results: list[dict]) -> dict | None:
    """Choose the right player from Cricbuzz search results.

    1. exact name match (ignoring case / dots / hyphens), preferring the right team;
    2. otherwise one result from the right team whose name contains the surname.

    Returns:
        The chosen search result, or None if no safe match.
    """
    wanted = normalize(target)
    exact = [r for r in results if normalize(r.get("name", "")) == wanted]
    same_team = [r for r in exact if normalize(r.get("team", "")) == normalize(team)]
    if same_team or exact:
        return (same_team or exact)[0]
    surname = wanted.split()[-1]
    candidates = [
        r
        for r in results
        if normalize(r.get("team", "")) == normalize(team)
        and surname in normalize(r.get("name", "")).split()
    ]
    return candidates[0] if len(candidates) == 1 else None


def tag_lookup() -> dict[str, list[str]]:
    """``{full_name: [tag, ...]}`` for every tagged player in the database."""
    try:
        frame = run_query(
            "SELECT p.full_name, t.tag FROM player_tags t "
            "JOIN players p ON p.player_id = t.player_id"
        )
    except DatabaseError:  # table missing on an old database - no preference then
        return {}
    lookup: dict[str, list[str]] = {}
    for row in frame.itertuples():
        lookup.setdefault(row.full_name, []).append(row.tag)
    return lookup


def _label(tags: list[str]) -> str:
    order = list(TAG_LABELS)
    return " · ".join(TAG_LABELS[t] for t in sorted(set(tags), key=order.index))


def apply_preference(frame: pd.DataFrame, lookup: dict[str, list[str]]) -> pd.DataFrame:
    """Add a ``tags`` column and list preferred players first among ties.

    The query's own order is kept. Only rows that tie - the same values in every
    numeric column, e.g. two players with 120 runs - are re-ordered so legends
    come first, then India World Cup players, then everyone else.

    Args:
        frame: A query result.
        lookup: Output of :func:`tag_lookup`.

    Returns:
        A new frame (unchanged if it has no player-name column or no tagged player).
    """
    names = [c for c in NAME_COLUMNS if c in frame.columns]
    if frame.empty or not names or not lookup:
        return frame

    def row_tags(row) -> list[str]:
        return [t for c in names for t in lookup.get(row[c], [])]

    tags = frame.apply(row_tags, axis=1)
    if not tags.map(bool).any():
        return frame
    out = frame.copy()
    out.insert(out.columns.get_loc(names[0]) + 1, TAG_COLUMN, tags.map(_label))

    numeric = out.select_dtypes("number").columns.tolist()
    if numeric:
        priority = tags.map(lambda t: min((TAG_PRIORITY[x] for x in t), default=9))
        values = out[numeric].map(repr).agg("|".join, axis=1)  # repr: NaN-safe
        tie_group = (values != values.shift()).cumsum()  # consecutive equal rows
        order = pd.DataFrame(
            {"group": tie_group, "priority": priority, "pos": range(len(out))}
        ).sort_values(["group", "priority", "pos"])
        out = out.loc[order.index]
    return out.reset_index(drop=True)
