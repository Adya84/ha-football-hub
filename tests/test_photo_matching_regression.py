"""Offline regressions for player identity matching (no provider calls)."""
import ast
import importlib.util
from pathlib import Path
import re
import unittest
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
cls.body = [n for n in cls.body if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef)) and n.name in {'_photo_normalize','_photo_country','_photo_club','_photo_candidate','_photo_unique'}]
ns = {'re': re, 'unicodedata': unicodedata, 'photo_name': matching.normal, 'name_variant': matching.name_variant, 'iso_dob': matching.iso_dob}
exec(compile(ast.fix_missing_locations(ast.Module(body=[cls], type_ignores=[])), str(API_DIR / 'api.py'), 'exec'), ns)
API = ns['FootballHubAPI']


def candidate(sid, name, country, alt='', **fields):
    return dict(idPlayer=sid, strPlayer=name, strPlayerAlternate=alt, strNationality=country, strTeam='Brentford', strSport='Soccer', strStatus='Active', **fields)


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
    def test_club_and_nationality_labels(self):
        person=dict(name='Josh Da Silva',nationality='United Kingdom',club='Brentford FC')
        self.assertFalse(self.api._photo_candidate(person,candidate('1','Josh Dasilva','England')))
        self.assertTrue(self.api._photo_candidate(person,candidate('1','Josh Da Silva','England')))
        self.assertEqual(self.api._photo_club('AFC Bournemouth'),'bournemouth')

if __name__ == '__main__': unittest.main()
