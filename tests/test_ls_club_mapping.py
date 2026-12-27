"""Club lookup and squad conversion using captured provider response shapes."""

import ast
import asyncio
import importlib.util
from pathlib import Path
from types import SimpleNamespace
import unittest
import runpy
import time
from unittest.mock import AsyncMock


source = Path(__file__).parents[1] / "custom_components/football_hub/api/api.py"
tree = ast.parse(source.read_text())
cls = next(node for node in tree.body if isinstance(node, ast.ClassDef) and node.name == "FootballHubAPI")
methods = [node for node in cls.body if isinstance(node, ast.AsyncFunctionDef) and node.name in {"find_team_id", "get_squad", "get_fixture_details"}]
namespace = {"COMPETITIONS": runpy.run_path(str(source.parents[1] / "competitions/competitions.py"))["COMPETITIONS"], "time": time, "LSError": Exception, "fixture": lambda *_: {"fixture": {"status": {"short": "FT", "long": "Full time", "elapsed": None}}}}
media = runpy.run_path(str(source.with_name("ls_match_media.py")))
identity = runpy.run_path(str(source.with_name("squad_identity.py")))
namespace.update(asyncio=asyncio, commentary=media["commentary"], social_highlights=media["social_highlights"],
                 enrich_ls_players=identity["enrich_ls_players"])
exec(compile(ast.fix_missing_locations(ast.Module(body=methods, type_ignores=[])), str(source), "exec"), namespace)
mapping_path = source.with_name("ls_mapping.py")
spec = importlib.util.spec_from_file_location("ls_mapping_under_test", mapping_path)
mapping = importlib.util.module_from_spec(spec)
spec.loader.exec_module(mapping)


class ClubMappingTests(unittest.IsolatedAsyncioTestCase):
    def test_overall_table_selected_even_when_last(self):
        team = {"Tid": "4328", "Tnm": "AS Monaco", "rnk": 1}
        payload = {"Stages": [{"LeagueTable": {"L": [{"Tables": [
            {"LTT": 3, "team": [dict(team, pts=7, pld=3)]},
            {"LTT": 2, "team": [dict(team, pts=9, pld=3)]},
            {"LTT": 1, "team": [dict(team, pts=16, pld=6)]},
        ]}]}}]}
        rows = mapping.standings(payload)[0]["league"]["standings"]
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0][0]["points"], 16)
        self.assertEqual(rows[0][0]["all"]["played"], 6)

    def test_cup_penalty_result_and_round(self):
        payload = {"CompN": "FA Cup", "Stages": [
            {"Snm": "FA Cup: Final"},
            {"Snm": "FA Cup: Round 2", "Events": [{
                "Eid": "123", "Esd": 20261204190000, "Eps": "AP",
                "T1": [{"ID": "1", "Nm": "Home"}],
                "T2": [{"ID": "2", "Nm": "Away"}],
                "Tr1": 2, "Tr2": 2, "Trp1": 3, "Trp2": 5,
            }]},
        ]}
        rows = mapping.competition_fixtures(payload, 1101, "England")
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0]["fixture"]["status"]["short"], "PEN")
        self.assertEqual(rows[0]["league"]["round"], "FA Cup: Round 2")
        self.assertEqual(rows[0]["goals"], {"home": 2, "away": 2})

    def test_card_leaders_keep_player_values_and_team_badge(self):
        payload = {
            "participants": [{"id": "2871", "name": "Hull City", "imageUrl": "enet/8667.png"}],
            "players": [{"id": "28208", "name": "Matt Crooks", "participantId": "2871"}],
            "group": {"players": [{"id": "28208", "yC": 8, "rank": 1}]},
        }
        result = mapping.player_leaders(payload, "yellow_cards")
        self.assertEqual(result[0]["statistics"][0]["cards"]["yellow"], 8)
        self.assertEqual(result[0]["statistics"][0]["team"]["logo"],
                         "https://storage.lsmedia1.com/images/team/medium/enet/8667.png")

    async def test_exact_country_team_lookup(self):
        api = SimpleNamespace(
            _club_lookup_cache={},
            _ls_competition=AsyncMock(return_value=(71, "England", "League One")),
            ls=SimpleNamespace(search_teams=AsyncMock(return_value={"Teams": [
                {"ID": "2880", "Nm": "Doncaster Rovers", "CoNm": "England"},
                {"ID": "9999", "Nm": "Doncaster Rovers", "CoNm": "Australia"},
            ]})),
        )
        self.assertEqual(await namespace["find_team_id"](api, "Doncaster Rovers", 41), "ls:2880")

    async def test_squad_excludes_manager_and_retains_player_identity(self):
        raw = {"ID": "2880", "Nm": "Doncaster Rovers", "Ps": [
            {"Aid": "45094", "Pnm": "Robbie Gotts", "PosA": 3, "Snu": 22, "CoNm": "England"},
            {"Aid": "123", "Pnm": "Grant McCann", "PosA": 10},
        ]}
        snapshot = identity["ls_squad"](raw, "ls:2880")
        api = SimpleNamespace(
            _ls_roster_snapshot=AsyncMock(return_value=snapshot),
            _load_photos=AsyncMock(), _refresh_shared_players=AsyncMock(),
            _v2_team=AsyncMock(return_value={"team": {"ls_id": "2880"}, "players": [
                {"ls_id": "999", "name": "Other Player", "verified": 1, "photo_url": "https://example.com/photo.png"},
            ]}),
            _shared_players={}, _shared_alternate_photos={},
        )
        result = await namespace["get_squad"](api, "ls:2880")
        self.assertEqual(result[0]["team"]["name"], "Doncaster Rovers")
        self.assertEqual(result[0]["players"], [{
            "id": "ls:45094", "name": "Robbie Gotts", "number": 22,
            "position": "Midfielder", "nationality": "England", "photo": None,
            "photo_full_name": "",
        }])

    async def test_completed_match_uses_verified_video_playlist(self):
        api = SimpleNamespace(_ls_match=AsyncMock(side_effect=[
            {"Eid": "1793722"},
            {"Vnm": "Stamford Bridge", "Refs": [{"Nm": "John Brooks"}]},
            {"Eid": "1793722", "Com": []},
            {"tweets": []},
            {"sections": [{"videoPlaylist": {"items": [
                {"type": "Y", "streamId": "Bok8A8zRau0", "name": "Match highlights"},
                {"type": "Y", "streamId": "not/a/video"},
            ]}}]},
        ]))
        details = await namespace["get_fixture_details"](api, "ls:1793722")
        self.assertEqual(details["highlights"], [{
            "title": "Match highlights",
            "url": "https://www.youtube.com/watch?v=Bok8A8zRau0",
        }])


if __name__ == "__main__":
    unittest.main()

