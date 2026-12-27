import ast
import asyncio
import logging
import runpy
from pathlib import Path
from types import SimpleNamespace
import unittest
from unittest.mock import AsyncMock

root = Path(__file__).parents[1]
api_dir = root / "custom_components/football_hub/api"
helpers = runpy.run_path(str(api_dir / "ls_match_media.py"))
commentary = helpers["commentary"]
social_highlights = helpers["social_highlights"]


class MatchMedia(unittest.IsolatedAsyncioTestCase):
    def test_commentary_cleans_and_checks_identity(self):
        data = {"Eid": "7", "Els": {"Txt": "<b>Home</b> lead &amp; attack"},
                "Com": [{"Min": 45, "MinEx": 2, "Txt": "<b>Goal</b>"},
                        {"Min": 45, "MinEx": 2, "Txt": "<b>Goal</b>"},
                        {"Min": 1, "Txt": "Earlier"}, None]}
        self.assertEqual(commentary(data, 7), {"live_summary": "Home lead & attack",
                         "commentary": [{"minute": "45+2", "text": "Goal"}, {"minute": "1", "text": "Earlier"}]})
        self.assertEqual(commentary(data, 8), {})
        self.assertEqual(commentary({"Eid": 7, "Com": "bad", "Els": 9}, 7), {"commentary": [], "live_summary": ""})

    def test_commentary_is_bounded(self):
        result = commentary({"Eid": 1, "Com": [{"Min": i, "Txt": "x"*500} for i in range(30)]}, 1)
        self.assertEqual(len(result["commentary"]), 20)
        self.assertEqual(len(result["commentary"][0]["text"]), 280)

    def test_only_matching_verified_region_allowed_posts(self):
        post = {"id": "123", "url": "https://x.com/Official/status/123",
                "author": {"username": "Official", "name": "Official <b>Sports</b>", "verified": True},
                "allowedRegions": ["GB"]}
        bad = [dict(post, url="https://evil.test/"), dict(post, allowedRegions=["US"]),
               dict(post, author={"username": "Official", "verified": False}), None]
        self.assertEqual(social_highlights({"tweets": bad + [post, post]}),
                         [{"title": "Match highlight", "publisher": "Official Sports", "url": post["url"]}])

    async def test_active_and_finished_preserve_existing_details(self):
        cls = next(n for n in ast.parse((api_dir / "api.py").read_text()).body
                   if isinstance(n, ast.ClassDef) and n.name == "FootballHubAPI")
        method = next(n for n in cls.body if isinstance(n, ast.AsyncFunctionDef) and n.name == "get_fixture_details")
        for status in ("1H", "FT", "NS"):
            namespace = dict(helpers, asyncio=asyncio, fixture=lambda *a: {"fixture": {"status": {"short": status}}})
            exec(compile(ast.Module(body=[method], type_ignores=[]), "api.py", "exec"), namespace)
            frames = {"scoreboard": {}, "info": {"Vnm": "Stadium"},
                      "commentary": {"Eid": "7", "Com": [{"Min": 10, "Txt": "Goal"}]},
                      "social_highlights": {"tweets": []},
                      "highlights": {"sections": [{"videoPlaylist": {"items": [{"type": "Y", "streamId": "abcdefghijk"}]}}]}}
            api = SimpleNamespace(_ls_match=AsyncMock(side_effect=lambda _id, section: frames[section]))
            result = await namespace["get_fixture_details"](api, "ls:7")
            self.assertEqual(result["stadium"], "Stadium")
            self.assertEqual(bool(result.get("commentary")), status != "NS")
            self.assertEqual(bool(result["highlights"]), status == "FT")
            self.assertEqual(any(c.args[1] == "commentary" for c in api._ls_match.await_args_list), status != "NS")
