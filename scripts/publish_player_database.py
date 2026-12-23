"""Run daily on the maintainer's machine with access to the HA cache.

Set FOOTBALL_HUB_GITHUB_TOKEN locally; never put credentials in the repository.
Only use with permission to redistribute the exported fields.
"""
import argparse
import base64
import json
import os
import subprocess
import sys
import tempfile
from pathlib import Path
from urllib.request import Request, urlopen

URL = "https://api.github.com/repos/Adya84/ha-football-hub/contents/custom_components/football_hub/api/player_database.json"
SCRIPTS = Path(__file__).resolve().parent

def request(token, method="GET", payload=None):
    req = Request(URL + ("?ref=main" if method == "GET" else ""), method=method,
                  headers={"Authorization": "Bearer " + token, "Accept": "application/vnd.github+json", "User-Agent": "Football-Hub-maintainer", "Content-Type": "application/json"},
                  data=json.dumps(payload).encode() if payload is not None else None)
    with urlopen(req, timeout=30) as response:
        return json.load(response)

def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("cache", type=Path)
    p.add_argument("--approved-for-redistribution", action="store_true", required=True)
    p.add_argument("--apply", action="store_true")
    args = p.parse_args()
    token = os.environ.get("FOOTBALL_HUB_GITHUB_TOKEN")
    if not token:
        p.error("Set FOOTBALL_HUB_GITHUB_TOKEN in your local environment")
    with tempfile.TemporaryDirectory() as folder:
        root = Path(folder)
        export, db = root / "export.json", root / "database.json"
        subprocess.run([sys.executable, str(SCRIPTS / "export_player_database.py"), str(args.cache), str(export)], check=True)
        # Publish only the fields approved for the initial shared database.
        candidate = json.loads(export.read_text(encoding="utf-8"))
        for record in candidate["players"].values():
            record.pop("height", None)
            record.pop("weight", None)
        export.write_text(json.dumps(candidate), encoding="utf-8")
        remote = request(token)
        original = base64.b64decode(remote["content"])
        db.write_bytes(original)
        subprocess.run([sys.executable, str(SCRIPTS / "merge_player_database.py"), str(db), str(export), "--approved-for-redistribution", "--apply"], check=True)
        updated = db.read_bytes()
        if json.loads(original) == json.loads(updated):
            print("No new records; nothing to publish.")
        elif not args.apply:
            print("Dry run: no GitHub changes.")
        else:
            request(token, "PUT", {"message": "Update shared player database", "content": base64.b64encode(updated).decode("ascii"), "sha": remote["sha"], "branch": "main"})
            print("Shared database updated.")

if __name__ == "__main__":
    main()
