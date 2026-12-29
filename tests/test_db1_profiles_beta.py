"""Offline DB1 feed and pre-match regression tests (no HA bootstrap required)."""
import asyncio, hashlib, importlib, json, sys, types, unittest
from pathlib import Path
from datetime import datetime, timezone, timedelta
from unittest.mock import patch
ROOT=Path(__file__).resolve().parents[1]/'custom_components'/'football_hub'/'api'
pkg=types.ModuleType('football_hub_beta_test');pkg.__path__=[str(ROOT)];sys.modules[pkg.__name__]=pkg
profiles=importlib.import_module(pkg.__name__+'.db1_profiles')
announced=importlib.import_module(pkg.__name__+'.announced')
SID='a'*32
PHOTO='https://img.thesports.com/football/player/'+SID+'.png'
DOC={'schema_version':1,'profiles':{'ls:1':{'role':'player','full_name':'Full Name','nationality':'England','height':180,'date_of_birth':'2000-01-01','position':'Defender','observed_number':42},'ls:2':{'role':'coach','full_name':'Coach','nationality':'France'}},'alternate_photos':{'ls:1':{'sportscore':{'photo':PHOTO,'source_player_id':SID}}}}
class Store:
    def __init__(self):self.data=None
    async def async_load(self):return self.data
    async def async_save(self,data):self.data=data
class Response:
    status=200
    def __init__(self,raw):self.raw=raw;self.headers={'ETag':'"'+hashlib.sha256(raw).hexdigest()+'"'};self.content=self
    async def iter_chunked(self,n):yield self.raw
    async def __aenter__(self):return self
    async def __aexit__(self,*args):pass
class Session:
    def __init__(self):self.calls=0;self.fail=False
    def get(self,*args,**kwargs):
        self.calls+=1
        if self.fail:raise OSError('offline')
        return Response(json.dumps(DOC).encode())
class TestProfiles(unittest.IsolatedAsyncioTestCase):
    def test_only_exact_identity_and_missing_fields(self):
        doc=profiles.validate(DOC)
        p={'id':'ls:1','number':7,'nationality':'Spain','photo':None}
        profiles.apply_profile(p,doc)
        self.assertEqual(p['photo'],PHOTO);self.assertEqual(p['height'],180);self.assertEqual(p['number'],7);self.assertEqual(p['nationality'],'Spain')
        q={'id':'ls:1','photo':'https://example.com/existing.png'}
        profiles.apply_profile(q,doc);self.assertEqual(q['photo'],'https://example.com/existing.png')
        c={'id':'ls:2'};profiles.apply_profile(c,doc,'coach');self.assertEqual(c['nationality'],'France');self.assertNotIn('photo',c)
        wrong={'id':'ls:1'};profiles.apply_profile(wrong,doc,'coach');self.assertEqual(wrong,{'id':'ls:1'})
        no={'id':'other:1','name':'Full Name'};profiles.apply_profile(no,doc);self.assertNotIn('height',no)
    async def test_background_refresh_is_single_flight(self):
        session=Session();store=Store();client=profiles.DB1Profiles(session,store)
        client.kick(asyncio.create_task)
        task=client.task
        client.kick(asyncio.create_task)
        self.assertIs(client.task,task)
        self.assertEqual(session.calls,0)
        await task
        client.kick(asyncio.create_task)
        self.assertIs(client.task,task)
        self.assertEqual(session.calls,1)
    async def test_cache_and_failure(self):
        session=Session();store=Store();client=profiles.DB1Profiles(session,store)
        await asyncio.gather(client.refresh(),client.refresh())
        self.assertEqual(session.calls,1)
        second=profiles.DB1Profiles(session,store);await second.refresh();self.assertEqual(session.calls,1)
        session.fail=True;second.next=0;await second.refresh();self.assertEqual(second.doc['profiles']['ls:1']['height'],180)
        await second.refresh();self.assertEqual(session.calls,2)
class TestAnnounced(unittest.IsolatedAsyncioTestCase):
    async def test_prefetch_and_no_live_poll(self):
        now=datetime.now(timezone.utc)
        def fixture(i,minutes,status='NS'):
            return {'fixture':{'id':f'ls:{i}','date':(now+timedelta(minutes=minutes)).isoformat(),'status':{'short':status}},'teams':{'home':{'id':'ls:100'},'away':{'id':'ls:200'}}}
        upcoming=fixture(1,65);live=fixture(2,0,'1H');later=fixture(3,100)
        rows=[{'team':{'id':x},'startXI':[{'player':{'id':'ls:1'}}]*11,'substitutes':[]} for x in ('ls:100','ls:200')]
        class API:
            calls=[]
            async def get_fixture_lineups(self,key):self.calls.append(key);return rows
        api=API();store=Store();cache=announced.AnnouncedLineups(api,store)
        await cache.refresh([upcoming,live,later]);self.assertEqual(api.calls,['ls:1'])
        self.assertEqual(cache.get('ls:1',upcoming),rows)
        self.assertFalse(cache.get('ls:1',fixture(1,90)))
        await cache.refresh([upcoming]);self.assertEqual(api.calls,['ls:1'])
        api.get_fixture_lineups=lambda _: None
        self.assertEqual(cache.get('ls:1',upcoming),rows)
if __name__=='__main__':unittest.main()
