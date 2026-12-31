"""Local source-only tests; no Home Assistant instance or network."""
import asyncio
import ast
import importlib
import json
import logging
from pathlib import Path
import re
import sys
import time
from types import ModuleType,SimpleNamespace
import unittest

# Works directly in the Home Assistant repository and in local isolated patch dir.
ROOT=Path(__file__).resolve().parents[1]
API=ROOT/"custom_components"/"football_hub"/"api"
if not API.exists(): API=ROOT/"patched"
PACKAGE="_fh_db1_precedence_test"
pkg=ModuleType(PACKAGE);pkg.__path__=[str(API)];sys.modules[PACKAGE]=pkg
identity=importlib.import_module(PACKAGE+".squad_identity")
profiles_module=importlib.import_module(PACKAGE+".db1_profiles")

# Extract methods verbatim from source so tests exercise actual code without
# needing the HA framework, football network endpoints, or FM fallback.
tree=ast.parse((API/"api.py").read_text())
klass=next(n for n in tree.body if isinstance(n,ast.ClassDef) and n.name=="FootballHubAPI")
methods={"_fill_photos","get_coach","get_squad","_v2_profile","_v2_submit_team","_v2_team","_load_v2_cache","get_fixture_lineups"}
module=ModuleType(PACKAGE+".api_methods");module.__package__=PACKAGE
module.__dict__.update({"time":time,"re":re,"asyncio":asyncio,"json":json,"_LOGGER":logging.getLogger(__name__),
                        "_actor_id":identity._actor_id,"_https_photo":identity._https_photo,
                        "apply_db1":identity.apply_db1,"apply_archived_profile":identity.apply_archived_profile,"apply_v2_metadata":identity.apply_v2_metadata,"apply_v2_photo":identity.apply_v2_photo,
                        "enrich_ls_players":identity.enrich_ls_players,"LSError":type("LSError",(Exception,),{})})
isolated=ast.ClassDef(name="Harness",bases=[],keywords=[],body=[n for n in klass.body if isinstance(n,(ast.FunctionDef,ast.AsyncFunctionDef)) and n.name in methods],decorator_list=[])
exec(compile(ast.fix_missing_locations(ast.Module(body=[isolated],type_ignores=[])),str(API/"api.py"),"exec"),module.__dict__)
Harness=module.Harness
TM="https://img.a.transfermarkt.technology/portrait/header/1.jpg"
SS="https://img.thesports.com/football/player/"+"a"*32+".png"
def feed():
    return {"schema_version":1,
            "profiles":{"ls:1":{"role":"player","full_name":"Player One","date_of_birth":"2000-01-01","nationality":"England","height":180,"position":"Forward"},
                        "ls:2":{"role":"coach","full_name":"New Coach","nationality":"England"}},
            "alternate_photos":{"ls:1":{"transfermarkt":{"photo":TM,"source_player_id":"1"}}}}
def verified(**kwargs):return {"verified":1,**kwargs}
class Store:
    def __init__(self,data=None):self.data=data;self.calls=0;self.saves=[]
    async def async_load(self):self.calls+=1;return self.data
    async def async_save(self,data):self.saves.append(data)
    def async_delay_save(self,*args):pass
def fail_task(coro):coro.close();raise AssertionError("Network refresh task should not be triggered")
class Response:
    def __init__(self,status,data):self.status=status;self.data=data
    async def __aenter__(self):return self
    async def __aexit__(self,*args):pass
    async def json(self):return self.data
class FakeSession:
    def __init__(self,responses):self.responses=list(responses);self.calls=[]
    def post(self,url,**kwargs):self.calls.append(url);return self.responses.pop(0)
    def get(self,url,**kwargs):self.calls.append(url);return self.responses.pop(0)
async def noop(*args,**kwargs):pass
class Tests(unittest.IsolatedAsyncioTestCase):
    def harness(self):
        h=Harness();h._load_photos=noop;h._refresh_shared_players=noop
        h._shared_players={};h._shared_alternate_photos={};h._v2_team_cache={};h._v2_loaded=True
        h._photo_hass=SimpleNamespace(async_create_task=fail_task);h._restore_coach_photo=lambda *_:None
        return h
    async def test_first_squad_uses_persisted_feed_without_http_and_no_empty_photo_refresh(self):
        h=self.harness()
        store=Store({"feed":feed(),"checked":time.time(),"etag":'"abc"'})
        h._db1_profiles=profiles_module.DB1Profiles(None,store)
        roster={"team":{"id":"ls:10","name":"Club"},"players":[{"id":"ls:1","name":"Player One","number":8}]}
        async def ls(*a):return roster
        async def shared(*a):return {"team":{"ls_id":"10"},"refresh_required":False,"players":[]}
        h._ls_roster_snapshot=ls;h._v2_team=shared
        result=await h.get_squad("ls:10")
        player=result[0]["players"][0]
        self.assertEqual(player["photo"],TM);self.assertEqual(player["height"],180);self.assertEqual(player["number"],8)
        self.assertEqual(store.calls,1);self.assertEqual(h._db1_profiles.diagnostics()["profiles"],2)
        self.assertEqual(h._db1_profiles.diagnostics()["status"],"cached")
    def test_db1_can_replace_db2_fallback_without_touching_current_fields(self):
        doc=profiles_module.validate(feed())
        actor={"id":"ls:1","position":"Defender","name":"LS Name","number":4,"nationality":"Scotland","photo":SS,"photo_source":"DB2","height":179,
               "profile_field_sources":{"height":"DB2"}}
        profiles_module.apply_profile(actor,doc)
        self.assertEqual(actor["photo"],TM)
        self.assertEqual(actor["db2_photo"],SS)
        self.assertEqual(actor["height"],180)
        self.assertEqual((actor["name"],actor["position"],actor["number"],actor["nationality"]),("LS Name","Defender",4,"Scotland"))
    async def test_global_fallback_uses_only_unique_values_and_db1_priority(self):
        h=self.harness();h._shared_alternate_photos={"ls:1":{"transfermarkt":{"photo":TM,"source_player_id":"1"}}}
        h._v2_team_cache={"10":(0,{"players":[verified(ls_id="1",photo_url=SS,height_cm=181),verified(ls_id="3",photo_url=SS,height_cm=175)]}),
                          "11":(0,{"players":[verified(ls_id="3",photo_url=TM,height_cm=176)]})}
        actors=[{"id":"ls:1"},{"id":"ls:3"}]
        await h._fill_photos(actors)
        self.assertEqual(actors[0]["photo"],TM);self.assertEqual(actors[0]["height"],181)
        self.assertEqual(actors[0]["db2_photo"],SS);self.assertTrue(actors[0]["db2_matched"])
        self.assertNotIn("photo",actors[1]);self.assertNotIn("height",actors[1])
    async def test_db2_cached_team_remains_available_before_squad_lookup(self):
        h=self.harness()
        h._v2_loaded=False;h._v2_team_lock=asyncio.Lock()
        h._v2_store=Store({"10":[0,{"players":[verified(ls_id="1",photo_url=SS,height_cm=181)]}]})
        actors=[{"id":"ls:1"}]
        await h._fill_photos(actors)
        self.assertEqual(actors[0]["photo"],SS)
        self.assertEqual(actors[0]["photo_source"],"DB2")
        self.assertEqual(h._v2_store.calls,1)
    async def test_db2_squad_uses_other_cached_verified_team_without_adding_members(self):
        h=self.harness()
        h._v2_team_cache={"11":(0,{"players":[verified(ls_id="1",photo_url=SS),verified(ls_id="99",photo_url=SS)]})}
        async def ls(*a):return {"team":{"id":"ls:10","name":"Club"},"players":[{"id":"ls:1","name":"Player"}]}
        async def shared(*a):return {"team":{"ls_id":"10"},"players":[],"refresh_required":False}
        h._ls_roster_snapshot=ls;h._v2_team=shared
        players=(await h.get_squad("ls:10"))[0]["players"]
        self.assertEqual(len(players),1)
        self.assertEqual(players[0]["photo_source"],"DB2")
        self.assertEqual(players[0]["photo"],SS)
    def test_db2_current_team_portrait_survives_conflicting_old_team(self):
        player={"id":"ls:1","photo":TM,"photo_source":"DB1"}
        identity.enrich_ls_players([player],{"team":{"ls_id":"10"},"players":[verified(ls_id="1",photo_url=SS)]},"ls:10",{}, {})
        identity.apply_v2_photo(player,[verified(ls_id="1",photo_url=TM)])
        self.assertEqual(player["db2_photo"],SS)
        self.assertEqual(player["photo"],TM)
    async def test_current_ls_coach_wins_over_stale_db2_manager(self):
        h=self.harness()
        async def shared(*_):return {"team":{"ls_id":"10"},"manager":verified(ls_id="99",name="Old Coach",photo_url=SS)}
        async def squad(*_):return {"ID":"10","Ps":[{"Aid":"2","Pnm":"New Coach","CoNm":"England","Pos":"10"}]}
        h._v2_team=shared;h.ls=SimpleNamespace(squad=squad)
        coaches=await h.get_coach("ls:10")
        self.assertEqual(len(coaches),1);self.assertEqual(coaches[0]["id"],"ls:2")
        self.assertEqual(coaches[0]["name"],"New Coach");self.assertIsNone(coaches[0]["photo"])
    async def test_role_guard_and_no_db2_shirt_number(self):
        actor={"id":"ls:1","name":"Manager"}
        profiles_module.apply_profile(actor,profiles_module.validate(feed()),role="coach")
        self.assertNotIn("photo",actor)
        p={"id":"ls:1","name":"Player One","position":"Forward"}
        identity.enrich_ls_players([p],{"team":{"ls_id":"10"},"players":[verified(ls_id="1",shirt_number=9,height_cm=185)]},"ls:10",{}, {})
        self.assertNotIn("number",p);self.assertEqual(p["height"],185)
    async def test_worker_cooldown_is_honoured_and_no_duplicate_unlock(self):
        h=self.harness(); h._photo_session=FakeSession([Response(409,{"acquired":False,"retry_after":1800})])
        await h._v2_submit_team("ls:10","Club")
        self.assertGreater(h._v2_submit_next["10"]-time.monotonic(),1700)
        await h._v2_submit_team("ls:10","Club");self.assertEqual(len(h._photo_session.calls),1)
        h._v2_submit_next={};h._photo_session=FakeSession([Response(200,{"acquired":True,"lock_token":"t","team_id":10}),Response(200,{"complete":True,"retry_after":43200})])
        await h._v2_submit_team("ls:10","Club");self.assertEqual(len(h._photo_session.calls),2)
    async def test_db2_failure_retains_last_verified_team(self):
        h=self.harness();h._v2_loaded=True;h._v2_store=Store();h._v2_team_lock=asyncio.Lock()
        old={"source":"sportscore","team":{"ls_id":"10"},"players":[verified(ls_id="1")],"refresh_required":False}
        h._v2_team_cache={"10":(0,old)};h._photo_session=FakeSession([Response(503,{})])
        got=await h._v2_team("ls:10")
        self.assertEqual(got["players"],old["players"]);self.assertTrue(got["db2_stale"])
        self.assertFalse(got["refresh_required"])
    async def test_live_fixture_data_keeps_own_membership_and_numeric_string_positions(self):
        h=self.harness()
        async def board_and_lineups(_,section):
            if section=="scoreboard":return {"Eid":"50","T1":[{"ID":10,"Nm":"Club"}]}
            return {"Eid":"50","Lu":[{"Tnb":1,"Ps":[{"Aid":1,"Snm":"Player One","Pos":"4","Snu":7},
                                                               {"Aid":2,"Snm":"Sub","Pos":"5","Snu":22}]}]}
        h._ls_match=board_and_lineups
        rows=await h.get_fixture_lineups("ls:50")
        self.assertEqual([x["player"]["number"] for x in rows[0]["startXI"]],[7])
        self.assertEqual([x["player"]["number"] for x in rows[0]["substitutes"]],[22])
        self.assertEqual(await h.get_fixture_lineups("ls:99"),[])
    def test_db2_unlinked_same_club_outfield_portrait(self):
        row=verified(ls_id=None,name="Leon Ayinde",sportscore_id="leon-ayinde",position="Forward",nationality="Ireland",photo_url=SS)
        player={"id":"ls:1","name":"Leon Ayinde","position":"Midfielder","number":11}
        for changes,rows,expected in (({},[row],True),({"nationality":"England"},[row],False),
            ({"position":"Goalkeeper"},[row],False),({},[row,dict(row)],False),
            ({},[dict(row,ls_id="99")],False),
            ({"date_of_birth":"2001-01-01"},[dict(row,date_of_birth="2002-01-01")],False)):
            actor={**player,**changes}
            identity.enrich_ls_players([actor],{"source":"sportscore","team":{"ls_id":"2880"},"players":rows},"ls:2880",{}, {})
            self.assertEqual(bool(actor.get("photo")),expected)
            self.assertEqual(actor["id"],"ls:1")
            if expected:
                self.assertEqual(actor["photo_source"],"DB2")
                self.assertEqual(actor["position"],"Midfielder")
                self.assertEqual(actor["db2_match_method"],"same_club_unique_outfield")
    def test_actual_doncaster_roster_pid_without_aid(self):
        raw={"ID":"2880","Nm":"Doncaster Rovers","Ps":[{"Pid":"1678277","Pnm":"Leon Ayinde","Fn":"Leon","Ln":"Ayinde","PosA":3,"Pos":3,"Snu":11}]}
        roster=identity.ls_squad(raw,"ls:2880")
        row=verified(ls_id=None,name="Leon Ayinde",sportscore_id="leon-ayinde",position="Forward",nationality="Ireland",photo_url=SS)
        shared={"source":"sportscore","team":{"ls_id":"2880"},"players":[row]}
        identity.enrich_ls_players(roster["players"],shared,"ls:2880",{}, {})
        player=roster["players"][0]
        self.assertIsNone(player["id"]);self.assertEqual(player["ls_roster_pid"],"1678277")
        self.assertEqual(player["photo"],SS);self.assertEqual(player["photo_source"],"DB2")
        self.assertEqual(player["position"],"Midfielder")
        raw["Ps"][0].pop("Pid");roster=identity.ls_squad(raw,"ls:2880")
        identity.enrich_ls_players(roster["players"],shared,"ls:2880",{}, {})
        self.assertIsNone(roster["players"][0]["photo"])
    def test_archive_fallback_is_exact_and_non_overwriting(self):
        actor={"id":"ls:32222","name":"James Collins","nationality":"Ireland","position":"Forward"}
        identity.apply_archived_profile(actor)
        self.assertEqual(actor["photo_source"],"Archive");self.assertEqual(actor["height"],188)
        self.assertEqual(actor["date_of_birth"],"1990-12-01")
        actor={"id":"ls:32223","name":"Will Keane","photo":SS,"photo_source":"DB2"}
        identity.apply_archived_profile(actor)
        self.assertEqual(actor["photo"],SS);self.assertEqual(actor["photo_source"],"DB2")
        actor={"id":"ls:32222","name":"James Collins","nationality":"Wales"}
        identity.apply_archived_profile(actor);self.assertNotIn("photo",actor)
if __name__=="__main__":unittest.main()
