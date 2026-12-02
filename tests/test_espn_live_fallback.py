"""ESPN fallback matches have the shape consumed by Live Centre."""

import ast
from datetime import datetime
from pathlib import Path
import re
import unittest


SOURCE = (Path(__file__).parents[1] / "custom_components/football_hub/api/fm.py").read_text()
TREE = ast.parse(SOURCE)
PROVIDER = next(node for node in TREE.body if isinstance(node, ast.ClassDef) and node.name == "FMProvider")
METHOD = next(node for node in PROVIDER.body if isinstance(node, ast.FunctionDef) and node.name == "_espn_fixture")
NAMESPACE = {"datetime": datetime, "re": re, "ESPN_UK_LEAGUES": {"700": (39, "Premier League", "England", "ENG")}}
exec(compile(ast.fix_missing_locations(ast.Module(body=[METHOD], type_ignores=[])), "fm.py", "exec"), NAMESPACE)


class ESPNLiveFallbackTests(unittest.TestCase):
    def test_premier_league_live_score_has_country_and_teams(self):
        event = {
            "id": "401879222", "uid": "s:600~l:700~e:401879222", "date": "2026-12-02T19:30Z",
            "status": {"type": {"state": "in", "name": "STATUS_SECOND_HALF", "description": "Second Half", "shortDetail": "57'"}},
            "competitions": [{"competitors": [
                {"homeAway": "home", "score": "0", "team": {"id": "363", "displayName": "Chelsea"}},
                {"homeAway": "away", "score": "1", "team": {"id": "384", "displayName": "Crystal Palace"}},
            ]}],
        }

        match = NAMESPACE["_espn_fixture"](event)

        self.assertEqual(match["league"]["country"], "England")
        self.assertEqual(match["league"]["name"], "Premier League")
        self.assertEqual(match["fixture"]["status"]["short"], "2H")
        self.assertEqual(match["goals"], {"home": 0, "away": 1})
        self.assertEqual(match["teams"]["home"]["name"], "Chelsea")
        self.assertEqual(match["fixture"]["id"], "espn:401879222")


if __name__ == "__main__":
    unittest.main()
