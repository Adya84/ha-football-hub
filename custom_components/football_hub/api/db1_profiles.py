"""Locally cached, published DB1 profiles. No writes or name-based identity matching."""
from __future__ import annotations
import asyncio
import hashlib
import json
import logging
import re
import time
from datetime import date
from .squad_identity import db1_alternates, apply_db1

URL="https://football-hub-profiles.graffidoodle.workers.dev/v1/profiles"
TTL=43200
RETRY=3600
MAX_BYTES=12*1024*1024
ID=re.compile(r"ls:[1-9][0-9]{0,11}")
LOG=logging.getLogger(__name__)
def valid_text(value,limit=200):
    return isinstance(value,str) and 0<len(value)<=limit and not any(ord(c)<32 for c in value)
def validate(doc):
    if not isinstance(doc,dict) or doc.get("schema_version")!=1 or not isinstance(doc.get("profiles"),dict) or not isinstance(doc.get("alternate_photos"),dict):
        raise ValueError("Invalid DB1 profile feed")
    profiles=doc["profiles"]
    if not profiles or len(profiles)>100000:raise ValueError("Invalid profile count")
    for key,r in profiles.items():
        if not ID.fullmatch(key) or not isinstance(r,dict) or r.get("role") not in ("player","coach","staff") or not valid_text(r.get("full_name")):
            raise ValueError("Invalid DB1 identity")
    # Public feed never contains unverified raw URLs. Still enforce provider allowlists.
    alts=db1_alternates(doc)
    primary={}
    raw_primary=doc.get("primary_photos") or {}
    if not isinstance(raw_primary,dict):raise ValueError("Invalid primary photos")
    for key,row in raw_primary.items():
        if ID.fullmatch(key) and isinstance(row,dict) and str(row.get("secondary_player_id") or "").isdigit() and re.fullmatch(r"https://r2\.thesportsdb\.com/images/media/player/(thumb|cutout)/[a-zA-Z0-9_-]+\.(png|jpg|jpeg|webp)",str(row.get("photo") or "")):
            primary[key]=row
    return {"schema_version":1,"profiles":profiles,"alternate_photos":alts,"primary_photos":primary}
def apply_profile(actor,doc,role="player"):
    key=actor.get("id")
    if not isinstance(key,str) or not ID.fullmatch(key):return
    record=doc.get("profiles",{}).get(key,{})
    if record and record.get("role")!=role:return
    # No role-less coach portrait or speculative association.
    if not record and role!="player":return
    sources=dict(actor.get("profile_field_sources") or {})
    for field in ("full_name","nationality","date_of_birth","height","position"):
        if actor.get(field) not in (None,"") and sources.get(field) not in ("DB1","DB2"):continue
        # Live lineups expose 'pos', not always 'position'. Never replace it.
        if field=="position" and actor.get("pos"):continue
        value=record.get(field)
        if field=="height":
            if isinstance(value,(float,int)) and not isinstance(value,bool) and 120<value<230:actor[field]=value;sources[field]="DB1"
        elif field=="date_of_birth":
            try:
                d=date.fromisoformat(value)
                if date(1900,1,1)<=d<=date.today():actor[field]=value;sources[field]="DB1"
            except (ValueError,TypeError):pass
        elif field=="position":
            if role=="player" and isinstance(value,str) and value.casefold() in ("goalkeeper","defender","midfielder","forward"):actor[field]=value.title();sources[field]="DB1"
        elif valid_text(value):actor[field]=value;sources[field]="DB1"
    if sources:actor["profile_field_sources"]=sources
    if record:
        if "DB1" in sources.values():actor["profile_source"]="DB1"
        if not actor.get("age") and isinstance(actor.get("date_of_birth"),str):
            try:
                born=date.fromisoformat(actor["date_of_birth"]);today=date.today()
                age=today.year-born.year-((today.month,today.day)<(born.month,born.day))
                if 0<age<120:actor["age"]=age
            except ValueError:pass
    apply_db1(actor,doc.get("primary_photos",{}),doc.get("alternate_photos",{}))
    # Keep roster, team, shirt number and current live position authoritative.
    # Do not write a placeholder URL or replace an existing photo.

class DB1Profiles:
    def __init__(self,session,store):
        self.session=session;self.store=store;self.doc={};self.etag="";self.next=0;self.loaded=False;self.lock=asyncio.Lock();self.task=None
        self.checked_at=0;self.last_attempt_at=0;self.state="not_loaded";self.last_error=None
    def kick(self,create_task):
        """Never stall the live update path awaiting a new profile download."""
        if (self.loaded and time.time()<self.next) or (self.task and not self.task.done()):return
        self.task=create_task(self.refresh())
    async def load_cached(self):
        """Read persisted profiles on the first view without waiting for HTTP."""
        if self.loaded:return
        async with self.lock:
            if self.loaded:return
            try:
                cached=await self.store.async_load()
                if cached:
                    self.doc=validate(cached["feed"]);self.etag=cached.get("etag","")
                    stamp=float(cached.get("checked",0))
                    self.checked_at=stamp if 0<=stamp<=time.time() else 0
                    self.state="cached" if 0<=time.time()-stamp<TTL else "stale_cache"
                    if self.state=="cached":self.next=stamp+TTL
                    LOG.debug("DB1 profile snapshot loaded: %d identities",len(self.doc["profiles"]))
                else:self.state="empty_cache"
            except Exception as exc:
                self.state="empty_cache";self.last_error=type(exc).__name__
                LOG.debug("DB1 profile disk cache unavailable")
            self.loaded=True
    async def refresh(self):
        await self.load_cached()
        if time.time()<self.next:return
        async with self.lock:
            if time.time()<self.next:return
            self.next=time.time()+RETRY
            self.last_attempt_at=time.time()
            try:
                headers={"If-None-Match":self.etag} if self.etag else {}
                async with self.session.get(URL,headers=headers,timeout=15,allow_redirects=False) as response:
                    if response.status==304 and self.doc:
                        self.next=time.time()+TTL
                    else:
                        if response.status!=200:raise ValueError("DB1 profile feed unavailable")
                        raw=bytearray()
                        async for chunk in response.content.iter_chunked(65536):
                            raw.extend(chunk)
                            if len(raw)>MAX_BYTES:raise ValueError("DB1 profile feed too large")
                        tag='"'+hashlib.sha256(raw).hexdigest()+'"'
                        if response.headers.get("ETag")!=tag:raise ValueError("DB1 profile integrity mismatch")
                        validated=validate(json.loads(raw))
                        self.doc=validated;self.etag=tag;self.next=time.time()+TTL
                self.checked_at=time.time();self.state="fresh";self.last_error=None
                await self.store.async_save({"feed":self.doc,"etag":self.etag,"checked":self.checked_at})
                LOG.info("DB1 profile snapshot ready: %d identities",len(self.doc.get("profiles",{})))
            except Exception as exc:
                self.state="stale_cache" if self.doc else "unavailable";self.last_error=type(exc).__name__
                LOG.debug("DB1 profile refresh deferred: %s",type(exc).__name__)
    def diagnostics(self):
        from collections import Counter
        profiles=self.doc.get("profiles") or {}
        roles=Counter(row.get("role","unknown") for row in profiles.values())
        photo_ids=set(self.doc.get("primary_photos") or {})|set(self.doc.get("alternate_photos") or {})
        return {"status":self.state,"checked_at":self.checked_at or None,
                "last_attempt_at":self.last_attempt_at or None,"next_check_at":self.next or None,
                "last_error":self.last_error,"snapshot_id":self.etag.strip('"') or None,
                "profiles":len(profiles),"roles":dict(roles),"photos":len(photo_ids&profiles.keys()),
                "nationality":sum(bool(r.get("nationality")) for r in profiles.values()),
                "date_of_birth":sum(bool(r.get("date_of_birth")) for r in profiles.values()),
                "height":sum(bool(r.get("height")) for r in profiles.values())}
    def apply(self,actor,role="player"):
        apply_profile(actor,self.doc,role)

