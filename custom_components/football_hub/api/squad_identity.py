"""Canonical LS squad membership; photo databases only enrich existing actors."""
from __future__ import annotations

import re
import unicodedata
from urllib.parse import urlsplit

POSITIONS = {"1": "Goalkeeper", "2": "Defender", "3": "Midfielder", "4": "Forward"}

def _norm(value):
    return "".join(c for c in unicodedata.normalize("NFKD", str(value or "").casefold())
                   if c.isalnum() and not unicodedata.combining(c))

def _aliases(value):
    words = str(value or "").split()
    return {_norm(value), _norm(" ".join(reversed(words)))} - {""}

def _names(player):
    return _aliases(player.get("name")) | _aliases(player.get("photo_full_name"))

def _country(value):
    key = _norm(value)
    return {"usa":"unitedstates", "unitedstatesofamerica":"unitedstates",
            "holland":"netherlands", "czechrepublic":"czechia",
            "korearepublic":"southkorea"}.get(key,key)

def _position(value):
    key = _norm(value)
    return {"1":"goalkeeper","g":"goalkeeper","gk":"goalkeeper","keeper":"goalkeeper",
            "2":"defender","d":"defender","3":"midfielder","m":"midfielder",
            "4":"forward","f":"forward","attacker":"forward","striker":"forward"}.get(key,key)

def _actor_id(value):
    value = str(value or "").removeprefix("ls:")
    return "ls:" + value if re.fullmatch(r"[0-9]{1,12}",value) else None

def ls_squad(raw, team_id):
    """Return a canonical snapshot or None if LS has not confirmed membership.
    No database record can create a squad member. Retain all named player
    actors, including unknown positions when a valid LS ID is present.
    """
    if not isinstance(raw,dict) or _actor_id(raw.get("ID")) != _actor_id(team_id) or not _actor_id(team_id):
        return None
    if not raw.get("Nm") or not isinstance(raw.get("Ps"),list):
        return None
    by_id={}; without_id=[]
    for item in raw["Ps"]:
        if not isinstance(item,dict): continue
        positions={str(item.get("PosA") or ""),str(item.get("Pos") or "")}
        role=_norm(item.get("Pon"))
        if "10" in positions or any(x in role for x in ("coach","manager","staff")): continue
        pos=next((str(item[k]) for k in ("PosA","Pos") if str(item.get(k)) in POSITIONS),None)
        pid=_actor_id(item.get("Aid"))
        name=item.get("Pnm") or " ".join(str(item.get(k)) for k in ("Fn","Ln") if item.get(k))
        if not isinstance(name,str) or not name.strip() or (not pos and not pid): continue
        p={"id":pid,"name":name,"number":item.get("Snu"),"position":POSITIONS.get(pos),
           "nationality":item.get("CoNm") or item.get("Cn"),"photo":None,
           "photo_full_name":" ".join(str(item.get(k)) for k in ("Fn","Ln") if item.get(k))}
        # Pid and Aid are distinct provider namespaces. Keep Pid only as
        # evidence that LS supplied a real roster row; never use it as an Aid.
        roster_pid=str(item.get("Pid") or "")
        if re.fullmatch(r"[0-9]{1,12}",roster_pid):p["ls_roster_pid"]=roster_pid
        for key, names in (("date_of_birth",("Dob","DOB","DoB","dateOfBirth","DateOfBirth")),
                           ("height",("Height","Hgt","Ht","height_cm"))):
            value=next((item[k] for k in names if item.get(k) not in (None,"")),None)
            if value is not None:p[key]=value
        if pid:
            if pid not in by_id:by_id[pid]=p
            else:
                # Repeated LS actor ID, e.g. display-name/full-name aliases.
                for k,v in p.items():
                    if by_id[pid].get(k) in (None,"") and v not in (None,""):by_id[pid][k]=v
        else: without_id.append(p)
    players=list(by_id.values())
    for p in without_id:
        # An unidentified duplicate doesn't add a second card if name and
        # available shirt/position agree with one known actor.
        matches=[q for q in players if _names(p)&_names(q)
                 and (not p.get("number") or not q.get("number") or str(p["number"])==str(q["number"]))
                 and (not p.get("position") or not q.get("position") or p["position"]==q["position"])]
        if len(matches)==1:
            for k,v in p.items():
                if matches[0].get(k) in (None,"") and v not in (None,""):matches[0][k]=v
        elif not matches:players.append(p)
    if not players:return None
    return {"team":{"id":team_id,"name":raw["Nm"],"logo":None},"players":players,"roster_source":"LS"}

def _https_photo(value):
    if not isinstance(value,str):return False
    try:
        u=urlsplit(value)
        return u.scheme=="https" and bool(u.hostname) and not u.username and not u.password and not u.fragment
    except ValueError:return False

def db1_alternates(data):
    """Read published, provider-aware alternate photos without conflating IDs."""
    if not isinstance(data,dict) or data.get("schema_version")!=1:return {}
    alternates=data.get("alternate_photos")
    if not isinstance(alternates,dict):return {}
    out={}
    for pid,sources in alternates.items():
        if not isinstance(pid,str) or not pid.startswith("ls:") or _actor_id(pid)!=pid or not isinstance(sources,dict):continue
        valid={}
        for provider,record in sources.items():
            if not isinstance(record,dict):continue
            photo=record.get("photo");source_id=str(record.get("source_player_id") or "")
            if not _https_photo(photo):continue
            if provider=="sportscore":
                if not re.fullmatch(r"[a-f0-9]{32}",source_id) or not re.fullmatch(r"https://img\.thesports\.com/football/player/"+source_id+r"\.(png|jpg|jpeg|jfif|webp)",photo):continue
            elif provider=="api_football":
                if not source_id.isdigit() or photo!="https://media.api-sports.io/football/players/"+source_id+".png":continue
            elif provider=="transfermarkt":
                if not source_id.isdigit() or not re.fullmatch(r"https://img\.a\.transfermarkt\.technology/portrait/(header|big|medium|small)/[A-Za-z0-9_.-]+\.(jpg|jpeg|png|webp)(\?lm=[0-9]+)?",photo,re.I) or re.search(r"default|placeholder",photo,re.I):continue
            else:continue
            valid[provider]=record
        if valid:out[pid]=valid
    return out

def apply_db1(player, legacy, alternates):
    """Verified new-source DB1 photo first, then original and other alternates."""
    pid=player.get("id")
    old=legacy.get(pid) or {}
    other=alternates.get(pid) or {}
    candidates=[("sportscore",other.get("sportscore")),("legacy",old)]
    candidates.extend((source,other.get(source)) for source in ("transfermarkt","api_football"))
    for source,r in candidates:
        if not isinstance(r,dict):continue
        photo=r.get("photo")
        # Prefer independently published DB1 photos to a DB2 fallback.
        if (not _https_photo(player.get("photo")) or player.get("photo_source")=="DB2") and _https_photo(photo):
            if player.get("photo_source")=="DB2" and _https_photo(player.get("photo")):
                player.setdefault("db2_photo",player["photo"])
            player.update(photo=photo,photo_source="DB1",photo_provider=source)
        for field in ("nationality","height","date_of_birth","full_name"):
            sources=player.get("profile_field_sources") or {}
            if (player.get(field) in (None,"") or sources.get(field)=="DB2") and r.get(field):
                player[field]=r[field]
                player.setdefault("profile_field_sources",{})[field]="DB1"

def enrich_ls_players(players, shared, team_id, legacy, alternates):
    """Only enrich canonical LS actors. Never append photo-database players."""
    if not isinstance(shared,dict):shared={}
    team=shared.get("team") or {}
    records=shared.get("players") or []
    if not isinstance(team,dict) or _actor_id(team.get("ls_id"))!=_actor_id(team_id) or not isinstance(records,list):records=[]
    # Group all plausible rows by canonical actor; conflicting pictures stay
    # absent until DB1 or a clearly verified LS ID supplies a photo.
    matched={}
    # Older DB2 rows can be verified source records without an LS crosswalk.
    # Count every named record, including competing linked rows, before using
    # the narrower same-club fallback. Never persist an inferred provider ID.
    record_names={}
    for record in records:
        if isinstance(record,dict):
            for key in _aliases(record.get("name")):
                record_names.setdefault(key,[]).append(record)
    for record in records:
        if not isinstance(record,dict) or str(record.get("verified")) not in ("1","True"):continue
        rid=_actor_id(record.get("ls_id"))
        if rid:
            # A conflicting explicit ID must never fall back to a name.
            matches=[p for p in players if p.get("id")==rid]
        else:
            if record.get("ls_id") not in (None,""):continue
            name=record.get("name")
            if not isinstance(name,str) or not name.strip():continue
            names=_aliases(name)
            matches=[p for p in players if names&_names(p)]
            if len(matches)==1:
                p=matches[0]
                # Exact, unique name alone isn't proof for a photo. Require
                # position and nationality or a unique, corroborating shirt.
                pos=_position(record.get("position")); nation=_country(record.get("nationality"))
                ppos=_position(p.get("position"));pnation=_country(p.get("nationality"))
                number=record.get("shirt_number")
                if nation and pnation and nation!=pnation:continue
                if number not in (None,"") and p.get("number") not in (None,"") and str(number)!=str(p["number"]):continue
                player_dob=str(p.get("date_of_birth") or "")[:10]
                record_dob=str(record.get("date_of_birth") or "")[:10]
                if player_dob and record_dob and player_dob!=record_dob:continue
                shirt_ok=(number not in (None,"") and p.get("number") not in (None,"") and str(number)==str(p["number"])
                          and sum(str(q.get("number"))==str(number) for q in players)==1)
                standard=bool(pos and pos==ppos and ((nation and nation==pnation) or shirt_ok))
                if not standard:
                    # Same verified team, exact full name, unique on BOTH
                    # rosters, verified SportScore slug and portrait, and both
                    # positions explicitly outfield. A provider's midfield /
                    # forward classification is not immutable identity evidence.
                    # No initial-only names, cross-team guesses, or GK matches.
                    words=re.findall(r"[^\W\d_]+",name,flags=re.UNICODE)
                    full_name=bool(len(words)>=2 and all(len(w)>1 for w in words))
                    exact=_norm(name) in {_norm(p.get("name")),_norm(p.get("photo_full_name"))}
                    unique=all(len(record_names.get(key,[]))==1 for key in names)
                    outfield={"defender","midfielder","forward"}
                    slug=str(record.get("sportscore_id") or "")
                    portrait=str(record.get("photo_url") or "")
                    aid=_actor_id(p.get("id"))
                    roster_pid=str(p.get("ls_roster_pid") or "")
                    roster_identity=bool(aid or (not p.get("id") and re.fullmatch(r"[0-9]{1,12}",roster_pid)
                            and sum(str(q.get("ls_roster_pid") or "")==roster_pid for q in players)==1))
                    if not (shared.get("source")=="sportscore" and full_name and exact and unique and roster_identity
                            and not (aid and any(_actor_id(r.get("ls_id"))==aid for r in records if isinstance(r,dict)))
                            and pos in outfield and ppos in outfield
                            and _norm(slug)==_norm(name)
                            and re.fullmatch(r"https://img\.thesports\.com/football/player/[a-f0-9]{32}\.(png|jpg|jpeg|jfif|webp)",portrait)):
                        continue
                    # Mark the weaker match transparently, local to this squad.
                    p["db2_match_method"]="same_club_unique_outfield"
        if len(matches)!=1:continue
        p=matches[0]
        matched.setdefault(id(p),[]).append(record)
    for p in players:
        # Published DB1 SportScore alternative is independently verified.
        # Prefer it over an unverified name-only DB2 enrichment.
        official=(alternates.get(p.get("id")) or {}).get("sportscore") or {}
        if _https_photo(official.get("photo")):
            apply_db1(p,{}, {p.get("id"):{"sportscore":official}})
        rows=matched.get(id(p),[])
        apply_v2_photo(p,rows,team_match=True)
        # Metadata is stable across appearances; club/shirt/position are not.
        # A DB2 shirt number never becomes a current LS observation.
        apply_db1(p,legacy,alternates)
        apply_v2_metadata(p,rows)
    return players

def apply_v2_photo(player, rows, *, team_match=False):
    """Keep independent verified DB2 evidence even when DB1 wins display priority."""
    if rows:
        player["db2_matched"]=True
    photos={r["photo_url"] for r in rows if _https_photo(r.get("photo_url"))}
    # Current team evidence outranks conflicting cached former-team copies.
    if team_match or not player.get("db2_photo_team"):
        if len(photos)==1:
            player["db2_photo"]=next(iter(photos))
            player["db2_photo_team"]=team_match
        elif len(photos)>1:
            player.pop("db2_photo",None)
            player.pop("db2_photo_team",None)
    fallback=player.get("db2_photo")
    if _https_photo(fallback) and not _https_photo(player.get("photo")):
        player.update(photo=fallback,photo_source="DB2",photo_provider="sportscore")

def apply_v2_metadata(player, rows):
    for field, source in (("height","height_cm"),("nationality","nationality"),("date_of_birth","date_of_birth")):
        vals={str(r[source]):r[source] for r in rows if r.get(source) not in (None,"")}
        if player.get(field) in (None,"") and len(vals)==1:
            player[field]=next(iter(vals.values()))
            player.setdefault("profile_field_sources",{})[field]="DB2"



# Small, explicitly corroborated archive crosswalk. This is not a DB1
# publication: exact LS public biographies confirm the archived TM rows.
# Never use historical clubs as current membership or infer an LS ID.
_ARCHIVE_PROFILES={
    "ls:32222":{"name":"James Collins","nationality":"Ireland","date_of_birth":"1990-12-01","height":188,
                "position":"Forward","photo":"https://img.a.transfermarkt.technology/portrait/header/62640-1723545151.jpg",
                "source":"https://www.livescore.com/en/season-stats/james-collins/32222/"},
    "ls:32223":{"name":"Will Keane","nationality":"Ireland","date_of_birth":"1993-01-11","height":188,
                "position":"Forward","photo":"https://img.a.transfermarkt.technology/portrait/header/118535-1708003188.jpg",
                "source":"https://www.livescore.com/en/season-stats/will-keane/32223/"},
}

def apply_archived_profile(player):
    """Fill only absent fields after DB1 and DB2; reject conflicting identities."""
    record=_ARCHIVE_PROFILES.get(player.get("id"))
    if not record or _norm(record["name"]) not in _names(player):return
    if _country(player.get("nationality")) not in ("",_country(record["nationality"])):return
    if _position(player.get("position")) not in ("",_position(record["position"])):return
    if player.get("date_of_birth") and str(player["date_of_birth"])[:10]!=record["date_of_birth"]:return
    for field in ("nationality","date_of_birth","height"):
        if player.get(field) in (None,""):
            player[field]=record[field]
            player.setdefault("profile_field_sources",{})[field]="Archive"
    if not _https_photo(player.get("photo")):
        player.update(photo=record["photo"],photo_source="Archive",photo_provider="transfermarkt")
