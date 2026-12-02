"""Pre-live fixtures retain their active competition's country."""

import ast
import copy
from datetime import datetime, timedelta, timezone
from pathlib import Path
from types import SimpleNamespace
from typing import Any
import unittest


SOURCE = (Path(__file__).parents[1] / "custom_components/football_hub/api/coordinator.py").read_text()
TREE = ast.parse(SOURCE)
CLASS = next(node for node in TREE.body if isinstance(node, ast.ClassDef) and node.name == "FootballHubCoordinator")
METHOD = next(node for node in CLASS.body if isinstance(node, ast.FunctionDef) and node.name == "_pre_live_matches")
CODE = compile(ast.fix_missing_locations(ast.Module(body=[METHOD], type_ignores=[])), "coordinator.py", "exec")
NAMESPACE = {
    "datetime": datetime,
    "timezone": timezone,
    "copy": copy,
    "Any": Any,
    "PRE_LIVE_WINDOW": timedelta(minutes=5),
    "PRE_LIVE_PROMOTION_END": timedelta(hours=2, minutes=15),
}
exec(CODE, NAMESPACE)


class PreLiveCountryTests(unittest.TestCase):
    def test_active_competition_country_is_added_when_provider_omits_it(self):
        fixture = {
            "fixture": {
                "date": (datetime.now(timezone.utc) + timedelta(minutes=1)).isoformat(),
                "status": {"short": "NS"},
            },
            "league": {"name": "Premier League", "country": None},
        }
        coordinator = SimpleNamespace(
            _cache={"fixtures": [fixture]},
            competition={"name": "Premier League", "country": "England"},
        )

        matches = NAMESPACE["_pre_live_matches"](coordinator)

        self.assertEqual(matches[0]["league"]["country"], "England")
        self.assertIsNone(fixture["league"]["country"])

    def test_match_still_awaits_live_data_after_twenty_minutes(self):
        fixture = {
            "fixture": {
                "date": (datetime.now(timezone.utc) - timedelta(minutes=30)).isoformat(),
                "status": {"short": "NS"},
            },
            "league": {"name": "Premier League", "country": "England"},
        }
        coordinator = SimpleNamespace(
            _cache={"fixtures": [fixture]},
            competition={"name": "Premier League", "country": "England"},
        )

        matches = NAMESPACE["_pre_live_matches"](coordinator)

        self.assertEqual(len(matches), 1)
        self.assertTrue(matches[0]["awaiting_live_api_data"])
