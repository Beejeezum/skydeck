"""Private read-only TV preference fixtures; no network, services or device."""
import json, os, sys, tempfile, unittest
from pathlib import Path
from unittest.mock import patch
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'runtime'))
import companion
from tv_preferences import read_tv_preferences

class PreferenceReaderTests(unittest.TestCase):
    def setUp(self):
        self.temporary=tempfile.TemporaryDirectory();self.addCleanup(self.temporary.cleanup)
        self.state=Path(self.temporary.name);self.path=self.state/'tv-preferences.json'
        self.valid={'target':'skybox','revision':'skybox-elevation-5-20261223','minimumElevation':5}
    def write(self,value):self.path.write_text(json.dumps(value),encoding='utf-8')
    def test_valid_boundaries_and_exact_three_field_result(self):
        for angle in (0,5,10,80):
            value=dict(self.valid,minimumElevation=angle,revision='x'*64);self.write(value)
            self.assertEqual(read_tv_preferences(self.state),value)
        self.write(dict(self.valid,revision='r1.test_case-2'))
        self.assertEqual(read_tv_preferences(self.state)['revision'],'r1.test_case-2')
    def test_invalid_schema_types_target_and_extra_fields(self):
        cases=[None,[],'text',5,{}, {'target':'skybox'},dict(self.valid,target='mac'),dict(self.valid,extra='private')]
        cases.extend(dict(self.valid,minimumElevation=value) for value in (True,False,5.0,'5',-5,85,6,None))
        for value in cases:
            with self.subTest(value=value):self.write(value);self.assertIsNone(read_tv_preferences(self.state))
    def test_revision_matches_frontend_token_grammar(self):
        for revision in ('','x'*65,'.starts-dot','-starts-dash','two words','line\nbreak','tab\t','\x00','\x7f','caf\u00e9','punct:colon','punct!bang',1,True,None):
            with self.subTest(revision=revision):self.write(dict(self.valid,revision=revision));self.assertIsNone(read_tv_preferences(self.state))
    def test_malformed_duplicate_fields_and_size_limit(self):
        self.assertIsNone(read_tv_preferences(self.state))
        for raw in (b'',b'{',b'\xff',b'{"target":"skybox","target":"skybox","revision":"x","minimumElevation":5}'):
            self.path.write_bytes(raw);self.assertIsNone(read_tv_preferences(self.state))
        raw=json.dumps(self.valid).encode();self.path.write_bytes(raw+b' '*(1024-len(raw)))
        self.assertEqual(read_tv_preferences(self.state),self.valid)
        self.path.write_bytes(raw+b' '*(1025-len(raw)));self.assertIsNone(read_tv_preferences(self.state))
    def test_symlink_directory_fifo_and_io_failure_rejected(self):
        outside=self.state/'other.json';outside.write_text(json.dumps(self.valid));self.path.symlink_to(outside)
        self.assertIsNone(read_tv_preferences(self.state));self.path.unlink();self.path.mkdir()
        self.assertIsNone(read_tv_preferences(self.state));self.path.rmdir();os.mkfifo(self.path)
        self.assertIsNone(read_tv_preferences(self.state));self.path.unlink()
        with patch.object(Path,'lstat',side_effect=PermissionError('private diagnostic')):self.assertIsNone(read_tv_preferences(self.state))
    def test_open_race_cannot_follow_a_replaced_symlink(self):
        self.write(self.valid);outside=self.state/'other.json';outside.write_text(json.dumps(dict(self.valid,revision='replacement')));original_open=os.open
        def swap_then_open(path,flags):
            self.path.unlink();self.path.symlink_to(outside);return original_open(path,flags)
        with patch.object(os,'open',side_effect=swap_then_open):self.assertIsNone(read_tv_preferences(self.state))
    def test_each_dashboard_poll_rereads_private_file(self):
        home=self.state/'home.json';home.write_text(json.dumps({'latitude':0,'longitude':0}))
        service=companion.DashboardService(home_file=home,nasa_provider=lambda:{'status':'unavailable','stories':[]},imagery_provider=lambda:{'status':'unavailable','variants':{}},cloud_provider=lambda:{'status':'unavailable'},metadata_provider=lambda rows,ids:(rows,{'status':'unavailable'}))
        self.addCleanup(lambda:service.pool.shutdown(wait=True))
        service.weather=lambda:({'temperature':75},{'status':'current'});service.aircraft=lambda:([],{'status':'current'});service.sky=lambda:({'sunAltitude':20},{'status':'current'})
        with patch.object(companion,'STATE',self.state):
            self.assertIsNone(service.dashboard()['tvPreferences']);self.write(self.valid)
            self.assertEqual(service.dashboard()['tvPreferences'],self.valid)
            updated=dict(self.valid,revision='v2',minimumElevation=10);self.write(updated)
            self.assertEqual(service.dashboard()['tvPreferences'],updated)
            self.write(dict(updated,extra='PRIVATE CONTENT'));result=service.dashboard()
            self.assertIsNone(result['tvPreferences']);self.assertNotIn('PRIVATE CONTENT',json.dumps(result))

if __name__=='__main__':unittest.main()
