"""An upgraded installation must not restore a DB2-based squad as fresh LS data."""
import ast
import logging
from pathlib import Path
from types import SimpleNamespace
import random
import time
import unittest
from unittest.mock import AsyncMock

path = Path(__file__).parents[1] / "custom_components/football_hub/api/coordinator.py"
tree = ast.parse(path.read_text())
cls = next(n for n in tree.body if isinstance(n, ast.ClassDef) and n.name == "FootballHubCoordinator")
cls.bases = []
cls.body = [n for n in cls.body if getattr(n, "name", "") in {"_restore_club_page", "_club_page_namespace", "_obsolete_ls_squad", "_is_stale"}]
env = {"_LOGGER": logging.getLogger("test"), "monotonic": time.monotonic, "time": time.time, "random": random}
exec(compile(ast.Module(body=[cls], type_ignores=[]), str(path), "exec"), env)
Coordinator = env["FootballHubCoordinator"]

def group(source=None, stale=False):
    row = {"team": {"id": "ls:12633"}, "players": [{"name": "Erling Haaland"}]}
    if source:
        row["roster_source"] = source
    if stale:
        row["roster_stale"] = True
    return [row]

def coordinator(squad):
    c = Coordinator()
    c.competition_key, c.season, c.my_club = "premier_league", 2026, "Manchester City"
    c._club_page_restored = c._club_page_saved = None
    c.favourite_clubs = []
    c._cache, c._updated_at, c._random_ttls, c._refresh_retry_after = {}, {}, {}, {}
    c._club_page_store = SimpleNamespace(async_load=AsyncMock(return_value={
        c._club_page_namespace("club_squad"): {
            "club_squad": {"data": squad, "checked": time.time()},
            "club_profile": {"data": [{"team": {"id": "ls:12633"}}], "checked": time.time()},
        }
    }))
    return c

class CacheTests(unittest.IsolatedAsyncioTestCase):
    async def test_upgrade_skips_legacy_squad_only(self):
        c = coordinator(group())
        await c._restore_club_page()
        self.assertNotIn("club_squad", c._cache)
        self.assertIn("club_profile", c._cache)
        self.assertTrue(c._is_stale("club_squad", 43200))
    async def test_confirmed_ls_snapshot_reusable(self):
        c = coordinator(group("LS"))
        await c._restore_club_page()
        self.assertFalse(c._is_stale("club_squad", 43200))
    async def test_stale_ls_retries_after_backoff(self):
        c = coordinator(group("LS", stale=True))
        await c._restore_club_page()
        self.assertTrue(c._is_stale("club_squad", 43200))
        c._refresh_retry_after[(c.competition_key, "club_squad")] = time.monotonic() + 300
        self.assertFalse(c._is_stale("club_squad", 43200))
    async def test_non_ls_club_not_invalidated(self):
        c = coordinator([{"team": {"id": 7}, "players": [{"name": "Player"}]}])
        await c._restore_club_page()
        self.assertIn("club_squad", c._cache)
