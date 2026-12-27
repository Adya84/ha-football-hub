"""Pure conversion helpers for the experimental LS provider."""
from datetime import datetime, timezone
import re

def _number(value):
    try:
        return int(value)
    except (ValueError, TypeError):
        return None

def _team(item):
    image = item.get("Img")
    return {"id": "ls:" + str(item["ID"]), "name": item["Nm"],
            "logo": "https://storage.lsmedia1.com/images/team/medium/" + image if image else None}

def fixture(event, league_id, league_name, country):
    """Convert a captured daily or competition event to Football Hub format."""
    if not event.get("Eid") or not event.get("T1") or not event.get("T2"):
        return None
    try:
        if event.get("Est") is not None:
            kickoff = datetime.fromtimestamp(int(event["Est"]), timezone.utc)
        else:
            kickoff = datetime.strptime(str(event["Esd"]), "%Y%m%d%H%M%S").replace(tzinfo=timezone.utc)
        home, away = _team(event["T1"][0]), _team(event["T2"][0])
    except (KeyError, TypeError, ValueError, OverflowError, OSError):
        return None
    raw = str(event.get("Eps") or "").strip().upper()
    raw = {"AP": "PEN", "POSTPONED": "PST", "POSTP": "PST", "PP": "PST", "PPD": "PST", "CANCELLED": "CANC", "CANCELED": "CANC", "ABANDONED": "ABD", "SUSPENDED": "SUSP"}.get(raw, raw)
    minute = re.fullmatch(r"(\d+)(?:\+(\d+))?'?", raw)
    short = raw if raw in {"NS", "FT", "HT", "AET", "PEN", "PST", "CANC", "ABD", "SUSP"} else "UNKNOWN"
    elapsed = None
    if short == "UNKNOWN" and not raw:
        short = {1: "NS", 6: "FT"}.get(_number(event.get("Esid")), "UNKNOWN")
    if minute:
        elapsed = int(minute.group(1))
        short = "2H" if _number(event.get("Esid")) == 3 else "1H" if elapsed <= 45 else "2H" if elapsed <= 90 else "ET"
    # Future events cannot be completed results, even if the feed has stale status.
    if kickoff > datetime.now(timezone.utc) and short in {"FT", "AET", "PEN"}:
        short, elapsed = "NS", None
    if short == "NS":
        raw = "Not started"
    home_goals = None if short in {"NS", "PST", "CANC", "ABD", "UNKNOWN"} else _number(event.get("Tr1"))
    away_goals = None if short in {"NS", "PST", "CANC", "ABD", "UNKNOWN"} else _number(event.get("Tr2"))
    return {"fixture": {"id": "ls:" + str(event["Eid"]), "date": kickoff.isoformat(),
                        "timestamp": int(kickoff.timestamp()),
                        "status": {"short": short, "long": raw, "elapsed": elapsed}},
            "league": {"id": league_id, "name": league_name, "country": country, "round": event.get("ErnInf")},
            "teams": {"home": home, "away": away},
            "goals": {"home": home_goals, "away": away_goals}}

def competition_fixtures(payload, league_id, country):
    result = {}
    for stage in payload.get("Stages", []):
        for event in stage.get("Events", []):
            item = fixture(event, league_id, payload.get("CompN", ""), country)
            if item:
                if stage.get("Snm"):
                    item["league"]["round"] = stage["Snm"]
                result[item["fixture"]["id"]] = item
    return sorted(result.values(), key=lambda item: item["fixture"]["timestamp"])

def standings(payload, *, regional=False):
    groups = []
    for stage in payload.get("Stages", []):
        for group in stage.get("LeagueTable", {}).get("L", []):
            for table in group.get("Tables", []):
                if _number(table.get("LTT")) not in ({1, 11, 21} if regional else {1}):
                    continue
                rows = []
                for item in table.get("team", []):
                    if not item.get("Tid") or not item.get("Tnm"):
                        continue
                    rows.append({"rank": item.get("rnk"),
                                 **({"group": table.get("name")} if regional and table.get("name") else {}), "team": _team({"ID": item["Tid"], "Nm": item["Tnm"], "Img": item.get("Img")}),
                                 "points": _number(item.get("pts")), "goalsDiff": _number(item.get("gd")),
                                 "all": {"played": _number(item.get("pld")), "win": _number(item.get("win")),
                                         "draw": _number(item.get("drw")), "lose": _number(item.get("lst")),
                                         "goals": {"for": _number(item.get("gf")), "against": _number(item.get("ga"))}}})
                if rows:
                    groups.append(rows)
    return [{"league": {"standings": groups, **({"regional": True} if regional else {})}}] if groups else []


def player_leaders(payload, group):
    """Join leaderboard values to player and club records by provider ID."""
    players = {str(item["id"]): item for item in (payload.get("players") or [])
               if isinstance(item, dict) and item.get("id") is not None}
    clubs = {str(item["id"]): item for item in (payload.get("participants") or [])
             if isinstance(item, dict) and item.get("id") is not None}
    stat_key = {"goals": "g", "assist": "a", "yellow_cards": "yC", "red_cards": "rC"}[group]
    output = []
    for row in (payload.get("group") or {}).get("players") or []:
        if not isinstance(row, dict) or row.get("id") is None:
            continue
        player = players.get(str(row.get("id")))
        if not player or row.get(stat_key) is None:
            continue
        club = clubs.get(str(player.get("participantId")), {})
        image = club.get("imageUrl")
        value = row[stat_key]
        output.append({"player": {"id": f"ls:{player['id']}", "name": player.get("name"), "photo": None},
                       "statistics": [{"team": {"id": f"ls:{club['id']}" if club.get("id") else None,
                                                "name": club.get("name"),
                                                "logo": f"https://storage.lsmedia1.com/images/team/medium/{image}" if image else None},
                                       "goals": {"total": value if group == "goals" else 0,
                                                 "assists": value if group == "assist" else 0},
                                       "cards": {"yellow": value if group == "yellow_cards" else 0,
                                                 "red": value if group == "red_cards" else 0}}]})
    return output
