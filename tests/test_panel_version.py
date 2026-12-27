"""The panel registration URL must use the current integration version."""
import ast
import json
import re
from pathlib import Path
import unittest

ROOT = Path(__file__).parents[1] / "custom_components" / "football_hub"


class PanelVersion(unittest.TestCase):
    def test_panel_registration_uses_integration_version(self):
        tree = ast.parse((ROOT / "__init__.py").read_text())
        values = {}
        for node in tree.body:
            if isinstance(node, ast.ImportFrom) and node.module == "const":
                self.assertIn("VERSION", [name.name for name in node.names])
            if isinstance(node, ast.Assign):
                for target in node.targets:
                    if isinstance(target, ast.Name):
                        values[target.id] = node.value
        self.assertIsInstance(values["PANEL_VERSION"], ast.Name)
        self.assertEqual(values["PANEL_VERSION"].id, "VERSION")
        self.assertIn("PANEL_VERSION", ast.unparse(values["PANEL_MODULE_URL"]))
        const = ast.parse((ROOT / "const.py").read_text())
        version = next(ast.literal_eval(n.value) for n in const.body if isinstance(n, ast.Assign)
                       and any(isinstance(t, ast.Name) and t.id == "VERSION" for t in n.targets))
        panel = (ROOT / "frontend" / "football-hub-panel.js").read_text()
        self.assertEqual(re.search(r'const PANEL_VERSION = "([^"]+)"', panel).group(1), version)
        self.assertEqual(json.loads((ROOT / "manifest.json").read_text())["version"], version)
