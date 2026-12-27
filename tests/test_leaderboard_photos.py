"""Verify shared DB1/DB2 portrait reuse without per-player discovery calls."""
import ast
import json
from pathlib import Path
import re
import runpy
import unicodedata
import unittest

api_path = Path(__file__).resolve().parents[1] / "custom_components" / "football_hub" / "api" / "api.py"
if not api_path.exists():
    api_path = Path(__file__).with_name("api.py")
tree = ast.parse(api_path.read_text(encoding="utf-8"))
api_class = next(node for node in tree.body if isinstance(node, ast.ClassDef) and node.name == "FootballHubAPI")
methods = {"_photo_normalize", "_photo_key", "_fill_photos", "fill_leaderboard_photos", "fill_match_photos"}
api_class.bases = []
api_class.body = [node for node in api_class.body if getattr(node, "name", None) in methods]
namespace = {**runpy.run_path(str(api_path.with_name("squad_identity.py"))), "json": json, "re": re, "unicodedata": unicodedata}
exec(compile(ast.Module(body=[api_class], type_ignores=[]), str(api_path), "exec"), namespace)
FootballHubAPI = namespace["FootballHubAPI"]


def row(player_id="ls:42303"):
    return {"player": {"id": player_id, "name": "Aaron Collins", "photo": None},
            "statistics": [{"team": {"name": "MK Dons"}}]}


class LeaderboardPhotoTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.api = FootballHubAPI()
        self.api._photo_cache = {}
        self.api._shared_players = {}
        self.api._shared_alternate_photos = {}
        self.api._v2_team_cache = {}
        self.api._photo_profiles = {}
        self.api._photo_queue = {}
        self.saved = 0

        async def load():
            pass

        def save():
            self.saved += 1

        self.api._load_photos = load
        self.api._save_photos = save

    async def test_shared_portrait_is_used_without_queueing(self):
        self.api._shared_players["ls:42303"] = {"photo": "https://example.com/portrait.png", "secondary_player_id": "123"}
        leaders = {"top_scorers": [row()], "top_assists": [row()]}
        await self.api.fill_leaderboard_photos(leaders)
        for rows in leaders.values():
            self.assertEqual(rows[0]["player"]["photo"], "https://example.com/portrait.png")
        self.assertFalse(self.api._photo_queue)

    async def test_same_player_reuses_verified_team_portrait_and_rich_metadata(self):
        squad = {"id": "ls:42303", "name": "Aaron Collins", "nationality": "Wales", "number": 10}
        picture = "https://example.com/verified.png"
        self.api._v2_team_cache["club"] = (9999999999, {"players": [
            {"ls_id": "42303", "verified": 1, "photo_url": picture},
            {"ls_id": "42304", "verified": 0, "photo_url": "https://example.com/unverified.png"},
        ]})
        await self.api._fill_photos([squad], "MK Dons", priority=2)
        leaders = {"top_scorers": [row()], "top_assists": [row()], "unverified": [row("ls:42304")]}
        await self.api.fill_leaderboard_photos(leaders)
        self.assertEqual(squad["nationality"], "Wales")
        self.assertEqual(squad["number"], 10)
        for key in ("top_scorers", "top_assists"):
            self.assertEqual(leaders[key][0]["player"]["photo"], picture)
            self.assertEqual(leaders[key][0]["player"]["photo_source"], "DB2")
        self.assertIsNone(leaders["unverified"][0]["player"]["photo"])
        self.assertFalse(self.api._photo_queue)

    async def test_match_lineups_and_verified_events_reuse_same_id(self):
        picture = "https://example.com/portrait.png"
        self.api._shared_players["ls:42303"] = {"photo": picture, "secondary_player_id": "123"}
        lineup_player = row()["player"]
        lineup_player["photo"] = "relative.png"
        event_player = row()["player"]
        event_player["photo_actor_id"] = event_player["id"]
        unverified = row()["player"]
        lineups = [{"team": {"name": "MK Dons"}, "startXI": [{"player": lineup_player}], "substitutes": []}]
        events = [{"team": {"name": "MK Dons"}, "player": event_player},
                  {"team": {"name": "MK Dons"}, "player": unverified}]
        await self.api.fill_match_photos(lineups, events)
        self.assertEqual(lineup_player["photo"], picture)
        self.assertEqual(event_player["photo"], picture)
        self.assertIsNone(unverified["photo"])
        self.assertFalse(self.api._photo_queue)

    async def test_legacy_players_preserved_and_missing_portraits_do_not_queue(self):
        squad = {"id": "ls:42303", "name": "Aaron Collins", "nationality": "Wales"}
        await self.api._fill_photos([squad], "MK Dons", priority=0)
        legacy = row("123")
        legacy["player"]["photo"] = "https://example.com/fm.png"
        await self.api.fill_leaderboard_photos({"top_scorers": [row(), legacy]})
        self.assertFalse(self.api._photo_queue)
        self.assertIsNone(squad.get("photo"))
        self.assertEqual(legacy["player"]["photo"], "https://example.com/fm.png")


if __name__ == "__main__":
    unittest.main()

