"""The 25 SQL analytics questions used by the SQL Analytics page.

Each question is a dict:
    id        - 1..25
    level     - 'Beginner' | 'Intermediate' | 'Advanced'
    title     - short label for menus
    question  - the full question text
    sql       - the query (``:name`` placeholders for parameters)
    params    - optional user-adjustable parameters (see ``build_params``)
    chart     - optional chart config {"type", "x", "y", "color"} or None
    note      - optional assumption shown in the UI

Levels follow the brief:
    Beginner     = SELECT / WHERE / GROUP BY / ORDER BY
    Intermediate = JOINs, subqueries, aggregates
    Advanced     = CTEs and window functions (ROW_NUMBER, RANK, LAG, AVG() OVER)

Dialect notes:
    The SQL targets SQLite 3.25+ (window functions). Differences for other
    databases are noted in the comments, mainly:
      * date parts: SQLite strftime('%Y', d) -> MySQL YEAR(d) /
        PostgreSQL EXTRACT(YEAR FROM d)
      * string concat: SQLite/PostgreSQL ``||`` -> MySQL CONCAT()
      * CAST(x AS INTEGER) -> MySQL CAST(x AS SIGNED)
      * ROUND(double, 2) on PostgreSQL needs CAST(x AS NUMERIC) first
    STDDEV_SAMP and SQRT are built into MySQL/PostgreSQL and registered as
    Python functions on SQLite by utils/db_connection.py.
"""

import re
from datetime import date, timedelta

LEVELS = ("Beginner", "Intermediate", "Advanced")

# Keywords that must never appear in a playground query (outside string literals).
_FORBIDDEN_SQL = re.compile(
    r"\b(INSERT|UPDATE|DELETE|DROP|ALTER|CREATE|REPLACE|TRUNCATE|ATTACH|DETACH|PRAGMA|"
    r"VACUUM|REINDEX|GRANT|REVOKE|MERGE|CALL|EXEC|EXECUTE|COPY|LOAD|HANDLER|LOCK|UNLOCK|"
    r"SET|BEGIN|COMMIT|ROLLBACK|SAVEPOINT|RELEASE|INTO)\b",
    re.IGNORECASE,
)

QUESTIONS: list[dict] = [
    # =====================================================================
    # BEGINNER
    # =====================================================================
    {
        "id": 1,
        "level": "Beginner",
        "title": "Find all Indian players",
        "question": "Find all players who represent India. Display their full name, playing "
                    "role, batting style, and bowling style.",
        "sql": """
-- Simple filter on the players table; ORDER BY makes the list easy to scan.
SELECT full_name,
       playing_role,
       batting_style,
       COALESCE(bowling_style, 'Does not bowl') AS bowling_style
FROM players
WHERE country = 'India'
ORDER BY playing_role, full_name;
""",
        "chart": None,
    },
    {
        "id": 2,
        "level": "Beginner",
        "title": "Matches in the last N days",
        "question": "Show all cricket matches played in the last few days (default 30). Include "
                    "the match description, both team names, venue name with city, and the "
                    "match date. Sort by most recent matches first.",
        "sql": """
-- Teams and venue live in other tables, so we join them by id.
-- The since_date / today parameters are computed in Python (portable across
-- databases; in pure SQLite you could write date('now', '-30 day')).
SELECT m.match_description,
       t1.team_name AS team1,
       t2.team_name AS team2,
       v.venue_name || ', ' || v.city AS venue,   -- MySQL: CONCAT(v.venue_name, ', ', v.city)
       m.match_format,
       m.match_date
FROM matches m
JOIN teams t1 ON t1.team_id = m.team1_id
JOIN teams t2 ON t2.team_id = m.team2_id
LEFT JOIN venues v ON v.venue_id = m.venue_id
WHERE m.match_date >= :since_date
  AND m.match_date <= :today
ORDER BY m.match_date DESC, m.match_id DESC;
""",
        "params": {"days": {"label": "Look-back window (days)", "default": 30, "min": 1,
                            "max": 3650}},
        "chart": None,
    },
    {
        "id": 3,
        "level": "Beginner",
        "title": "Top 10 ODI run scorers",
        "question": "List the top 10 highest run scorers in ODI cricket. Show player name, total "
                    "runs scored, batting average, and number of centuries. Display the highest "
                    "run scorer first.",
        "sql": """
-- Career totals per format are stored in player_career_stats.
SELECT p.full_name,
       c.runs            AS total_runs,
       c.batting_average,
       c.hundreds        AS centuries
FROM player_career_stats c
JOIN players p ON p.player_id = c.player_id
WHERE c.format = 'ODI'
ORDER BY c.runs DESC
LIMIT 10;
""",
        "chart": {"type": "barh", "x": "total_runs", "y": "full_name"},
    },
    {
        "id": 4,
        "level": "Beginner",
        "title": "Venues with capacity > 25,000",
        "question": "Display all cricket venues that have a seating capacity of more than 25,000 "
                    "spectators. Show venue name, city, country, and capacity. Order by largest "
                    "capacity first (top 10).",
        "sql": """
-- Plain filter + sort + LIMIT on the venues table.
SELECT venue_name, city, country, capacity
FROM venues
WHERE capacity > 25000
ORDER BY capacity DESC
LIMIT 10;
""",
        "chart": {"type": "barh", "x": "capacity", "y": "venue_name"},
    },
    {
        "id": 5,
        "level": "Beginner",
        "title": "Matches won by each team",
        "question": "Calculate how many matches each team has won. Show team name and total "
                    "number of wins. Display teams with most wins first.",
        "sql": """
-- Each completed match has one winner_id; count matches per winner.
-- Ties, draws and no-results have winner_id = NULL and are not counted.
SELECT t.team_name,
       COUNT(*) AS total_wins
FROM matches m
JOIN teams t ON t.team_id = m.winner_id
WHERE m.status = 'Completed'
GROUP BY t.team_id, t.team_name
ORDER BY total_wins DESC;
""",
        "chart": {"type": "bar", "x": "team_name", "y": "total_wins"},
    },
    {
        "id": 6,
        "level": "Beginner",
        "title": "Players per playing role",
        "question": "Count how many players belong to each playing role (Batsman, Bowler, "
                    "All-rounder, Wicket-keeper).",
        "sql": """
-- GROUP BY role; COALESCE puts players with no recorded role into 'Unknown'.
SELECT COALESCE(playing_role, 'Unknown') AS playing_role,
       COUNT(*) AS player_count
FROM players
GROUP BY COALESCE(playing_role, 'Unknown')
ORDER BY player_count DESC;
""",
        "chart": {"type": "pie", "x": "playing_role", "y": "player_count"},
    },
    {
        "id": 7,
        "level": "Beginner",
        "title": "Highest score in each format",
        "question": "Find the highest individual batting score achieved in each cricket format "
                    "(Test, ODI, T20I).",
        "sql": """
-- MAX() per format from the career table, plus who scored it.
-- The subquery finds each format's maximum; the outer query returns the player(s).
SELECT c.format,
       c.highest_score,
       p.full_name
FROM player_career_stats c
JOIN players p ON p.player_id = c.player_id
WHERE c.highest_score = (SELECT MAX(c2.highest_score)
                         FROM player_career_stats c2
                         WHERE c2.format = c.format)
ORDER BY CASE c.format WHEN 'Test' THEN 1 WHEN 'ODI' THEN 2 ELSE 3 END;
""",
        "chart": {"type": "bar", "x": "format", "y": "highest_score", "color": "full_name"},
    },
    {
        "id": 8,
        "level": "Beginner",
        "title": "Series that started in 2024",
        "question": "Show all cricket series that started in the year 2024. Include series name, "
                    "host country, match type, start date, and total number of matches planned.",
        "sql": """
-- A date range is portable (works on every database) and can use the index.
SELECT series_name,
       host_country,
       match_type,
       start_date,
       total_matches
FROM series
WHERE start_date >= '2024-01-01'
  AND start_date <  '2025-01-01'
ORDER BY start_date;
""",
        "chart": None,
    },
    # =====================================================================
    # INTERMEDIATE
    # =====================================================================
    {
        "id": 9,
        "level": "Intermediate",
        "title": "All-rounders: 1000+ runs & 50+ wickets",
        "question": "Find all-rounder players who have scored more than 1000 runs AND taken more "
                    "than 50 wickets in their career. Display player name, total runs, total "
                    "wickets, and the cricket format.",
        "sql": """
-- Join players to their per-format career rows and apply both thresholds.
SELECT p.full_name,
       c.format,
       c.runs    AS total_runs,
       c.wickets AS total_wickets
FROM player_career_stats c
JOIN players p ON p.player_id = c.player_id
WHERE p.playing_role = 'All-rounder'
  AND c.runs > 1000
  AND c.wickets > 50
ORDER BY c.runs + c.wickets * 20 DESC;
""",
        "chart": {"type": "scatter", "x": "total_runs", "y": "total_wickets", "color": "format"},
    },
    {
        "id": 10,
        "level": "Intermediate",
        "title": "Last 20 completed matches",
        "question": "Get details of the last 20 completed matches. Show match description, both "
                    "team names, winning team, victory margin, victory type, and venue name. "
                    "Display most recent matches first.",
        "sql": """
-- The teams table is joined three times (team1, team2, winner) using aliases.
-- LEFT JOIN on the winner keeps ties / draws (winner_id IS NULL).
SELECT m.match_description,
       t1.team_name AS team1,
       t2.team_name AS team2,
       COALESCE(w.team_name, 'No winner') AS winner,
       m.victory_margin,
       m.victory_type,
       v.venue_name,
       m.match_date
FROM matches m
JOIN teams t1 ON t1.team_id = m.team1_id
JOIN teams t2 ON t2.team_id = m.team2_id
LEFT JOIN teams w  ON w.team_id = m.winner_id
LEFT JOIN venues v ON v.venue_id = m.venue_id
WHERE m.status = 'Completed'
ORDER BY m.match_date DESC, m.match_id DESC
LIMIT 20;
""",
        "chart": None,
    },
    {
        "id": 11,
        "level": "Intermediate",
        "title": "Players across multiple formats",
        "question": "Compare each player's performance across different cricket formats. For "
                    "players who have played at least 2 different formats, show their total runs "
                    "in Test cricket, ODI cricket, and T20I cricket, along with their overall "
                    "batting average across all formats.",
        "sql": """
-- Pivot: CASE WHEN inside SUM turns format rows into columns.
-- Overall average = all runs / all dismissals (innings - not outs);
-- NULLIF avoids division by zero for players never dismissed.
SELECT p.full_name,
       SUM(CASE WHEN c.format = 'Test' THEN c.runs ELSE 0 END) AS test_runs,
       SUM(CASE WHEN c.format = 'ODI'  THEN c.runs ELSE 0 END) AS odi_runs,
       SUM(CASE WHEN c.format = 'T20I' THEN c.runs ELSE 0 END) AS t20i_runs,
       COUNT(DISTINCT c.format) AS formats_played,
       ROUND(SUM(c.runs) * 1.0 / NULLIF(SUM(c.innings - c.not_outs), 0), 2) AS overall_batting_avg
FROM player_career_stats c
JOIN players p ON p.player_id = c.player_id
WHERE c.matches > 0
GROUP BY p.player_id, p.full_name
HAVING COUNT(DISTINCT c.format) >= 2
ORDER BY test_runs + odi_runs + t20i_runs DESC;
""",
        "chart": None,
    },
    {
        "id": 12,
        "level": "Intermediate",
        "title": "Home vs away wins",
        "question": "Analyze each international team's performance when playing at home versus "
                    "playing away. Determine whether each team played at home or away based on "
                    "whether the venue country matches the team's country. Count wins for each "
                    "team in both home and away conditions.",
        "sql": """
-- A win is 'home' when the venue's country equals the winning team's country.
SELECT t.team_name,
       SUM(CASE WHEN v.country = t.country THEN 1 ELSE 0 END)  AS home_wins,
       SUM(CASE WHEN v.country <> t.country THEN 1 ELSE 0 END) AS away_wins,
       COUNT(*) AS total_wins
FROM matches m
JOIN teams t  ON t.team_id = m.winner_id
JOIN venues v ON v.venue_id = m.venue_id
WHERE m.status = 'Completed'
  AND t.team_type = 'international'
GROUP BY t.team_id, t.team_name
ORDER BY total_wins DESC;
""",
        "chart": {"type": "bar", "x": "team_name", "y": ["home_wins", "away_wins"]},
    },
    {
        "id": 13,
        "level": "Intermediate",
        "title": "100+ run partnerships",
        "question": "Identify batting partnerships where two consecutive batsmen (batting "
                    "positions next to each other) scored a combined total of 100 or more runs "
                    "in the same innings. Show both player names, their combined partnership "
                    "runs, and which innings it occurred in.",
        "sql": """
-- There is no partnership table: self-join batting_scorecard on the same
-- match + innings where b2 batted one position after b1, then add their runs.
SELECT p1.full_name AS batter_1,
       p2.full_name AS batter_2,
       b1.runs + b2.runs AS partnership_runs,
       b1.innings_no,
       b1.batting_position || '-' || b2.batting_position AS positions,  -- MySQL: CONCAT()
       m.match_description,
       m.match_date
FROM batting_scorecard b1
JOIN batting_scorecard b2
  ON  b2.match_id = b1.match_id
  AND b2.innings_no = b1.innings_no
  AND b2.batting_position = b1.batting_position + 1
JOIN players p1 ON p1.player_id = b1.player_id
JOIN players p2 ON p2.player_id = b2.player_id
JOIN matches m  ON m.match_id = b1.match_id
WHERE b1.runs + b2.runs >= 100
ORDER BY partnership_runs DESC, m.match_date DESC;
""",
        "chart": None,
    },
    {
        "id": 14,
        "level": "Intermediate",
        "title": "Bowlers at the same venue",
        "question": "Examine bowling performance at different venues. For bowlers who have "
                    "played at least 3 matches at the same venue, calculate their average economy "
                    "rate, total wickets taken, and number of matches played at each venue. Focus "
                    "on bowlers who bowled at least 4 overs in each match.",
        "sql": """
-- Only spells of 4+ overs count; group per bowler per venue and keep 3+ matches.
SELECT p.full_name   AS bowler,
       v.venue_name,
       COUNT(DISTINCT bs.match_id) AS matches_played,
       ROUND(AVG(bs.economy), 2)  AS avg_economy,
       SUM(bs.wickets)            AS total_wickets
FROM bowling_scorecard bs
JOIN matches m  ON m.match_id = bs.match_id
JOIN venues v   ON v.venue_id = m.venue_id
JOIN players p  ON p.player_id = bs.player_id
WHERE bs.overs >= 4
GROUP BY p.player_id, p.full_name, v.venue_id, v.venue_name
HAVING COUNT(DISTINCT bs.match_id) >= 3
ORDER BY avg_economy ASC, total_wickets DESC;
""",
        "chart": None,
    },
    {
        "id": 15,
        "level": "Intermediate",
        "title": "Performance in close matches",
        "question": "Identify players who perform exceptionally well in close matches. A close "
                    "match is one decided by less than 50 runs OR less than 5 wickets. For these "
                    "close matches, calculate each player's average runs scored, total number of "
                    "close matches played, and how many of those close matches their team won "
                    "when they batted.",
        "sql": """
-- The derived table (subquery in FROM) selects the close matches; then each
-- player's innings in those matches is aggregated. COUNT(DISTINCT CASE ...)
-- counts only matches where the player's team was the winner.
SELECT p.full_name,
       ROUND(AVG(b.runs), 2)        AS avg_runs,
       COUNT(DISTINCT b.match_id)   AS close_matches_played,
       COUNT(DISTINCT CASE WHEN cm.winner_id = b.team_id THEN b.match_id END)
                                    AS close_matches_won
FROM batting_scorecard b
JOIN (SELECT match_id, winner_id
      FROM matches
      WHERE status = 'Completed'
        AND ((victory_type = 'runs'    AND victory_margin < 50)
          OR (victory_type = 'wickets' AND victory_margin < 5))) cm
  ON cm.match_id = b.match_id
JOIN players p ON p.player_id = b.player_id
GROUP BY p.player_id, p.full_name
HAVING COUNT(DISTINCT b.match_id) >= 3
ORDER BY close_matches_won DESC, avg_runs DESC;
""",
        "note": "Only players with at least 3 close-match innings are listed, so averages "
                "are meaningful.",
        "chart": None,
    },
    {
        "id": 16,
        "level": "Intermediate",
        "title": "Yearly batting since 2020",
        "question": "Track how players' batting performance changes over different years. For "
                    "matches since 2020, show each player's average runs per match and average "
                    "strike rate for each year. Only include players who played at least 5 "
                    "matches in that year.",
        "sql": """
-- Group innings by player and calendar year.
-- SQLite: strftime('%Y', d)   MySQL: YEAR(d)   PostgreSQL: EXTRACT(YEAR FROM d)
SELECT p.full_name,
       CAST(strftime('%Y', m.match_date) AS INTEGER) AS season_year,
       COUNT(DISTINCT b.match_id) AS matches_played,
       ROUND(SUM(b.runs) * 1.0 / COUNT(DISTINCT b.match_id), 2) AS avg_runs_per_match,
       ROUND(AVG(b.strike_rate), 2) AS avg_strike_rate
FROM batting_scorecard b
JOIN matches m ON m.match_id = b.match_id
JOIN players p ON p.player_id = b.player_id
WHERE m.match_date >= '2020-01-01'
GROUP BY p.player_id, p.full_name, CAST(strftime('%Y', m.match_date) AS INTEGER)
HAVING COUNT(DISTINCT b.match_id) >= 5
ORDER BY p.full_name, season_year;
""",
        "chart": None,
    },
    # =====================================================================
    # ADVANCED
    # =====================================================================
    {
        "id": 17,
        "level": "Advanced",
        "title": "Toss advantage",
        "question": "Investigate whether winning the toss gives teams an advantage in winning "
                    "matches. Calculate what percentage of matches are won by the team that wins "
                    "the toss, broken down by their toss decision (choosing to bat first or bowl "
                    "first).",
        "sql": """
-- CTE flags whether the toss winner also won the match.
-- SUM(COUNT(*)) OVER () is a window total, giving each decision's share of all tosses.
WITH decided AS (
    SELECT toss_decision,
           CASE WHEN winner_id = toss_winner_id THEN 1 ELSE 0 END AS toss_winner_won
    FROM matches
    WHERE status = 'Completed'
      AND toss_winner_id IS NOT NULL
      AND winner_id IS NOT NULL          -- ties/draws have no winner
)
SELECT toss_decision,
       COUNT(*)             AS matches,
       SUM(toss_winner_won) AS toss_winner_wins,
       ROUND(100.0 * SUM(toss_winner_won) / NULLIF(COUNT(*), 0), 2) AS win_pct_for_toss_winner,
       ROUND(100.0 * COUNT(*) / SUM(COUNT(*)) OVER (), 2)         AS pct_of_all_decisions
FROM decided
GROUP BY toss_decision
ORDER BY toss_decision;
""",
        "chart": {"type": "bar", "x": "toss_decision", "y": "win_pct_for_toss_winner"},
    },
    {
        "id": 18,
        "level": "Advanced",
        "title": "Most economical bowlers (ODI + T20I)",
        "question": "Find the most economical bowlers in limited-overs cricket (ODI and T20I "
                    "formats). Calculate each bowler's overall economy rate and total wickets "
                    "taken. Only consider bowlers who have bowled in at least 10 matches and "
                    "bowled at least 2 overs per match on average.",
        "sql": """
-- Overs like 9.4 mean 9 overs + 4 balls, so convert to balls before adding up.
-- Overall economy = total runs * 6 / total balls (a true weighted economy).
-- MySQL: use CAST(x AS SIGNED) instead of CAST(x AS INTEGER).
WITH limited_overs AS (
    SELECT bs.player_id,
           bs.match_id,
           bs.runs_conceded,
           bs.wickets,
           CAST(bs.overs AS INTEGER) * 6
             + CAST(ROUND((bs.overs - CAST(bs.overs AS INTEGER)) * 10) AS INTEGER) AS balls
    FROM bowling_scorecard bs
    JOIN matches m ON m.match_id = bs.match_id
    WHERE m.match_format IN ('ODI', 'T20I')
),
bowler_totals AS (
    SELECT player_id,
           COUNT(DISTINCT match_id) AS matches,
           SUM(balls)               AS balls,
           SUM(runs_conceded)       AS runs_conceded,
           SUM(wickets)             AS wickets
    FROM limited_overs
    GROUP BY player_id
)
SELECT p.full_name,
       bt.matches,
       ROUND(bt.balls / 6.0, 1)                         AS total_overs,
       ROUND(bt.balls / 6.0 / bt.matches, 2)            AS avg_overs_per_match,
       bt.wickets                                       AS total_wickets,
       ROUND(bt.runs_conceded * 6.0 / NULLIF(bt.balls, 0), 2) AS economy_rate,
       RANK() OVER (ORDER BY bt.runs_conceded * 1.0 / NULLIF(bt.balls, 0)) AS economy_rank
FROM bowler_totals bt
JOIN players p ON p.player_id = bt.player_id
WHERE bt.matches >= 10
  AND bt.balls / 6.0 / bt.matches >= 2
ORDER BY economy_rank
LIMIT 25;
""",
        "chart": {"type": "barh", "x": "economy_rate", "y": "full_name"},
    },
    {
        "id": 19,
        "level": "Advanced",
        "title": "Most consistent batsmen since 2022",
        "question": "Determine which batsmen are most consistent in their scoring. Calculate the "
                    "average runs scored and the standard deviation of runs for each player. Only "
                    "include players who have faced at least 10 balls per innings and played "
                    "since 2022. A lower standard deviation indicates more consistent "
                    "performance.",
        "sql": """
-- Innings with 10+ balls since 2022 -> mean and sample standard deviation.
-- STDDEV_SAMP is built into MySQL/PostgreSQL and registered on SQLite.
-- Assumption: at least 10 such innings, so the standard deviation is meaningful.
WITH qualifying_innings AS (
    SELECT b.player_id, b.runs
    FROM batting_scorecard b
    JOIN matches m ON m.match_id = b.match_id
    WHERE m.match_date >= '2022-01-01'
      AND b.balls_faced >= 10
)
SELECT p.full_name,
       COUNT(*)                      AS innings,
       ROUND(AVG(q.runs), 2)         AS avg_runs,
       ROUND(STDDEV_SAMP(q.runs), 2) AS runs_std_dev,
       RANK() OVER (ORDER BY STDDEV_SAMP(q.runs)) AS consistency_rank
FROM qualifying_innings q
JOIN players p ON p.player_id = q.player_id
GROUP BY p.player_id, p.full_name
HAVING COUNT(*) >= 10
ORDER BY runs_std_dev ASC
LIMIT 25;
""",
        "note": "Players need at least 10 qualifying innings so the standard deviation is "
                "meaningful.",
        "chart": {"type": "scatter", "x": "avg_runs", "y": "runs_std_dev"},
    },
    {
        "id": 20,
        "level": "Advanced",
        "title": "Matches & averages per format",
        "question": "Analyze how many matches each player has played in different cricket "
                    "formats and their batting average in each format. Show the count of Test "
                    "matches, ODI matches, and T20I matches for each player, along with their "
                    "respective batting averages. Only include players who have played at least "
                    "20 total matches across all formats.",
        "sql": """
-- CTE pivots the per-format rows; the outer query filters on the total and
-- ranks players by experience with a window function.
WITH per_player AS (
    SELECT player_id,
           SUM(CASE WHEN format = 'Test' THEN matches ELSE 0 END) AS test_matches,
           SUM(CASE WHEN format = 'ODI'  THEN matches ELSE 0 END) AS odi_matches,
           SUM(CASE WHEN format = 'T20I' THEN matches ELSE 0 END) AS t20i_matches,
           MAX(CASE WHEN format = 'Test' THEN batting_average END) AS test_avg,
           MAX(CASE WHEN format = 'ODI'  THEN batting_average END) AS odi_avg,
           MAX(CASE WHEN format = 'T20I' THEN batting_average END) AS t20i_avg,
           SUM(matches) AS total_matches
    FROM player_career_stats
    GROUP BY player_id
)
SELECT p.full_name,
       pp.test_matches, pp.odi_matches, pp.t20i_matches, pp.total_matches,
       pp.test_avg, pp.odi_avg, pp.t20i_avg,
       RANK() OVER (ORDER BY pp.total_matches DESC) AS experience_rank
FROM per_player pp
JOIN players p ON p.player_id = pp.player_id
WHERE pp.total_matches >= 20
ORDER BY experience_rank;
""",
        "chart": None,
    },
    {
        "id": 21,
        "level": "Advanced",
        "title": "Weighted performance ranking",
        "question": "Create a comprehensive performance ranking system for players. Combine "
                    "their batting performance (runs scored, batting average, strike rate), "
                    "bowling performance (wickets taken, bowling average, economy rate), and "
                    "fielding performance into a single weighted score. Rank the top performers "
                    "in each cricket format.",
        "sql": """
-- Points per the brief:
--   Batting  = runs*0.01 + batting_average*0.5 + strike_rate*0.3
--   Bowling  = wickets*2 + (50 - bowling_average)*0.5 + (6 - economy)*2
--   Fielding = catches*3 + stumpings*3 + run_outs*2   (assumption: no formula in the brief)
-- Each part is wrapped in COALESCE so NULLs (e.g. no bowling average) count as 0.
WITH points AS (
    SELECT c.player_id,
           c.format,
           COALESCE(c.runs, 0) * 0.01
             + COALESCE(c.batting_average, 0) * 0.5
             + COALESCE(c.strike_rate, 0) * 0.3                       AS batting_points,
           COALESCE(c.wickets, 0) * 2
             + COALESCE((50 - c.bowling_average) * 0.5, 0)
             + COALESCE((6 - c.economy) * 2, 0)                       AS bowling_points,
           COALESCE(c.catches, 0) * 3
             + COALESCE(c.stumpings, 0) * 3
             + COALESCE(c.run_outs, 0) * 2                            AS fielding_points
    FROM player_career_stats c
),
ranked AS (
    SELECT pt.*,
           batting_points + bowling_points + fielding_points AS total_points,
           RANK() OVER (PARTITION BY format
                        ORDER BY batting_points + bowling_points + fielding_points DESC)
             AS performance_rank
    FROM points pt
)
SELECT r.format,
       r.performance_rank,
       p.full_name,
       p.playing_role,
       ROUND(r.batting_points, 1)  AS batting_points,
       ROUND(r.bowling_points, 1)  AS bowling_points,
       ROUND(r.fielding_points, 1) AS fielding_points,
       ROUND(r.total_points, 1)    AS total_points
FROM ranked r
JOIN players p ON p.player_id = r.player_id
WHERE r.performance_rank <= 10
ORDER BY CASE r.format WHEN 'Test' THEN 1 WHEN 'ODI' THEN 2 ELSE 3 END, r.performance_rank;
""",
        "note": "Fielding points = catches x 3 + stumpings x 3 + run-outs x 2. The brief names "
                "fielding but gives no formula, so this weighting is our assumption.",
        "chart": {"type": "bar", "x": "full_name", "y": "total_points", "color": "format"},
    },
    {
        "id": 22,
        "level": "Advanced",
        "title": "Head-to-head analysis",
        "question": "Build a head-to-head match prediction analysis between teams. For each pair "
                    "of teams that have played at least 5 matches against each other in the last "
                    "3 years, calculate: total matches played, wins for each team, average "
                    "victory margin when each team wins, performance when batting first vs "
                    "bowling first at different venues, and overall win percentage for each "
                    "team.",
        "sql": """
-- 1. recent: completed matches in the window, with the pair ordered (team_a < team_b)
--    and whether the winner batted first (toss winner + decision tell us who batted first).
-- 2. pairs: keep pairs with 5+ matches.
-- 3. Final rows are per pair AND venue; window functions (PARTITION BY pair) add the
--    pair-level totals, so you see both the overall head-to-head and the venue breakdown.
WITH recent AS (
    SELECT m.match_id,
           m.venue_id,
           m.winner_id,
           m.victory_margin,
           m.victory_type,
           CASE WHEN m.team1_id < m.team2_id THEN m.team1_id ELSE m.team2_id END AS team_a,
           CASE WHEN m.team1_id < m.team2_id THEN m.team2_id ELSE m.team1_id END AS team_b,
           CASE WHEN m.toss_decision = 'bat' THEN m.toss_winner_id
                WHEN m.toss_winner_id = m.team1_id THEN m.team2_id
                ELSE m.team1_id END AS batted_first_id
    FROM matches m
    WHERE m.status = 'Completed'
      AND m.match_date >= :since_date
),
pairs AS (
    SELECT team_a, team_b
    FROM recent
    GROUP BY team_a, team_b
    HAVING COUNT(*) >= 5
),
by_venue AS (
    SELECT r.team_a, r.team_b, r.venue_id,
           COUNT(*) AS venue_matches,
           SUM(CASE WHEN r.winner_id = r.team_a THEN 1 ELSE 0 END) AS venue_a_wins,
           SUM(CASE WHEN r.winner_id = r.team_b THEN 1 ELSE 0 END) AS venue_b_wins,
           SUM(CASE WHEN r.winner_id IS NOT NULL AND r.winner_id = r.batted_first_id
                    THEN 1 ELSE 0 END) AS won_batting_first,
           SUM(CASE WHEN r.winner_id IS NOT NULL AND r.winner_id <> r.batted_first_id
                    THEN 1 ELSE 0 END) AS won_bowling_first,
           SUM(CASE WHEN r.winner_id = r.team_a AND r.victory_type = 'runs'
                    THEN r.victory_margin END) AS a_run_margin_sum,
           SUM(CASE WHEN r.winner_id = r.team_a AND r.victory_type = 'runs' THEN 1 ELSE 0 END)
                AS a_run_wins,
           SUM(CASE WHEN r.winner_id = r.team_a AND r.victory_type = 'wickets'
                    THEN r.victory_margin END) AS a_wkt_margin_sum,
           SUM(CASE WHEN r.winner_id = r.team_a AND r.victory_type = 'wickets' THEN 1 ELSE 0 END)
                AS a_wkt_wins,
           SUM(CASE WHEN r.winner_id = r.team_b AND r.victory_type = 'runs'
                    THEN r.victory_margin END) AS b_run_margin_sum,
           SUM(CASE WHEN r.winner_id = r.team_b AND r.victory_type = 'runs' THEN 1 ELSE 0 END)
                AS b_run_wins,
           SUM(CASE WHEN r.winner_id = r.team_b AND r.victory_type = 'wickets'
                    THEN r.victory_margin END) AS b_wkt_margin_sum,
           SUM(CASE WHEN r.winner_id = r.team_b AND r.victory_type = 'wickets' THEN 1 ELSE 0 END)
                AS b_wkt_wins
    FROM recent r
    JOIN pairs p ON p.team_a = r.team_a AND p.team_b = r.team_b
    GROUP BY r.team_a, r.team_b, r.venue_id
),
with_totals AS (
    SELECT bv.*,
           SUM(venue_matches) OVER (PARTITION BY team_a, team_b) AS total_matches,
           SUM(venue_a_wins)  OVER (PARTITION BY team_a, team_b) AS team_a_wins,
           SUM(venue_b_wins)  OVER (PARTITION BY team_a, team_b) AS team_b_wins,
           SUM(a_run_margin_sum) OVER (PARTITION BY team_a, team_b) * 1.0
             / NULLIF(SUM(a_run_wins) OVER (PARTITION BY team_a, team_b), 0) AS a_avg_runs,
           SUM(a_wkt_margin_sum) OVER (PARTITION BY team_a, team_b) * 1.0
             / NULLIF(SUM(a_wkt_wins) OVER (PARTITION BY team_a, team_b), 0) AS a_avg_wkts,
           SUM(b_run_margin_sum) OVER (PARTITION BY team_a, team_b) * 1.0
             / NULLIF(SUM(b_run_wins) OVER (PARTITION BY team_a, team_b), 0) AS b_avg_runs,
           SUM(b_wkt_margin_sum) OVER (PARTITION BY team_a, team_b) * 1.0
             / NULLIF(SUM(b_wkt_wins) OVER (PARTITION BY team_a, team_b), 0) AS b_avg_wkts
    FROM by_venue bv
)
SELECT ta.team_name AS team_a,
       tb.team_name AS team_b,
       w.total_matches,
       w.team_a_wins,
       w.team_b_wins,
       ROUND(100.0 * w.team_a_wins / w.total_matches, 1) AS team_a_win_pct,
       ROUND(100.0 * w.team_b_wins / w.total_matches, 1) AS team_b_win_pct,
       ROUND(w.a_avg_runs, 1) AS team_a_avg_margin_runs,
       ROUND(w.a_avg_wkts, 1) AS team_a_avg_margin_wkts,
       ROUND(w.b_avg_runs, 1) AS team_b_avg_margin_runs,
       ROUND(w.b_avg_wkts, 1) AS team_b_avg_margin_wkts,
       COALESCE(v.venue_name, 'Unknown venue') AS venue,
       w.venue_matches,
       w.won_batting_first  AS venue_wins_batting_first,
       w.won_bowling_first  AS venue_wins_bowling_first
FROM with_totals w
JOIN teams ta ON ta.team_id = w.team_a
JOIN teams tb ON tb.team_id = w.team_b
LEFT JOIN venues v ON v.venue_id = w.venue_id
ORDER BY w.total_matches DESC, ta.team_name, tb.team_name, w.venue_matches DESC;
""",
        "params": {"years": {"label": "Look-back window (years)", "default": 3, "min": 1,
                             "max": 10}},
        "chart": None,
    },
    {
        "id": 23,
        "level": "Advanced",
        "title": "Recent form (last 10 innings)",
        "question": "Analyze player form and momentum over their last 10 batting innings: "
                    "average runs in their last 5 vs last 10 innings, recent strike rate, number "
                    "of scores above 50, and a consistency score. Categorise players as "
                    "'Excellent Form', 'Good Form', 'Average Form', or 'Poor Form'.",
        "sql": """
-- ROW_NUMBER() numbers each player's innings from newest (1) to oldest.
-- Form thresholds (applied in order):
--   Excellent Form : avg of last 5 >= 50, OR (avg of last 10 >= 40 AND 3+ fifties)
--   Good Form      : avg of last 10 >= 30, OR 2+ fifties
--   Average Form   : avg of last 10 >= 15
--   Poor Form      : everything else
-- Consistency = standard deviation of the last 10 scores (lower = steadier).
WITH numbered AS (
    SELECT b.player_id,
           b.runs,
           b.balls_faced,
           ROW_NUMBER() OVER (PARTITION BY b.player_id
                              ORDER BY m.match_date DESC, b.match_id DESC, b.innings_no DESC) AS rn
    FROM batting_scorecard b
    JOIN matches m ON m.match_id = b.match_id
),
last10 AS (
    SELECT player_id,
           COUNT(*) AS innings,
           AVG(CASE WHEN rn <= 5 THEN runs END) AS avg_last5,
           AVG(runs) AS avg_last10,
           100.0 * SUM(runs) / NULLIF(SUM(balls_faced), 0) AS recent_sr,
           SUM(CASE WHEN runs >= 50 THEN 1 ELSE 0 END) AS fifty_plus,
           STDDEV_SAMP(runs) AS consistency_sd
    FROM numbered
    WHERE rn <= 10
    GROUP BY player_id
    HAVING COUNT(*) >= 5
)
SELECT p.full_name,
       l.innings,
       ROUND(l.avg_last5, 2)      AS avg_last_5,
       ROUND(l.avg_last10, 2)     AS avg_last_10,
       ROUND(l.recent_sr, 2)      AS recent_strike_rate,
       l.fifty_plus               AS scores_50_plus,
       ROUND(l.consistency_sd, 2) AS consistency_std_dev,
       CASE
           WHEN l.avg_last5 >= 50 OR (l.avg_last10 >= 40 AND l.fifty_plus >= 3) THEN 'Excellent Form'
           WHEN l.avg_last10 >= 30 OR l.fifty_plus >= 2                          THEN 'Good Form'
           WHEN l.avg_last10 >= 15                                               THEN 'Average Form'
           ELSE 'Poor Form'
       END AS form_category
FROM last10 l
JOIN players p ON p.player_id = l.player_id
ORDER BY l.avg_last5 DESC;
""",
        "chart": {"type": "pie", "x": "form_category", "y": None},
    },
    {
        "id": 24,
        "level": "Advanced",
        "title": "Best batting partnerships",
        "question": "Study successful batting partnerships. For pairs of players who have batted "
                    "together (consecutive batting positions) at least 5 times, calculate their "
                    "average partnership runs, number of partnerships above 50 runs, highest "
                    "partnership, and success rate (percentage of partnerships above 50). Rank "
                    "the pairs.",
        "sql": """
-- Partnerships are derived by the same self-join as Q13. The pair is stored
-- with the smaller player_id first so (A, B) and (B, A) count as one pair.
WITH partnerships AS (
    SELECT CASE WHEN b1.player_id < b2.player_id THEN b1.player_id ELSE b2.player_id END AS player_a,
           CASE WHEN b1.player_id < b2.player_id THEN b2.player_id ELSE b1.player_id END AS player_b,
           b1.runs + b2.runs AS runs
    FROM batting_scorecard b1
    JOIN batting_scorecard b2
      ON  b2.match_id = b1.match_id
      AND b2.innings_no = b1.innings_no
      AND b2.batting_position = b1.batting_position + 1
),
pair_stats AS (
    SELECT player_a, player_b,
           COUNT(*)  AS partnerships,
           AVG(runs) AS avg_runs,
           SUM(CASE WHEN runs > 50 THEN 1 ELSE 0 END) AS fifty_plus,
           MAX(runs) AS highest
    FROM partnerships
    GROUP BY player_a, player_b
    HAVING COUNT(*) >= 5
)
SELECT RANK() OVER (ORDER BY ps.avg_runs DESC) AS pair_rank,
       pa.full_name AS batter_1,
       pb.full_name AS batter_2,
       ps.partnerships,
       ROUND(ps.avg_runs, 2) AS avg_partnership_runs,
       ps.fifty_plus        AS partnerships_over_50,
       ps.highest           AS highest_partnership,
       ROUND(100.0 * ps.fifty_plus / ps.partnerships, 1) AS success_rate_pct
FROM pair_stats ps
JOIN players pa ON pa.player_id = ps.player_a
JOIN players pb ON pb.player_id = ps.player_b
ORDER BY pair_rank
LIMIT 25;
""",
        "chart": None,
    },
    {
        "id": 25,
        "level": "Advanced",
        "title": "Quarterly career trajectory",
        "question": "Perform a time-series analysis of player performance evolution. For each "
                    "player and quarter, calculate average runs and strike rate, compare with the "
                    "previous quarter (Improving / Declining / Stable), and determine the overall "
                    "career trajectory (Career Ascending / Career Declining / Career Stable). "
                    "Only players with at least 6 quarters of data and at least 3 matches per "
                    "quarter.",
        "sql": """
-- 1. quarterly: per player per quarter (only quarters with 3+ matches).
-- 2. eligible : players with 6+ such quarters.
-- 3. trend    : LAG() fetches the previous quarter's average.
--    Improving = >10% better than last quarter, Declining = >10% worse, else Stable.
-- 4. career   : more Improving than Declining quarters -> Career Ascending, etc.
-- SQLite date parts shown; MySQL: YEAR(d), QUARTER(d); PostgreSQL: EXTRACT(QUARTER FROM d).
WITH quarterly AS (
    SELECT b.player_id,
           CAST(strftime('%Y', m.match_date) AS INTEGER) AS yr,
           (CAST(strftime('%m', m.match_date) AS INTEGER) + 2) / 3 AS qtr,
           COUNT(DISTINCT b.match_id) AS matches,
           AVG(b.runs)        AS avg_runs,
           AVG(b.strike_rate) AS avg_sr
    FROM batting_scorecard b
    JOIN matches m ON m.match_id = b.match_id
    GROUP BY b.player_id,
             CAST(strftime('%Y', m.match_date) AS INTEGER),
             (CAST(strftime('%m', m.match_date) AS INTEGER) + 2) / 3
    HAVING COUNT(DISTINCT b.match_id) >= 3
),
eligible AS (
    SELECT player_id FROM quarterly GROUP BY player_id HAVING COUNT(*) >= 6
),
trend AS (
    SELECT q.*,
           LAG(q.avg_runs) OVER (PARTITION BY q.player_id ORDER BY q.yr, q.qtr) AS prev_avg_runs,
           LAG(q.avg_sr)   OVER (PARTITION BY q.player_id ORDER BY q.yr, q.qtr) AS prev_avg_sr
    FROM quarterly q
    JOIN eligible e ON e.player_id = q.player_id
),
labelled AS (
    SELECT t.*,
           CASE WHEN t.prev_avg_runs IS NULL            THEN 'First Quarter'
                WHEN t.avg_runs > t.prev_avg_runs * 1.1 THEN 'Improving'
                WHEN t.avg_runs < t.prev_avg_runs * 0.9 THEN 'Declining'
                ELSE 'Stable' END AS quarter_trend
    FROM trend t
),
career AS (
    SELECT player_id,
           SUM(CASE WHEN quarter_trend = 'Improving' THEN 1 ELSE 0 END) AS improving_quarters,
           SUM(CASE WHEN quarter_trend = 'Declining' THEN 1 ELSE 0 END) AS declining_quarters
    FROM labelled
    GROUP BY player_id
)
SELECT p.full_name,
       l.yr || '-Q' || l.qtr       AS quarter,   -- MySQL: CONCAT(l.yr, '-Q', l.qtr)
       l.matches,
       ROUND(l.avg_runs, 2)        AS avg_runs,
       ROUND(l.avg_sr, 2)          AS avg_strike_rate,
       ROUND(l.prev_avg_runs, 2)   AS prev_quarter_avg_runs,
       l.quarter_trend,
       CASE WHEN c.improving_quarters > c.declining_quarters THEN 'Career Ascending'
            WHEN c.declining_quarters > c.improving_quarters THEN 'Career Declining'
            ELSE 'Career Stable' END AS career_trajectory
FROM labelled l
JOIN career c  ON c.player_id = l.player_id
JOIN players p ON p.player_id = l.player_id
ORDER BY p.full_name, l.yr, l.qtr;
""",
        "chart": {"type": "line", "x": "quarter", "y": "avg_runs", "color": "full_name",
                  "max_series": 5},
    },
]


def validate_readonly_sql(sql: str) -> tuple[bool, str]:
    """Check that a playground query is a single SELECT / WITH statement.

    String literals and comments are removed before checking, so a value like
    ``'Delete'`` inside quotes is fine, but ``DELETE FROM ...`` is rejected.
    (The query is additionally run in a read-only DB session.)

    Returns:
        ``(True, cleaned_sql)`` or ``(False, reason)``.
    """
    cleaned = (sql or "").strip()
    if not cleaned:
        return False, "Please enter a query."
    without_comments = re.sub(r"--[^\n]*|/\*.*?\*/", " ", cleaned, flags=re.DOTALL)
    without_strings = re.sub(r"'(?:[^']|'')*'|\"(?:[^\"]|\"\")*\"", "''", without_comments)
    body = without_strings.strip().rstrip(";").strip()
    if ";" in body:
        return False, "Only one statement is allowed (remove the extra ';')."
    first_word = body.split(None, 1)[0].upper() if body else ""
    if first_word not in ("SELECT", "WITH"):
        return False, "Only SELECT or WITH queries are allowed in the playground."
    forbidden = _FORBIDDEN_SQL.search(body)
    if forbidden:
        return False, f"The keyword '{forbidden.group(1).upper()}' is not allowed - read-only queries only."
    return True, without_comments.strip().rstrip(";")


def get_question(question_id: int) -> dict:
    """Return the question dict with the given id (raises KeyError if unknown)."""
    for question in QUESTIONS:
        if question["id"] == question_id:
            return question
    raise KeyError(f"No question with id {question_id}")


def questions_by_level(level: str = "All") -> list[dict]:
    """Return all questions, or only those of one level."""
    if level == "All":
        return list(QUESTIONS)
    return [q for q in QUESTIONS if q["level"] == level]


def default_param_values(question: dict) -> dict:
    """Return ``{param_name: default}`` for a question's adjustable parameters."""
    return {name: spec["default"] for name, spec in question.get("params", {}).items()}


def build_params(question: dict, values: dict | None = None) -> dict:
    """Turn user-facing parameter values into the SQL bind parameters.

    * ``days``  -> ``since_date`` (today minus N days) and ``today``
    * ``years`` -> ``since_date`` (today minus N years)

    Dates are passed as ISO strings, which compare correctly with DATE columns
    in SQLite, MySQL and PostgreSQL.
    """
    values = {**default_param_values(question), **(values or {})}
    today = date.today()
    params = {}
    if "days" in values:
        params["since_date"] = (today - timedelta(days=int(values["days"]))).isoformat()
        params["today"] = today.isoformat()
    if "years" in values:
        years = int(values["years"])
        try:
            since = today.replace(year=today.year - years)
        except ValueError:  # 29 February
            since = today.replace(year=today.year - years, day=28)
        params["since_date"] = since.isoformat()
    return params
