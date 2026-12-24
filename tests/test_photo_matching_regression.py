"""Offline regressions for player identity matching (no provider calls)."""
import ast
import importlib.util
from pathlib import Path
import re
import json
import unittest
from unittest.mock import AsyncMock, Mock
import unicodedata

ROOT = Path(__file__).resolve().parents[1]
API_DIR = ROOT / 'custom_components' / 'football_hub' / 'api'
spec = importlib.util.spec_from_file_location('photo_matching', API_DIR / 'photo_matching.py')
matching = importlib.util.module_from_spec(spec)
spec.loader.exec_module(matching)
# Exercise the production identity methods without importing Home Assistant.
module = ast.parse((API_DIR / 'api.py').read_text())
cls = next(n for n in module.body if isinstance(n, ast.ClassDef) and n.name == 'FootballHubAPI')
cls.bases = []
cls.body = [n for n in cls.body if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef)) and n.name in {'_photo_normalize','_photo_country','_photo_club','_photo_candidate','_photo_unique','_fill_photos','_photo_key'}]
ns = {'re': re, 'json': json, 'unicodedata': unicodedata, 'photo_name': matching.normal, 'name_variant': matching.name_variant, 'iso_dob': matching.iso_dob, 'documented_aliases': matching.documented_aliases, 'position_group': matching.position_group, 'shirt_number': matching.shirt_number}
exec(compile(ast.fix_missing_locations(ast.Module(body=[cls], type_ignores=[])), str(API_DIR / 'api.py'), 'exec'), ns)
API = ns['FootballHubAPI']


def candidate(sid, name, country, alt='', **fields):
    return dict(idPlayer=sid, strPlayer=name, strPlayerAlternate=alt, strNationality=country, strTeam='Brentford', strSport='Soccer', strStatus='Active', **fields)


CASES=[
 ('13388','Gaga Slonina','USA',44,1,'34184096','Gabriel Slonina','Gabriel Paweł Słonina','United States','Chelsea','Goalkeeper','2004-05-15'),
 ('93646','Joshua Acheampong','England',34,2,'34234235','Josh Acheampong','Joshua Kofi Acheampong','England','Chelsea','Right-Back','2006-05-05'),
 ('29942','Reece James','England',24,2,'34170138','Reece James','Reece Lewis James','England','Chelsea','Right-Back','1999-12-08'),
 ('22678','Wesley Fofana','France',3,2,'34172848','Wesley Fofana','Wesley Tidjan Fofana','France','Chelsea','Centre-Back','2000-12-17'),
 ('37406','Alex Scott','England',8,3,'34192695','Alex Scott','','England','Bournemouth','Central Midfield','2003-08-21'),
 ('42110','António Silva','Portugal',14,2,'34200488','António Silva','António João Pereira de Albuquerque Tavares da Silva','Portugal','Bournemouth','Centre-Back','2003-10-31'),
 ('24912','Julio Soler','Argentina',6,2,'34236945','Julio Soler','Julio César Soler Barreto','Paraguay','Bournemouth','Left-Back','2005-02-16'),
 ('66004','Rayan','Brazil',37,4,'34235442','Rayan','Rayan Vitor Simplício Rocha','Brazil','Bournemouth','Right Winger','2006-08-03'),
 ('5869','Savinho','Brazil',17,3,'34216794','Sávio','Sávio Moreira de Oliveira','Brazil','Tottenham Hotspur','Left Wing','2004-04-10'),
]

class PhotoRegression(unittest.TestCase):
    def setUp(self): self.api = API()

    def test_confirmed_brentford_variants(self):
        cases=[('Yehor Yarmoliuk','Ukraine',candidate('34222359','Yehor Yarmolyuk','Ukraine','Yehor Yarmoliuk')),
               ('Kim Ji-soo','South Korea',candidate('34258844','Ji-Soo Kim','South Korea','Kim Jisoo')),
               ('Malick Diouf','Senegal',candidate('34229663','El Hadji Malick Diouf','Senegal')),
               ('Josh Da Silva','England',candidate('34172665','Josh Dasilva','England','Joshua Dasilva'))]
        for name,nation,p in cases:
            with self.subTest(name=name):
                self.assertTrue(self.api._photo_candidate(dict(name=name,nationality=nation,club='Brentford'),p))
    def test_thin_search_needs_full_lookup(self):
        p=candidate('34222359','Yehor Yarmolyuk','Ukraine')
        person=dict(name='Yehor Yarmoliuk',nationality='Ukraine',club='Brentford')
        self.assertFalse(self.api._photo_candidate(person,p))
        p['strPlayerAlternate']='Yehor Yarmoliuk'
        self.assertTrue(self.api._photo_candidate(person,p))
    def test_wrong_sport_club_country_dob_and_ambiguity(self):
        p=candidate('34258844','Ji-Soo Kim','South Korea',dateBorn='2004-12-24')
        person=dict(name='Kim Ji-soo',nationality='Korea Republic',club='Brentford',dob='2004-12-24')
        self.assertTrue(self.api._photo_candidate(person,p))
        for changes in [{'strSport':'Baseball'},{'strTeam':'Chelsea'},{'dateBorn':'2004-12-23'},{'strPlayer':'Hyun Soo Kim'}]:
            self.assertFalse(self.api._photo_candidate(person,dict(p,**changes)))
        self.assertFalse(self.api._photo_candidate(dict(person,dob=None),dict(p,strNationality='Japan')))
        self.assertIsNone(self.api._photo_unique(person,[p,dict(p,idPlayer='8')]))
    def test_name_query_and_image_validation(self):
        self.assertIn('josh dasilva',matching.name_queries('Josh Da Silva'))
        self.assertEqual(matching.known_lookup_hint('Kim Ji-soo','Brentford','South Korea'),'34258844')
        self.assertIsNone(matching.known_lookup_hint('Kim Ji-soo','Chelsea','South Korea'))
        self.assertIsNone(matching.photo_url({'strThumb':'https://example.com/photo.jpg'}))
        good='https://r2.thesportsdb.com/images/media/player/cutout/test.png'
        self.assertEqual(matching.photo_url({'strThumb':'bad','strCutout':good}),good)
    def test_nine_live_cases_with_confirmed_squad(self):
        for aid,name,nation,num,pos,sid,canonical,alternate,pnation,team,position,dob in CASES:
            with self.subTest(name=name):
                person=dict(name=name,nationality=nation,club='AFC Bournemouth' if team=='Bournemouth' else team,number=num,position=pos,unique_shirt=True)
                p=candidate(sid,canonical,pnation,alternate,strNumber=str(num),strPosition=position,dateBorn=dob)
                p['strTeam']=team
                self.assertTrue(self.api._photo_candidate(person,p))
                self.assertEqual(matching.known_lookup_hint(name,person['club'],nation),sid)
                if name in {'Gaga Slonina','Savinho','Julio Soler'}:
                    self.assertFalse(self.api._photo_candidate(dict(person,unique_shirt=False),p))
                    self.assertFalse(self.api._photo_candidate(dict(person,number=99),p))
                if name=='Julio Soler':
                    self.assertFalse(self.api._photo_candidate(dict(person,position=4),p))
                self.assertFalse(self.api._photo_candidate(dict(person,dob='1999-01-01'),p))
                self.assertFalse(self.api._photo_candidate(dict(person,club='Arsenal'),p))
    def test_club_and_nationality_labels(self):
        person=dict(name='Josh Da Silva',nationality='United Kingdom',club='Brentford FC')
        self.assertFalse(self.api._photo_candidate(person,candidate('1','Josh Dasilva','England')))
        self.assertTrue(self.api._photo_candidate(person,candidate('1','Josh Da Silva','England')))
        self.assertEqual(self.api._photo_club('AFC Bournemouth'),'bournemouth')

class SquadEvidenceRegression(unittest.IsolatedAsyncioTestCase):
    async def test_only_complete_squad_can_attest_unique_shirt(self):
        api=API()
        api._load_photos=AsyncMock()
        api._save_photos=Mock()
        api._photo_cache={}
        api._shared_players={}
        api._photo_profiles={}
        api._photo_queue={}
        p={'id':'ls:1','name':'Julio Soler','number':6,'position':'Defender','nationality':'Argentina'}
        key=api._photo_key(p)
        await api._fill_photos([p],'Bournemouth')
        self.assertFalse(api._photo_queue[key]['unique_shirt'])
        await api._fill_photos([p],'Bournemouth',complete_squad=True)
        self.assertTrue(api._photo_queue[key]['unique_shirt'])
        await api._fill_photos([p,dict(p,id='ls:2',name='Other Player')],'Bournemouth',complete_squad=True)
        self.assertFalse(api._photo_queue[key]['unique_shirt'])

if __name__ == '__main__': unittest.main()
