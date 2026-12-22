import sys as _sys
from pathlib import Path as _RuntimePath
_sys.path.insert(0,str(_RuntimePath(__file__).resolve().parents[1]/'runtime'))
"""Read-only module audit. Fixtures live in TemporaryDirectory; no HTTP calls."""
import copy
import hashlib
import importlib.util
import json
import math
from pathlib import Path
import tempfile
import threading
import time
import unittest
from unittest.mock import patch

ROOT=Path(__file__).resolve().parents[1]
SPEC=importlib.util.spec_from_file_location('neighborhood_imagery_audit',ROOT/'runtime/neighborhood_imagery.py')
n=importlib.util.module_from_spec(SPEC);SPEC.loader.exec_module(n)


class NeighborhoodImageryTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory();self.root=Path(self.tmp.name)
        self.state=self.root/'state';self.state.mkdir();self.cache=self.state/'home-imagery';self.cache.mkdir()
        self.home=dict(latitude=28.1234567,longitude=-81.1234567)
        (self.state/'home-location.json').write_text(json.dumps(self.home))
        self.patches=[patch.object(n,'STATE',self.state),patch.object(n,'CACHE',self.cache),patch.object(n,'_worker',None),patch.object(n,'_last_attempt',time.time()),patch.object(n,'_error',None),patch.object(n,'_download',side_effect=AssertionError('External HTTP is forbidden in this audit'))]
        for p in self.patches:p.start()
        self.addCleanup(self.tmp.cleanup)
        for p in self.patches:self.addCleanup(p.stop)
    def seed(self):
        variants={}
        for name,radius in n.VARIANTS.items():
            body=b'\xff\xd8fixture-'+name.encode()+b'\xff\xd9';(self.cache/(name+'.jpg')).write_bytes(body)
            variants[name]=dict(url='/api/map/imagery/'+name,bounds=dict(west=-radius,east=radius,south=-radius,north=radius),width=4000,height=4000,bytes=len(body),sha256=hashlib.sha256(body).hexdigest(),_exportUrl='https://imagery.nationalmap.gov/exportImage?bbox=PRIVATE_BBOX_SENTINEL',_providerImageUrl='https://imagery.nationalmap.gov/PRIVATE_IMAGE_SENTINEL.jpg',_extent=dict(xmin=123456.789,xmax=234567.891,ymin=345678.912,ymax=456789.123))
        data=dict(preparedAt='2026-12-22T00:00:00Z',_home=self.home,source='USDA / USGS NAIP',variants=variants)
        (self.cache/'manifest.json').write_text(json.dumps(data));return data
    def test_public_payload_omits_home_bbox_and_provider_urls(self):
        self.seed();result=n.build_imagery();text=json.dumps(result)
        self.assertEqual(result['status'],'current');self.assertFalse(result['isLive'])
        for private in ('latitude','longitude','_home','_extent','_exportUrl','_providerImageUrl','PRIVATE_BBOX_SENTINEL','PRIVATE_IMAGE_SENTINEL',str(self.home['latitude']),str(self.home['longitude']),'123456.789','exportImage?'):
            self.assertNotIn(private,text)
        self.assertEqual(result['sourceUrl'],n.SERVICE)
        self.assertEqual(set(result['variants']),{'near','wide'})
        self.assertEqual(result['variants']['near']['bounds']['west'],-3)
        self.assertTrue(result['variants']['near']['url'].startswith('/api/map/imagery/near?v='))
    def test_only_near_and_wide_are_served(self):
        self.seed()
        for name in ('near','wide'):
            self.assertEqual(n.get_imagery_path(name),self.cache/(name+'.jpg'))
        for bad in (None,'../home-location.json','manifest.json','near.jpg','near?x=1','%2e%2e%2fhome-location.json','/etc/passwd',str(self.state/'home-location.json')):
            self.assertIsNone(n.get_imagery_path(bad))
    def test_image_symlink_is_rejected(self):
        self.seed();p=self.cache/'near.jpg';p.unlink();p.symlink_to(self.state/'home-location.json')
        self.assertIsNone(n.get_imagery_path('near'));self.assertEqual(n.build_imagery()['status'],'unavailable')
    def test_home_mismatch_invalidates_cache(self):
        self.seed();(self.state/'home-location.json').write_text(json.dumps(dict(latitude=29.1234567,longitude=self.home['longitude'])))
        self.assertIsNone(n.get_imagery_path('near'));self.assertEqual(n.build_imagery()['variants'],{})
    def test_missing_or_invalid_home_is_unavailable(self):
        self.seed();(self.state/'home-location.json').write_text('not JSON')
        self.assertEqual(n.build_imagery()['status'],'unavailable');self.assertIsNone(n.get_imagery_path('wide'))
    def test_missing_image_invalidates_complete_pair(self):
        self.seed();(self.cache/'wide.jpg').unlink()
        self.assertEqual(n.build_imagery()['variants'],{});self.assertIsNone(n.get_imagery_path('near'))
    def test_missing_cache_startup_is_nonblocking(self):
        started=threading.Event();release=threading.Event()
        def stub():started.set();release.wait(2);return False
        with patch.object(n,'_last_attempt',0),patch.object(n,'prepare_cache',side_effect=stub) as worker:
            began=time.perf_counter();result=n.build_imagery();elapsed=time.perf_counter()-began
            self.assertLess(elapsed,.15);self.assertEqual(result['status'],'loading');self.assertTrue(started.wait(.5))
            n.build_imagery();worker.assert_called_once()
            release.set();n._worker.join(2)
    def test_cache_directory_symlink_cannot_escape_private_root(self):
        self.seed();outside=self.root/'outside';self.cache.rename(outside);self.cache.symlink_to(outside,target_is_directory=True)
        self.assertIsNone(n.get_imagery_path('near'))
    def test_manifest_symlink_is_rejected(self):
        self.seed();p=self.cache/'manifest.json';outside=self.root/'outside-manifest.json';p.rename(outside);p.symlink_to(outside)
        self.assertIsNone(n.get_imagery_path('near'))
    def test_nan_cached_home_marker_is_rejected(self):
        data=self.seed();data['_home']=dict(latitude=float('nan'),longitude=self.home['longitude']);(self.cache/'manifest.json').write_text(json.dumps(data))
        self.assertIsNone(n.get_imagery_path('near'));self.assertEqual(n.build_imagery()['variants'],{})
    def test_incomplete_variant_metadata_fails_closed(self):
        data=self.seed();data['variants']['near']={};(self.cache/'manifest.json').write_text(json.dumps(data))
        self.assertEqual(n.build_imagery()['variants'],{})


if __name__=='__main__':unittest.main(verbosity=2)
