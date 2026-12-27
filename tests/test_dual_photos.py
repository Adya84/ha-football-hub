"""Regression tests for provider ordering without a live Home Assistant instance."""
import ast
import json
from pathlib import Path
import re
import unittest
import unicodedata
from unittest.mock import AsyncMock, Mock

source = Path(__file__).parents[1] / "custom_components/football_hub/api/api.py"
tree = ast.parse(source.read_text())
cls = next(node for node in tree.body if isinstance(node, ast.ClassDef) and node.name == "FootballHubAPI")
names = {"_photo_normalize", "_photo_key", "_valid_alternate_photos", "_is_legacy_portrait", "_fill_photos"}
harness = ast.ClassDef(name="API", bases=[], keywords=[], decorator_list=[],
                       body=[node for node in cls.body if getattr(node, "name", "") in names])
namespace = dict(re=re, json=json, unicodedata=unicodedata)
exec(compile(ast.fix_missing_locations(ast.Module(body=[harness], type_ignores=[])), str(source), "exec"), namespace)
TM = "https://img.a.transfermarkt.technology/portrait/header/s_100011_15172_2010_1.jpg?lm=1"
TS = "https://r2.thesportsdb.com/images/media/player/thumb/abcdef.jpg"
AF = "https://media.api-sports.io/football/players/123.png"
PID = "ls:123"
ALT = {PID: {"transfermarkt": {"photo": TM, "source_player_id": "100011"},
             "api_football": {"photo": AF, "source_player_id": "123"}}}

class Photos(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.api = namespace["API"]()
        self.api._load_photos = AsyncMock()
        self.api._save_photos = Mock()
        self.api._photo_cache = {}
        self.api._photo_profiles = {}
        self.api._photo_queue = {}
        self.api._shared_players = {}
        self.api._shared_alternate_photos = self.api._valid_alternate_photos(ALT)
        self.api._shared_requested = False
        self.player = {"id": PID, "name": "Example Player"}

    async def test_transfermarkt_first_legacy_backup_and_repeat(self):
        self.api._shared_players[PID] = {"photo": TS, "secondary_player_id": "789", "nationality": "England"}
        for _ in range(2):
            await self.api._fill_photos([self.player], "Example")
            self.assertEqual(self.player["photo"], TM)
            self.assertEqual(self.player["photo_backup"], TS)
            self.assertEqual(self.player["nationality"], "England")
            self.assertEqual(self.api._photo_cache[self.api._photo_key(self.player)][1], TS)
            self.assertFalse(self.api._photo_queue)

    async def test_api_fallback_without_legacy(self):
        await self.api._fill_photos([self.player], "Example")
        await self.api._fill_photos([self.player], "Example")
        self.assertEqual(self.player["photo"], TM)
        self.assertEqual(self.player["photo_backup"], AF)
        self.assertFalse(self.api._photo_cache)
        self.assertTrue(self.api._photo_queue)

    async def test_legacy_only_database(self):
        self.api._shared_alternate_photos = {}
        self.api._shared_players[PID] = {"photo": TS, "secondary_player_id": "789"}
        await self.api._fill_photos([self.player], "Example")
        self.assertEqual(self.player["photo"], TS)
        self.assertNotIn("photo_backup", self.player)

    async def test_api_only(self):
        del self.api._shared_alternate_photos[PID]["transfermarkt"]
        await self.api._fill_photos([self.player], "Example")
        self.assertEqual(self.player["photo"], AF)
        self.assertNotIn("photo_backup", self.player)

    def test_reject_invalid_alternates(self):
        bad = {PID: {"transfermarkt": {"photo": "https://evil.example/image.jpg", "source_player_id": "1"},
                     "api_football": {"photo": AF, "source_player_id": "456"}},
               "other": ALT[PID]}
        self.assertEqual(self.api._valid_alternate_photos(bad), {})

if __name__ == "__main__":
    unittest.main()
