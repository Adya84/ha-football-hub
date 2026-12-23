import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

SCRIPTS = Path(__file__).resolve().parent

class DatabaseTests(unittest.TestCase):
    def test_export_and_merge(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            cache, export, db = (root / name for name in ("cache.json", "export.json", "db.json"))
            key = json.dumps(["player", "ls:123"])
            cache.write_text(json.dumps({"data": {"cache": {key: [0, "https://example.com/photo.png", 0]}, "profiles": {key: {"secondary_player_id": "456", "nationality": "England", "biography": "excluded"}}}}))
            subprocess.run([sys.executable, str(SCRIPTS / "export_player_database.py"), str(cache), str(export)], check=True)
            record = json.loads(export.read_text())["players"]["ls:123"]
            self.assertNotIn("biography", record)
            db.write_text(json.dumps({"schema_version": 1, "players": {}}))
            command = [sys.executable, str(SCRIPTS / "merge_player_database.py"), str(db), str(export), "--approved-for-redistribution"]
            subprocess.run(command, check=True)
            self.assertEqual(json.loads(db.read_text())["players"], {})
            subprocess.run(command + ["--apply"], check=True)
            self.assertEqual(json.loads(db.read_text())["players"]["ls:123"], record)
            record["secondary_player_id"] = "999"
            export.write_text(json.dumps({"schema_version": 1, "players": {"ls:123": record}}))
            subprocess.run(command + ["--apply"], check=True)
            self.assertEqual(json.loads(db.read_text())["players"]["ls:123"]["secondary_player_id"], "456")

if __name__ == "__main__":
    unittest.main()
