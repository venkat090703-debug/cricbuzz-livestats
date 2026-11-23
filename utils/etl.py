"""Transform Cricbuzz API JSON into clean Python rows and load them into the DB.

Two groups of functions live here:

1. **Parsers** (``parse_*``) - turn raw API JSON into simple dicts or
   DataFrames. The Cricbuzz API has shipped two JSON styles over time
   (camelCase nested keys such as ``batTeamDetails`` and newer flat
   lowercase keys such as ``batteamname``), and it omits fields whose value
   is zero. Every parser therefore looks keys up case-insensitively, accepts
   several aliases and defaults missing numbers to 0.

2. **Loaders** (``save_*``) - upsert parsed rows into the database through
   ``utils.db_connection`` so re-running the ETL never creates duplicates.
"""

import re
from datetime import date, datetime, timedelta, timezone

import pandas as pd

from utils.db_connection import execute, run_query

IST = timezone(timedelta(hours=5, minutes=30))  # India has no daylight saving

ROLE_MAP = {
    "batsman": "Batsman",
    "batter": "Batsman",
    "bowler": "Bowler",
    "bowling allrounder": "All-rounder",
    "batting allrounder": "All-rounder",
    "allrounder": "All-rounder",
    "all rounder": "All-rounder",
    "all-rounder": "All-rounder",
    "wk-batsman": "Wicket-keeper",
    "wk-batter": "Wicket-keeper",
    "wicket keeper": "Wicket-keeper",
    "wicket-keeper": "Wicket-keeper",
    "wicketkeeper": "Wicket-keeper",
}


# ===========================================================================
# Small, generic helpers
# ===========================================================================
def pick(data, *keys, default=None):
    """Return the first present key from a dict, ignoring letter case.

    Example: ``pick(row, "strikeRate", "strkrate")`` works for both JSON styles.
    """
    if not isinstance(data, dict):
        return default
    lowered = {str(k).lower(): v for k, v in data.items()}
    for key in keys:
        if key in data and data[key] is not None:
            return data[key]
        value = lowered.get(key.lower())
        if value is not None:
            return value
    return default


def to_int(value, default: int | None = 0) -> int | None:
    """Convert API values like ``"45"``, ``45.0``, ``"254*"`` or ``"70,000"`` to int."""
    if value is None or value == "":
        return default
    if isinstance(value, bool):
        return int(value)
    if isinstance(value, (int, float)):
        return int(value)
    digits = re.sub(r"[^\d.\-]", "", str(value))
    try:
        return int(float(digits)) if digits not in ("", "-", ".") else default
    except ValueError:
        return default


def to_float(value, default: float | None = 0.0) -> float | None:
    """Convert API values like ``"87.5"`` or ``"-"`` to float."""
    if value is None or value == "":
        return default
    if isinstance(value, (int, float)):
        return float(value)
    cleaned = re.sub(r"[^\d.\-]", "", str(value))
    try:
        return float(cleaned) if cleaned not in ("", "-", ".") else default
    except ValueError:
        return default


def to_bool(value) -> bool:
    """Convert API flags to bool; the flat JSON style sends ``"True"`` / ``"False"`` strings."""
    if isinstance(value, str):
        return value.strip().lower() in ("true", "1", "yes")
    return bool(value)


def normalize_format(raw) -> str | None:
    """Map API formats ('TEST', 'odi', 'T20', 'T20I') to 'Test' / 'ODI' / 'T20I'."""
    text = str(raw or "").strip().upper()
    if text.startswith("TEST"):
        return "Test"
    if text == "ODI":
        return "ODI"
    if text in ("T20", "T20I"):
        return "T20I"
    return None


def normalize_role(raw) -> str | None:
    """Map API role text ('Batting Allrounder', 'WK-Batsman'...) to our 4 roles."""
    return ROLE_MAP.get(str(raw or "").strip().lower())


def ms_to_ist(value) -> datetime | None:
    """Convert an epoch-milliseconds value (int or string) to an IST datetime."""
    millis = to_int(value, None)
    if not millis:
        return None
    try:
        return datetime.fromtimestamp(millis / 1000, tz=IST)
    except (OverflowError, OSError, ValueError):
        return None


def ms_to_date(value) -> date | None:
    """Convert an epoch-milliseconds value to a ``date`` (IST)."""
    moment = ms_to_ist(value)
    return moment.date() if moment else None


def parse_date_text(value) -> date | None:
    """Parse dates such as 'December 12, 1988', '1988-12-12' or epoch ms."""
    if value is None or value == "":
        return None
    if str(value).isdigit() and len(str(value)) >= 11:
        return ms_to_date(value)
    text = re.sub(r"\s*\(.*\)$", "", str(value)).strip()  # drop "(35 years)"
    for fmt in ("%B %d, %Y", "%b %d, %Y", "%Y-%m-%d", "%d %B %Y", "%d-%m-%Y"):
        try:
            return datetime.strptime(text, fmt).date()
        except ValueError:
            continue
    return None


def data_source_label(data) -> str:
    """Return 'api' or 'cache' from a response tagged by api_client."""
    return data.get("_source", "api") if isinstance(data, dict) else "api"


# ===========================================================================
# Parsers - matches
# ===========================================================================
def _team_score_text(score_block) -> str:
    """Format a team's innings scores as '245/6 (50) & 120/3 (30.2)'."""
    if not isinstance(score_block, dict):
        return ""
    parts = []
    for key in sorted(score_block):
        innings = score_block[key]
        if not isinstance(innings, dict):
            continue
        runs = to_int(pick(innings, "runs"))
        wickets = to_int(pick(innings, "wickets", "wkts"))
        overs = pick(innings, "overs")
        text = f"{runs}/{wickets}" if wickets < 10 else f"{runs}"
        if overs not in (None, ""):
            text += f" ({overs})"
        parts.append(text)
    return " & ".join(parts)


def map_state(state) -> str:
    """Map an API match state to our status values: Live / Completed / Upcoming."""
    text = str(state or "").lower()
    if text in ("complete", "completed", "result", "abandon", "abandoned", "no result"):
        return "Completed"
    if text in ("preview", "upcoming", "scheduled", ""):
        return "Upcoming"
    return "Live"  # in progress, innings break, stumps, lunch, tea, toss, delay...


def parse_match_list(data) -> list[dict]:
    """Flatten a /matches/v1/{live|recent|upcoming} response into match dicts.

    Each dict has: match_id, series_id, series_name, match_desc, format,
    category (International/League/Domestic/Women), team1/team2 (id, name,
    short), team1_score, team2_score, state, status, venue_id, venue, city,
    start_ist.
    """
    matches = []
    if not isinstance(data, dict):
        return matches
    for type_block in pick(data, "typeMatches", default=[]) or []:
        category = pick(type_block, "matchType", default="")
        for series_block in pick(type_block, "seriesMatches", default=[]) or []:
            wrapper = pick(series_block, "seriesAdWrapper", default=None)
            if not isinstance(wrapper, dict):
                continue  # advert entries
            for item in pick(wrapper, "matches", default=[]) or []:
                info = pick(item, "matchInfo", default={}) or {}
                score = pick(item, "matchScore", default={}) or {}
                team1 = pick(info, "team1", default={}) or {}
                team2 = pick(info, "team2", default={}) or {}
                venue = pick(info, "venueInfo", default={}) or {}
                matches.append(
                    {
                        "match_id": to_int(pick(info, "matchId"), None),
                        "series_id": to_int(
                            pick(info, "seriesId") or pick(wrapper, "seriesId"), None
                        ),
                        "series_name": pick(info, "seriesName")
                        or pick(wrapper, "seriesName", default=""),
                        "match_desc": pick(info, "matchDesc", default=""),
                        # League / domestic T20s are not T20 *Internationals*.
                        "format": normalize_format(pick(info, "matchFormat"))
                        if str(category).lower().startswith(("international", "women"))
                        else None,
                        "raw_format": pick(info, "matchFormat", default=""),
                        "category": category,
                        "team1_id": to_int(pick(team1, "teamId", "id"), None),
                        "team1": pick(team1, "teamName", "name", default="Team 1"),
                        "team1_short": pick(team1, "teamSName", "shortName", default=""),
                        "team2_id": to_int(pick(team2, "teamId", "id"), None),
                        "team2": pick(team2, "teamName", "name", default="Team 2"),
                        "team2_short": pick(team2, "teamSName", "shortName", default=""),
                        "team1_score": _team_score_text(pick(score, "team1Score")),
                        "team2_score": _team_score_text(pick(score, "team2Score")),
                        "state": pick(info, "state", default=""),
                        "status": pick(info, "status", default=""),
                        "venue_id": to_int(pick(venue, "id"), None),
                        "venue": pick(venue, "ground", default=""),
                        "city": pick(venue, "city", default=""),
                        "start_ist": ms_to_ist(pick(info, "startDate")),
                    }
                )
    return [m for m in matches if m["match_id"]]


_RESULT_RE = re.compile(
    r"^(?P<team>.+?)\s+won\s+by\s+(?P<innings>an\s+innings\s+and\s+)?"
    r"(?P<margin>\d+)\s*(?P<unit>runs?|wkts?|wickets?)",
    re.IGNORECASE,
)
_TOSS_RE = re.compile(
    r"^(?P<team>.+?)\s+(?:opt|opted|elected|chose)\s+to\s+(?P<decision>bat|bowl|field)",
    re.IGNORECASE,
)


def parse_result_text(status: str) -> dict:
    """Parse texts like 'India won by 7 wkts' into winner name, margin and type."""
    text = str(status or "").strip()
    match = _RESULT_RE.search(text)
    if match:
        if match.group("innings"):
            victory_type = "innings"
        elif match.group("unit").lower().startswith("run"):
            victory_type = "runs"
        else:
            victory_type = "wickets"
        return {
            "winner_name": match.group("team").strip(),
            "victory_margin": int(match.group("margin")),
            "victory_type": victory_type,
        }
    lowered = text.lower()
    if "tied" in lowered:
        return {"winner_name": None, "victory_margin": None, "victory_type": "tie"}
    if "drawn" in lowered:
        return {"winner_name": None, "victory_margin": None, "victory_type": "draw"}
    if "no result" in lowered or "abandon" in lowered:
        return {"winner_name": None, "victory_margin": None, "victory_type": "no result"}
    return {"winner_name": None, "victory_margin": None, "victory_type": None}


def parse_toss_text(text: str) -> dict:
    """Parse 'India opt to bat' / 'X won the toss and elected to field'."""
    cleaned = re.sub(r"\s+won the toss and", "", str(text or ""), flags=re.IGNORECASE)
    match = _TOSS_RE.search(cleaned)
    if not match:
        return {"toss_winner_name": None, "toss_decision": None}
    decision = match.group("decision").lower()
    return {
        "toss_winner_name": match.group("team").strip(),
        "toss_decision": "bat" if decision == "bat" else "bowl",
    }


def parse_match_info(data) -> dict:
    """Parse ``/mcenter/v1/{id}`` (both the nested and the flat JSON style)."""
    if not isinstance(data, dict):
        return {}
    info = pick(data, "matchInfo", default=None) or data
    team1 = pick(info, "team1", default={}) or {}
    team2 = pick(info, "team2", default={}) or {}
    venue = (
        pick(data, "venueInfo", default=None) or pick(info, "venue", "venueinfo", default={}) or {}
    )
    series = pick(info, "series", default={}) or {}
    toss = pick(info, "tossResults", "tossresults", default={}) or {}
    result = pick(info, "result", default={}) or {}
    status = pick(info, "status", default="")
    if parse_toss_text(status)["toss_decision"]:
        # The flat match-info style puts the toss text ("India opt to bowl") in
        # ``status`` even after the match ends, so it is not a result.
        status = ""

    decision_raw = str(pick(toss, "decision", default="")).lower()
    toss_decision = "bat" if decision_raw.startswith("bat") else ("bowl" if decision_raw else None)
    toss_text = parse_toss_text(pick(info, "tossstatus", "tossStatus", default=""))
    parsed_result = parse_result_text(status)

    winner_id = to_int(pick(result, "winningteamId", "winningTeamId", "winningteamid"), None)
    margin = to_int(pick(result, "winningMargin", "winningmargin"), None)
    if pick(result, "winByInnings", "winbyinnings"):
        victory_type = "innings"
    elif pick(result, "winByRuns", "winbyruns") is True:
        victory_type = "runs"
    elif winner_id and margin is not None:
        victory_type = "wickets"
    else:
        victory_type = parsed_result["victory_type"]

    return {
        "match_id": to_int(pick(info, "matchId", "matchid"), None),
        "match_desc": pick(info, "matchDescription", "matchDesc", "matchdesc", default=""),
        "format": normalize_format(pick(info, "matchFormat", "matchformat")),
        "state": pick(info, "state", default=""),
        "status": status,
        "start_ist": ms_to_ist(
            pick(info, "matchStartTimestamp", "matchstarttimestamp", "startDate")
        ),
        "series_id": to_int(pick(series, "id", "seriesId") or pick(info, "seriesid"), None),
        "series_name": pick(series, "name", "seriesName") or pick(info, "seriesname", default=""),
        "team1_id": to_int(pick(team1, "id", "teamId", "teamid"), None),
        "team1": pick(team1, "name", "teamName", "teamname", default=""),
        "team1_short": pick(team1, "shortName", "teamSName", "teamsname", default=""),
        "team2_id": to_int(pick(team2, "id", "teamId", "teamid"), None),
        "team2": pick(team2, "name", "teamName", "teamname", default=""),
        "team2_short": pick(team2, "shortName", "teamSName", "teamsname", default=""),
        "venue_id": to_int(pick(venue, "id"), None),
        "venue": pick(venue, "ground", "name", default=""),
        "city": pick(venue, "city", default=""),
        "country": pick(venue, "country", default=None),
        "capacity": to_int(pick(venue, "capacity"), None),
        "toss_winner_id": to_int(pick(toss, "tossWinnerId", "tosswinnerid"), None),
        "toss_winner_name": pick(toss, "tossWinnerName", "tosswinnername")
        or toss_text["toss_winner_name"],
        "toss_decision": toss_decision or toss_text["toss_decision"],
        "winner_id": winner_id,
        "winner_name": pick(result, "winningTeam", "winningteam") or parsed_result["winner_name"],
        "victory_margin": margin if margin is not None else parsed_result["victory_margin"],
        "victory_type": victory_type,
    }


# ===========================================================================
# Parsers - scorecard
# ===========================================================================
def _as_list(block) -> list:
    """Return dict-of-dicts (``{"bat_1": {...}}``) or a list as a plain list."""
    if isinstance(block, list):
        return [x for x in block if isinstance(x, dict)]
    if isinstance(block, dict):

        def order(key):
            """Sort 'bat_10' after 'bat_9' by the numeric suffix."""
            digits = re.findall(r"\d+", str(key))
            return int(digits[-1]) if digits else 0

        return [block[k] for k in sorted(block, key=order) if isinstance(block[k], dict)]
    return []


def _parse_batting(rows: list) -> list[dict]:
    """Parse batter rows; skips players who did not bat."""
    batting = []
    for row in rows:
        runs = to_int(pick(row, "runs"))
        balls = to_int(pick(row, "balls"))
        dismissal = str(pick(row, "outDesc", "outdec", default="") or "").strip()
        if not dismissal and balls == 0 and runs == 0:
            continue  # did not bat
        strike = to_float(pick(row, "strikeRate", "strkrate"), None)
        if strike is None and balls:
            strike = round(runs * 100 / balls, 2)
        batting.append(
            {
                "player_id": to_int(pick(row, "batId", "id", "batsmanId"), None),
                "name": pick(row, "batName", "name", default=""),
                "dismissal": dismissal or "not out",
                "runs": runs,
                "balls": balls,
                "fours": to_int(pick(row, "fours")),
                "sixes": to_int(pick(row, "sixes")),
                "strike_rate": strike or 0.0,
                "is_captain": to_bool(pick(row, "isCaptain", "iscaptain", default=False)),
                "is_keeper": to_bool(pick(row, "isKeeper", "iskeeper", default=False)),
            }
        )
    for position, row in enumerate(batting, start=1):
        row["batting_position"] = min(position, 11)
    return batting


def _parse_bowling(rows: list) -> list[dict]:
    """Parse bowler rows."""
    bowling = []
    for row in rows:
        overs = to_float(pick(row, "overs"))
        runs = to_int(pick(row, "runs"))
        economy = to_float(pick(row, "economy"), None)
        if economy is None:
            balls = int(overs) * 6 + round((overs - int(overs)) * 10)
            economy = round(runs * 6 / balls, 2) if balls else 0.0
        bowling.append(
            {
                "player_id": to_int(pick(row, "bowlerId", "bowlId", "id"), None),
                "name": pick(row, "bowlName", "name", default=""),
                "overs": overs,
                "maidens": to_int(pick(row, "maidens")),
                "runs": runs,
                "wickets": to_int(pick(row, "wickets")),
                "economy": economy,
            }
        )
    return bowling


def _parse_fow(block) -> list[dict]:
    """Parse fall-of-wickets entries."""
    if isinstance(block, dict) and "fow" in block:
        block = block["fow"]
    wickets = []
    for number, row in enumerate(_as_list(block), start=1):
        wickets.append(
            {
                "wicket": to_int(pick(row, "wktNbr"), number) or number,
                "batter": pick(row, "batName", "batsmanname", "batsmanName", default=""),
                "score": to_int(pick(row, "wktRuns", "runs")),
                "over": pick(row, "wktOver", "overnbr", "overNbr", default=""),
            }
        )
    return wickets


def parse_scorecard(data) -> list[dict]:
    """Parse ``/hscard`` or ``/scard`` into a list of innings dicts.

    Each innings dict: innings_no, bat_team_id, bat_team, bowl_team_id,
    total, wickets, overs, run_rate, extras (dict), batting, bowling, fow.
    """
    if not isinstance(data, dict):
        return []
    innings_blocks = pick(data, "scoreCard", "scorecard", default=[]) or []
    innings_list = []
    for number, block in enumerate(innings_blocks, start=1):
        if not isinstance(block, dict):
            continue
        bat_team = pick(block, "batTeamDetails", default=None)
        bowl_team = pick(block, "bowlTeamDetails", default=None)
        if isinstance(bat_team, dict):  # older nested style
            batting = _parse_batting(_as_list(pick(bat_team, "batsmenData", default={})))
            bowling = _parse_bowling(_as_list(pick(bowl_team or {}, "bowlersData", default={})))
            score = pick(block, "scoreDetails", default={}) or {}
            extras = pick(block, "extrasData", default={}) or {}
            fow = _parse_fow(pick(block, "wicketsData", default={}))
            bat_team_id = to_int(pick(bat_team, "batTeamId"), None)
            bat_team_name = pick(bat_team, "batTeamName", default="")
            bat_team_short = pick(bat_team, "batTeamShortName", default="")
            bowl_team_id = to_int(pick(bowl_team or {}, "bowlTeamId"), None)
        else:  # newer flat style
            batting = _parse_batting(_as_list(pick(block, "batsman", "batsmen", default=[])))
            bowling = _parse_bowling(_as_list(pick(block, "bowler", "bowlers", default=[])))
            score = block
            extras = pick(block, "extras", default={}) or {}
            fow = _parse_fow(pick(block, "fow", default=[]))
            bat_team_id = to_int(pick(block, "batteamid", "batTeamId"), None)
            bat_team_name = pick(block, "batteamname", "batTeamName", default="")
            bat_team_short = pick(block, "batteamsname", "batTeamShortName", default="")
            bowl_team_id = to_int(pick(block, "bowlteamid", "bowlTeamId"), None)

        innings_list.append(
            {
                "innings_no": to_int(pick(block, "inningsId", "inningsid"), number) or number,
                "bat_team_id": bat_team_id,
                "bat_team": bat_team_name,
                "bat_team_short": bat_team_short,
                "bowl_team_id": bowl_team_id,
                "total": to_int(pick(score, "runs", "score")),
                "wickets": to_int(pick(score, "wickets")),
                "overs": to_float(pick(score, "overs")),
                "run_rate": to_float(pick(score, "runRate", "runrate"), None),
                "extras": {
                    "total": to_int(pick(extras, "total")),
                    "byes": to_int(pick(extras, "byes")),
                    "leg_byes": to_int(pick(extras, "legByes", "legbyes")),
                    "wides": to_int(pick(extras, "wides")),
                    "no_balls": to_int(pick(extras, "noBalls", "noballs")),
                    "penalty": to_int(pick(extras, "penalty")),
                },
                "batting": batting,
                "bowling": bowling,
                "fow": fow,
            }
        )
    return innings_list


def parse_miniscore(data) -> dict:
    """Extract current batters / bowler from ``/mcenter/v1/{id}/comm``."""
    mini = pick(data, "miniscore", "miniScore", default={}) or {}
    if not mini:
        return {}

    def batter(block):
        """Normalise a batter block from either JSON style."""
        if not isinstance(block, dict) or not pick(block, "batName", "name"):
            return None  # right after a wicket the API sends an empty striker
        return {
            "name": pick(block, "batName", "name", default=""),
            "runs": to_int(pick(block, "batRuns", "runs")),
            "balls": to_int(pick(block, "batBalls", "balls")),
        }

    def bowler(block):
        """Normalise a bowler block from either JSON style."""
        if not isinstance(block, dict) or not pick(block, "bowlName", "name"):
            return None
        return {
            "name": pick(block, "bowlName", "name", default=""),
            "overs": pick(block, "bowlOvs", "overs", default=0),
            "runs": to_int(pick(block, "bowlRuns", "runs")),
            "wickets": to_int(pick(block, "bowlWkts", "wickets")),
        }

    return {
        "striker": batter(pick(mini, "batsmanStriker", "batsmanstriker")),
        "non_striker": batter(pick(mini, "batsmanNonStriker", "batsmannonstriker")),
        "bowler": bowler(pick(mini, "bowlerStriker", "bowlerstriker")),
        "crr": pick(mini, "currentRunRate", "crr", default=None),
        "rrr": pick(mini, "requiredRunRate", "rrr", default=None),
        "partnership": pick(mini, "partnerShip", "partnership", default=None),
        "status": pick(
            pick(mini, "matchScoreDetails", default={}) or {},
            "customStatus",
            default=pick(mini, "custStatus", "status", default=""),
        ),
    }


# ===========================================================================
# Parsers - stats, rankings, players, series, venues, teams
# ===========================================================================
def _numeric_frame(frame: pd.DataFrame) -> pd.DataFrame:
    """Convert columns that look numeric (e.g. '1,234', '45.6') to numbers."""
    for column in frame.columns:
        converted = pd.to_numeric(frame[column].astype(str).str.replace(",", ""), errors="coerce")
        if converted.notna().sum() >= max(1, int(len(frame) * 0.8)):
            frame[column] = converted
    return frame


def parse_top_stats(data) -> pd.DataFrame:
    """Turn ``/stats/v1/topstats/0`` (headers + values) into a DataFrame."""
    headers = list(pick(data, "headers", default=[]) or [])
    rows = []
    for entry in pick(data, "values", default=[]) or []:
        values = pick(entry, "values", default=None) if isinstance(entry, dict) else entry
        if isinstance(values, list) and values:
            rows.append(values)
    if not rows:
        return pd.DataFrame()
    width = max(len(r) for r in rows)
    if len(headers) == width - 1:
        columns = ["Player ID"] + headers  # first value is the player id
    else:
        columns = (headers + [f"col{i}" for i in range(len(headers), width)])[:width]
    padded = [r + [None] * (width - len(r)) for r in rows]
    return _numeric_frame(pd.DataFrame(padded, columns=columns))


def parse_rankings(data) -> pd.DataFrame:
    """Turn ``/stats/v1/rankings/{category}`` into a DataFrame."""
    rows = []
    for entry in pick(data, "rank", "rankings", default=[]) or []:
        if not isinstance(entry, dict):
            continue
        row = {
            "Rank": to_int(pick(entry, "rank"), None),
            "Name": pick(entry, "name", default=""),
            "Country": pick(entry, "country", default=None),
            "Rating": to_int(pick(entry, "rating"), None),
            "Points": to_int(pick(entry, "points"), None),
            "Matches": to_int(pick(entry, "matches"), None),
            "Trend": pick(entry, "trend", default=None),
        }
        rows.append(row)
    frame = pd.DataFrame(rows)
    return frame.dropna(axis=1, how="all") if not frame.empty else frame


def parse_player_search(data) -> list[dict]:
    """Turn ``/stats/v1/player/search`` into ``[{id, name, team, dob}]``."""
    results = []
    for entry in pick(data, "player", "players", default=[]) or []:
        player_id = to_int(pick(entry, "id"), None)
        if player_id:
            results.append(
                {
                    "id": player_id,
                    "name": pick(entry, "name", default=""),
                    "team": pick(entry, "teamName", default=""),
                    "dob": pick(entry, "dob", default=""),
                }
            )
    return results


def parse_player_profile(data) -> dict:
    """Turn ``/stats/v1/player/{id}`` into a flat profile dict."""
    if not isinstance(data, dict):
        return {}
    dob = parse_date_text(pick(data, "DoB", "dob", "DoBFormat"))
    return {
        "player_id": to_int(pick(data, "id"), None),
        "full_name": pick(data, "name", default=""),
        "nickname": pick(data, "nickName", default=""),
        "role_text": pick(data, "role", default=""),
        "playing_role": normalize_role(pick(data, "role")),
        "batting_style": pick(data, "bat", "battingStyle", default=None),
        "bowling_style": pick(data, "bowl", "bowlingStyle", default=None),
        "country": pick(data, "intlTeam", "country", default=None),
        "teams": pick(data, "teams", default=""),
        "date_of_birth": dob,
        "birth_place": pick(data, "birthPlace", default=""),
    }


def parse_career_table(data) -> pd.DataFrame:
    """Turn ``/batting`` or ``/bowling`` career tables into a DataFrame.

    Rows are stats ('Matches', 'Runs'...), columns are formats; 'T20' is
    renamed to 'T20I'. Empty DataFrame if the shape is not recognised.
    """
    headers = list(pick(data, "headers", default=[]) or [])
    rows = []
    for entry in pick(data, "values", default=[]) or []:
        values = pick(entry, "values", default=None) if isinstance(entry, dict) else entry
        if isinstance(values, list) and values:
            rows.append(values)
    if not headers or not rows:
        return pd.DataFrame()
    names = [str(h or f"col{i}") for i, h in enumerate(headers[1:], start=1)]
    columns = ["Stat"] + [("T20I" if h.upper() == "T20" else h) for h in names]
    width = len(columns)
    frame = pd.DataFrame([(r + [None] * width)[:width] for r in rows], columns=columns)
    return frame.set_index("Stat")


def parse_series_list(data) -> list[dict]:
    """Turn ``/series/v1/international`` into series dicts."""
    series = []
    for month_block in pick(data, "seriesMapProto", "seriesMap", default=[]) or []:
        for entry in pick(month_block, "series", default=[]) or []:
            series_id = to_int(pick(entry, "id"), None)
            if not series_id:
                continue
            name = pick(entry, "name", default="")
            formats = {
                fmt
                for fmt in ("Test", "ODI", "T20I")
                if re.search(rf"\b{fmt[:3]}", name, re.IGNORECASE)
            }
            series.append(
                {
                    "series_id": series_id,
                    "series_name": name,
                    "start_date": ms_to_date(pick(entry, "startDt")),
                    "end_date": ms_to_date(pick(entry, "endDt")),
                    "match_type": formats.pop() if len(formats) == 1 else None,
                }
            )
    return series


def parse_venue(data) -> dict:
    """Turn ``/venues/v1/{id}`` into a venue dict."""
    if not isinstance(data, dict):
        return {}
    return {
        "venue_name": pick(data, "ground", "name", default=""),
        "city": pick(data, "city", default=None),
        "country": pick(data, "country", default=None),
        "capacity": to_int(pick(data, "capacity"), None),
    }


def parse_team_players(data) -> list[dict]:
    """Turn ``/teams/v1/{id}/players`` into player dicts.

    The list mixes section headers (entries without an id such as
    'BATSMEN', 'ALL ROUNDER', 'WICKET KEEPER', 'BOWLER') with players; the
    current header gives each player's role.
    """
    section_roles = {
        "bats": "Batsman",
        "all": "All-rounder",
        "wicket": "Wicket-keeper",
        "bowl": "Bowler",
    }
    players, current_role = [], None
    for entry in pick(data, "player", "players", default=[]) or []:
        player_id = to_int(pick(entry, "id"), None)
        if not player_id:
            header = str(pick(entry, "name", default="")).lower()
            current_role = next(
                (role for key, role in section_roles.items() if key in header), None
            )
            continue
        players.append(
            {
                "player_id": player_id,
                "full_name": pick(entry, "name", default=""),
                "playing_role": current_role,
                "batting_style": pick(entry, "battingStyle", default=None),
                "bowling_style": pick(entry, "bowlingStyle", default=None),
            }
        )
    return players


# ===========================================================================
# Loaders - upsert parsed rows into the database
# ===========================================================================
class LoadSummary:
    """Counts inserted / updated rows per table for the ETL report."""

    def __init__(self):
        """Start with empty counters."""
        self.counts: dict[str, dict[str, int]] = {}

    def add(self, table: str, action: str) -> None:
        """Record one 'inserted' or 'updated' row for a table."""
        self.counts.setdefault(table, {"inserted": 0, "updated": 0})[action] += 1

    def as_frame(self) -> pd.DataFrame:
        """Return the counters as a DataFrame (table, inserted, updated)."""
        rows = [{"table": t, **c} for t, c in sorted(self.counts.items())]
        return pd.DataFrame(rows, columns=["table", "inserted", "updated"])


def upsert_row(
    table: str, key_columns: list[str], row: dict, summary: LoadSummary | None = None
) -> str:
    """Insert a row, or update it if a row with the same key already exists.

    Table and column names come from this module's code (never from user
    input); all values are passed as bound parameters. On update, NULL
    values in ``row`` do not overwrite existing data (COALESCE).

    Returns:
        'inserted' or 'updated'.
    """
    where = " AND ".join(f"{col} = :{col}" for col in key_columns)
    exists = run_query(
        f"SELECT 1 FROM {table} WHERE {where}", {col: row[col] for col in key_columns}
    )
    if exists.empty:
        columns = ", ".join(row)
        values = ", ".join(f":{col}" for col in row)
        execute(f"INSERT INTO {table} ({columns}) VALUES ({values})", row)
        action = "inserted"
    else:
        updates = ", ".join(
            f"{col} = COALESCE(:{col}, {col})" for col in row if col not in key_columns
        )
        if updates:
            execute(f"UPDATE {table} SET {updates} WHERE {where}", row)
        action = "updated"
    if summary is not None:
        summary.add(table, action)
    return action


def save_team(team_id, name, short_name=None, summary=None, team_type="international") -> None:
    """Upsert one team (international team: country = team name)."""
    if not team_id or not name:
        return
    upsert_row(
        "teams",
        ["team_id"],
        {
            "team_id": int(team_id),
            "team_name": name,
            "short_name": short_name or None,
            "country": name if team_type == "international" else None,
            "team_type": team_type,
            "data_source": "api",
        },
        summary,
    )


def save_venue(venue_id, venue: dict, summary=None) -> None:
    """Upsert one venue."""
    if not venue_id or not venue.get("venue_name"):
        return
    upsert_row(
        "venues",
        ["venue_id"],
        {
            "venue_id": int(venue_id),
            "venue_name": venue["venue_name"],
            "city": venue.get("city"),
            "country": venue.get("country"),
            "capacity": venue.get("capacity"),
            "data_source": "api",
        },
        summary,
    )
    merge_seed_venue_duplicates(int(venue_id), venue["venue_name"])


def merge_seed_venue_duplicates(venue_id: int, venue_name: str) -> int:
    """Fold sample (seed) venues with the same name into the real API venue.

    The seed data invents rows for famous grounds (e.g. Melbourne Cricket
    Ground). Once the real venue arrives from the API, keeping both would list
    the ground twice, so the seed matches are moved to the real venue and the
    seed copy is deleted.

    Returns:
        How many seed venues were merged.
    """
    duplicates = run_query(
        "SELECT venue_id FROM venues WHERE LOWER(venue_name) = :name "
        "AND venue_id <> :vid AND data_source = 'seed'",
        {"name": venue_name.strip().lower(), "vid": venue_id},
    )
    for seed_id in duplicates.venue_id:
        execute(
            "UPDATE matches SET venue_id = :vid WHERE venue_id = :sid",
            {"vid": venue_id, "sid": int(seed_id)},
        )
        execute("DELETE FROM venues WHERE venue_id = :sid", {"sid": int(seed_id)})
    return len(duplicates)


def merge_all_seed_venue_duplicates() -> int:
    """Run :func:`merge_seed_venue_duplicates` for every API venue."""
    merged = 0
    for row in run_query(
        "SELECT venue_id, venue_name FROM venues WHERE data_source = 'api'"
    ).itertuples():
        merged += merge_seed_venue_duplicates(int(row.venue_id), str(row.venue_name))
    return merged


def save_series(series: dict, summary=None) -> None:
    """Upsert one series."""
    upsert_row(
        "series",
        ["series_id"],
        {
            "series_id": series["series_id"],
            "series_name": series["series_name"],
            "host_country": series.get("host_country"),
            "match_type": series.get("match_type"),
            "start_date": series.get("start_date"),
            "end_date": series.get("end_date"),
            "total_matches": series.get("total_matches"),
            "data_source": "api",
        },
        summary,
    )


def save_player(player: dict, summary=None) -> None:
    """Upsert one player (only non-empty fields are written on update)."""
    row = {
        "player_id": int(player["player_id"]),
        "full_name": player.get("full_name") or f"Player {player['player_id']}",
        "country": player.get("country"),
        "team_id": player.get("team_id"),
        "playing_role": player.get("playing_role"),
        "batting_style": player.get("batting_style"),
        "bowling_style": player.get("bowling_style"),
        "date_of_birth": player.get("date_of_birth"),
        "data_source": "api",
    }
    upsert_row("players", ["player_id"], row, summary)


def _team_id_by_name(name: str | None, match: dict) -> int | None:
    """Resolve a team name/short name from a scorecard to team1_id / team2_id."""
    if not name:
        return None
    lowered = name.strip().lower()
    for side in ("team1", "team2"):
        if lowered in (
            str(match.get(side, "")).lower(),
            str(match.get(f"{side}_short", "")).lower(),
        ):
            return match.get(f"{side}_id")
    return None


def save_match(match: dict, summary=None) -> bool:
    """Upsert one match row from merged list + match-info data.

    Returns:
        False if the match could not be stored (e.g. unsupported format).
    """
    if not match.get("match_id") or not match.get("format"):
        return False
    if not match.get("team1_id") or not match.get("team2_id"):
        return False
    start = match.get("start_ist")
    if not match.get("victory_type"):
        # Flat match-info has no result block: read it from the status text,
        # e.g. "India won by 7 wkts" from the recent-matches list.
        match = {**match, **parse_result_text(match.get("status"))}
    winner_id = match.get("winner_id") or _team_id_by_name(match.get("winner_name"), match)
    toss_id = match.get("toss_winner_id") or _team_id_by_name(match.get("toss_winner_name"), match)
    upsert_row(
        "matches",
        ["match_id"],
        {
            "match_id": match["match_id"],
            "series_id": match.get("series_id_db"),
            "match_description": match.get("match_desc"),
            "match_format": match["format"],
            "team1_id": match["team1_id"],
            "team2_id": match["team2_id"],
            "venue_id": match.get("venue_id_db"),
            "match_date": start.date() if start else date.today(),
            "status": map_state(match.get("state")),
            "toss_winner_id": toss_id,
            "toss_decision": match.get("toss_decision"),
            "winner_id": winner_id,
            "victory_margin": match.get("victory_margin"),
            "victory_type": match.get("victory_type"),
            "data_source": "api",
        },
        summary,
    )
    return True


def save_scorecard(match: dict, innings_list: list[dict], summary=None) -> None:
    """Store batting and bowling rows for every innings of a match.

    Players appearing in the scorecard but not yet in the ``players`` table
    are inserted with the information available (name + team).
    """
    team_names = {
        match.get("team1_id"): match.get("team1"),
        match.get("team2_id"): match.get("team2"),
    }
    for innings in innings_list:
        bat_team = (
            innings.get("bat_team_id")
            or _team_id_by_name(innings.get("bat_team"), match)
            or _team_id_by_name(innings.get("bat_team_short"), match)
        )
        bowl_team = innings.get("bowl_team_id")
        if not bowl_team and bat_team:
            bowl_team = match["team2_id"] if bat_team == match["team1_id"] else match["team1_id"]
        innings_no = min(max(int(innings["innings_no"]), 1), 4)

        for bat in innings["batting"]:
            if not bat["player_id"]:
                continue
            save_player(
                {
                    "player_id": bat["player_id"],
                    "full_name": bat["name"],
                    "team_id": bat_team,
                    "country": team_names.get(bat_team),
                },
                summary,
            )
            upsert_row(
                "batting_scorecard",
                ["match_id", "innings_no", "player_id"],
                {
                    "match_id": match["match_id"],
                    "innings_no": innings_no,
                    "player_id": bat["player_id"],
                    "team_id": bat_team,
                    "batting_position": bat["batting_position"],
                    "runs": bat["runs"],
                    "balls_faced": bat["balls"],
                    "fours": bat["fours"],
                    "sixes": bat["sixes"],
                    "strike_rate": bat["strike_rate"],
                    "dismissal": bat["dismissal"][:200],
                    "data_source": "api",
                },
                summary,
            )

        for bowl in innings["bowling"]:
            if not bowl["player_id"]:
                continue
            save_player(
                {
                    "player_id": bowl["player_id"],
                    "full_name": bowl["name"],
                    "team_id": bowl_team,
                    "country": team_names.get(bowl_team),
                },
                summary,
            )
            upsert_row(
                "bowling_scorecard",
                ["match_id", "innings_no", "player_id"],
                {
                    "match_id": match["match_id"],
                    "innings_no": innings_no,
                    "player_id": bowl["player_id"],
                    "team_id": bowl_team,
                    "overs": bowl["overs"],
                    "maidens": bowl["maidens"],
                    "runs_conceded": bowl["runs"],
                    "wickets": min(bowl["wickets"], 10),
                    "economy": bowl["economy"],
                    "data_source": "api",
                },
                summary,
            )


_BATTING_FIELDS = {
    "matches": "matches",
    "innings": "innings",
    "runs": "runs",
    "not out": "not_outs",
    "average": "batting_average",
    "sr": "strike_rate",
    "100s": "hundreds",
    "50s": "fifties",
    "highest": "highest_score",
    "fours": "fours",
    "sixes": "sixes",
}
_BOWLING_FIELDS = {
    "wickets": "wickets",
    "avg": "bowling_average",
    "eco": "economy",
    "bbi": "best_bowling",
    "5w": "five_wicket_hauls",
}


def career_rows(player_id: int, batting: pd.DataFrame, bowling: pd.DataFrame) -> list[dict]:
    """Combine batting + bowling career tables into one DB row per format."""
    rows = []
    for fmt in ("Test", "ODI", "T20I"):
        row = {"player_id": int(player_id), "format": fmt, "data_source": "api"}
        for frame, fields in ((batting, _BATTING_FIELDS), (bowling, _BOWLING_FIELDS)):
            if frame is None or frame.empty or fmt not in frame.columns:
                continue
            for stat, value in frame[fmt].items():
                column = fields.get(str(stat).strip().lower())
                if not column:
                    continue
                if column == "best_bowling":
                    row[column] = str(value) if value not in (None, "", "-", "-/-") else None
                elif column in ("batting_average", "strike_rate", "bowling_average", "economy"):
                    row[column] = to_float(value, None)
                else:
                    row[column] = to_int(value, 0)
        if (
            bowling is not None
            and not bowling.empty
            and fmt in bowling.columns
            and "matches" not in row
        ):
            matches = bowling[fmt].get("Matches")
            row["matches"] = to_int(matches, 0)
        if not row.get("wickets"):
            # With no wicket the API still sends an average "0.0" and best figures
            # such as "0/0" - these are not real bowling records.
            row["bowling_average"] = None
            row["best_bowling"] = None
        if not row.get("economy"):
            row["economy"] = None  # "0.0" means the player did not bowl in this format
        if row.get("matches"):
            rows.append(row)
    return rows


def save_career_stats(
    player_id: int, batting: pd.DataFrame, bowling: pd.DataFrame, summary=None
) -> int:
    """Upsert a player's per-format career rows. Returns rows written."""
    rows = career_rows(player_id, batting, bowling)
    for row in rows:
        upsert_row("player_career_stats", ["player_id", "format"], row, summary)
    return len(rows)


def team_id_for_country(country: str | None) -> int | None:
    """Find the national team whose name matches a player's country."""
    if not country:
        return None
    found = run_query(
        "SELECT team_id FROM teams WHERE LOWER(team_name) = :name ORDER BY team_id LIMIT 1",
        {"name": str(country).strip().lower()},
    )
    return None if found.empty else int(found.team_id[0])


def import_player(
    player_id: int,
    fallback: dict | None = None,
    with_career: bool = True,
    with_profile: bool = True,
) -> dict:
    """Fetch one real player from Cricbuzz and save them (and their career stats).

    Uses 1 API request for the profile, plus 2 more for career batting/bowling
    when ``with_career`` is True (saved responses are reused when available).

    Args:
        player_id: Cricbuzz player id.
        fallback: Search-result fields (name, team, dob) used if the profile is empty.
        with_career: Also load per-format career stats.
        with_profile: Fetch the profile too; False for players already saved
            (then only the 2 career requests are used).

    Returns:
        ``{"player": <saved row values>, "career_rows": <count>}``.
    """
    from utils import api_client as api  # local import: etl stays usable without requests

    fallback = fallback or {}
    profile = parse_player_profile(api.get_player_info(player_id) or {}) if with_profile else {}
    profile["player_id"] = int(player_id)
    profile["full_name"] = profile.get("full_name") or fallback.get("name")
    profile["country"] = profile.get("country") or fallback.get("team") or None
    if not profile.get("date_of_birth") and fallback.get("dob"):
        profile["date_of_birth"] = parse_date_text(fallback["dob"])
    profile["team_id"] = team_id_for_country(profile.get("country"))
    already_saved = not run_query(
        "SELECT 1 FROM players WHERE player_id = :p", {"p": int(player_id)}
    ).empty
    if with_profile or not already_saved:
        save_player(profile)

    career = 0
    if with_career:
        batting = parse_career_table(api.get_player_batting(player_id) or {})
        bowling = parse_career_table(api.get_player_bowling(player_id) or {})
        career = save_career_stats(player_id, batting, bowling)
    return {"player": profile, "career_rows": career}
