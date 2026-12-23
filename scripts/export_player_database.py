"""Export verified local player identities for review; never uploads data."""
import argparse
import json
from pathlib import Path

def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("cache", type=Path)
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    if args.cache.resolve() == args.output.resolve():
        parser.error("Output must not overwrite the Home Assistant cache")
    data = json.loads(args.cache.read_text(encoding="utf-8"))["data"]
    players = {}
    for key, record in data.get("cache", {}).items():
        try:
            identity = json.loads(key)
            if len(identity) != 2 or identity[0] != "player" or not str(identity[1]).startswith("ls:"):
                continue
            photo = record[1]
            profile = data.get("profiles", {}).get(key, {})
            if not isinstance(photo, str) or not photo.startswith("https://") or not profile.get("secondary_player_id"):
                continue
            fields = ("full_name", "nationality", "date_of_birth", "height", "weight", "secondary_player_id")
            players[str(identity[1])] = {"photo": photo, **{field: profile[field] for field in fields if profile.get(field)}}
        except (ValueError, TypeError, IndexError, AttributeError):
            continue
    with args.output.open("x", encoding="utf-8") as handle:
        json.dump({"schema_version": 1, "players": players}, handle, indent=2, ensure_ascii=False)
        handle.write("\n")
    print(f"Exported {len(players)} candidate records for review. No data uploaded.")

if __name__ == "__main__":
    main()
