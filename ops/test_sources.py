"""Provider contract fixtures: no HTTP or private-home reads."""
from pathlib import Path
import json
import tempfile
import unittest
import sys
sys.path.insert(0,str(Path(__file__).resolve().parent))
import check_sources as checks

class ProviderTests(unittest.TestCase):
    def encode(self,value):return json.dumps(value).encode(),'application/json'
    def test_nws_discovery_and_hourly_contract(self):
        calls=[]
        def fetch(url,**kwargs):
            calls.append(url)
            if url==checks.NWS_POINT:return self.encode({'properties':{'forecastHourly':'https://api.weather.gov/gridpoints/BOU/1,1/forecast/hourly'}})
            return self.encode({'properties':{'periods':[{'startTime':'2026-12-22T16:00:00-07:00','temperature':40,'shortForecast':'Clear','windSpeed':'5 mph'}]}})
        self.assertEqual(checks.check_nws(fetch)['periods'],1);self.assertEqual(len(calls),2)
        self.assertIn('39.7392,-104.9903',calls[0])
        with self.assertRaises(checks.CheckError):checks.nws_contract({'properties':[]})
        with self.assertRaises(checks.CheckError):checks.nws_contract({'properties':{'periods':[{'temperature':None}]}})
    def test_aircraft_and_nasa_schema_changes_are_detected(self):
        self.assertEqual(checks.aircraft_contract({'ac':[]})['records'],0)
        with self.assertRaises(checks.CheckError):checks.aircraft_contract({'aircraft':{}})
        self.assertEqual(checks.nasa_contract({'collection':{'items':[{'data':[{'nasa_id':'fixture','title':'Fixture'}]}]}})['items'],1)
        for value in [{'collection':[]},{'collection':{'items':[{'data':[None]}]}}]:
            with self.assertRaises(checks.CheckError):checks.nasa_contract(value)
    def test_image_contract_rejects_html_and_wrong_type(self):
        self.assertEqual(checks.image_contract(b'\xff\xd8\xfffixture','image/jpeg')['contentType'],'image/jpeg')
        for body,kind in [(b'<html>error</html>','image/jpeg'),(b'\xff\xd8\xfffixture','text/html')]:
            with self.assertRaises(checks.CheckError):checks.image_contract(body,kind)
    def test_provider_failures_are_isolated(self):
        def fetch(url,**kwargs):
            if url==checks.NWS_POINT:raise OSError('fixture outage')
            if url==checks.NASA:return self.encode({'collection':{'items':[]}})
            return b'\xff\xd8\xfffixture','image/jpeg'
        report=checks.run_checks(['nws','nasa','clouds'],fetcher=fetch)
        self.assertEqual(report['nws']['status'],'failed');self.assertEqual(report['nasa']['status'],'ok');self.assertEqual(report['clouds']['status'],'ok')
    def test_imagery_export_stays_on_approved_provider(self):
        calls=[]
        def fetch(url,**kwargs):
            calls.append(url)
            return self.encode({'width':64,'height':64,'href':'https://unapproved.example/image.jpg'})
        with self.assertRaises(checks.CheckError):checks.check_naip(fetch)
        self.assertEqual(len(calls),1);self.assertIn('-77.06',calls[0])
    def test_orbital_cache_and_error_stop_policy(self):
        csv=b'OBJECT_NAME,NORAD_CAT_ID,EPOCH,MEAN_MOTION\nISS,25544,2026-12-22T09:56:42Z,15.5\n';calls=[]
        def fetch(url,**kwargs):calls.append(url);return csv,'text/csv'
        with tempfile.TemporaryDirectory() as directory:
            self.assertFalse(checks.check_orbit(directory,fetch)['cached']);self.assertTrue(checks.check_orbit(directory,fetch)['cached']);self.assertEqual(len(calls),1)
        with self.assertRaises(checks.CheckError):checks.check_orbit(None,fetch)
        with tempfile.TemporaryDirectory() as directory:
            failures=[]
            def fail(url,**kwargs):failures.append(url);raise OSError('fixture error')
            with self.assertRaises(OSError):checks.check_orbit(directory,fail)
            with self.assertRaises(checks.CheckError):checks.check_orbit(directory,fail)
            self.assertEqual(len(failures),1)
    def test_socket_budget_distinguishes_background_export(self):
        from unittest.mock import patch,MagicMock
        opener=MagicMock();response=opener.open.return_value.__enter__.return_value
        response.status=200;response.read.return_value=b'fixture';response.headers={'Content-Type':'image/jpeg'}
        with patch.object(checks.urllib.request,'build_opener',return_value=opener):
            checks.fetch(checks.NAIP+'/exportImage?size=64,64')
            self.assertEqual(opener.open.call_args.kwargs['timeout'],20)
            checks.fetch(checks.NASA)
            self.assertEqual(opener.open.call_args.kwargs['timeout'],6)
    def test_no_redirect_and_https_only(self):
        self.assertIsNone(checks.NoRedirect().redirect_request(None,None,None,None,None,None))
        with self.assertRaises(checks.CheckError):checks.fetch('file:///not-read')

if __name__=='__main__':unittest.main()
