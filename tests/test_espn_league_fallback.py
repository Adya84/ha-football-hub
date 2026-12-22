"""ESPN fallback data uses the same IDs and shapes as Football Hub pages."""

import ast
import asyncio
from datetime import datetime
from pathlib import Path
import re
from types import SimpleNamespace
import unittest


SOURCE = (Path(__file__).parents[1] / "custom_components/football_hub/api/fm.py").read_text()
TREE = ast.parse(SOURCE)
PROVIDER = next(node for node in TREE.body if isinstance(node, ast.ClassDef) and node.name == "FMProvider")
METHODS = [node for node in PROVIDER.body if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef))
           and node.name in {"_espn_fixture", "_espn_standings", "_espn_leaderboards"}]
NAMESPACE = {
    "datetime": datetime, "re": re, "aiohttp": SimpleNamespace(ClientTimeout=lambda **_: None),
    "asyncio": asyncio, "FMProviderError": RuntimeError,
    "ESPN_LEAGUES": {61: "fra.1"},
    "ESPN_LEAGUE_DETAILS": {61: ("Ligue 1", "France", "FRA")},
    "ESPN_UK_LEAGUES": {},
}
exec(compile(ast.fix_missing_locations(ast.Module(body=[ast.ClassDef(
    name="Provider", bases=[], keywords=[], body=METHODS, decorator_list=[]
)], type_ignores=[])), "fm.py", "exec"), NAMESPACE)


class Response:
    status = 200

    def __init__(self, data):
        self.data = data

    async def __aenter__(self):
        return self

    async def __aexit__(self, *_):
        pass

    async def json(self, **_):
        return self.data


class Session:
    def __init__(self, data):
        self.data = data
        self.urls = []

    def get(self, url, **_):
        self.urls.append(url)
        return Response(self.data)


class ESPNLeagueFallbackTests(unittest.IsolatedAsyncioTestCase):
    def test_ligue_one_match_and_table_share_team_ids(self):
        event = {
            "id": "123", "date": "2026-12-22T20:00Z", "status": {"type": {"state": "in"}},
            "competitions": [{"competitors": [
                {"homeAway": "home", "score": "1", "team": {"id": "160", "displayName": "Paris Saint-Germain"}},
                {"homeAway": "away", "score": "0", "team": {"id": "169", "displayName": "Stade Rennais"}},
            ]}],
        }
        match = NAMESPACE["Provider"]._espn_fixture(event, 61)
        self.assertEqual(match["league"]["country"], "France")
        self.assertEqual(match["teams"]["home"]["id"], "espn:160")

    async def test_standings_keep_football_hub_table_shape(self):
        provider = NAMESPACE["Provider"]()
        provider.session = Session({"children": [{"standings": {"entries": [{
            "team": {"id": "160", "displayName": "Paris Saint-Germain", "logos": [{"href": "logo.png"}]},
            "stats": [{"name": name, "value": value} for name, value in {
                "rank": 1, "points": 35, "pointDifferential": 19, "gamesPlayed": 14,
                "wins": 11, "ties": 2, "losses": 1, "pointsFor": 31, "pointsAgainst": 12,
            }.items()],
        }]}}]})
        provider._memory = {}
        provider._team_names = {}
        provider._cache_get = lambda *_: None
        provider._cache_put = lambda _, data: data
        result = await provider._espn_standings(61)
        row = result[0]["league"]["standings"][0][0]
        self.assertEqual(row["team"]["id"], "espn:160")
        self.assertEqual(row["points"], 35)
        self.assertEqual(row["all"]["draw"], 2)
        self.assertEqual(provider._team_names["espn:160"], "Paris Saint-Germain")

    async def test_goal_leaders_use_player_and_team_ids(self):
        provider = NAMESPACE["Provider"]()
        provider.session = Session({"stats": [{"name": "goalsLeaders", "leaders": [{
            "value": 12, "athlete": {"id": "323850", "displayName": "Esteban Lepaul",
                                     "team": {"id": "169", "displayName": "Stade Rennais"}},
        }]}]})
        provider._cache_get = lambda *_: None
        provider._cache_put = lambda _, data: data
        result = await provider._espn_leaderboards(61)
        self.assertEqual(result["goals"][0]["player"]["id"], "espn:323850")
        self.assertEqual(result["goals"][0]["statistics"][0]["team"]["id"], "espn:169")


if __name__ == "__main__":
    unittest.main()
