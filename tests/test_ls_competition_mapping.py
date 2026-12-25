"""Regression tests for competition IDs observed in LS's feeds."""
import ast
import logging
from pathlib import Path
from types import SimpleNamespace
import unittest
from unittest.mock import AsyncMock

source = Path(__file__).parents[1] / "custom_components/football_hub/api/api.py"
tree = ast.parse(source.read_text())
names = {"LS_COMPETITIONS", "LS_NAMES"}
assignments = [n for n in tree.body if isinstance(n, ast.Assign)
               and any(isinstance(t, ast.Name) and t.id in names for t in n.targets)]
cls = next(n for n in tree.body if isinstance(n, ast.ClassDef) and n.name == "FootballHubAPI")
method = next(n for n in cls.body if isinstance(n, ast.AsyncFunctionDef) and n.name == "_ls_competition")
namespace = {"FM_COUNTRY_CODES": {}, "_LOGGER": logging.getLogger(__name__),
             "LSError": RuntimeError}
exec(compile(ast.Module(body=assignments + [method], type_ignores=[]), str(source), "exec"), namespace)


class LeagueMappingTests(unittest.IsolatedAsyncioTestCase):
    async def test_confirmed_leagues_resolve_without_name_search(self):
        # Captured competition identifiers from LS daily and search responses.
        expected = [
            (39, (65, "England", "Premier League")),
            (40, (70, "England", "Championship")),
            (41, (71, "England", "League One")),
            (42, (72, "England", "League Two")),
            (43, (123, "England", "National League")),
            (179, (69, "Scotland", "Scottish Premiership")),
            (180, (769, "Scotland", "Scottish Championship")),
            (181, (770, "Scotland", "Scottish League One")),
            (110, (130, "Wales", "Cymru Premier")),
            (3010, (145, "USA", "MLS")),
            (3015, (565, "USA", "NWSL")),
            (408, (291, "Northern Ireland", "Premiership")),
            (357, (750, "Ireland", "Premier Division")),
            (140, (75, "Spain", "LaLiga")),
            (78, (67, "Germany", "Bundesliga")),
            (135, (77, "Italy", "Serie A")),
            (61, (68, "France", "Ligue 1")),
            (88, (64, "Netherlands", "Eredivisie")),
            (94, (79, "Portugal", "Primeira Liga")),
            (144, (73, "Belgium", "Belgian Pro League")),
            (203, (32, "Turkiye", "Süper Lig")),
            (2400, (88, "Greece", "Super League 1")),
        ]
        ls = SimpleNamespace(search_competitions=AsyncMock(return_value={"Stages": []}))
        api = SimpleNamespace(_ls_competitions=dict(namespace["LS_COMPETITIONS"]), ls=ls,
                              _norm=lambda value: value.casefold())
        for league_id, mapping in expected:
            with self.subTest(league_id=league_id):
                self.assertEqual(await namespace["_ls_competition"](api, league_id), mapping)

    async def test_welsh_lower_divisions_keep_existing_data_source(self):
        ls = SimpleNamespace(search_competitions=AsyncMock())
        api = SimpleNamespace(_ls_competitions=dict(namespace["LS_COMPETITIONS"]), ls=ls)
        for league_id in (111, 112):
            self.assertIsNone(await namespace["_ls_competition"](api, league_id))
        ls.search_competitions.assert_not_awaited()

    async def test_stage_only_competition_is_not_mistaken_for_competition_id(self):
        ls = SimpleNamespace(search_competitions=AsyncMock(return_value={"Stages": [
            {"Sid": "25542", "Snm": "League 2", "Cnm": "Scotland"},
            {"Sid": "25617", "Snm": "League 2", "Cnm": "England", "CompId": "72"},
        ]}))
        api = SimpleNamespace(_ls_competitions=dict(namespace["LS_COMPETITIONS"]), ls=ls,
                              _norm=lambda value: value.casefold())
        self.assertIsNone(await namespace["_ls_competition"](api, 182))


if __name__ == "__main__":
    unittest.main()

