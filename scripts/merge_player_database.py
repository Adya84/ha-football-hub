"""Merge explicitly approved player records into the shared database."""
import argparse
import json
import re
from pathlib import Path

FIELDS = {"photo", "full_name", "nationality", "date_of_birth", "height", "weight", "secondary_player_id"}

def load(path):
    data = json.loads(path.read_text(encoding="utf-8"))
    if data.get("schema_version") != 1 or not isinstance(data.get("players"), dict):
        raise ValueError(f"Invalid database: {path}")
    return data["players"]

def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("database", type=Path)
    p.add_argument("reviewed", type=Path)
    p.add_argument("--approved-for-redistribution", action="store_true", required=True)
    p.add_argument("--apply", action="store_true")
    args = p.parse_args()
    existing = load(args.database)
    incoming = load(args.reviewed)
    merged = dict(existing)
    added = updated = conflicts = 0
    for key, record in incoming.items():
        if not re.fullmatch(r"ls:\d+", key) or not isinstance(record, dict):
            conflicts += 1
            continue
        clean = {k: v for k, v in record.items() if k in FIELDS and isinstance(v, (str, int)) and v}
        if not str(clean.get("photo", "")).startswith("https://") or not clean.get("secondary_player_id"):
            conflicts += 1
            continue
        old = existing.get(key, {})
        if not isinstance(old, dict) or (old.get("secondary_player_id") and str(old["secondary_player_id"]) != str(clean["secondary_player_id"])):
            conflicts += 1
            continue
        new = {**clean, **{k: v for k, v in old.items() if v}}
        merged[key] = new
        added += key not in existing
        updated += key in existing and new != old
    print(f"Added: {added}; enriched: {updated}; skipped/conflicts: {conflicts}; total: {len(merged)}")
    if args.apply:
        tmp = args.database.with_suffix(".tmp")
        tmp.write_text(json.dumps({"schema_version": 1, "players": merged}, ensure_ascii=False, indent=2, sort_keys=True) + "\n", encoding="utf-8")
        tmp.replace(args.database)
    else:
        print("Dry run: no files changed.")

if __name__ == "__main__":
    main()
