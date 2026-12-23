"""Verify leaderboard photo reuse with the actual cache methods, no HA required."""
import ast
import json
from pathlib import Path
import re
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
namespace = {"json": json, "re": re, "unicodedata": unicodedata}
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

    async def test_same_player_one_queue_and_rich_squad_metadata(self):
        squad = {"id": "ls:42303", "name": "Aaron Collins", "nationality": "Wales", "number": 10}
        await self.api._fill_photos([squad], "MK Dons", priority=2)
        leaders = {"top_scorers": [row()], "top_assists": [row()]}
        await self.api.fill_leaderboard_photos(leaders)
        self.assertEqual(len(self.api._photo_queue), 1)
        key = self.api._photo_key(squad, "MK Dons")
        self.assertEqual(self.api._photo_queue[key]["nationality"], "Wales")
        self.assertEqual(self.api._photo_queue[key]["number"], 10)
        self.api._photo_cache[key] = (0, "https://example.com/cached.png", 0)
        self.api._photo_profiles[key] = {"secondary_player_id": "123"}
        await self.api.fill_leaderboard_photos(leaders)
        self.assertEqual(leaders["top_scorers"][0]["player"]["photo"], "https://example.com/cached.png")
        self.assertEqual(leaders["top_assists"][0]["player"]["photo"], "https://example.com/cached.png")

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

    async def test_fm_players_and_active_club_priority_preserved(self):
        squad = {"id": "ls:42303", "name": "Aaron Collins", "nationality": "Wales"}
        await self.api._fill_photos([squad], "MK Dons", priority=0)
        legacy = row("123")
        legacy["player"]["photo"] = "https://example.com/fm.png"
        await self.api.fill_leaderboard_photos({"top_scorers": [row(), legacy]})
        self.assertEqual(len(self.api._photo_queue), 1)
        self.assertEqual(next(iter(self.api._photo_queue.values()))["priority"], 0)
        self.assertEqual(legacy["player"]["photo"], "https://example.com/fm.png")


if __name__ == "__main__":
    unittest.main()
