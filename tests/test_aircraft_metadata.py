"""Offline adapter regressions. Fake published routes are synthetic examples."""
import json,sys,tempfile,threading,time,unittest
from pathlib import Path
from unittest.mock import patch
from urllib.error import HTTPError
ROOT=Path(__file__).resolve().parents[1];sys.path.insert(0,str(ROOT/'runtime'))
import aircraft_metadata as m
import companion

NOW=time.time()
AIR={'response':{'aircraft':{'mode_s':'ABC123','registration':'G-TEST','type':'Example jet','icao_type':'B738','manufacturer':'Example Manufacturer','registered_owner':'Private Trustee Name','url_photo':'https://third-party.example/photo.jpg'}}}
CALL={'response':{'flightroute':{'callsign':'EXM123','callsign_icao':'EXM123','airline':{'name':'Example Air','icao':'EXM','iata':'EX'},'origin':{'iata_code':'XYZ','name':'Example Origin','latitude':11,'longitude':22},'destination':{'icao_code':'KABC','name':'Example Destination','latitude':33,'longitude':44}}}}
ROW={'id':'abc123','hex':'abc123','callsign':'EXM123','seenSeconds':3,'observedAt':m.iso(NOW-3),'status':'current','source':'adsb.fi','icaoType':'B738','image':'type-reference.png','route':{'origin':None,'destination':None,'verified':False}}

class AdapterTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory();self.addCleanup(self.tmp.cleanup);self.clock=[NOW]
        self.e=m.AircraftMetadata(Path(self.tmp.name),lambda:self.clock[0])
        self.network=patch.object(m,'request_json',side_effect=AssertionError('No external HTTP in tests'));self.mock=self.network.start();self.addCleanup(self.network.stop)
    def seed(self):
        def response(key):return AIR if key.startswith('aircraft:') else CALL
        with patch.object(m,'request_json',side_effect=response):
            self.e.enrich([ROW],[ROW['id']]);self.e._worker.join(2)
        return self.e.enrich([ROW],[ROW['id']])
    def test_published_route_and_operator_are_qualified(self):
        value=m.normalize('callsign:EXM123',CALL,m.iso(NOW));route=value['route']
        self.assertEqual(route['origin'],'XYZ');self.assertEqual(route['destination'],'KABC')
        self.assertEqual(route['quality'],'published-callsign-route');self.assertFalse(route['verified'])
        self.assertEqual(value['operator']['name'],'Example Air');self.assertFalse(value['operator']['verified'])
        self.assertNotIn('latitude',json.dumps(value));self.assertNotIn('longitude',json.dumps(value))
    def test_registration_requires_matching_hex(self):
        self.assertEqual(m.normalize('aircraft:ABC123',AIR,m.iso(NOW))['registration'],'G-TEST')
        self.assertIsNone(m.normalize('aircraft:DEF456',AIR,m.iso(NOW)))
        value=m.normalize('aircraft:ABC123',AIR,m.iso(NOW));self.assertNotIn('Private Trustee',json.dumps(value));self.assertNotIn('url_photo',json.dumps(value))
    def test_wrong_callsign_and_missing_airports_are_not_invented(self):
        self.assertIsNone(m.normalize('callsign:EXM999',CALL,m.iso(NOW)))
        raw={'response':{'flightroute':dict(CALL['response']['flightroute'],origin=None)}}
        value=m.normalize('callsign:EXM123',raw,m.iso(NOW));self.assertNotIn('route',value);self.assertIn('operator',value)
    def test_demo_and_stale_records_never_query(self):
        for changes in ({'id':'DEMO-1'},{'callsign':'DEMO123'},{'isDemo':True},{'source':'Design sample'},{'seenSeconds':61}):
            row=dict(ROW,**changes);result,status=self.e.enrich([row],[row['id']]);self.assertNotIn('operator',result[0])
        self.mock.assert_not_called();self.assertFalse(self.e._pending)
    def test_all_selected_rows_prioritize_callsigns_under_six_request_budget(self):
        rows=[dict(ROW,id=str(i),hex='ABC12'+str(i),callsign='EXM12'+str(i)) for i in range(5)]
        with patch.object(m,'request_json',return_value={'response':'unknown'}) as source:
            self.e.enrich(rows,[r['id'] for r in rows]);self.e._worker.join(2)
            result,status=self.e.enrich(rows,[r['id'] for r in rows]);self.e._worker.join(2)
        self.assertEqual(source.call_count,6)
        self.assertTrue(all(call.args[0].startswith('callsign:') for call in source.call_args_list[:5]))
        self.assertEqual(status['selectedCount'],5);self.assertIsNone(status['maxCandidates'])
    def test_bounded_queue_progresses_across_all_commercial_rows(self):
        rows=[dict(ROW,id=str(i),hex='%06X'%(0xABC100+i),callsign='EXM'+str(100+i),registration='G-KNOWN') for i in range(20)]
        with patch.object(m,'request_json',return_value={'response':'unknown'}) as source:
            for minute in range(4):
                self.e.enrich(rows,[r['id'] for r in rows]);self.e._worker.join(2)
                self.assertLessEqual(len(self.e._pending),m.MAX_PENDING)
                self.assertLessEqual(source.call_count,(minute+1)*m.REQUESTS_PER_MINUTE)
                self.clock[0]+=61
        self.assertEqual(source.call_count,20)
        self.assertEqual(len({call.args[0] for call in source.call_args_list}),20)
        self.assertTrue(all(call.args[0].startswith('callsign:') for call in source.call_args_list))
    def test_cached_metadata_attaches_beyond_first_three(self):
        rows=[]
        for i in range(12):
            callsign='EXM'+str(200+i);row=dict(ROW,id=str(i),callsign=callsign,registration='G-KNOWN')
            payload={'response':{'flightroute':dict(CALL['response']['flightroute'],callsign=callsign,callsign_icao=callsign)}}
            self.e._routes['callsign:'+callsign]=dict(value=m.normalize('callsign:'+callsign,payload,m.iso(NOW)),lookedUpAt=m.iso(NOW),attemptedAt=m.iso(NOW),error=False)
            rows.append(row)
        result,status=self.e.enrich(rows,[r['id'] for r in rows])
        self.assertEqual(status['selectedCount'],12);self.assertTrue(all('operator' in r and r['route']['quality']=='published-callsign-route' for r in result))
        self.mock.assert_not_called()
    def test_departed_aircraft_are_removed_from_pending_queue(self):
        self.e._requests.extend([NOW]*m.REQUESTS_PER_MINUTE);self.e._pending={'callsign:EXM999':True}
        self.e.enrich([ROW],[ROW['id']]);self.e._worker.join(2)
        self.assertNotIn('callsign:EXM999',self.e._pending)
        self.e.enrich([],[]);self.e._worker.join(2)
        self.assertFalse(self.e._pending);self.mock.assert_not_called()
    def test_unselected_rows_never_query(self):
        result,status=self.e.enrich([ROW],[]);self.mock.assert_not_called();self.assertEqual(result,[ROW])
    def test_background_is_nonblocking(self):
        started=threading.Event();release=threading.Event()
        def slow(key):started.set();release.wait(2);return AIR if key.startswith('aircraft:') else CALL
        with patch.object(m,'request_json',side_effect=slow):
            begin=time.perf_counter();self.e.enrich([ROW],[ROW['id']]);self.assertLess(time.perf_counter()-begin,.15)
            self.assertTrue(started.wait(.5));release.set();self.e._worker.join(2)
    def test_repeated_dashboard_reads_do_not_requeue_inflight_lookup(self):
        for failed in (False, True):
            with self.subTest(failed=failed):
                engine=m.AircraftMetadata(Path(self.tmp.name)/str(failed),lambda:self.clock[0])
                row=dict(ROW,registration='G-KNOWN')
                started=threading.Event();release=threading.Event()
                def slow(key):
                    started.set();release.wait(2)
                    if failed:raise OSError('offline')
                    return CALL
                with patch.object(m,'request_json',side_effect=slow) as source:
                    engine.enrich([row],[row['id']])
                    try:
                        self.assertTrue(started.wait(.5))
                        for _ in range(4):engine.enrich([row],[row['id']])
                        self.assertNotIn('callsign:EXM123',engine._pending)
                    finally:
                        release.set();engine._worker.join(2)
                    self.assertFalse(engine._worker.is_alive())
                    engine.enrich([row],[row['id']])
                    self.assertEqual(source.call_count,1)
                self.assertFalse(engine._inflight)
                self.assertEqual(len(engine._requests),1)
    def test_already_refreshed_pending_key_does_not_consume_request_budget(self):
        key='callsign:EXM123'
        self.e._routes[key]=dict(value=m.normalize(key,CALL,m.iso(NOW)),lookedUpAt=m.iso(NOW),attemptedAt=m.iso(NOW),error=False)
        self.e._pending[key]=True
        self.e._run()
        self.mock.assert_not_called()
        self.assertFalse(self.e._pending);self.assertFalse(self.e._requests)
    def test_cached_lookup_preserves_position_age_and_input(self):
        result,status=self.seed();row=result[0]
        for key in ('id','hex','callsign','seenSeconds','observedAt','status','source','image','icaoType'):self.assertEqual(row[key],ROW[key])
        self.assertNotIn('operator',ROW);self.assertEqual(row['registration'],'G-TEST');self.assertIn('operator',row)
        self.assertFalse(row['route']['verified']);self.assertEqual(status['status'],'current')
    def test_missing_type_can_be_filled_without_overriding_reported_type(self):
        self.seed();result,status=self.e.enrich([dict(ROW,icaoType=None)],[ROW['id']])
        self.assertEqual(result[0]['icaoType'],'B738')
        result,status=self.e.enrich([dict(ROW,icaoType='A320')],[ROW['id']])
        self.assertEqual(result[0]['icaoType'],'A320')
    def test_routes_never_persist_and_restart_drops_them(self):
        self.seed();disk=self.e.path.read_text()
        for forbidden in ('EXM123','callsign:','origin','destination','operator','url_photo','Private Trustee'):self.assertNotIn(forbidden,disk)
        loaded=m.AircraftMetadata(Path(self.tmp.name),lambda:self.clock[0]);self.assertFalse(loaded._routes);self.assertIn('aircraft:ABC123',loaded._entries)
    def test_expired_routes_are_omitted_and_discarded(self):
        self.seed();self.clock[0]+=m.ROUTE_TTL+1
        with patch.object(m,'request_json',side_effect=OSError('offline')):
            result,status=self.e.enrich([ROW],[ROW['id']]);self.e._worker.join(2)
        self.assertNotIn('operator',result[0]);self.assertNotIn('quality',result[0]['route'])
        self.assertIsNone(self.e._routes['callsign:EXM123']['value'])
    def test_conflicting_feed_registration_is_preserved(self):
        self.seed();result,status=self.e.enrich([dict(ROW,registration='N12345')],[ROW['id']])
        self.assertEqual(result[0]['registration'],'N12345');self.assertNotIn('aircraftMetadata',result[0])
    def test_404_negative_cache_and_invalid_identifier(self):
        with patch.object(m,'request_json',side_effect=HTTPError('public',404,'missing',{},None)) as source:
            self.e.enrich([ROW],[ROW['id']]);self.e._worker.join(2);self.e.enrich([ROW],[ROW['id']])
            self.assertEqual(source.call_count,2)
        for bad in ('callsign:../SECRET','aircraft:https://evil.example','aircraft:abc123','callsign:random'):
            with self.assertRaises(ValueError):m.key_url(bad)

class IntegrationTests(unittest.TestCase):
    def test_adapter_failure_preserves_other_sources_and_health(self):
        with tempfile.TemporaryDirectory() as tmp:
            home=Path(tmp)/'home.json';home.write_text(json.dumps({'latitude':0,'longitude':0}))
            def failed(rows,ids):raise OSError('private source diagnostic')
            service=companion.DashboardService(home_file=home,nasa_provider=lambda:{'status':'unavailable','stories':[]},imagery_provider=lambda:{'status':'unavailable','variants':{}},cloud_provider=lambda:{'status':'unavailable'},metadata_provider=failed)
            try:
                service.weather=lambda:({'temperature':75},{'status':'current'})
                service.aircraft=lambda:([dict(ROW,distanceMi=1,elevation=55,altitudeFt=3000)],{'status':'current'})
                service.sky=lambda:({'sunAltitude':20},{'status':'current'})
                service.spotting_weather=lambda:({'usable':False},{'status':'unavailable'})
                result=service.dashboard()
            finally:service.pool.shutdown(wait=True)
            self.assertEqual(result['weather']['temperature'],75)
            self.assertEqual(result['sourceStatus']['aircraftMetadata']['status'],'unavailable')
            self.assertEqual(result['aircraft'][0]['observedAt'],ROW['observedAt'])
            self.assertNotIn('private source diagnostic',json.dumps(result))
    def test_metadata_cache_is_bounded_and_symlink_rejected(self):
        with tempfile.TemporaryDirectory() as tmp:
            engine=m.AircraftMetadata(Path(tmp))
            engine._entries={'aircraft:%06X'%i:{'value':None,'attemptedAt':m.iso(NOW),'lookedUpAt':m.iso(NOW),'error':False} for i in range(300)}
            engine._persist();self.assertLessEqual(len(engine._entries),m.MAX_ENTRIES)
            outside=Path(tmp)/'outside';outside.mkdir();engine.path.unlink();engine.root.rmdir();engine.root.symlink_to(outside,target_is_directory=True)
            with self.assertRaises(ValueError):engine._persist()

if __name__=='__main__':unittest.main(verbosity=2)
