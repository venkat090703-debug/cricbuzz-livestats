"""Generate realistic SAMPLE data for the SQL practice questions.

Usage:
    python database/seed_data.py

Why this exists:
    The free RapidAPI plan cannot provide years of history (partnerships,
    quarterly trends, 3-year head-to-heads...). This script simulates
    international cricket from 2020 to today so every one of the 25 SQL
    questions returns rows.

What is real and what is not:
    * Team ids/names follow Cricbuzz team ids; venue names, cities and
      approximate capacities are real grounds.
    * PLAYERS, MATCHES, SCORES AND STATS ARE FICTIONAL. Player names are
      generated from common name parts, so no real person's record is
      misrepresented.
    * Every seeded row has ``data_source = 'seed'`` and the UI labels it.

Consistency rules:
    * Scorecards are simulated innings-by-innings: team totals, results,
      margins, toss outcomes and bowling figures all agree with each other.
    * Career stats = a simulated pre-2020 career + the totals of the 2020+
      scorecards, so scorecard runs are always <= career runs.

A fixed random seed (42) makes the output identical on every run. Re-running
the script deletes previous seed rows first (API rows are left untouched).
"""

import os
import random
import sys
from collections import defaultdict
from dataclasses import dataclass, field
from datetime import date, timedelta
from pathlib import Path

os.environ.setdefault("OPENBLAS_NUM_THREADS", "1")
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from utils.db_connection import (  # noqa: E402
    DatabaseError,
    execute,
    execute_many,
    get_table_names,
    run_query,
)

SEED = 42
rng = random.Random(SEED)
TODAY = date.today()
HISTORY_START = date(2020, 1, 10)

# Seed id ranges are far away from real Cricbuzz ids, so API data never clashes.
VENUE_ID_START = 90_001
PLAYER_ID_START = 9_000_001
SERIES_ID_START = 900_001
MATCH_ID_START = 90_000_001

# (cricbuzz team id, name, short name, strength, popularity)
TEAMS = [
    (2, "India", "IND", 1.22, 1.6),
    (4, "Australia", "AUS", 1.20, 1.5),
    (9, "England", "ENG", 1.12, 1.5),
    (3, "Pakistan", "PAK", 1.04, 1.2),
    (11, "South Africa", "SA", 1.10, 1.2),
    (13, "New Zealand", "NZ", 1.08, 1.2),
    (5, "Sri Lanka", "SL", 0.95, 1.0),
    (10, "West Indies", "WI", 0.92, 0.9),
    (6, "Bangladesh", "BAN", 0.90, 0.9),
    (96, "Afghanistan", "AFG", 0.93, 0.7),
    (27, "Ireland", "IRE", 0.80, 0.5),
    (12, "Zimbabwe", "ZIM", 0.78, 0.5),
]
TEST_NATIONS = {2, 4, 9, 3, 11, 13, 5, 10, 6}  # play most of the Tests

# (venue name, city, country, approximate capacity, home team id)
VENUES = [
    ("Narendra Modi Stadium", "Ahmedabad", "India", 132000, 2),
    ("Eden Gardens", "Kolkata", "India", 68000, 2),
    ("Wankhede Stadium", "Mumbai", "India", 33100, 2),
    ("M. Chinnaswamy Stadium", "Bengaluru", "India", 40000, 2),
    ("MA Chidambaram Stadium", "Chennai", "India", 50000, 2),
    ("Arun Jaitley Stadium", "Delhi", "India", 41800, 2),
    ("Rajiv Gandhi International Stadium", "Hyderabad", "India", 55000, 2),
    ("Melbourne Cricket Ground", "Melbourne", "Australia", 100024, 4),
    ("Sydney Cricket Ground", "Sydney", "Australia", 48000, 4),
    ("Adelaide Oval", "Adelaide", "Australia", 53500, 4),
    ("Perth Stadium", "Perth", "Australia", 60000, 4),
    ("The Gabba", "Brisbane", "Australia", 42000, 4),
    ("Bellerive Oval", "Hobart", "Australia", 20000, 4),
    ("Lord's", "London", "England", 31100, 9),
    ("The Oval", "London", "England", 27500, 9),
    ("Old Trafford", "Manchester", "England", 26000, 9),
    ("Edgbaston", "Birmingham", "England", 25000, 9),
    ("Headingley", "Leeds", "England", 18350, 9),
    ("Trent Bridge", "Nottingham", "England", 17500, 9),
    ("Gaddafi Stadium", "Lahore", "Pakistan", 27000, 3),
    ("National Stadium", "Karachi", "Pakistan", 34200, 3),
    ("Rawalpindi Cricket Stadium", "Rawalpindi", "Pakistan", 15000, 3),
    ("Multan Cricket Stadium", "Multan", "Pakistan", 35000, 3),
    ("Wanderers Stadium", "Johannesburg", "South Africa", 34000, 11),
    ("Newlands", "Cape Town", "South Africa", 25000, 11),
    ("Kingsmead", "Durban", "South Africa", 25000, 11),
    ("SuperSport Park", "Centurion", "South Africa", 22000, 11),
    ("Eden Park", "Auckland", "New Zealand", 50000, 13),
    ("Basin Reserve", "Wellington", "New Zealand", 11600, 13),
    ("Hagley Oval", "Christchurch", "New Zealand", 18000, 13),
    ("R. Premadasa Stadium", "Colombo", "Sri Lanka", 35000, 5),
    ("Galle International Stadium", "Galle", "Sri Lanka", 35000, 5),
    ("Pallekele International Cricket Stadium", "Kandy", "Sri Lanka", 35000, 5),
    ("Kensington Oval", "Bridgetown", "West Indies", 28000, 10),
    ("Queen's Park Oval", "Port of Spain", "West Indies", 25000, 10),
    ("Sabina Park", "Kingston", "West Indies", 20000, 10),
    ("Shere Bangla National Stadium", "Dhaka", "Bangladesh", 25400, 6),
    ("Zahur Ahmed Chowdhury Stadium", "Chattogram", "Bangladesh", 20000, 6),
    ("Harare Sports Club", "Harare", "Zimbabwe", 10000, 12),
    ("Queens Sports Club", "Bulawayo", "Zimbabwe", 13000, 12),
    ("Malahide Cricket Club Ground", "Dublin", "Ireland", 11500, 27),
    ("Sharjah Cricket Stadium", "Sharjah", "United Arab Emirates", 16000, 96),
    ("Dubai International Cricket Stadium", "Dubai", "United Arab Emirates", 25000, 96),
]

# Name parts used to build fictional player names per country.
NAME_PARTS = {
    2: (
        [
            "Arjun",
            "Rohan",
            "Vikram",
            "Karan",
            "Aditya",
            "Siddharth",
            "Rahul",
            "Ishan",
            "Nikhil",
            "Varun",
            "Pranav",
            "Aakash",
            "Dev",
            "Harsh",
            "Manish",
            "Tarun",
        ],
        [
            "Sharma",
            "Iyer",
            "Patel",
            "Reddy",
            "Nair",
            "Kulkarni",
            "Chauhan",
            "Menon",
            "Rathore",
            "Desai",
            "Joshi",
            "Pillai",
            "Saini",
            "Bhat",
            "Yadav",
            "Malhotra",
        ],
    ),
    4: (
        [
            "Jack",
            "Liam",
            "Mitchell",
            "Cameron",
            "Nathan",
            "Riley",
            "Lachlan",
            "Tom",
            "Josh",
            "Sam",
            "Hamish",
            "Callum",
            "Brody",
            "Ethan",
        ],
        [
            "Harris",
            "Walsh",
            "McKenzie",
            "Fraser",
            "Doyle",
            "Bennett",
            "Carter",
            "Whitfield",
            "Lyle",
            "Pearce",
            "Dawson",
            "Hughes",
            "Gibson",
            "Barrett",
        ],
    ),
    9: (
        [
            "Oliver",
            "Harry",
            "George",
            "Freddie",
            "Alfie",
            "Charlie",
            "Ben",
            "Will",
            "Ollie",
            "Joe",
            "Rory",
            "Toby",
            "Archie",
            "Max",
        ],
        [
            "Clarke",
            "Hollis",
            "Wright",
            "Ashworth",
            "Pemberton",
            "Fletcher",
            "Hayward",
            "Brookes",
            "Thornton",
            "Lambert",
            "Barker",
            "Sutton",
            "Ellis",
            "Garner",
        ],
    ),
    3: (
        [
            "Hassan",
            "Usman",
            "Bilal",
            "Fahad",
            "Imran",
            "Zain",
            "Saad",
            "Hamza",
            "Kamran",
            "Faisal",
            "Shoaib",
            "Asad",
            "Junaid",
            "Talha",
        ],
        [
            "Malik",
            "Qureshi",
            "Butt",
            "Siddiqui",
            "Akhtar",
            "Chaudhry",
            "Raza",
            "Mirza",
            "Abbasi",
            "Javed",
            "Hashmi",
            "Sheikh",
            "Iqbal",
            "Rana",
        ],
    ),
    11: (
        [
            "Thabo",
            "Pieter",
            "Johan",
            "Sipho",
            "Ruan",
            "Kagiso",
            "Dewald",
            "Lungi",
            "Wiaan",
            "Tristan",
            "Morne",
            "Heinrich",
            "Andile",
            "Kyle",
        ],
        [
            "van Wyk",
            "Botha",
            "Ndlovu",
            "du Toit",
            "Mokoena",
            "Pretorius",
            "Venter",
            "Khumalo",
            "Steyn",
            "Erasmus",
            "Nkosi",
            "Fourie",
            "Smit",
            "Jacobs",
        ],
    ),
    13: (
        [
            "Blair",
            "Finn",
            "Hamish",
            "Kane",
            "Logan",
            "Mason",
            "Ross",
            "Tane",
            "Will",
            "Corey",
            "Devon",
            "Scott",
            "Ajaz",
            "Glenn",
        ],
        [
            "Henare",
            "McLeod",
            "Thompson",
            "Ngata",
            "Sinclair",
            "Fergus",
            "Wallace",
            "Robertson",
            "Paterson",
            "Mackay",
            "Kerr",
            "Anderson",
            "Reid",
            "Hughes",
        ],
    ),
    5: (
        [
            "Kasun",
            "Dinesh",
            "Lahiru",
            "Nuwan",
            "Chamika",
            "Pathum",
            "Dhananjaya",
            "Kusal",
            "Wanindu",
            "Charith",
            "Asitha",
            "Dilshan",
            "Ramesh",
            "Sadeera",
        ],
        [
            "Perera",
            "Fernando",
            "Silva",
            "Jayasuriya",
            "Bandara",
            "Rajapaksa",
            "Mendis",
            "Herath",
            "Gunaratne",
            "Wickrama",
            "Dissanayake",
            "Kumara",
            "Samarawickrama",
            "Ranasinghe",
        ],
    ),
    10: (
        [
            "Shai",
            "Jason",
            "Nicholas",
            "Alzarri",
            "Kyle",
            "Brandon",
            "Rovman",
            "Akeal",
            "Kemar",
            "Roston",
            "Jermaine",
            "Shamarh",
            "Obed",
            "Gudakesh",
        ],
        [
            "Joseph",
            "Thomas",
            "Charles",
            "Holder",
            "Campbell",
            "Phillip",
            "Greaves",
            "Blackwood",
            "Mayers",
            "Walsh",
            "Seales",
            "Motie",
            "Brathwaite",
            "Hope",
        ],
    ),
    6: (
        [
            "Tamim",
            "Mushfiq",
            "Litton",
            "Taskin",
            "Mehidy",
            "Najmul",
            "Shoriful",
            "Afif",
            "Towhid",
            "Mahmud",
            "Nasum",
            "Ebadot",
            "Zakir",
            "Jaker",
        ],
        [
            "Hossain",
            "Rahman",
            "Islam",
            "Ahmed",
            "Hasan",
            "Chowdhury",
            "Uddin",
            "Karim",
            "Miah",
            "Sarkar",
            "Das",
            "Alam",
            "Haque",
            "Ali",
        ],
    ),
    96: (
        [
            "Rahmat",
            "Ibrahim",
            "Najib",
            "Azmat",
            "Fazal",
            "Noor",
            "Gulbadin",
            "Hashmat",
            "Ikram",
            "Karim",
            "Sediq",
            "Farid",
            "Naveen",
            "Zia",
        ],
        [
            "Zadran",
            "Shah",
            "Omarzai",
            "Farooqi",
            "Ahmad",
            "Naib",
            "Shahidi",
            "Alikhil",
            "Janat",
            "Atal",
            "Malik",
            "Safi",
            "Stanikzai",
            "Khan",
        ],
    ),
    27: (
        [
            "Paul",
            "Andrew",
            "Harry",
            "Lorcan",
            "Curtis",
            "Mark",
            "Barry",
            "George",
            "Gareth",
            "Josh",
            "Neil",
            "Fionn",
            "Conor",
            "Ross",
        ],
        [
            "Stirling",
            "Balbirnie",
            "Tector",
            "Tucker",
            "Campher",
            "Adair",
            "McCarthy",
            "Dockrell",
            "Delany",
            "Little",
            "Rock",
            "Hand",
            "Olphert",
            "Murphy",
        ],
    ),
    12: (
        [
            "Tendai",
            "Blessing",
            "Richard",
            "Wellington",
            "Sikandar",
            "Craig",
            "Tinashe",
            "Brian",
            "Clive",
            "Wessly",
            "Ryan",
            "Luke",
            "Joylord",
            "Tony",
        ],
        [
            "Chatara",
            "Muzarabani",
            "Ngarava",
            "Masakadza",
            "Raza",
            "Ervine",
            "Kamunhukamwe",
            "Bennett",
            "Madande",
            "Madhevere",
            "Burl",
            "Jongwe",
            "Gumbie",
            "Munyonga",
        ],
    ),
}

ROLE_PLAN = ["Batsman"] * 6 + ["Wicket-keeper"] * 2 + ["All-rounder"] * 3 + ["Bowler"] * 6
PACE_STYLES = [
    "Right-arm fast",
    "Right-arm fast-medium",
    "Left-arm fast-medium",
    "Right-arm medium",
]
SPIN_STYLES = ["Right-arm offbreak", "Left-arm orthodox", "Right-arm legbreak"]

FORMAT_RULES = {
    # balls per innings, run factor vs Test, base strike rate, extras range,
    # max balls per bowler, typical economy
    "T20I": {
        "balls": 120,
        "run_factor": 0.72,
        "sr": 132,
        "extras": (4, 14),
        "cap": 24,
        "econ": 8.0,
    },
    "ODI": {"balls": 300, "run_factor": 1.15, "sr": 96, "extras": (6, 20), "cap": 60, "econ": 5.4},
    "Test": {
        "balls": 900,
        "run_factor": 1.0,
        "sr": 56,
        "extras": (5, 25),
        "cap": 10_000,
        "econ": 3.3,
    },
}
MAX_SCORE = {"T20I": 125, "ODI": 210, "Test": 320}


@dataclass
class SeedPlayer:
    """A fictional player with simple skill ratings used by the simulation."""

    player_id: int
    name: str
    team_id: int
    country: str
    role: str
    dob: date
    debut: date
    bat_mean: float
    sr_factor: float
    bowl_weight: float  # how often captains give him the ball (0 = never)
    wicket_skill: float
    econ_factor: float
    batting_style: str
    bowling_style: str | None
    is_spinner: bool
    order_rank: int = 0
    stats: dict = field(default_factory=lambda: defaultdict(lambda: defaultdict(float)))


# ---------------------------------------------------------------------------
# Reference data
# ---------------------------------------------------------------------------
def build_teams() -> dict[int, dict]:
    """Return team info keyed by team id."""
    return {
        tid: {"team_id": tid, "name": name, "short": short, "strength": strength, "popularity": pop}
        for tid, name, short, strength, pop in TEAMS
    }


def build_venues() -> list[dict]:
    """Return venue rows with seed ids."""
    return [
        {
            "venue_id": VENUE_ID_START + i,
            "venue_name": name,
            "city": city,
            "country": country,
            "capacity": capacity,
            "home_team": home,
        }
        for i, (name, city, country, capacity, home) in enumerate(VENUES)
    ]


def random_date(start: date, end: date) -> date:
    """Return a random date between start and end (inclusive)."""
    return start + timedelta(days=rng.randint(0, max((end - start).days, 0)))


def build_players(teams: dict[int, dict]) -> dict[int, list[SeedPlayer]]:
    """Create 17 fictional players per team with role-appropriate skills."""
    squads: dict[int, list[SeedPlayer]] = {}
    used_names: set[str] = set()
    next_id = PLAYER_ID_START
    for team_id, team in teams.items():
        firsts, lasts = NAME_PARTS[team_id]
        squad = []
        for index, role in enumerate(ROLE_PLAN):
            while True:
                name = f"{rng.choice(firsts)} {rng.choice(lasts)}"
                if name not in used_names:
                    used_names.add(name)
                    break
            dob = random_date(date(1986, 1, 1), date(2003, 12, 31))
            debut_age_date = dob.replace(year=dob.year + 21)
            debut = max(HISTORY_START, debut_age_date + timedelta(days=rng.randint(0, 500)))

            is_spinner = rng.random() < 0.4
            style = rng.choice(SPIN_STYLES if is_spinner else PACE_STYLES)
            if role == "Batsman":
                bat_mean, sr_f = rng.uniform(30, 48), rng.uniform(0.9, 1.15)
                bowl_w, wkt, econ = (0.15, 0.35, 1.25) if rng.random() < 0.35 else (0.0, 0.0, 1.0)
                bowling_style = style if bowl_w else None
            elif role == "Wicket-keeper":
                bat_mean = rng.uniform(28, 38) if index == 6 else rng.uniform(20, 30)
                sr_f, bowl_w, wkt, econ, bowling_style = rng.uniform(0.9, 1.12), 0.0, 0.0, 1.0, None
            elif role == "All-rounder":
                bat_mean, sr_f = rng.uniform(24, 34), rng.uniform(0.95, 1.2)
                bowl_w, wkt, econ, bowling_style = (
                    0.65,
                    rng.uniform(0.7, 1.05),
                    rng.uniform(0.95, 1.12),
                    style,
                )
            else:
                bat_mean, sr_f = rng.uniform(5, 13), rng.uniform(0.7, 0.95)
                bowl_w, wkt, econ, bowling_style = (
                    1.0,
                    rng.uniform(0.9, 1.4),
                    rng.uniform(0.85, 1.08),
                    style,
                )

            squad.append(
                SeedPlayer(
                    player_id=next_id,
                    name=name,
                    team_id=team_id,
                    country=team["name"],
                    role=role,
                    dob=dob,
                    debut=debut,
                    bat_mean=bat_mean,
                    sr_factor=sr_f,
                    bowl_weight=bowl_w,
                    wicket_skill=wkt,
                    econ_factor=econ,
                    batting_style="Left-hand bat" if rng.random() < 0.3 else "Right-hand bat",
                    bowling_style=bowling_style,
                    is_spinner=is_spinner and bowl_w > 0,
                )
            )
            next_id += 1
        # Stable batting order: better batters bat higher within each role group.
        for rank, player in enumerate(sorted(squad, key=lambda p: -p.bat_mean)):
            player.order_rank = rank
        squads[team_id] = squad
    return squads


# ---------------------------------------------------------------------------
# Schedule: bilateral tours from 2020 to a little after today
# ---------------------------------------------------------------------------
def ordinal(number: int) -> str:
    """Return 1st, 2nd, 3rd, 4th..."""
    suffix = (
        "th" if 10 <= number % 100 <= 20 else {1: "st", 2: "nd", 3: "rd"}.get(number % 10, "th")
    )
    return f"{number}{suffix}"


def pick_pair(teams: dict[int, dict]) -> tuple[int, int]:
    """Pick two different teams, favouring popular match-ups."""
    ids = list(teams)
    weights = [teams[t]["popularity"] for t in ids]
    first = rng.choices(ids, weights)[0]
    others = [t for t in ids if t != first]
    second = rng.choices(others, [teams[t]["popularity"] for t in others])[0]
    return first, second


def tour_plan(home: int, away: int) -> list[str]:
    """Return the list of match formats for one tour."""
    both_test = home in TEST_NATIONS and away in TEST_NATIONS
    options = [(["T20I"] * rng.randint(3, 5), 3), (["ODI"] * 3, 3), (["ODI"] * 3 + ["T20I"] * 3, 3)]
    if both_test:
        options += [
            (["Test"] * rng.randint(2, 4), 3),
            (["Test"] * 2 + ["ODI"] * 3 + ["T20I"] * 3, 2),
        ]
    plans, weights = zip(*options)
    return list(rng.choices(plans, weights)[0])


def build_schedule(teams: dict[int, dict], venues: list[dict]) -> tuple[list[dict], list[dict]]:
    """Create series and match fixtures (without results).

    Returns:
        ``(series_rows, fixtures)``
    """
    venues_by_home = defaultdict(list)
    for venue in venues:
        venues_by_home[venue["home_team"]].append(venue)

    series_rows, fixtures = [], []
    start = HISTORY_START
    series_id, match_id = SERIES_ID_START, MATCH_ID_START
    while start <= TODAY + timedelta(days=12):
        home, away = pick_pair(teams)
        formats = tour_plan(home, away)
        host_country = "United Arab Emirates" if home == 96 else teams[home]["name"]
        season = f"{start.year}" if start.month < 9 else f"{start.year}-{str(start.year + 1)[2:]}"
        name = f"{teams[away]['name']} tour of {teams[home]['name']}, {season}"
        if home == 96:
            name = f"Afghanistan v {teams[away]['name']} in UAE, {season}"

        counters: dict[str, int] = defaultdict(int)
        day = start
        tour_fixtures = []
        for fmt in formats:
            counters[fmt] += 1
            tour_fixtures.append(
                {
                    "match_id": match_id,
                    "series_id": series_id,
                    "format": fmt,
                    "description": f"{ordinal(counters[fmt])} {fmt}",
                    "home": home,
                    "away": away,
                    "date": day,
                    "venue": rng.choice(venues_by_home[home]),
                }
            )
            match_id += 1
            day += timedelta(
                days={
                    "Test": rng.randint(7, 10),
                    "ODI": rng.randint(2, 4),
                    "T20I": rng.randint(2, 3),
                }[fmt]
            )
        kinds = set(formats)
        series_rows.append(
            {
                "series_id": series_id,
                "series_name": name,
                "host_country": host_country,
                "match_type": kinds.pop() if len(kinds) == 1 else "Mixed",
                "start_date": start,
                "end_date": tour_fixtures[-1]["date"],
                "total_matches": len(tour_fixtures),
            }
        )
        fixtures.extend(tour_fixtures)
        series_id += 1
        start += timedelta(days=rng.randint(16, 30))
    return series_rows, fixtures


# ---------------------------------------------------------------------------
# Match simulation
# ---------------------------------------------------------------------------
def pick_xi(squad: list[SeedPlayer], when: date) -> list[SeedPlayer]:
    """Choose a playing XI in batting order (5 bat, 1 keeper, 2 AR, 3 bowlers)."""
    available = [p for p in squad if p.debut <= when] or squad

    def choose(role: str, count: int, rotate: float) -> list[SeedPlayer]:
        """Take the best ``count`` players of a role, sometimes resting one."""
        pool = sorted([p for p in available if p.role == role], key=lambda p: p.order_rank)
        chosen = pool[:count]
        if len(pool) > count and rng.random() < rotate:
            chosen[rng.randrange(count)] = rng.choice(pool[count:])
        return chosen

    batters = choose("Batsman", 5, 0.25)
    keeper = choose("Wicket-keeper", 1, 0.12)
    rounders = choose("All-rounder", 2, 0.3)
    bowlers = sorted(choose("Bowler", 3, 0.45), key=lambda p: -p.wicket_skill)
    xi = sorted(batters, key=lambda p: p.order_rank) + keeper + rounders + bowlers
    if len(xi) < 11:  # not enough players of some role have debuted yet
        fillers = [p for p in available if p not in xi] or [p for p in squad if p not in xi]
        xi += fillers[: 11 - len(xi)]
    return xi[:11]


def sample_runs(player: SeedPlayer, fmt: str, factor: float) -> int:
    """Draw one innings score: ~18% cheap dismissals, else an exponential tail."""
    mean = max(player.bat_mean * FORMAT_RULES[fmt]["run_factor"] * factor, 2.0)
    if rng.random() < 0.18:
        return rng.randint(0, 9)
    tail_mean = max((mean - 0.18 * 4.5) / 0.82, 2.0)
    for _ in range(20):  # redraw implausibly large scores instead of clipping them
        runs = int(rng.expovariate(1 / tail_mean))
        if runs <= MAX_SCORE[fmt]:
            return runs
    return int(tail_mean)


def boundaries(runs: int, fmt: str) -> tuple[int, int]:
    """Split runs into a plausible number of fours and sixes."""
    six_share = {"T20I": 0.22, "ODI": 0.12, "Test": 0.05}[fmt] * rng.uniform(0.3, 1.5)
    sixes = int(runs * six_share / 6)
    fours = int((runs - sixes * 6) * rng.uniform(0.35, 0.6) / 4)
    return fours, sixes


def overs_text(balls: int) -> float:
    """Convert balls to cricket overs notation: 27 balls -> 4.3."""
    return float(f"{balls // 6}.{balls % 6}")


def simulate_innings(
    batting: list[SeedPlayer],
    bowling: list[SeedPlayer],
    fmt: str,
    bat_strength: float,
    bowl_strength: float,
    target: int | None = None,
    max_balls: int | None = None,
) -> dict:
    """Simulate one innings and return batting rows, bowling rows and totals."""
    rules = FORMAT_RULES[fmt]
    limit = max_balls or rules["balls"]
    factor = bat_strength / bowl_strength
    extras = rng.randint(*rules["extras"])
    total, balls_used, wickets = extras, 0, 0
    rows = []

    for position, player in enumerate(batting, start=1):
        if wickets >= 10 or balls_used >= limit or (target and total >= target):
            break
        runs = sample_runs(player, fmt, factor)
        strike = rules["sr"] * player.sr_factor * rng.uniform(0.75, 1.25)
        balls = max(1, round(runs * 100 / strike)) if runs else rng.randint(1, 9)
        out = True
        remaining = limit - balls_used
        if balls >= remaining:  # overs ran out while he was batting
            runs = int(runs * remaining / balls)
            balls, out = remaining, False
        if target and total + runs >= target:  # winning runs
            runs = max(target - total, 0) + rng.choice([0, 0, 0, 1, 2, 3])
            balls = min(max(1, round(runs * 100 / strike)), remaining)
            out = False
        rows.append(
            {"player": player, "position": position, "runs": runs, "balls": balls, "out": out}
        )
        total += runs
        balls_used += balls
        wickets += 1 if out else 0

    # All out: the last man (No. 11) is left "not out".
    if wickets >= 10 and len(rows) == 10 and len(batting) > 10:
        runs = rng.randint(0, 6)
        if target:
            runs = max(min(runs, target - total - 1), 0)
        balls = min(max(runs, 1), max(limit - balls_used, 0)) if runs or limit > balls_used else 0
        rows.append(
            {"player": batting[10], "position": 11, "runs": runs, "balls": balls, "out": False}
        )
        total += runs
        balls_used += balls

    bowling_rows = allocate_bowling(bowling, fmt, balls_used, total - extras + int(extras * 0.55))
    assign_dismissals(rows, bowling, bowling_rows, fmt)
    return {
        "batting": rows,
        "bowling": bowling_rows,
        "total": total,
        "wickets": wickets,
        "balls": balls_used,
    }


def allocate_bowling(
    bowling_xi: list[SeedPlayer], fmt: str, balls: int, runs_pool: int
) -> list[dict]:
    """Share the innings' overs and runs among the bowlers."""
    attack = [p for p in bowling_xi if p.bowl_weight > 0] or bowling_xi[-5:]
    cap_overs = FORMAT_RULES[fmt]["cap"] // 6
    full_overs, spare_balls = divmod(balls, 6)
    overs = {p.player_id: 0 for p in attack}
    for _ in range(full_overs):
        open_bowlers = [p for p in attack if overs[p.player_id] < cap_overs] or attack
        chosen = rng.choices(open_bowlers, [p.bowl_weight for p in open_bowlers])[0]
        overs[chosen.player_id] += 1
    bowled = [p for p in attack if overs[p.player_id] > 0]
    if spare_balls:
        last = rng.choice(bowled or attack)
        if last not in bowled:
            bowled.append(last)
    if not bowled:
        return []

    balls_by = {p.player_id: overs[p.player_id] * 6 for p in bowled}
    if spare_balls:
        balls_by[last.player_id] += spare_balls
    weights = {
        p.player_id: balls_by[p.player_id] * p.econ_factor * rng.uniform(0.8, 1.2) for p in bowled
    }
    weight_sum = sum(weights.values()) or 1
    rows, assigned = [], 0
    for index, player in enumerate(bowled):
        if index == len(bowled) - 1:
            runs = max(runs_pool - assigned, 0)
        else:
            runs = int(runs_pool * weights[player.player_id] / weight_sum)
        assigned += runs
        ball_count = balls_by[player.player_id]
        max_maidens = ball_count // 6
        maiden_rate = {"T20I": 0.03, "ODI": 0.08, "Test": 0.22}[fmt]
        maidens = min(sum(rng.random() < maiden_rate for _ in range(max_maidens)), max_maidens)
        rows.append(
            {
                "player": player,
                "balls": ball_count,
                "overs": overs_text(ball_count),
                "maidens": maidens,
                "runs": runs,
                "wickets": 0,
                "economy": round(runs * 6 / ball_count, 2) if ball_count else 0.0,
            }
        )
    return rows


def assign_dismissals(
    batting_rows: list[dict], bowling_xi: list[SeedPlayer], bowling_rows: list[dict], fmt: str
) -> None:
    """Give each dismissed batter a dismissal text and credit bowler/fielder."""
    keeper = next((p for p in bowling_xi if p.role == "Wicket-keeper"), bowling_xi[0])
    for row in batting_rows:
        if not row["out"]:
            row["dismissal"] = "not out"
            continue
        if rng.random() < 0.05 or not bowling_rows:
            fielder = rng.choice(bowling_xi)
            row["dismissal"] = f"run out ({fielder.name})"
            fielder.stats[fmt]["run_outs"] += 1
            continue
        bowler_row = rng.choices(
            bowling_rows, [r["balls"] * (r["player"].wicket_skill + 0.15) for r in bowling_rows]
        )[0]
        if bowler_row["wickets"] >= 10:
            bowler_row = min(bowling_rows, key=lambda r: r["wickets"])
        bowler = bowler_row["player"]
        bowler_row["wickets"] += 1
        kind = rng.random()
        if kind < 0.58:
            fielder = rng.choices(bowling_xi, [6 if p is keeper else 1 for p in bowling_xi])[0]
            if fielder is bowler:
                row["dismissal"] = f"c & b {bowler.name}"
            else:
                row["dismissal"] = f"c {fielder.name} b {bowler.name}"
            fielder.stats[fmt]["catches"] += 1
        elif kind < 0.78:
            row["dismissal"] = f"b {bowler.name}"
        elif kind < 0.94 or not bowler.is_spinner:
            row["dismissal"] = f"lbw b {bowler.name}"
        else:
            row["dismissal"] = f"st {keeper.name} b {bowler.name}"
            keeper.stats[fmt]["stumpings"] += 1


def simulate_match(fixture: dict, teams: dict, squads: dict) -> dict:
    """Simulate toss, innings and result for one fixture."""
    home, away, fmt = fixture["home"], fixture["away"], fixture["format"]
    toss_winner = rng.choice([home, away])
    bat_choice = {"Test": 0.7, "ODI": 0.45, "T20I": 0.4}[fmt]
    toss_decision = "bat" if rng.random() < bat_choice else "bowl"
    first = toss_winner if toss_decision == "bat" else (away if toss_winner == home else home)
    second = away if first == home else home

    strength = {t: teams[t]["strength"] * rng.uniform(0.9, 1.1) for t in (home, away)}
    strength[home] *= 1.06  # home advantage
    strength[toss_winner] *= 1.03  # small toss advantage
    xi = {t: pick_xi(squads[t], fixture["date"]) for t in (home, away)}

    innings = []
    if fmt in ("ODI", "T20I"):
        inn1 = simulate_innings(xi[first], xi[second], fmt, strength[first], strength[second])
        inn2 = simulate_innings(
            xi[second], xi[first], fmt, strength[second], strength[first], target=inn1["total"] + 1
        )
        innings = [(first, second, inn1), (second, first, inn2)]
        if inn2["total"] > inn1["total"]:
            winner, vtype, margin = second, "wickets", 10 - inn2["wickets"]
        elif inn2["total"] == inn1["total"]:
            winner, vtype, margin = None, "tie", None
        else:
            winner, vtype, margin = first, "runs", inn1["total"] - inn2["total"]
    else:
        inn1 = simulate_innings(xi[first], xi[second], fmt, strength[first], strength[second])
        inn2 = simulate_innings(xi[second], xi[first], fmt, strength[second], strength[first])
        inn3 = simulate_innings(
            xi[first],
            xi[second],
            fmt,
            strength[first],
            strength[second],
            max_balls=rng.randint(420, 720),
        )
        innings = [(first, second, inn1), (second, first, inn2), (first, second, inn3)]
        lead_needed = inn1["total"] + inn3["total"] - inn2["total"]
        if lead_needed < 0:
            winner, vtype, margin = second, "innings", -lead_needed
        else:
            inn4 = simulate_innings(
                xi[second],
                xi[first],
                fmt,
                strength[second],
                strength[first],
                target=lead_needed + 1,
                max_balls=rng.randint(480, 600),
            )
            innings.append((second, first, inn4))
            if inn4["total"] > lead_needed:
                winner, vtype, margin = second, "wickets", 10 - inn4["wickets"]
            elif inn4["wickets"] >= 10:
                if inn4["total"] == lead_needed:
                    winner, vtype, margin = None, "tie", None
                else:
                    winner, vtype, margin = first, "runs", lead_needed - inn4["total"]
            else:
                winner, vtype, margin = None, "draw", None

    return {
        "toss_winner": toss_winner,
        "toss_decision": toss_decision,
        "winner": winner,
        "victory_type": vtype,
        "margin": margin,
        "innings": innings,
        "xi": xi,
    }


# ---------------------------------------------------------------------------
# Career statistics
# ---------------------------------------------------------------------------
def record_innings(
    match_id: int,
    fmt: str,
    innings_no: int,
    bat_team: int,
    bowl_team: int,
    innings: dict,
    batting_rows: list,
    bowling_rows: list,
) -> None:
    """Store scorecard rows for the DB and add them to each player's totals."""
    for row in innings["batting"]:
        player, runs, balls = row["player"], row["runs"], row["balls"]
        fours, sixes = boundaries(runs, fmt)
        stats = player.stats[fmt]
        stats["innings"] += 1
        stats["runs"] += runs
        stats["balls_faced"] += balls
        stats["fours"] += fours
        stats["sixes"] += sixes
        stats["not_outs"] += 0 if row["out"] else 1
        stats["hundreds"] += 1 if runs >= 100 else 0
        stats["fifties"] += 1 if 50 <= runs < 100 else 0
        stats["highest"] = max(stats["highest"], runs)
        batting_rows.append(
            {
                "match_id": match_id,
                "innings_no": innings_no,
                "player_id": player.player_id,
                "team_id": bat_team,
                "batting_position": row["position"],
                "runs": runs,
                "balls_faced": balls,
                "fours": fours,
                "sixes": sixes,
                "strike_rate": round(runs * 100 / balls, 2) if balls else 0.0,
                "dismissal": row["dismissal"],
                "data_source": "seed",
            }
        )
    for row in innings["bowling"]:
        player = row["player"]
        stats = player.stats[fmt]
        stats["balls_bowled"] += row["balls"]
        stats["runs_conceded"] += row["runs"]
        stats["wickets"] += row["wickets"]
        stats["five_wickets"] += 1 if row["wickets"] >= 5 else 0
        best = (row["wickets"], -row["runs"])
        if best > (stats["best_w"], -stats.get("best_r", 10_000)):
            stats["best_w"], stats["best_r"] = row["wickets"], row["runs"]
        bowling_rows.append(
            {
                "match_id": match_id,
                "innings_no": innings_no,
                "player_id": player.player_id,
                "team_id": bowl_team,
                "overs": row["overs"],
                "maidens": row["maidens"],
                "runs_conceded": row["runs"],
                "wickets": row["wickets"],
                "economy": row["economy"],
                "data_source": "seed",
            }
        )


def add_pre2020_career(player: SeedPlayer) -> None:
    """Simulate a player's international career before 2020 (not in scorecards)."""
    seasons = max(0, 2020 - (player.dob.year + 21))
    if not seasons:
        return
    core = player.order_rank < 11
    per_season = {"Test": 5, "ODI": 11, "T20I": 6}
    for fmt, rate in per_season.items():
        matches = int(seasons * rate * (0.75 if core else 0.35) * rng.uniform(0.6, 1.1))
        if fmt == "Test" and player.team_id not in TEST_NATIONS:
            matches //= 4
        if not matches:
            continue
        stats = player.stats[fmt]
        stats["matches"] += matches
        innings_per_match = 1.75 if fmt == "Test" else 1.0
        bat_prob = 1.0 if player.role != "Bowler" else 0.6
        for _ in range(int(matches * innings_per_match * bat_prob)):
            runs = sample_runs(player, fmt, 1.0)
            strike = FORMAT_RULES[fmt]["sr"] * player.sr_factor * rng.uniform(0.75, 1.25)
            balls = max(1, round(runs * 100 / strike))
            fours, sixes = boundaries(runs, fmt)
            not_out = rng.random() < (0.25 if player.role == "Bowler" else 0.1)
            stats["innings"] += 1
            stats["runs"] += runs
            stats["balls_faced"] += balls
            stats["fours"] += fours
            stats["sixes"] += sixes
            stats["not_outs"] += 1 if not_out else 0
            stats["hundreds"] += 1 if runs >= 100 else 0
            stats["fifties"] += 1 if 50 <= runs < 100 else 0
            stats["highest"] = max(stats["highest"], runs)
        if player.bowl_weight > 0:
            econ = FORMAT_RULES[fmt]["econ"] * player.econ_factor
            balls_per_match = {"Test": 150, "ODI": 48, "T20I": 21}[fmt] * min(
                player.bowl_weight + 0.2, 1
            )
            for _ in range(matches):
                balls = int(balls_per_match * rng.uniform(0.5, 1.3))
                runs = int(balls / 6 * econ * rng.uniform(0.7, 1.3))
                expected = balls / {"Test": 60, "ODI": 36, "T20I": 20}[fmt] * player.wicket_skill
                wickets = min(sum(rng.random() < expected / 6 for _ in range(6)), 10)
                stats["balls_bowled"] += balls
                stats["runs_conceded"] += runs
                stats["wickets"] += wickets
                stats["five_wickets"] += 1 if wickets >= 5 else 0
                if (wickets, -runs) > (stats["best_w"], -stats.get("best_r", 10_000)):
                    stats["best_w"], stats["best_r"] = wickets, runs
        fielding = {"Wicket-keeper": 1.6}.get(player.role, 0.35)
        stats["catches"] += int(matches * fielding * rng.uniform(0.7, 1.2))
        stats["stumpings"] += (
            int(matches * 0.15 * rng.uniform(0.5, 1.5)) if player.role == "Wicket-keeper" else 0
        )
        stats["run_outs"] += int(matches * 0.05 * rng.uniform(0.3, 1.5))


def career_rows(players: list[SeedPlayer]) -> list[dict]:
    """Convert accumulated stats into player_career_stats rows."""
    rows = []
    for player in players:
        for fmt in ("Test", "ODI", "T20I"):
            stats = player.stats.get(fmt)
            if not stats or not stats.get("matches"):
                continue
            innings, not_outs, runs = (
                int(stats["innings"]),
                int(stats["not_outs"]),
                int(stats["runs"]),
            )
            dismissals = innings - not_outs
            wickets = int(stats["wickets"])
            balls_bowled = stats["balls_bowled"]
            rows.append(
                {
                    "player_id": player.player_id,
                    "format": fmt,
                    "matches": int(stats["matches"]),
                    "innings": innings,
                    "not_outs": not_outs,
                    "runs": runs,
                    "batting_average": round(runs / dismissals, 2) if dismissals else None,
                    "strike_rate": round(runs * 100 / stats["balls_faced"], 2)
                    if stats["balls_faced"]
                    else None,
                    "hundreds": int(stats["hundreds"]),
                    "fifties": int(stats["fifties"]),
                    "highest_score": int(stats["highest"]) if innings else None,
                    "fours": int(stats["fours"]),
                    "sixes": int(stats["sixes"]),
                    "wickets": wickets,
                    "bowling_average": round(stats["runs_conceded"] / wickets, 2)
                    if wickets
                    else None,
                    "economy": round(stats["runs_conceded"] * 6 / balls_bowled, 2)
                    if balls_bowled
                    else None,
                    "best_bowling": f"{int(stats['best_w'])}/{int(stats['best_r'])}"
                    if balls_bowled
                    else None,
                    "five_wicket_hauls": int(stats["five_wickets"]),
                    "catches": int(stats["catches"]),
                    "stumpings": int(stats["stumpings"]),
                    "run_outs": int(stats["run_outs"]),
                    "data_source": "seed",
                }
            )
    return rows


# ---------------------------------------------------------------------------
# Database writing
# ---------------------------------------------------------------------------
def clear_previous_seed() -> None:
    """Delete earlier seed rows (children first, so foreign keys stay valid)."""
    for table in (
        "player_career_stats",
        "bowling_scorecard",
        "batting_scorecard",
        "matches",
        "series",
        "players",
        "venues",
    ):
        execute(f"DELETE FROM {table} WHERE data_source = 'seed'")


def insert_rows(table: str, rows: list[dict]) -> int:
    """Bulk insert rows into a table (column names come from this script)."""
    if not rows:
        return 0
    columns = list(rows[0])
    sql = (
        f"INSERT INTO {table} ({', '.join(columns)}) VALUES ({', '.join(':' + c for c in columns)})"
    )
    return execute_many(sql, rows)


def main() -> int:
    """Generate the sample data and write it to the database."""
    try:
        if "matches" not in get_table_names():
            print("[ERROR] Tables not found. Run `python scripts/init_db.py` first.")
            return 1
        print("Removing previous seed rows ...")
        clear_previous_seed()
    except DatabaseError as exc:
        print(f"[ERROR] {exc}")
        return 1

    teams = build_teams()
    venues = build_venues()
    squads = build_players(teams)
    all_players = [p for squad in squads.values() for p in squad]
    for player in all_players:
        add_pre2020_career(player)
    series_rows, fixtures = build_schedule(teams, venues)

    match_rows, batting_rows, bowling_rows = [], [], []
    for fixture in fixtures:
        base = {
            "match_id": fixture["match_id"],
            "series_id": fixture["series_id"],
            "match_description": f"{fixture['description']}, {teams[fixture['away']]['name']} "
            f"tour of {teams[fixture['home']]['name']}",
            "match_format": fixture["format"],
            "team1_id": fixture["home"],
            "team2_id": fixture["away"],
            "venue_id": fixture["venue"]["venue_id"],
            "match_date": fixture["date"],
            "data_source": "seed",
        }
        if fixture["date"] >= TODAY:
            match_rows.append(
                {
                    **base,
                    "status": "Upcoming",
                    "toss_winner_id": None,
                    "toss_decision": None,
                    "winner_id": None,
                    "victory_margin": None,
                    "victory_type": None,
                }
            )
            continue
        result = simulate_match(fixture, teams, squads)
        for team_xi in result["xi"].values():
            for player in team_xi:
                player.stats[fixture["format"]]["matches"] += 1
        for number, (bat_team, bowl_team, innings) in enumerate(result["innings"], start=1):
            record_innings(
                fixture["match_id"],
                fixture["format"],
                number,
                bat_team,
                bowl_team,
                innings,
                batting_rows,
                bowling_rows,
            )
        match_rows.append(
            {
                **base,
                "status": "Completed",
                "toss_winner_id": result["toss_winner"],
                "toss_decision": result["toss_decision"],
                "winner_id": result["winner"],
                "victory_margin": result["margin"],
                "victory_type": result["victory_type"],
            }
        )

    try:
        existing_teams = set(run_query("SELECT team_id FROM teams")["team_id"].tolist())
        team_rows = [
            {
                "team_id": t["team_id"],
                "team_name": t["name"],
                "short_name": t["short"],
                "country": t["name"],
                "team_type": "international",
                "data_source": "seed",
            }
            for t in teams.values()
            if t["team_id"] not in existing_teams
        ]
        counts = {
            "teams": insert_rows("teams", team_rows),
            "venues": insert_rows(
                "venues",
                [
                    {k: v for k, v in venue.items() if k != "home_team"} | {"data_source": "seed"}
                    for venue in venues
                ],
            ),
            "players": insert_rows(
                "players",
                [
                    {
                        "player_id": p.player_id,
                        "full_name": p.name,
                        "country": p.country,
                        "team_id": p.team_id,
                        "playing_role": p.role,
                        "batting_style": p.batting_style,
                        "bowling_style": p.bowling_style,
                        "date_of_birth": p.dob,
                        "data_source": "seed",
                    }
                    for p in all_players
                ],
            ),
            "series": insert_rows("series", [{**s, "data_source": "seed"} for s in series_rows]),
            "matches": insert_rows("matches", match_rows),
            "batting_scorecard": insert_rows("batting_scorecard", batting_rows),
            "bowling_scorecard": insert_rows("bowling_scorecard", bowling_rows),
            "player_career_stats": insert_rows("player_career_stats", career_rows(all_players)),
        }
        from utils.etl import merge_all_seed_venue_duplicates

        merged = merge_all_seed_venue_duplicates()  # real API venues win over seed copies
    except DatabaseError as exc:
        print(f"[ERROR] {exc}")
        return 1

    if merged:
        print(f"Merged {merged} seed venue(s) into the real API venue with the same name.")
    print("\nSeed data inserted (data_source = 'seed'):")
    for table, count in counts.items():
        print(f"  {table:<22} {count:>6} rows")
    completed = sum(1 for m in match_rows if m["status"] == "Completed")
    print(
        f"\nMatches: {completed} completed, {len(match_rows) - completed} upcoming "
        f"({HISTORY_START} to {max(m['match_date'] for m in match_rows)})"
    )
    return 0


if __name__ == "__main__":
    sys.exit(main())
