"""Drill-downs for the SQL Analytics page: "show me the rows behind this number".

Clicking a cell in a question's result (or a bar / slice in its chart) opens a
pop-up listing the underlying records, e.g. Q6 'Unknown = 44' -> the 44
players without a recorded role, or Q5 'India = 30 wins' -> those 30 matches.

How a drill-down is chosen for a clicked cell:
    1. a rule for this question + clicked column (``QUESTION_DRILLS[q][column]``)
    2. a rule for this question + any column (``QUESTION_DRILLS[q]["*"]``)
    3. a generic rule for the clicked column (player / team / venue / match)
    4. a generic rule for any other column in the row (so every row opens something)

Each rule is a :class:`Drill`: a title template, a SQL query with ``:name``
parameters, and which result columns feed those parameters. Rows are matched
by name (the questions return names, not ids). SQL is written for SQLite like
utils/queries.py.
"""

from dataclasses import dataclass, field

# Shared pieces -------------------------------------------------------------
_MATCH_COLUMNS = """
       m.match_date,
       m.match_format AS format,
       m.match_description,
       t1.team_name || ' v ' || t2.team_name AS teams,
       COALESCE(w.team_name, '-') AS winner,
       CASE WHEN m.victory_margin IS NOT NULL
            THEN m.victory_margin || ' ' || m.victory_type
            ELSE COALESCE(m.victory_type, m.status) END AS result,
       COALESCE(v.venue_name, '-') AS venue"""

_MATCH_JOINS = """
FROM matches m
JOIN teams t1 ON t1.team_id = m.team1_id
JOIN teams t2 ON t2.team_id = m.team2_id
LEFT JOIN teams w  ON w.team_id = m.winner_id
LEFT JOIN venues v ON v.venue_id = m.venue_id"""

_INNINGS_COLUMNS = """
       m.match_date,
       m.match_format AS format,
       m.match_description,
       b.innings_no,
       b.batting_position AS pos,
       b.runs,
       b.balls_faced AS balls,
       b.fours,
       b.sixes,
       b.strike_rate,
       COALESCE(b.dismissal, '-') AS dismissal"""

_SPELL_COLUMNS = """
       m.match_date,
       m.match_format AS format,
       m.match_description,
       COALESCE(v.venue_name, '-') AS venue,
       bs.overs,
       bs.maidens,
       bs.runs_conceded,
       bs.wickets,
       bs.economy"""


@dataclass(frozen=True)
class Drill:
    """One drill-down: what to show when a cell is clicked.

    Attributes:
        title: Pop-up title; ``{column}`` placeholders are filled from the row.
        sql: Query with ``:param`` placeholders.
        params: ``{sql_param: result_column}`` - values taken from the clicked row.
        question_params: Also pass the question's own parameters (e.g. ``since_date``).
    """

    title: str
    sql: str
    params: dict = field(default_factory=dict)
    question_params: bool = False

    def describe(self, row: dict) -> str:
        """Fill the title template from the clicked row."""
        try:
            return self.title.format(**{k: _plain(v) for k, v in row.items()})
        except (KeyError, IndexError, ValueError):
            return self.title

    def bind(self, row: dict) -> dict:
        """SQL parameters taken from the clicked row."""
        return {name: _plain(row.get(column)) for name, column in self.params.items()}


def _plain(value):
    """numpy / pandas scalars -> plain Python values the DB driver accepts."""
    if hasattr(value, "item"):
        try:
            return value.item()
        except (ValueError, AttributeError):
            pass
    if hasattr(value, "isoformat") and not isinstance(value, str):
        return value.isoformat()[:10]
    return value


# Generic drills (by column name) ------------------------------------------
PLAYER = Drill(
    "🧑 {_value} - profile & career by format",
    """
-- LEFT JOIN: players without saved career stats still show their profile row.
SELECT p.full_name, p.country, p.playing_role, p.batting_style, p.bowling_style,
       COALESCE(c.format, 'no career stats saved') AS format,
       c.matches, c.innings, c.runs, c.batting_average,
       c.strike_rate, c.hundreds, c.fifties, c.highest_score,
       c.wickets, c.bowling_average, c.economy, c.best_bowling
FROM players p
LEFT JOIN player_career_stats c ON c.player_id = p.player_id
WHERE p.full_name = :name
ORDER BY CASE c.format WHEN 'Test' THEN 1 WHEN 'ODI' THEN 2 ELSE 3 END;
""",
    {"name": "_value"},
)

TEAM = Drill(
    "🏏 Matches played by {_value}",
    f"""
SELECT {_MATCH_COLUMNS}
{_MATCH_JOINS}
WHERE t1.team_name = :team OR t2.team_name = :team
ORDER BY m.match_date DESC, m.match_id DESC;
""",
    {"team": "_value"},
)

VENUE = Drill(
    "📍 Matches at {_value}",
    f"""
SELECT {_MATCH_COLUMNS}
{_MATCH_JOINS}
WHERE v.venue_name = :venue OR v.venue_name || ', ' || v.city = :venue
ORDER BY m.match_date DESC, m.match_id DESC;
""",
    {"venue": "_value"},
)

MATCH_SCORECARD = Drill(
    "📋 Batting scorecard - {match_description}",
    """
SELECT b.innings_no, bt.team_name AS batting_team, b.batting_position AS pos,
       p.full_name, b.runs, b.balls_faced AS balls, b.fours, b.sixes,
       b.strike_rate, COALESCE(b.dismissal, '-') AS dismissal
FROM batting_scorecard b
JOIN matches m  ON m.match_id = b.match_id
JOIN players p  ON p.player_id = b.player_id
LEFT JOIN teams bt ON bt.team_id = b.team_id
WHERE m.match_description = :description
  AND (:match_date IS NULL OR m.match_date = :match_date)
ORDER BY m.match_id, b.innings_no, b.batting_position;
""",
    {"description": "match_description", "match_date": "match_date"},
)

GENERIC_DRILLS: dict[str, Drill] = {
    **dict.fromkeys(("full_name", "bowler", "batter_1", "batter_2"), PLAYER),
    **dict.fromkeys(("team_name", "team1", "team2", "winner", "team_a", "team_b"), TEAM),
    **dict.fromkeys(("venue_name", "venue"), VENUE),
    "match_description": MATCH_SCORECARD,
}
# When the clicked column has no rule, the first of these present in the row is used.
_ROW_FALLBACK_ORDER = (
    "full_name",
    "bowler",
    "batter_1",
    "team_name",
    "match_description",
    "venue_name",
    "venue",
)

# Question-specific drills --------------------------------------------------
_TEAM_WINS = Drill(
    "🏆 Matches won by {team_name}",
    f"""
SELECT {_MATCH_COLUMNS}
{_MATCH_JOINS}
WHERE m.status = 'Completed' AND w.team_name = :team
ORDER BY m.match_date DESC, m.match_id DESC;
""",
    {"team": "team_name"},
)


def _home_away(kind: str) -> Drill:
    comparison = {"home": "v.country = w.country", "away": "v.country <> w.country"}[kind]
    return Drill(
        f"🏠 {kind.title()} wins of {{team_name}}",
        f"""
SELECT {_MATCH_COLUMNS}, v.country AS venue_country
{_MATCH_JOINS}
WHERE m.status = 'Completed' AND w.team_name = :team AND {comparison}
ORDER BY m.match_date DESC, m.match_id DESC;
""",
        {"team": "team_name"},
    )


def _close_innings(won_only: bool) -> Drill:
    return Drill(
        "🤏 Close-match innings of {full_name}" + (" (team won)" if won_only else ""),
        f"""
SELECT {_INNINGS_COLUMNS}, COALESCE(w.team_name, '-') AS winner,
       m.victory_margin || ' ' || m.victory_type AS result
FROM batting_scorecard b
JOIN matches m  ON m.match_id = b.match_id
JOIN players p  ON p.player_id = b.player_id
LEFT JOIN teams w ON w.team_id = m.winner_id
WHERE p.full_name = :name
  AND m.status = 'Completed'
  AND ((m.victory_type = 'runs' AND m.victory_margin < 50)
    OR (m.victory_type = 'wickets' AND m.victory_margin < 5))
  {"AND m.winner_id = b.team_id" if won_only else ""}
ORDER BY m.match_date DESC;
""",
        {"name": "full_name"},
    )


def _toss(won_only: bool) -> Drill:
    return Drill(
        "🪙 Toss winners who chose to {toss_decision}" + (" and won" if won_only else ""),
        f"""
SELECT {_MATCH_COLUMNS}, tw.team_name AS toss_winner
{_MATCH_JOINS}
JOIN teams tw ON tw.team_id = m.toss_winner_id
WHERE m.status = 'Completed' AND m.winner_id IS NOT NULL
  AND m.toss_decision = :decision
  {"AND m.winner_id = m.toss_winner_id" if won_only else ""}
ORDER BY m.match_date DESC, m.match_id DESC;
""",
        {"decision": "toss_decision"},
    )


def _head_to_head(at_venue: bool) -> Drill:
    return Drill(
        "⚔️ {team_a} v {team_b}" + (" at {venue}" if at_venue else ""),
        f"""
SELECT {_MATCH_COLUMNS}
{_MATCH_JOINS}
WHERE m.status = 'Completed'
  AND m.match_date >= :since_date
  AND ((t1.team_name = :a AND t2.team_name = :b) OR (t1.team_name = :b AND t2.team_name = :a))
  {"AND COALESCE(v.venue_name, 'Unknown venue') = :venue" if at_venue else ""}
ORDER BY m.match_date DESC, m.match_id DESC;
""",
        {"a": "team_a", "b": "team_b", **({"venue": "venue"} if at_venue else {})},
        question_params=True,
    )


_PAIR_PARTNERSHIPS = Drill(
    "🤝 Partnerships of {batter_1} & {batter_2}",
    """
SELECT m.match_date, m.match_format AS format, m.match_description, b1.innings_no,
       b1.batting_position || '-' || b2.batting_position AS positions,
       b1.runs + b2.runs AS partnership_runs
FROM batting_scorecard b1
JOIN batting_scorecard b2
  ON  b2.match_id = b1.match_id
  AND b2.innings_no = b1.innings_no
  AND b2.batting_position = b1.batting_position + 1
JOIN players p1 ON p1.player_id = b1.player_id
JOIN players p2 ON p2.player_id = b2.player_id
JOIN matches m  ON m.match_id = b1.match_id
WHERE (p1.full_name = :a AND p2.full_name = :b) OR (p1.full_name = :b AND p2.full_name = :a)
ORDER BY m.match_date DESC;
""",
    {"a": "batter_1", "b": "batter_2"},
)

QUESTION_DRILLS: dict[int, dict[str, Drill]] = {
    5: {"*": _TEAM_WINS},
    6: {
        "*": Drill(
            "👥 Players with role: {playing_role}",
            """
SELECT full_name, country, batting_style, bowling_style, date_of_birth, data_source
FROM players
WHERE COALESCE(playing_role, 'Unknown') = :role
ORDER BY full_name;
""",
            {"role": "playing_role"},
        )
    },
    8: {
        "*": Drill(
            "🗓️ Matches in {series_name}",
            f"""
SELECT {_MATCH_COLUMNS}
{_MATCH_JOINS}
JOIN series s ON s.series_id = m.series_id
WHERE s.series_name = :series
ORDER BY m.match_date, m.match_id;
""",
            {"series": "series_name"},
        )
    },
    12: {
        "home_wins": _home_away("home"),
        "away_wins": _home_away("away"),
        "*": _TEAM_WINS,
    },
    13: {
        "partnership_runs": Drill(
            "📋 Innings {innings_no} - {match_description}",
            """
SELECT b.batting_position AS pos, p.full_name, b.runs, b.balls_faced AS balls,
       b.fours, b.sixes, b.strike_rate, COALESCE(b.dismissal, '-') AS dismissal
FROM batting_scorecard b
JOIN matches m ON m.match_id = b.match_id
JOIN players p ON p.player_id = b.player_id
WHERE m.match_description = :description AND m.match_date = :match_date
  AND b.innings_no = :innings
ORDER BY b.batting_position;
""",
            {
                "description": "match_description",
                "match_date": "match_date",
                "innings": "innings_no",
            },
        )
    },
    14: {
        "*": Drill(
            "🎯 {bowler} at {venue_name} (spells of 4+ overs)",
            f"""
SELECT {_SPELL_COLUMNS}
FROM bowling_scorecard bs
JOIN matches m ON m.match_id = bs.match_id
JOIN players p ON p.player_id = bs.player_id
LEFT JOIN venues v ON v.venue_id = m.venue_id
WHERE p.full_name = :name AND v.venue_name = :venue AND bs.overs >= 4
ORDER BY m.match_date DESC;
""",
            {"name": "bowler", "venue": "venue_name"},
        ),
        "bowler": PLAYER,
    },
    15: {
        "close_matches_won": _close_innings(won_only=True),
        "*": _close_innings(won_only=False),
    },
    16: {
        "*": Drill(
            "📅 {full_name} - innings in {season_year}",
            f"""
SELECT {_INNINGS_COLUMNS}
FROM batting_scorecard b
JOIN matches m ON m.match_id = b.match_id
JOIN players p ON p.player_id = b.player_id
WHERE p.full_name = :name AND CAST(strftime('%Y', m.match_date) AS INTEGER) = :year
ORDER BY m.match_date;
""",
            {"name": "full_name", "year": "season_year"},
        )
    },
    17: {
        "toss_winner_wins": _toss(won_only=True),
        "*": _toss(won_only=False),
    },
    18: {
        "*": Drill(
            "🎯 {full_name} - ODI & T20I spells",
            f"""
SELECT {_SPELL_COLUMNS}
FROM bowling_scorecard bs
JOIN matches m ON m.match_id = bs.match_id
JOIN players p ON p.player_id = bs.player_id
LEFT JOIN venues v ON v.venue_id = m.venue_id
WHERE p.full_name = :name AND m.match_format IN ('ODI', 'T20I')
ORDER BY m.match_date DESC;
""",
            {"name": "full_name"},
        )
    },
    19: {
        "*": Drill(
            "📈 {full_name} - innings since 2022 (10+ balls)",
            f"""
SELECT {_INNINGS_COLUMNS}
FROM batting_scorecard b
JOIN matches m ON m.match_id = b.match_id
JOIN players p ON p.player_id = b.player_id
WHERE p.full_name = :name AND m.match_date >= '2022-01-01' AND b.balls_faced >= 10
ORDER BY m.match_date DESC;
""",
            {"name": "full_name"},
        )
    },
    22: {
        "venue": _head_to_head(at_venue=True),
        "venue_matches": _head_to_head(at_venue=True),
        "venue_wins_batting_first": _head_to_head(at_venue=True),
        "venue_wins_bowling_first": _head_to_head(at_venue=True),
        "*": _head_to_head(at_venue=False),
    },
    23: {
        "*": Drill(
            "🔥 {full_name} - last 10 innings",
            f"""
SELECT {_INNINGS_COLUMNS}
FROM batting_scorecard b
JOIN matches m ON m.match_id = b.match_id
JOIN players p ON p.player_id = b.player_id
WHERE p.full_name = :name
ORDER BY m.match_date DESC, b.match_id DESC, b.innings_no DESC
LIMIT 10;
""",
            {"name": "full_name"},
        )
    },
    24: {"*": _PAIR_PARTNERSHIPS, "batter_1": PLAYER, "batter_2": PLAYER},
    25: {
        "*": Drill(
            "📊 {full_name} - innings in {quarter}",
            f"""
SELECT {_INNINGS_COLUMNS}
FROM batting_scorecard b
JOIN matches m ON m.match_id = b.match_id
JOIN players p ON p.player_id = b.player_id
WHERE p.full_name = :name
  AND strftime('%Y', m.match_date) || '-Q'
      || ((CAST(strftime('%m', m.match_date) AS INTEGER) + 2) / 3) = :quarter
ORDER BY m.match_date;
""",
            {"name": "full_name", "quarter": "quarter"},
        ),
        "full_name": PLAYER,
    },
}
# Q13's names open the player card; any other Q13 cell opens the innings scorecard.
QUESTION_DRILLS[13]["*"] = QUESTION_DRILLS[13]["partnership_runs"]
QUESTION_DRILLS[13]["batter_1"] = PLAYER
QUESTION_DRILLS[13]["batter_2"] = PLAYER


def find_drill(question_id: int, column: str, row: dict) -> tuple[Drill, dict] | None:
    """Pick the drill-down for a clicked cell.

    Args:
        question_id: The SQL question (1-25).
        column: Name of the clicked result column.
        row: The clicked result row as ``{column: value}``.

    Returns:
        ``(drill, row_with_value)`` - the row gets an extra ``_value`` key (the
        value of the column the generic rule is based on) - or None.
    """
    specific = QUESTION_DRILLS.get(question_id, {})
    if column in specific:
        return specific[column], {**row, "_value": row.get(column)}
    if "*" in specific:
        return specific["*"], {**row, "_value": row.get(column)}
    if column in GENERIC_DRILLS and _is_real(row.get(column)):
        return GENERIC_DRILLS[column], {**row, "_value": row.get(column)}
    for fallback in _ROW_FALLBACK_ORDER:
        if fallback in row and _is_real(row[fallback]):
            return GENERIC_DRILLS[fallback], {**row, "_value": row[fallback]}
    return None


# Placeholder texts the questions show instead of a real name.
_PLACEHOLDERS = {"", "-", "no winner", "unknown venue", "unknown"}


def _is_real(value) -> bool:
    """True for a real name/value (not None, NaN or a placeholder like 'No winner')."""
    if value is None or value != value:  # NaN is not equal to itself
        return False
    return str(value).strip().lower() not in _PLACEHOLDERS


def chart_point_to_cell(point: dict, config: dict, frame) -> dict | None:
    """Map a clicked chart point back to ``{row, column}`` of the result table.

    Args:
        point: One point from Streamlit's Plotly selection event.
        config: The question's ``chart`` config (type, x, y, color).
        frame: The question's result (with a 0..n-1 index).

    Returns:
        ``{"row": i, "column": name}``, or ``{"category": label, "column": name}``
        for a pie of category counts (lists the result rows in that slice), or None.
    """
    x, y, color, kind = config.get("x"), config.get("y"), config.get("color"), config["type"]
    if kind == "pie":
        label = point.get("label")
        if label is None:
            return None
        if y is None:
            return {"category": label, "column": x}
        matches = frame.index[frame[x].astype(str) == str(label)]
        return {"row": int(matches[0]), "column": y} if len(matches) else None
    if isinstance(y, list):  # one trace per value column (e.g. Q12 home / away wins)
        column = y[point.get("curve_number", 0)]
    else:  # the value axis: x for horizontal bars, y otherwise
        column = x if kind == "barh" else y
    if not color and point.get("point_index") is not None:
        return {"row": int(point["point_index"]), "column": column}
    # Several traces (one per colour): find the row by its x / y values.
    for index, row in frame.iterrows():
        if str(row.get(x)) == str(point.get("x")) and str(row.get(y)) == str(point.get("y")):
            return {"row": int(index), "column": column}
    return None


def drillable_columns(question_id: int, columns: list[str]) -> set[str]:
    """Result columns that open a drill-down when clicked (for header hints)."""
    specific = QUESTION_DRILLS.get(question_id, {})
    if "*" in specific or any(c in _ROW_FALLBACK_ORDER for c in columns):
        return set(columns)
    return {c for c in columns if c in specific or c in GENERIC_DRILLS}
