"""Fake Cricbuzz API responses used by the tests.

They cover both JSON styles the API has used: nested camelCase
(``scoreCard`` / ``batTeamDetails``) and flat lowercase (``scorecard`` /
``batteamname``), plus fields that the API leaves out when they are 0.
"""

MS = "1763280000000"  # 2025-11-16 in epoch milliseconds

# --------------------------------------------------------------------------
# Data used by the ETL loader test (scripts/load_from_api.py)
# --------------------------------------------------------------------------
RECENT = {
    "typeMatches": [
        {
            "matchType": "International",
            "seriesMatches": [
                {
                    "seriesAdWrapper": {
                        "seriesId": 7777,
                        "seriesName": "Test tour 2025",
                        "matches": [
                            {
                                "matchInfo": {
                                    "matchId": 111,
                                    "seriesId": 7777,
                                    "seriesName": "Test tour 2025",
                                    "matchDesc": "1st ODI",
                                    "matchFormat": "ODI",
                                    "startDate": MS,
                                    "state": "Complete",
                                    "status": "India won by 7 wkts",
                                    "team1": {"teamId": 2, "teamName": "India", "teamSName": "IND"},
                                    "team2": {
                                        "teamId": 4,
                                        "teamName": "Australia",
                                        "teamSName": "AUS",
                                    },
                                    "venueInfo": {
                                        "id": 31,
                                        "ground": "Fixture Test Stadium",
                                        "city": "Mumbai",
                                    },
                                },
                                "matchScore": {
                                    "team1Score": {
                                        "inngs1": {"runs": 251, "wickets": 3, "overs": 45.2}
                                    },
                                    "team2Score": {
                                        "inngs1": {"runs": 250, "wickets": 10, "overs": 49.5}
                                    },
                                },
                            },
                            {
                                "matchInfo": {
                                    "matchId": 222,
                                    "matchDesc": "2nd ODI",
                                    "matchFormat": "ODI",
                                    "startDate": MS,
                                    "state": "Complete",
                                    "status": "Australia won by 12 runs",
                                    "team1": {"teamId": 2, "teamName": "India", "teamSName": "IND"},
                                    "team2": {
                                        "teamId": 4,
                                        "teamName": "Australia",
                                        "teamSName": "AUS",
                                    },
                                    "venueInfo": {
                                        "id": 31,
                                        "ground": "Fixture Test Stadium",
                                        "city": "Mumbai",
                                    },
                                }
                            },
                        ],
                    }
                },
                {"adDetail": {"name": "ad"}},
            ],
        },
        {"matchType": "League", "seriesMatches": []},
    ]
}

INFO_NESTED = {
    "matchInfo": {
        "matchId": 111,
        "matchDescription": "1st ODI",
        "matchFormat": "ODI",
        "tossResults": {"tossWinnerId": 4, "tossWinnerName": "Australia", "decision": "Batting"},
        "result": {
            "winningTeam": "India",
            "winningteamId": 2,
            "winningMargin": 7,
            "winByRuns": False,
        },
        "team1": {"id": 2, "name": "India", "shortName": "IND"},
        "team2": {"id": 4, "name": "Australia", "shortName": "AUS"},
        "status": "India won by 7 wkts",
    },
    "venueInfo": {"ground": "Fixture Test Stadium", "city": "Mumbai", "capacity": "33,108"},
}

INFO_FLAT = {
    "matchid": 222,
    "matchdesc": "2nd ODI",
    "matchformat": "ODI",
    "status": "Australia won by 12 runs",
    "tossstatus": "India opt to bowl",
    "team1": {"teamid": 2, "teamname": "India", "teamsname": "IND"},
    "team2": {"teamid": 4, "teamname": "Australia", "teamsname": "AUS"},
}

SCORECARD_FLAT = {
    "scorecard": [
        {
            "inningsid": 1,
            "batteamname": "Australia",
            "batteamsname": "AUS",
            "score": 250,
            "wickets": 10,
            "overs": 49.5,
            "batsman": [
                {
                    "id": 501,
                    "name": "Aus Opener",
                    "runs": 120,
                    "balls": 110,
                    "fours": 10,
                    "sixes": 2,
                    "strkrate": "109.09",
                    "outdec": "c X b Y",
                },
                {
                    "id": 502,
                    "name": "Aus Two",
                    "runs": 30,
                    "balls": 40,
                    "fours": 3,
                    "outdec": "b Z",
                },
                {"id": 503, "name": "Did Not Bat"},
            ],
            "bowler": [
                {
                    "id": 601,
                    "name": "Ind Pacer",
                    "overs": 10,
                    "maidens": 1,
                    "wickets": 3,
                    "runs": 45,
                    "economy": "4.5",
                }
            ],
            "fow": {"fow": [{"batsmanname": "Aus Two", "overnbr": 12.3, "runs": 70}]},
            "extras": {"total": 12, "wides": 8},
        }
    ]
}

SCORECARD_NESTED = {
    "scoreCard": [
        {
            "inningsId": 1,
            "batTeamDetails": {
                "batTeamId": 2,
                "batTeamName": "India",
                "batTeamShortName": "IND",
                "batsmenData": {
                    "bat_1": {
                        "batId": 601,
                        "batName": "Ind Pacer",
                        "runs": 15,
                        "balls": 9,
                        "strikeRate": 166.67,
                        "outDesc": "not out",
                    }
                },
            },
            "bowlTeamDetails": {
                "bowlTeamId": 4,
                "bowlersData": {
                    "bowl_1": {
                        "bowlerId": 501,
                        "bowlName": "Aus Opener",
                        "overs": 2.4,
                        "runs": 20,
                        "wickets": 1,
                    }
                },
            },
            "scoreDetails": {"runs": 238, "wickets": 10, "overs": 48.1},
        }
    ]
}

SQUAD = {
    "player": [
        {"name": "BATSMEN"},
        {"id": 501, "name": "Aus Opener", "battingStyle": "Right-hand bat"},
        {"name": "BOWLER"},
        {"id": 701, "name": "Aus Spinner", "bowlingStyle": "Right-arm offbreak"},
    ]
}

PROFILE = {
    "id": 501,
    "name": "Aus Opener",
    "role": "Batsman",
    "bat": "Right Handed Bat",
    "intlTeam": "Australia",
    "DoB": "December 12, 1990 (34 years)",
}

CAREER_BATTING = {
    "headers": ["ROWHEADER", "Test", "ODI", "T20", "IPL"],
    "values": [
        {"values": ["Matches", "10", "50", "20", "5"]},
        {"values": ["Innings", "18", "48", "19", "5"]},
        {"values": ["Runs", "700", "2000", "500", "100"]},
        {"values": ["Highest", "150*", "130", "80", "40"]},
        {"values": ["Average", "41.2", "45.5", "30.1", "20"]},
        {"values": ["SR", "55", "90.1", "135", "120"]},
        {"values": ["Not Out", "1", "4", "2", "0"]},
        {"values": ["100s", "2", "5", "0", "0"]},
        {"values": ["50s", "3", "12", "3", "1"]},
        {"values": ["Sixes", "4", "30", "20", "3"]},
    ],
}

CAREER_BOWLING = {
    "headers": ["ROWHEADER", "Test", "ODI", "T20"],
    "values": [
        {"values": ["Matches", "10", "50", "20"]},
        {"values": ["Wickets", "0", "2", "0"]},
        {"values": ["Avg", "-", "60.5", "-"]},
        {"values": ["Eco", "-", "6.1", "-"]},
        {"values": ["BBI", "-/-", "1/20", "-/-"]},
    ],
}

SERIES = {
    "seriesMapProto": [
        {
            "date": "NOV 2025",
            "series": [
                {"id": 7777, "name": "Australia tour of India, 2025", "startDt": MS, "endDt": MS}
            ],
        }
    ]
}

VENUE = {
    "ground": "Fixture Test Stadium",
    "city": "Mumbai",
    "country": "India",
    "capacity": "33,108",
}

LOADER_FIXTURES = {
    "/series/v1/international": SERIES,
    "/matches/v1/recent": RECENT,
    "/mcenter/v1/111": INFO_NESTED,
    "/mcenter/v1/222": INFO_FLAT,
    "/mcenter/v1/111/scard": SCORECARD_FLAT,
    # 222 only has the alternate /hscard path cached: exercises the fallback.
    "/mcenter/v1/222/hscard": SCORECARD_NESTED,
    "/venues/v1/31": VENUE,
    "/teams/v1/4/players": SQUAD,
    "/stats/v1/player/501": PROFILE,
    "/stats/v1/player/501/batting": CAREER_BATTING,
    "/stats/v1/player/501/bowling": CAREER_BOWLING,
}

# --------------------------------------------------------------------------
# Data used by the Live Matches page test
# --------------------------------------------------------------------------
LIVE = {
    "typeMatches": [
        {
            "matchType": "International",
            "seriesMatches": [
                {
                    "seriesAdWrapper": {
                        "seriesId": 1,
                        "seriesName": "Australia tour of India",
                        "matches": [
                            {
                                "matchInfo": {
                                    "matchId": 9001,
                                    "matchDesc": "2nd T20I",
                                    "matchFormat": "T20",
                                    "startDate": MS,
                                    "state": "In Progress",
                                    "status": "India need 45 runs in 30 balls",
                                    "team1": {"teamId": 2, "teamName": "India", "teamSName": "IND"},
                                    "team2": {
                                        "teamId": 4,
                                        "teamName": "Australia",
                                        "teamSName": "AUS",
                                    },
                                    "venueInfo": {
                                        "id": 5,
                                        "ground": "Eden Gardens",
                                        "city": "Kolkata",
                                    },
                                },
                                "matchScore": {
                                    "team1Score": {
                                        "inngs1": {"runs": 140, "wickets": 3, "overs": 15}
                                    },
                                    "team2Score": {
                                        "inngs1": {"runs": 184, "wickets": 6, "overs": 20}
                                    },
                                },
                            }
                        ],
                    }
                }
            ],
        },
        {
            "matchType": "League",
            "seriesMatches": [
                {
                    "seriesAdWrapper": {
                        "seriesName": "Big Bash",
                        "matches": [
                            {
                                "matchInfo": {
                                    "matchId": 9002,
                                    "matchDesc": "Match 3",
                                    "matchFormat": "T20",
                                    "state": "Innings Break",
                                    "status": "Innings break",
                                    "team1": {"teamId": 100, "teamName": "Sydney Sixers"},
                                    "team2": {"teamId": 101, "teamName": "Perth Scorchers"},
                                }
                            }
                        ],
                    }
                }
            ],
        },
    ]
}

LIVE_RECENT = {
    "typeMatches": [
        {
            "matchType": "International",
            "seriesMatches": [
                {
                    "seriesAdWrapper": {
                        "seriesName": "England tour of NZ",
                        "matches": [
                            {
                                "matchInfo": {
                                    "matchId": 9003,
                                    "matchDesc": "1st Test",
                                    "matchFormat": "TEST",
                                    "startDate": MS,
                                    "state": "Complete",
                                    "status": "England won by an innings and 12 runs",
                                    "team1": {
                                        "teamId": 13,
                                        "teamName": "New Zealand",
                                        "teamSName": "NZ",
                                    },
                                    "team2": {
                                        "teamId": 9,
                                        "teamName": "England",
                                        "teamSName": "ENG",
                                    },
                                }
                            }
                        ],
                    }
                }
            ],
        }
    ]
}

LIVE_SCORECARD = {
    "scorecard": [
        {
            "inningsid": 1,
            "batteamname": "Australia",
            "batteamsname": "AUS",
            "score": 184,
            "wickets": 6,
            "overs": 20,
            "runrate": 9.2,
            "batsman": [
                {
                    "id": 1,
                    "name": "A Opener",
                    "runs": 70,
                    "balls": 41,
                    "fours": 6,
                    "sixes": 3,
                    "strkrate": "170.73",
                    "outdec": "c X b Y",
                },
                {"id": 2, "name": "B Second", "runs": 44, "balls": 30, "outdec": "b Z"},
            ],
            "bowler": [
                {
                    "id": 11,
                    "name": "Ind Pacer",
                    "overs": 4,
                    "wickets": 2,
                    "runs": 30,
                    "economy": "7.5",
                }
            ],
            "extras": {"total": 9, "wides": 5, "legbyes": 4},
        },
        {
            "inningsid": 2,
            "batteamname": "India",
            "batteamsname": "IND",
            "score": 140,
            "wickets": 3,
            "overs": 15,
            "batsman": [
                {"id": 12, "name": "I Captain", "runs": 66, "balls": 40, "outdec": "batting"}
            ],
            "bowler": [{"id": 3, "name": "Aus Quick", "overs": 3, "wickets": 1, "runs": 28}],
        },
    ]
}

LIVE_COMMENTARY = {
    "miniscore": {
        "batsmanStriker": {"batName": "I Captain", "batRuns": 66, "batBalls": 40},
        "bowlerStriker": {"bowlName": "Aus Quick", "bowlOvs": 3, "bowlRuns": 28, "bowlWkts": 1},
        "currentRunRate": 9.33,
        "requiredRunRate": 9.0,
    }
}

LIVE_FIXTURES = {
    "/matches/v1/live": LIVE,
    "/matches/v1/recent": LIVE_RECENT,
    "/matches/v1/upcoming": {"typeMatches": []},
    "/mcenter/v1/9001/scard": LIVE_SCORECARD,
    "/mcenter/v1/9001/leanback": LIVE_COMMENTARY,
}
