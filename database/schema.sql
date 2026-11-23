-- ==========================================================================
-- Cricbuzz LiveStats - database schema
--
-- Portable across SQLite, MySQL and PostgreSQL: only INTEGER, VARCHAR, REAL
-- and DATE column types are used.
--
-- AUTO_INCREMENT_PK is a placeholder that scripts/init_db.py replaces with
-- the right auto-increment primary key for your database:
--   SQLite     -> INTEGER PRIMARY KEY AUTOINCREMENT
--   MySQL      -> INTEGER PRIMARY KEY AUTO_INCREMENT
--   PostgreSQL -> SERIAL PRIMARY KEY
-- (MySQL also has "IF NOT EXISTS" removed from CREATE INDEX automatically.)
--
-- data_source on every table records where a row came from:
--   'api'    = loaded from the Cricbuzz RapidAPI
--   'seed'   = generated sample data (database/seed_data.py)
--   'manual' = created through the CRUD page
-- ==========================================================================

CREATE TABLE IF NOT EXISTS teams (
    team_id      INTEGER      PRIMARY KEY,
    team_name    VARCHAR(100) NOT NULL,
    short_name   VARCHAR(20),
    country      VARCHAR(100),
    team_type    VARCHAR(20)  NOT NULL DEFAULT 'international'
                 CHECK (team_type IN ('international', 'league')),
    data_source  VARCHAR(10)  NOT NULL DEFAULT 'api'
                 CHECK (data_source IN ('api', 'seed', 'manual'))
);

CREATE TABLE IF NOT EXISTS venues (
    venue_id     INTEGER      PRIMARY KEY,
    venue_name   VARCHAR(150) NOT NULL,
    city         VARCHAR(100),
    country      VARCHAR(100),
    capacity     INTEGER      CHECK (capacity IS NULL OR capacity >= 0),
    data_source  VARCHAR(10)  NOT NULL DEFAULT 'api'
                 CHECK (data_source IN ('api', 'seed', 'manual'))
);

CREATE TABLE IF NOT EXISTS players (
    player_id     INTEGER      PRIMARY KEY,
    full_name     VARCHAR(150) NOT NULL,
    country       VARCHAR(100),
    team_id       INTEGER      REFERENCES teams (team_id),
    playing_role  VARCHAR(20)
                  CHECK (playing_role IS NULL OR playing_role IN
                         ('Batsman', 'Bowler', 'All-rounder', 'Wicket-keeper')),
    batting_style VARCHAR(50),
    bowling_style VARCHAR(80),
    date_of_birth DATE,
    data_source   VARCHAR(10)  NOT NULL DEFAULT 'api'
                  CHECK (data_source IN ('api', 'seed', 'manual'))
);

CREATE TABLE IF NOT EXISTS series (
    series_id     INTEGER      PRIMARY KEY,
    series_name   VARCHAR(200) NOT NULL,
    host_country  VARCHAR(100),
    match_type    VARCHAR(10)
                  CHECK (match_type IS NULL OR match_type IN ('Test', 'ODI', 'T20I', 'Mixed')),
    start_date    DATE,
    end_date      DATE,
    total_matches INTEGER      CHECK (total_matches IS NULL OR total_matches >= 0),
    data_source   VARCHAR(10)  NOT NULL DEFAULT 'api'
                  CHECK (data_source IN ('api', 'seed', 'manual'))
);

CREATE TABLE IF NOT EXISTS matches (
    match_id          INTEGER      PRIMARY KEY,
    series_id         INTEGER      REFERENCES series (series_id),
    match_description VARCHAR(200),
    match_format      VARCHAR(10)  NOT NULL
                      CHECK (match_format IN ('Test', 'ODI', 'T20I')),
    team1_id          INTEGER      NOT NULL REFERENCES teams (team_id),
    team2_id          INTEGER      NOT NULL REFERENCES teams (team_id),
    venue_id          INTEGER      REFERENCES venues (venue_id),
    match_date        DATE         NOT NULL,
    status            VARCHAR(20)  NOT NULL DEFAULT 'Completed'
                      CHECK (status IN ('Upcoming', 'Live', 'Completed')),
    toss_winner_id    INTEGER      REFERENCES teams (team_id),
    toss_decision     VARCHAR(10)
                      CHECK (toss_decision IS NULL OR toss_decision IN ('bat', 'bowl')),
    winner_id         INTEGER      REFERENCES teams (team_id),
    victory_margin    INTEGER      CHECK (victory_margin IS NULL OR victory_margin >= 0),
    victory_type      VARCHAR(20)
                      CHECK (victory_type IS NULL OR victory_type IN
                             ('runs', 'wickets', 'innings', 'tie', 'draw', 'no result')),
    data_source       VARCHAR(10)  NOT NULL DEFAULT 'api'
                      CHECK (data_source IN ('api', 'seed', 'manual')),
    CHECK (team1_id <> team2_id)
);

CREATE TABLE IF NOT EXISTS batting_scorecard (
    id               AUTO_INCREMENT_PK,
    match_id         INTEGER      NOT NULL REFERENCES matches (match_id),
    innings_no       INTEGER      NOT NULL CHECK (innings_no BETWEEN 1 AND 4),
    player_id        INTEGER      NOT NULL REFERENCES players (player_id),
    team_id          INTEGER      REFERENCES teams (team_id),
    batting_position INTEGER      CHECK (batting_position IS NULL OR batting_position BETWEEN 1 AND 11),
    runs             INTEGER      NOT NULL DEFAULT 0 CHECK (runs >= 0),
    balls_faced      INTEGER      NOT NULL DEFAULT 0 CHECK (balls_faced >= 0),
    fours            INTEGER      NOT NULL DEFAULT 0 CHECK (fours >= 0),
    sixes            INTEGER      NOT NULL DEFAULT 0 CHECK (sixes >= 0),
    strike_rate      REAL         CHECK (strike_rate IS NULL OR strike_rate >= 0),
    dismissal        VARCHAR(200),
    data_source      VARCHAR(10)  NOT NULL DEFAULT 'api'
                     CHECK (data_source IN ('api', 'seed', 'manual')),
    UNIQUE (match_id, innings_no, player_id)
);

CREATE TABLE IF NOT EXISTS bowling_scorecard (
    id             AUTO_INCREMENT_PK,
    match_id       INTEGER      NOT NULL REFERENCES matches (match_id),
    innings_no     INTEGER      NOT NULL CHECK (innings_no BETWEEN 1 AND 4),
    player_id      INTEGER      NOT NULL REFERENCES players (player_id),
    team_id        INTEGER      REFERENCES teams (team_id),
    overs          REAL         NOT NULL DEFAULT 0 CHECK (overs >= 0),
    maidens        INTEGER      NOT NULL DEFAULT 0 CHECK (maidens >= 0),
    runs_conceded  INTEGER      NOT NULL DEFAULT 0 CHECK (runs_conceded >= 0),
    wickets        INTEGER      NOT NULL DEFAULT 0 CHECK (wickets BETWEEN 0 AND 10),
    economy        REAL         CHECK (economy IS NULL OR economy >= 0),
    data_source    VARCHAR(10)  NOT NULL DEFAULT 'api'
                   CHECK (data_source IN ('api', 'seed', 'manual')),
    UNIQUE (match_id, innings_no, player_id)
);

CREATE TABLE IF NOT EXISTS player_career_stats (
    id                AUTO_INCREMENT_PK,
    player_id         INTEGER      NOT NULL REFERENCES players (player_id),
    format            VARCHAR(10)  NOT NULL CHECK (format IN ('Test', 'ODI', 'T20I')),
    matches           INTEGER      NOT NULL DEFAULT 0 CHECK (matches >= 0),
    innings           INTEGER      NOT NULL DEFAULT 0 CHECK (innings >= 0),
    not_outs          INTEGER      NOT NULL DEFAULT 0 CHECK (not_outs >= 0),
    runs              INTEGER      NOT NULL DEFAULT 0 CHECK (runs >= 0),
    batting_average   REAL         CHECK (batting_average IS NULL OR batting_average >= 0),
    strike_rate       REAL         CHECK (strike_rate IS NULL OR strike_rate >= 0),
    hundreds          INTEGER      NOT NULL DEFAULT 0 CHECK (hundreds >= 0),
    fifties           INTEGER      NOT NULL DEFAULT 0 CHECK (fifties >= 0),
    highest_score     INTEGER      CHECK (highest_score IS NULL OR highest_score >= 0),
    fours             INTEGER      NOT NULL DEFAULT 0 CHECK (fours >= 0),
    sixes             INTEGER      NOT NULL DEFAULT 0 CHECK (sixes >= 0),
    wickets           INTEGER      NOT NULL DEFAULT 0 CHECK (wickets >= 0),
    bowling_average   REAL         CHECK (bowling_average IS NULL OR bowling_average >= 0),
    economy           REAL         CHECK (economy IS NULL OR economy >= 0),
    best_bowling      VARCHAR(20),
    five_wicket_hauls INTEGER      NOT NULL DEFAULT 0 CHECK (five_wicket_hauls >= 0),
    catches           INTEGER      NOT NULL DEFAULT 0 CHECK (catches >= 0),
    stumpings         INTEGER      NOT NULL DEFAULT 0 CHECK (stumpings >= 0),
    run_outs          INTEGER      NOT NULL DEFAULT 0 CHECK (run_outs >= 0),
    data_source       VARCHAR(10)  NOT NULL DEFAULT 'api'
                      CHECK (data_source IN ('api', 'seed', 'manual')),
    UNIQUE (player_id, format)
);

-- Player groups that get preference in the app (see utils/player_groups.py):
--   'legend'       = legend of any team (1st preference)
--   'india_wc2011' = India's 2011 ODI World Cup squad (2nd preference)
--   'india_wc2023' = India's 2023 ODI World Cup squad (2nd preference)
CREATE TABLE IF NOT EXISTS player_tags (
    player_id    INTEGER      NOT NULL REFERENCES players (player_id),
    tag          VARCHAR(20)  NOT NULL
                 CHECK (tag IN ('legend', 'india_wc2011', 'india_wc2023')),
    PRIMARY KEY (player_id, tag)
);

-- --------------------------------------------------------------------------
-- Indexes on frequently filtered / joined columns
-- --------------------------------------------------------------------------
CREATE INDEX IF NOT EXISTS idx_players_country      ON players (country);
CREATE INDEX IF NOT EXISTS idx_players_role         ON players (playing_role);
CREATE INDEX IF NOT EXISTS idx_players_team         ON players (team_id);
CREATE INDEX IF NOT EXISTS idx_matches_date         ON matches (match_date);
CREATE INDEX IF NOT EXISTS idx_matches_winner       ON matches (winner_id);
CREATE INDEX IF NOT EXISTS idx_matches_format       ON matches (match_format);
CREATE INDEX IF NOT EXISTS idx_matches_venue        ON matches (venue_id);
CREATE INDEX IF NOT EXISTS idx_matches_series       ON matches (series_id);
CREATE INDEX IF NOT EXISTS idx_batting_player_match ON batting_scorecard (player_id, match_id);
CREATE INDEX IF NOT EXISTS idx_batting_match_inn    ON batting_scorecard (match_id, innings_no, batting_position);
CREATE INDEX IF NOT EXISTS idx_bowling_player_match ON bowling_scorecard (player_id, match_id);
CREATE INDEX IF NOT EXISTS idx_career_player_format ON player_career_stats (player_id, format);
CREATE INDEX IF NOT EXISTS idx_series_start         ON series (start_date);
