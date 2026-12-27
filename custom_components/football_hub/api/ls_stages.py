"""Verified LS stage-only competitions, using captured calendar-year seasons."""
from .ls_mapping import competition_fixtures, standings

# Stage IDs are not competition IDs. Each tuple contains confirmed slugs and Sid.
LS_STAGES = {
    3011: ("usa", "USL Championship", (("usl-championship", "24235"),
                                      ("usl-championship-play-off", "26684"))),
    3012: ("usa", "USL League One", (("usl-league-one", "24234"),)),
    3013: ("usa", "MLS Next Pro", (("mls-next-pro", "24459"),)),
    3014: ("usa", "NISA", (("nisa", "17014"), ("nisa-play-off", "19523"))),
    3016: ("usa", "USL League Two", (("usl-league-two", "21161"),)),
}


def stage_payload(raw, country, slug, sid):
    """Reject an ambiguous/mismatched stage instead of importing another league."""
    entries = raw.get("Stages") if isinstance(raw, dict) else None
    if not isinstance(entries, list):
        raise ValueError("Missing stage list")
    matches = [stage for stage in entries
               if isinstance(stage, dict) and str(stage.get("Sid")) == sid
               and stage.get("Ccd") == country and stage.get("Scd") == slug
               and isinstance(stage.get("Events"), list)]
    if len(matches) != 1:
        raise ValueError("Missing or ambiguous confirmed stage")
    return {"Stages": matches}


def stage_fixtures(payload, league_id, season):
    """Convert and deduplicate fixtures, restricting to the requested calendar year."""
    name = LS_STAGES[league_id][1]
    rows = competition_fixtures(payload, league_id, "USA")
    for row in rows:
        row["league"].update(name=name, country_code="USA")
    return [row for row in rows if row["fixture"]["date"][:4] == str(season)]


def stage_standings(payload, league_id, season):
    """Only expose tables with a confirmed season and consistent team membership."""
    all_rows = competition_fixtures(payload, league_id, "USA")
    years = {row["fixture"]["date"][:4] for row in all_rows}
    if not years or str(season) != max(years):
        return []
    # Table records have no explicit season. The USL League Two capture spans
    # multiple seasons and contains mixed membership, so do not mislabel it.
    if len(years) != 1:
        return []
    groups = standings(payload, regional=True)
    teams = {team["id"] for row in all_rows for team in row["teams"].values()}
    for result in groups:
        if any(row["team"]["id"] not in teams
               for group in result["league"]["standings"] for row in group):
            return []
    return groups


def stage_live_mapping(stage):
    """Resolve only explicitly confirmed stage IDs (never country or competition ID)."""
    for league_id, (country, name, stages) in LS_STAGES.items():
        for slug, sid in stages:
            if str(stage.get("Sid")) == sid:
                if stage.get("Ccd") not in (None, country) or stage.get("Scd") not in (None, slug):
                    return None
                return league_id, (None, "USA", name)
    return None
