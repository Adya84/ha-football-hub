"""Candidate lookup improved without relaxing identity acceptance."""
import ast
import pathlib
import runpy
import unittest
import re, unicodedata

root=pathlib.Path(__file__).parents[1]/'custom_components/football_hub/api'
mapping=runpy.run_path(str(root/'photo_matching.py'))
source=ast.parse((root/'api.py').read_text())
cls=next(n for n in source.body if isinstance(n,ast.ClassDef) and n.name=='FootballHubAPI')
namespace={**mapping,'photo_name':mapping['normal'],'re':re,'unicodedata':unicodedata}
methods=[n for n in cls.body if isinstance(n,ast.FunctionDef) and n.name in {'_photo_normalize','_photo_club','_photo_country','_photo_candidate','_photo_unique'}]
exec(compile(ast.fix_missing_locations(ast.Module(body=[ast.ClassDef(name='Matcher',bases=[],keywords=[],body=methods,decorator_list=[])],type_ignores=[])),str(root/'api.py'),'exec'),namespace)

namespace["FootballHubAPI"]=namespace["Matcher"]
class PhotoCandidateHints(unittest.TestCase):
    def test_shortened_full_name_and_club_alias(self):
        m=namespace['Matcher']()
        p={'name':'John Smith','club':'PSG','nationality':'England'}
        c={'strPlayer':'John Alex Smith','strTeam':'Paris Saint-Germain','strNationality':'England','strSport':'Soccer','idPlayer':'20'}
        self.assertTrue(m._photo_candidate(p,c))
        self.assertFalse(m._photo_candidate(p,dict(c,strTeam='Paris Saint-Germain II')))
    def test_typo_only_is_a_lookup_hint(self):
        m=namespace['Matcher']()
        p={'name':'Yehor Yarmoliuk','club':'Brentford','nationality':'Ukraine'}
        c={'strPlayer':'Yehor Yarmolyuk','strTeam':'Brentford','strNationality':'Ukraine','strSport':'Soccer','idPlayer':'20'}
        self.assertTrue(mapping['candidate_name_hint'](p['name'],c['strPlayer']))
        self.assertFalse(m._photo_candidate(p,c))
        self.assertTrue(m._photo_candidate(p,dict(c,strPlayerAlternate='Yehor Yarmoliuk')))
    def test_ambiguous_matches_are_rejected(self):
        m=namespace['Matcher']()
        p={'name':'John Smith','club':'Walsall','nationality':'England'}
        c={'strPlayer':'John Smith','strTeam':'Walsall FC','strNationality':'England','strSport':'Soccer','idPlayer':'20'}
        self.assertIsNone(m._photo_unique(p,[c,dict(c,idPlayer='21')]))
