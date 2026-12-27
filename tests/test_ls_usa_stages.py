"""Regression tests for stage-only USA competitions and their season isolation."""
import ast
import importlib
import logging
import runpy
from pathlib import Path
import sys
from types import ModuleType, SimpleNamespace
import unittest
from unittest.mock import AsyncMock

root = Path(__file__).parents[1]
api_dir = root / "custom_components/football_hub/api"
# Load pure helpers without importing Home Assistant.
package = ModuleType("usa_stage_test")
package.__path__ = [str(api_dir)]
sys.modules[package.__name__] = package
stages = importlib.import_module("usa_stage_test.ls_stages")

def event(eid, year, a="1", b="2"):
    return {"Eid": eid, "Esd": int(f"{year}0601120000"), "Eps": "FT",
            "T1": [{"ID": a, "Nm": f"Team {a}", "Img": "a.png"}],
            "T2": [{"ID": b, "Nm": f"Team {b}"}], "Tr1": 1, "Tr2": 0}

def table(kind, name, team):
    return {"LTT": kind, "name": name, "team": [{"Tid": team, "Tnm": f"Team {team}", "rnk": 1}]}

def payload(slug, sid, events, tables=()):
    return {"Stages": [{"Ccd": "usa", "Scd": slug, "Sid": sid, "Snm": slug, "Events": events,
                        "LeagueTable": {"L": [{"Tables": list(tables)}]}}]}

class USAStages(unittest.IsolatedAsyncioTestCase):
    async def test_all_confirmed_stages_route_by_slug_not_competition_id(self):
        module = ast.parse((api_dir / "api.py").read_text())
        cls = next(n for n in module.body if isinstance(n, ast.ClassDef) and n.name == "FootballHubAPI")
        names = {"_ls_stage_payload", "get_fixtures", "get_standings", "get_teams", "get_player_leaderboards"}
        namespace = {**vars(stages), "LSError": RuntimeError, "_LOGGER": logging.getLogger(__name__)}
        exec(compile(ast.Module(body=[n for n in cls.body if isinstance(n, ast.AsyncFunctionDef) and n.name in names], type_ignores=[]), "api.py", "exec"), namespace)
        for lid, (country, name, routes) in stages.LS_STAGES.items():
            with self.subTest(league=lid):
                route_payloads = {(c, slug): payload(slug, sid, [event(sid, 2026)], [table(1, None, "1")])
                                  for c in [country] for slug, sid in routes}
                api = SimpleNamespace(ls=SimpleNamespace(stage=AsyncMock(side_effect=lambda c,s: route_payloads[c,s])),
                                      _team_names={}, _ls_competition=AsyncMock(side_effect=AssertionError("Do not resolve stage as competition")))
                api._ls_stage_payload = lambda league, **kw: namespace["_ls_stage_payload"](api, league, **kw)
                rows = await namespace["get_fixtures"](api, lid, 2026)
                self.assertEqual(len(rows), len(routes))
                self.assertTrue(all(r["league"]["name"] == name and r["league"]["id"] == lid for r in rows))
                self.assertEqual(len(await namespace["get_teams"](api, lid, 2026)), 2)
                self.assertEqual(len(await namespace["get_standings"](api, lid, 2026)), 1)
                self.assertFalse(any((await namespace["get_player_leaderboards"](api, lid, 2026)).values()))
                api._ls_competition.assert_not_awaited()

    def test_seasons_and_duplicate_playoff_match(self):
        p = payload("usl-league-two", "21161", [event("a", 2025, "3", "4"), event("b", 2026)])
        p["Stages"].append(dict(p["Stages"][0], Events=[event("b", 2026)]))
        rows = stages.stage_fixtures(p, 3016, 2026)
        self.assertEqual([r["fixture"]["id"] for r in rows], ["ls:b"])
        self.assertEqual(stages.stage_standings(p, 3016, 2026), [])
        self.assertEqual(stages.stage_fixtures(p, 3016, 2027), [])

    def test_conferences_divisions_and_home_away_tables(self):
        p = payload("usl-championship", "24235", [event("a", 2026)],
                    [table(11, "Eastern", "1"), table(12, "Eastern", "1"),
                     table(11, "Western", "2"), table(21, "Division", "2")])
        groups = stages.stage_standings(p, 3011, 2026)[0]["league"]["standings"]
        self.assertEqual([g[0]["group"] for g in groups], ["Eastern", "Western", "Division"])
        engine = runpy.run_path(str(api_dir.parent / "engine/standings.py"))["league_table"]
        raw = stages.stage_standings(p, 3011, 2026)
        self.assertEqual([r["group"] for r in engine(raw)], ["Eastern", "Western", "Division"])
        self.assertEqual(stages.stage_standings(p, 3011, 2025), [])

    def test_wrong_stage_is_rejected_and_historical_nisa_never_current(self):
        p = payload("nisa", "17014", [event("a", 2024)])
        self.assertEqual(stages.stage_payload(p, "usa", "nisa", "17014"), p)
        with self.assertRaises(ValueError):
            stages.stage_payload(p, "usa", "nisa", "24459")
        self.assertEqual(stages.stage_fixtures(p, 3014, 2026), [])
        self.assertEqual(stages.stage_standings(p, 3014, 2026), [])

    def test_live_stage_identity_is_not_a_competition_id(self):
        self.assertEqual(stages.stage_live_mapping({"Sid": "24459", "Ccd": "usa"})[0], 3013)
        self.assertIsNone(stages.stage_live_mapping({"CompId": "24459"}))
        self.assertIsNone(stages.stage_live_mapping({"Sid": "24459", "Ccd": "england"}))

if __name__ == "__main__":
    unittest.main()
