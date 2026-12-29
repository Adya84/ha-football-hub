"""Bounded, local pre-kickoff lineup collection, isolated from live polling."""
from __future__ import annotations
from datetime import datetime, timezone
import re
import time
import logging
LOG=logging.getLogger(__name__)
WINDOW=75*60
RETRY=5*60
READY_RETRY=15*60
MAX_PER_PASS=4
MAX_RECORDS=300

def upcoming(fixtures,now):
    found={}
    for item in fixtures:
        if not isinstance(item,dict):continue
        f=item.get("fixture") or {}
        key=str(f.get("id") or "")
        if not re.fullmatch(r"ls:[1-9][0-9]{0,11}",key) or (f.get("status") or {}).get("short") not in {"NS","TBD"}:continue
        try:
            stamp=datetime.fromisoformat(str(f["date"]).replace("Z","+00:00"))
            if stamp.tzinfo is None:continue
            kickoff=stamp.timestamp()
        except (KeyError,ValueError,TypeError,OverflowError):continue
        if not 0<kickoff-now<=WINDOW:continue
        teams=item.get("teams") or {}
        ids={str((teams.get(side) or {}).get("id") or "") for side in ("home","away")}
        if len(ids)!=2 or not all(re.fullmatch(r"ls:[1-9][0-9]{0,11}",x) for x in ids):continue
        found[key]=(kickoff,ids)
    return found

def valid_lineups(rows,teams):
    if not isinstance(rows,list) or not rows:return False
    seen=set()
    for row in rows:
        if not isinstance(row,dict):return False
        team=str((row.get("team") or {}).get("id") or "")
        if team not in teams or team in seen:return False
        seen.add(team)
        if not isinstance(row.get("startXI"),list) or not isinstance(row.get("substitutes"),list):return False
        if not row["startXI"] and not row["substitutes"]:return False
    return True

def complete(rows):
    return len(rows)==2 and all(len(x.get("startXI",[]))==11 for x in rows)

class AnnouncedLineups:
    def __init__(self,api,store):
        self.api=api;self.store=store;self.records={};self.loaded=False;self.next_due={}
    async def refresh(self,fixtures):
        now=time.time()
        if not self.loaded:
            self.loaded=True
            try:
                cached=await self.store.async_load()
                if isinstance(cached,dict):
                    self.records={k:v for k,v in cached.items() if isinstance(v,dict) and isinstance(v.get("kickoff"),(int,float)) and now-172800<v["kickoff"]<now+WINDOW and isinstance(v.get("lineups"),list)}
            except Exception:LOG.debug("Pre-match lineup store unavailable")
        matches=upcoming(fixtures,now)
        changed=False
        for key,r in list(self.records.items()):
            if r["kickoff"]<now-172800:
                self.records.pop(key);changed=True
        self.next_due={k:v for k,v in self.next_due.items() if k in matches}
        due=[]
        for key,(kickoff,teams) in matches.items():
            if self.next_due.get(key,0)>now:continue
            due.append((kickoff,key,teams))
        for kickoff,key,teams in sorted(due)[:MAX_PER_PASS]:
            self.next_due[key]=now+RETRY
            try:
                rows=await self.api.get_fixture_lineups(key)
                if not valid_lineups(rows,teams):continue
                old=self.records.get(key)
                # Never replace a confirmed two-team lineup with a partial transient result.
                if old and old["kickoff"]==kickoff and complete(old["lineups"]) and not complete(rows):continue
                if not old or old["kickoff"]!=kickoff or old["lineups"]!=rows:
                    self.records[key]={"kickoff":kickoff,"lineups":rows};changed=True
                if complete(rows):self.next_due[key]=now+READY_RETRY
            except Exception as exc:
                if "429" in str(exc) or "rate limit" in str(exc).lower():break
                LOG.debug("Pre-match lineup deferred: %s",type(exc).__name__)
        if len(self.records)>MAX_RECORDS:
            self.records=dict(sorted(self.records.items(),key=lambda item:item[1]["kickoff"],reverse=True)[:MAX_RECORDS]);changed=True
        if changed:await self.store.async_save(self.records)
    def get(self,key,fixture):
        row=self.records.get(str(key),{})
        if not isinstance(fixture,dict):return []
        f=fixture.get("fixture") or {}
        if (f.get("status") or {}).get("short") in {"PST","CANC","ABD","AWD","WO","TBD"}:return []
        try:
            dt=datetime.fromisoformat(str(f["date"]).replace("Z","+00:00"))
            if dt.tzinfo is None or dt.timestamp()!=row.get("kickoff"):return []
        except (KeyError,ValueError,TypeError,OverflowError):return []
        return row.get("lineups",[]) if time.time()-172800<row.get("kickoff",0)<time.time()+WINDOW else []
