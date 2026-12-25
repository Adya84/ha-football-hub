"""Club lookup must not require a competition ID or confuse provider namespaces."""
import ast
import asyncio
import time
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import AsyncMock, Mock
from typing import Any
import runpy

root = Path(__file__).parents[1]
catalogue = runpy.run_path(str(root / "custom_components/football_hub/competitions/competitions.py"))["COMPETITIONS"]
def methods(file, cls, names, namespace):
    path = root / "custom_components/football_hub/api" / file
    tree = ast.parse(path.read_text())
    body = next(n.body for n in tree.body if isinstance(n, ast.ClassDef) and n.name == cls)
    exec(compile(ast.Module(body=[n for n in body if isinstance(n, (ast.AsyncFunctionDef, ast.FunctionDef)) and n.name in names], type_ignores=[]), str(path), "exec"), namespace)
    return namespace

api = methods("api.py", "FootballHubAPI", {"find_team_id"}, {"COMPETITIONS": catalogue, "time": time, "LSError": RuntimeError})
coord = methods("coordinator.py", "FootballHubCoordinator", {"_resolve_club_data_id", "_store"}, {"Any": Any, "_LOGGER": Mock(), "monotonic": lambda: 100, "time": lambda: 100})

class ClubLinks(unittest.IsolatedAsyncioTestCase):
    async def test_all_30_leagues_without_competition_lookup(self):
        leagues = [c for c in catalogue.values() if c["type"] == "league"]
        self.assertEqual(len(leagues), 30)
        for league in leagues:
            with self.subTest(league=league["name"]):
                country = {"United States": "USA", "Türkiye": "Turkiye"}.get(league["country"], league["country"])
                ls = SimpleNamespace(search_teams=AsyncMock(return_value={"Teams": [
                    {"Nm": "Example", "CoNm": country, "ID": "100"},
                    {"Nm": "Example", "CoNm": "Wrong country", "ID": "101"}]}))
                obj = SimpleNamespace(ls=ls, _club_lookup_cache={})
                self.assertEqual(await api["find_team_id"](obj, "Example", league["league_id"]), "ls:100")
                self.assertEqual(await api["find_team_id"](obj, "Example", league["league_id"]), "ls:100")
                ls.search_teams.assert_awaited_once()

    async def test_ambiguous_names_are_not_linked(self):
        obj = SimpleNamespace(ls=SimpleNamespace(search_teams=AsyncMock(return_value={"Teams": [
            {"Nm": "Example", "CoNm": "Wales", "ID": "100"},
            {"Nm": "Example", "CoNm": "Wales", "ID": "101"}]})), _club_lookup_cache={})
        self.assertIsNone(await api["find_team_id"](obj, "Example", 111))

    async def test_fallback_fixture_id_does_not_prevent_enrichment(self):
        obj = SimpleNamespace(my_club="Airbus UK Broughton", api=SimpleNamespace(find_team_id=AsyncMock(return_value="ls:2738")))
        self.assertEqual(await coord["_resolve_club_data_id"](obj, "123456", 111), "ls:2738")
        self.assertEqual(await coord["_resolve_club_data_id"](obj, "espn:123", 182), "ls:2738")
        obj.api.find_team_id.reset_mock()
        self.assertEqual(await coord["_resolve_club_data_id"](obj, "ls:2738", 111), "ls:2738")
        obj.api.find_team_id.assert_not_awaited()

    async def test_no_match_never_reuses_a_foreign_provider_id(self):
        obj = SimpleNamespace(my_club="Example", api=SimpleNamespace(find_team_id=AsyncMock(return_value=None)))
        self.assertIsNone(await coord["_resolve_club_data_id"](obj, 123456, 112))
        self.assertIsNone(await coord["_resolve_club_data_id"](obj, "espn:123", 3011))
        self.assertEqual(await coord["_resolve_club_data_id"](obj, 123, 39), 123)

    def test_profile_accepts_verified_cross_provider_identity(self):
        obj = SimpleNamespace(my_club="Airbus UK Broughton", _club_context=lambda: (123456, None, None),
            _club_data_id="ls:2738", _cache={}, _updated_at={}, _random_ttls={}, _club_page_saved=None)
        result = [{"team": {"id": "ls:2738", "name": obj.my_club}}]
        coord["_store"](obj, "club_profile", result)
        self.assertEqual(obj._cache["club_profile"], result)

if __name__ == "__main__":
    unittest.main()
