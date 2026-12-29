"""Regression coverage for independently matched manager portraits."""
import ast
import json
import re
import runpy
import unittest
from pathlib import Path
from unittest.mock import AsyncMock, Mock
from types import SimpleNamespace

API=Path(__file__).parents[1]/"custom_components/football_hub/api/api.py"
helpers=runpy.run_path(str(API.with_name("squad_identity.py")))
tree=ast.parse(API.read_text())
cls=next(n for n in tree.body if isinstance(n,ast.ClassDef) and n.name=="FootballHubAPI")
cls.bases=[]
cls.body=[n for n in cls.body if getattr(n,"name",None) in ("_restore_coach_photo","_fill_photos","get_coach","_v2_profile")]
ns={**helpers,"json":json,"re":re,"photo_name":helpers["_norm"]}
exec(compile(ast.Module(body=[cls],type_ignores=[]),str(API),"exec"),ns)
PHOTO="https://example.com/coach.png"
def api():
    a=ns["FootballHubAPI"]()
    a._shared_players={};a._shared_alternate_photos={}
    a._photo_cache={};a._photo_profiles={};a._v2_team_cache={}
    a._save_photos=Mock();a._load_photos=AsyncMock()
    a._v2_team=AsyncMock()
    return a
def coach(**kw):return {"id":"ls:123", "name":"Grant McCann","photo":None,**kw}
class CoachTests(unittest.IsolatedAsyncioTestCase):
    async def test_legacy_fallback_without_new_feed(self):
        a=api();a._shared_players={"ls:123":{"full_name":"Grant McCann","photo":PHOTO}}
        c=coach();await a._fill_photos([c],role="coach")
        self.assertEqual(c["photo"],PHOTO)
        a._shared_players={};c=coach()
        await a._fill_photos([c],role="coach")
        self.assertEqual(c["photo"],PHOTO)
    async def test_wrong_name_or_id_never_used(self):
        a=api();a._shared_players={"ls:123":{"full_name":"Different Person","photo":PHOTO},"ls:124":{"full_name":"Grant McCann","photo":PHOTO}}
        c=coach();await a._fill_photos([c],role="coach")
        self.assertIsNone(c["photo"]);a._save_photos.assert_not_called()
    async def test_verified_db2_manager_photo_preserved(self):
        a=api();a._v2_team.return_value={"team":{"ls_id":"ls:9"},"manager":{"ls_id":"123","name":"Grant McCann","verified":"1","photo_url":PHOTO}}
        c=(await a.get_coach("ls:9"))[0]
        self.assertEqual(c["photo"],PHOTO);self.assertEqual(c["id"],"ls:123")
    async def test_verified_db2_original_fallback(self):
        a=api();a._v2_team_cache={"9":(0,{"players":[{"ls_id":123,"name":"Grant McCann","verified":1,"photo_url":PHOTO}]})}
        c=coach();await a._fill_photos([c],role="coach")
        self.assertEqual(c["photo"],PHOTO)
    async def test_existing_portrait_never_replaced(self):
        a=api();a._shared_players={"ls:123":{"full_name":"Grant McCann","photo":PHOTO}}
        c=coach(photo="https://example.com/other.png");await a._fill_photos([c],role="coach")
        self.assertEqual(c["photo"],"https://example.com/other.png")
    async def test_player_path_does_not_use_manager_cache(self):
        a=api();c=coach(photo=PHOTO);await a._fill_photos([c],role="coach")
        p=coach();await a._fill_photos([p])
        self.assertIsNone(p["photo"])
