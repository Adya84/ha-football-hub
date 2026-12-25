"""Regression: LS uses League 2 for the English League Two competition."""
import ast
from pathlib import Path
from types import SimpleNamespace
import logging
import unittest
from unittest.mock import AsyncMock

source = Path(__file__).parents[1] / "custom_components/football_hub/api/api.py"
tree = ast.parse(source.read_text())
mapping = next(node for node in tree.body if isinstance(node, ast.Assign)
               and any(isinstance(t, ast.Name) and t.id == "LS_COMPETITIONS" for t in node.targets))
cls = next(node for node in tree.body if isinstance(node, ast.ClassDef) and node.name == "FootballHubAPI")
method = next(node for node in cls.body if isinstance(node, ast.AsyncFunctionDef) and node.name == "_ls_competition")
names = next(node for node in tree.body if isinstance(node, ast.Assign)
             and any(isinstance(t, ast.Name) and t.id == "LS_NAMES" for t in node.targets))
namespace = {"FM_COUNTRY_CODES": {42: "ENG"}, "_LOGGER": logging.getLogger(__name__),
             "LSError": RuntimeError}
exec(compile(ast.Module(body=[mapping, names, method], type_ignores=[]), str(source), "exec"), namespace)


class LeagueTwoTests(unittest.IsolatedAsyncioTestCase):
    async def test_resolves_english_league_two_without_search(self):
        ls = SimpleNamespace(search_competitions=AsyncMock(return_value={"Stages": [
            {"Snm": "League 2", "CompN": "League 2", "Cnm": "England", "CompId": "72"}]}))
        api = SimpleNamespace(_ls_competitions=dict(namespace["LS_COMPETITIONS"]), ls=ls,
                              _norm=lambda value: value.casefold())
        for league_id in (42, "42"):
            self.assertEqual(await namespace["_ls_competition"](api, league_id),
                             (72, "England", "League Two"))
        ls.search_competitions.assert_not_awaited()

    async def test_other_fixed_competitions_unchanged(self):
        api = SimpleNamespace(_ls_competitions=dict(namespace["LS_COMPETITIONS"]))
        self.assertEqual(await namespace["_ls_competition"](api, 39), (65, "England", "Premier League"))
        self.assertEqual(await namespace["_ls_competition"](api, 41), (71, "England", "League One"))


if __name__ == "__main__":
    unittest.main()

