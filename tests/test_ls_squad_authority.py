"""Regression: DB2 was rendering partial squads; LS is membership authority."""
import ast
import asyncio
import logging
from pathlib import Path
import re
import runpy
import time
from types import SimpleNamespace
import unittest
from unittest.mock import AsyncMock, Mock

ROOT=Path(__file__).parents[1]
API=ROOT/"custom_components/football_hub/api/api.py"
helpers=runpy.run_path(str(API.with_name("squad_identity.py")))
ls_squad=helpers["ls_squad"]
db1_alternates=helpers["db1_alternates"]
enrich=helpers["enrich_ls_players"]
tree=ast.parse(API.read_text())
cls=next(n for n in tree.body if isinstance(n,ast.ClassDef) and n.name=="FootballHubAPI")
cls.bases=[]
cls.body=[n for n in cls.body if getattr(n,"name",None) in ("get_squad","_ls_roster_snapshot")]
class LSError(Exception):pass
ns={**helpers,"time":time,"asyncio":asyncio,"re":re,"LSError":LSError,"_LOGGER":logging.getLogger("test")}
exec(compile(ast.Module(body=[cls],type_ignores=[]),str(API),"exec"),ns)
APIClass=ns["FootballHubAPI"]
def actor(id,name,pos=3,**fields):return {"Aid":id,"Pnm":name,"PosA":pos,**fields}
def raw(*actors):return {"ID":"12633","Nm":"Manchester City","Ps":list(actors)}
def db2(*players):return {"source":"sportscore","team":{"ls_id":"12633"},"players":list(players)}
def entry(name,ls_id=None,**fields):
    return {"name":name,"ls_id":ls_id,"verified":1,**fields}
def url(ch="a"):return "https://img.thesports.com/football/player/"+ch*32+".png"
def photo_data():
    return {"schema_version":1,"players":{},"alternate_photos":{"ls:1":{"sportscore":{"source_player_id":"a"*32,"photo":url(),"nationality":"Norway"}}}}
def setup_api(payload,shared):
    api=APIClass()
    api.ls=SimpleNamespace(squad=AsyncMock(return_value=payload))
    api._ls_squad_store=SimpleNamespace(async_load=AsyncMock(return_value=None),async_delay_save=Mock())
    api._ls_squad_loaded=False;api._ls_squad_lock=asyncio.Lock();api._ls_squad_cache={}
    api._v2_team=AsyncMock(return_value=shared)
    api._v2_submit_team=AsyncMock()
    api._load_photos=AsyncMock();api._refresh_shared_players=AsyncMock()
    api._shared_players={};api._shared_alternate_photos={}
    def close_task(coroutine):coroutine.close()
    api._photo_hass=SimpleNamespace(async_create_task=Mock(side_effect=close_task))
    return api

class SquadTests(unittest.IsolatedAsyncioTestCase):
    async def test_ls_membership_not_replaced_or_appended(self):
        payload=raw(actor(1,"Erling Haaland",4,CoNm="Norway"),
                    actor(2,"Savinho",3,CoNm="Brazil",Fn="Sávio",Ln="Moreira de Oliveira"),
                    actor(2,"Sávio Moreira de Oliveira",3),
                    actor(3,"Tijjani Reijnders",3,CoNm="Netherlands"),
                    actor(4,"Player with unknown position",0),
                    actor(99,"Coach",10))
        shared=db2(entry("Savinho",2,photo_url=url("b")),entry("Sávio Moreira de Oliveira",2,photo_url=url("b")),
                   entry("Tijani Reijnders",3,photo_url=url("c")),entry("DB2-only player",77,photo_url=url("d")))
        api=setup_api(payload,shared)
        result=(await api.get_squad("ls:12633"))[0]
        self.assertEqual([p["id"] for p in result["players"]],["ls:1","ls:2","ls:3","ls:4"])
        self.assertEqual(result["players"][0]["name"],"Erling Haaland")
        self.assertEqual(result["players"][1]["photo_source"],"DB2")
        self.assertEqual(result["roster_source"],"LS")
        self.assertIsNone(result["players"][3]["position"])
    async def test_ls_error_never_returns_db2_roster(self):
        api=setup_api(None,db2(entry("DB2-only player",99,photo_url=url())))
        api.ls.squad.side_effect=LSError("unavailable")
        self.assertEqual(await api.get_squad("ls:12633"),[])
        api._v2_team.assert_not_awaited()
    async def test_empty_ls_never_uses_db2(self):
        api=setup_api(raw(),db2(entry("DB2-only player",99,photo_url=url())))
        self.assertEqual(await api.get_squad("ls:12633"),[])
    async def test_wrong_ls_team_never_uses_db2(self):
        api=setup_api({"ID":"999","Nm":"Wrong","Ps":[actor(5,"Wrong player")]},db2(entry("DB2-only",99)))
        self.assertEqual(await api.get_squad("ls:12633"),[])
    async def test_ls_cache_after_temporary_error(self):
        api=setup_api(raw(actor(1,"Erling Haaland",4)),db2(entry("Erling Haaland",1,photo_url=url())))
        good=(await api.get_squad("ls:12633"))[0]
        self.assertEqual(good["players"][0]["photo"],url())
        # Stored LS snapshot has no image derived from DB2.
        self.assertIsNone(api._ls_squad_cache["12633"]["squad"]["players"][0]["photo"])
        api.ls.squad.side_effect=LSError("temporary")
        fallback=(await api.get_squad("ls:12633"))[0]
        self.assertTrue(fallback["roster_stale"])
        self.assertEqual(fallback["players"][0]["name"],"Erling Haaland")
    async def test_persisted_ls_cache_on_new_instance(self):
        snapshot=ls_squad(raw(actor(1,"Erling Haaland",4)),"ls:12633")
        api=setup_api(None,db2(entry("wrong",99)))
        api._ls_squad_store.async_load.return_value={"12633":{"squad":snapshot,"updated_at":12345}}
        api.ls.squad.side_effect=LSError("offline")
        result=(await api.get_squad("ls:12633"))[0]
        self.assertTrue(result["roster_stale"]);self.assertEqual(result["roster_updated_at"],12345)
        self.assertEqual(result["players"][0]["id"],"ls:1")
    async def test_db1_new_alternate_photograph(self):
        api=setup_api(raw(actor(1,"Erling Haaland",4,CoNm="Norway")),db2())
        api._shared_alternate_photos=db1_alternates(photo_data())
        api._shared_players={"ls:1":{"photo":"https://example.com/old.png","secondary_player_id":"5"}}
        p=(await api.get_squad("ls:12633"))[0]["players"][0]
        self.assertEqual(p["photo"],url());self.assertEqual(p["photo_source"],"DB1");self.assertEqual(p["photo_provider"],"sportscore")
    async def test_db2_discovery_does_not_block_roster(self):
        api=setup_api(raw(actor(1,"Erling Haaland",4)),{})
        result=await api.get_squad("ls:12633")
        self.assertEqual(len(result[0]["players"]),1)
        api._photo_hass.async_create_task.assert_called_once()
        api._v2_submit_team.assert_not_awaited()
    def test_wrong_explicit_db2_id_does_not_name_match(self):
        players=ls_squad(raw(actor(1,"Erling Haaland",4,CoNm="Norway")),"ls:12633")["players"]
        enrich(players,db2(entry("Erling Haaland",2,photo_url=url(),position="Forward",nationality="Norway")),"ls:12633",{}, {})
        self.assertIsNone(players[0]["photo"])
    def test_unmapped_db2_name_needs_corroboration(self):
        players=ls_squad(raw(actor(1,"Erling Haaland",4,CoNm="Norway")),"ls:12633")["players"]
        enrich(players,db2(entry("Erling Haaland",photo_url=url())),"ls:12633",{}, {})
        self.assertIsNone(players[0]["photo"])
        enrich(players,db2(entry("Erling Haaland",photo_url=url(),position="Forward",nationality="Norway")),"ls:12633",{}, {})
        self.assertEqual(players[0]["photo"],url())
    def test_duplicate_conflicting_db2_images_not_chosen(self):
        players=ls_squad(raw(actor(1,"Erling Haaland",4)),"ls:12633")["players"]
        enrich(players,db2(entry("Erling Haaland",1,photo_url=url("a")),entry("Erling Haaland",1,photo_url=url("b"))),"ls:12633",{}, {})
        self.assertIsNone(players[0]["photo"])
    def test_bad_alternate_url_and_source_id_rejected(self):
        data=photo_data();data["alternate_photos"]["ls:1"]["sportscore"]["source_player_id"]="b"*32
        self.assertEqual(db1_alternates(data),{})
    def test_same_name_distinct_ls_ids_kept(self):
        players=ls_squad(raw(actor(1,"Same Name"),actor(2,"Same Name")),"ls:12633")["players"]
        self.assertEqual(len(players),2)
if __name__=="__main__":unittest.main()
