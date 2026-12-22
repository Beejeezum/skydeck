import sys as _sys
from pathlib import Path as _RuntimePath
_sys.path.insert(0,str(_RuntimePath(__file__).resolve().parents[1]/'runtime'))
"""Cloud cache, privacy, local HTTP proxy and independent process-health tests."""
import hashlib,json,os,struct,sys,tempfile,threading,time,unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch
from urllib.request import urlopen
from urllib.error import HTTPError
ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/'runtime'))
import cloud_imagery as c
import companion
NAME='20263562056_GOES19-ABI-se-GEOCOLOR-2400x2400.jpg'
CLOCK=c.observation_from_filename(NAME)+240
JPEG=b'\xff\xd8\xff\xc0'+struct.pack('>H',17)+b'\x08'+struct.pack('>HH',2400,2400)+b'\x03'+b'\0'*12+b'\xff\xd9'

class CacheTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory();self.addCleanup(self.tmp.cleanup)
        self.clock=[CLOCK];self.e=c.CloudImagery(Path(self.tmp.name),lambda:self.clock[0])
    def seed(self,name=NAME):
        def response(url,limit):return ('<a href="'+name+'">frame</a>').encode() if url==c.BASE else JPEG
        with patch.object(c,'request_bytes',side_effect=response):return self.e.refresh_now()
    def test_observation_time_and_private_payload(self):
        r=self.seed();self.assertEqual(r['status'],'current');self.assertEqual(r['computedAgeSeconds'],240)
        self.assertEqual(r['observedAt'],c.utc_iso(CLOCK-240));self.assertEqual(r['fetchedAt'],c.utc_iso(CLOCK))
        self.assertEqual(r['refreshIntervalSeconds'],3600);self.assertFalse(r['isLive'])
        for hidden in ('_providerUrl','_file','latitude','longitude','home-location','bbox'):self.assertNotIn(hidden,json.dumps(r))
        self.assertTrue(r['image'].startswith('/api/clouds/image/cloud-'))
    def test_hourly_due_and_unchanged_frame(self):
        first=self.seed();self.clock[0]+=3599;self.assertFalse(self.e._due());self.clock[0]+=2;self.assertTrue(self.e._due())
        def response(url,limit):self.assertEqual(url,c.BASE);return ('<a href="'+NAME+'">same frame</a>').encode()
        with patch.object(c,'request_bytes',side_effect=response) as fetch:r=self.e.refresh_now()
        self.assertEqual(fetch.call_count,1)
        for k in ('observedAt','fetchedAt','image','generation'):self.assertEqual(r[k],first[k])
    def test_new_frame_has_versioned_url_and_old_grace(self):
        first=self.seed();self.clock[0]+=3600;second=self.seed('20263562156_GOES19-ABI-se-GEOCOLOR-2400x2400.jpg')
        self.assertNotEqual(first['image'],second['image']);self.assertEqual(second['generation'],2)
        self.assertIsNotNone(self.e.get_image_path(first['image'].rsplit('/',1)[-1]))
    def test_last_good_fallback_redaction_and_retry(self):
        first=self.seed();self.clock[0]+=3601
        with patch.object(c,'request_bytes',side_effect=OSError('private-home-secret')):r=self.e.refresh_now()
        self.assertEqual(r['image'],first['image']);self.assertEqual(r['observedAt'],first['observedAt']);self.assertEqual(r['status'],'stale')
        self.assertNotIn('private-home-secret',json.dumps(r));self.assertFalse(self.e._due())
        self.clock[0]+=601;self.assertTrue(self.e._due())
    def test_observation_age_alone_can_be_stale(self):
        self.seed();self.clock[0]+=c.STALE_SECONDS+1;self.assertEqual(self.e.snapshot(False)['status'],'stale')
    def test_bad_image_preserves_cache(self):
        first=self.seed();self.clock[0]+=3600
        def response(url,limit):return b'<a href="20263562156_GOES19-ABI-se-GEOCOLOR-2400x2400.jpg">x</a>' if url==c.BASE else b'<html>not JPEG</html>'
        with patch.object(c,'request_bytes',side_effect=response):r=self.e.refresh_now()
        self.assertEqual(r['image'],first['image']);self.assertEqual(r['status'],'stale')
    def test_nonblocking_background_startup(self):
        started=threading.Event();release=threading.Event()
        def slow(url,limit):started.set();release.wait(2);raise OSError('offline')
        with patch.object(c,'request_bytes',side_effect=slow):
            began=time.perf_counter();r=self.e.snapshot();self.assertLess(time.perf_counter()-began,.15)
            self.assertEqual(r['status'],'loading');self.assertTrue(started.wait(.5));release.set();self.e._worker.join(2)
    def test_safe_paths_symlinks_and_reload(self):
        r=self.seed();sid=r['image'].rsplit('/',1)[-1];p=self.e.get_image_path(sid);self.assertIsNotNone(p)
        self.assertEqual(c.CloudImagery(Path(self.tmp.name),lambda:self.clock[0]).snapshot(False)['image'],r['image'])
        for bad in ('../manifest.json','..%2Fsecret',sid+'.jpg',sid+'/..',None):self.assertIsNone(self.e.get_image_path(bad))
        p.unlink();p.symlink_to(Path(self.tmp.name)/'private.json');self.assertIsNone(self.e.get_image_path(sid))
        self.assertEqual(c.CloudImagery(Path(self.tmp.name)).snapshot(False)['status'],'unavailable')
    def test_allowlisted_sources_and_valid_observation_dates(self):
        for bad in ('http://cdn.star.nesdis.noaa.gov/GOES19/ABI/SECTOR/se/GEOCOLOR/','https://evil.example/image.jpg','https://cdn.star.nesdis.noaa.gov.evil.example/x',c.BASE+'latest.jpg',c.BASE+'../private.jpg'):
            with self.assertRaises(ValueError):c.checked_url(bad)
        with self.assertRaises(ValueError):c.observation_from_filename('20263662056_GOES19-ABI-se-GEOCOLOR-2400x2400.jpg')
    def test_bounded_cache_refuses_excess_bytes(self):
        with patch.object(c,'MAX_CACHE_BYTES',1):r=self.seed()
        self.assertEqual(r['status'],'unavailable');self.assertNotIn('image',r)
        self.assertEqual(list(self.e.root.glob('cloud-*.jpg')),[])
    def test_corrupt_observation_marker_cannot_reload(self):
        self.seed();data=json.loads(self.e.manifest.read_text())
        data['current']['observedAt']='2026-12-21T20:56:00Z';self.e.manifest.write_text(json.dumps(data))
        self.assertEqual(c.CloudImagery(Path(self.tmp.name)).snapshot(False)['status'],'unavailable')
    def test_future_listing_does_not_replace_cache(self):
        first=self.seed()
        with patch.object(c,'request_bytes',return_value=b'<a href="20263562356_GOES19-ABI-se-GEOCOLOR-2400x2400.jpg">future</a>'):r=self.e.refresh_now()
        self.assertEqual(first['image'],r['image']);self.assertEqual(r['status'],'stale')

class RouteAndHealthTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory();self.addCleanup(self.tmp.cleanup)
        self.e=c.CloudImagery(Path(self.tmp.name),lambda:CLOCK)
        def response(url,limit):return ('<a href="'+NAME+'">x</a>').encode() if url==c.BASE else JPEG
        with patch.object(c,'request_bytes',side_effect=response):self.result=self.e.refresh_now()
        self.patch=patch.object(c,'engine',return_value=self.e);self.patch.start();self.addCleanup(self.patch.stop)
        self.server=companion.ThreadingHTTPServer(('127.0.0.1',0),companion.SkyDeckHandler)
        self.server.daemon_threads=True;self.server.started_monotonic=time.monotonic()-7
        self.server.dashboard_service=SimpleNamespace(_health_source_status={'clouds':{'status':'stale','fetchedAt':c.utc_iso(time.time()-90),'error':'private raw error','latitude':44}},dashboard=lambda: (_ for _ in ()).throw(OSError('providers down')))
        self.worker=threading.Thread(target=self.server.serve_forever,daemon=True);self.worker.start();self.addCleanup(self.stop)
        self.base='http://127.0.0.1:'+str(self.server.server_port)
    def stop(self):self.server.shutdown();self.server.server_close();self.worker.join(2)
    def test_proxy_hash_headers_and_invalid_ids(self):
        with urlopen(self.base+self.result['image'],timeout=3) as r:
            body=r.read();self.assertEqual(r.status,200);self.assertEqual(r.headers['Content-Type'],'image/jpeg');self.assertEqual(r.headers['X-Content-Type-Options'],'nosniff');self.assertEqual(hashlib.sha256(body).hexdigest(),self.result['imageSha256']);self.assertEqual(r.headers['Cache-Control'],'private, max-age=3600')
        for bad in ('unknown','..%2Fhome-location.json'):
            with self.assertRaises(HTTPError) as exc:urlopen(self.base+'/api/clouds/image/'+bad,timeout=3)
            self.assertEqual(exc.exception.code,404)
    def test_health_independent_of_failed_providers(self):
        with patch.dict(os.environ,{'SKY_DECK_RELEASE_VERSION':'test-release-1'}),urlopen(self.base+'/api/health',timeout=3) as r:data=json.load(r)
        self.assertEqual(data['service'],'sky-deck');self.assertEqual(data['status'],'ok');self.assertEqual(data['version'],'test-release-1');self.assertGreaterEqual(data['uptimeSeconds'],7)
        self.assertEqual(data['sources']['clouds']['status'],'stale');self.assertGreaterEqual(data['sources']['clouds']['cacheAgeSeconds'],89)
        self.assertNotIn('private',json.dumps(data));self.assertNotIn('latitude',json.dumps(data))
    def test_cloud_failure_does_not_break_dashboard(self):
        home=Path(self.tmp.name)/'home.json';home.write_text(json.dumps({'latitude':0,'longitude':0}))
        def failed():raise OSError('private failure detail')
        service=companion.DashboardService(home_file=home,nasa_provider=lambda:{'status':'unavailable','stories':[]},imagery_provider=lambda:{'status':'unavailable','variants':{}},cloud_provider=failed, metadata_provider=lambda rows,ids:(rows,{'status':'unavailable'}))
        try:
            service.weather=lambda:({'temperature':75},{'status':'current'})
            service.aircraft=lambda:([],{'status':'current'})
            service.sky=lambda:({'sunAltitude':20},{'status':'current'})
            r=service.dashboard()
        finally:service.pool.shutdown(wait=True)
        self.assertEqual(r['weather']['temperature'],75);self.assertEqual(r['clouds']['status'],'unavailable')
        self.assertEqual(r['sourceStatus']['clouds']['status'],'unavailable');self.assertNotIn('private failure detail',json.dumps(r))
    def test_static_code_revalidates_without_changing_photo_cache(self):
        for path in ('/assets/ambient.js','/assets/ambient.css','/assets/nasa-stories.json'):
            with urlopen(self.base+path,timeout=3) as r:self.assertEqual(r.headers.get('Cache-Control'),'no-cache')

if __name__=='__main__':unittest.main(verbosity=2)
