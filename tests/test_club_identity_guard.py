"""A stale provider response must not replace the selected club."""

import ast
from pathlib import Path
from types import SimpleNamespace
import unittest
from unittest.mock import Mock
from typing import Any


source = Path(__file__).parents[1] / "custom_components/football_hub/api/coordinator.py"
tree = ast.parse(source.read_text())
cls = next(node for node in tree.body if isinstance(node, ast.ClassDef) and node.name == "FootballHubCoordinator")
method = next(node for node in cls.body if isinstance(node, ast.FunctionDef) and node.name == "_store")
namespace = {"_LOGGER": Mock(), "monotonic": lambda: 100, "time": lambda: 100, "Any": Any}
exec(compile(ast.fix_missing_locations(ast.Module(body=[method], type_ignores=[])), str(source), "exec"), namespace)


class ClubIdentityGuardTests(unittest.TestCase):
    def test_different_team_is_discarded_with_its_cached_sections(self):
        coordinator = SimpleNamespace(
            my_club="Doncaster Rovers",
            _club_context=lambda: ("ls:123", None, None),
            _cache={"club_squad": [{"players": ["Chelsea player"]}], "fixtures": []},
            _updated_at={"club_squad": 99},
        )

        namespace["_store"](coordinator, "club_profile", [{"team": {"id": "ls:456", "name": "Chelsea"}}])

        self.assertNotIn("club_profile", coordinator._cache)
        self.assertNotIn("club_squad", coordinator._cache)
        self.assertIn("fixtures", coordinator._cache)


if __name__ == "__main__":
    unittest.main()
