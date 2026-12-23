"""Synthetic-only current-flight, credentials and durable paid-budget tests."""
import copy,hashlib,json,os,sys,tempfile,threading,unittest
from datetime import datetime,timezone
from pathlib import Path
from unittest.mock import patch
from urllib.error import HTTPError
ROOT=Path(__file__).resolve().parents[1];sys.path.insert(0,str(ROOT/'runtime'))
import aerodatabox as a
NOW=datetime(2026,12,22,17,tzinfo=timezone.utc).timestamp()
KEY='synthetic-test-key-0123456789ABCDEF'
TAG=hashlib.sha256(KEY.encode()).hexdigest()
ROW=dict(id='abc123',hex='abc123',callsign='EXM123',registration='G-TEST',seenSeconds=2,observedAt=a.iso(NOW-2),altitudeFt=5000,icaoType='A320',source='adsb.fi',trafficEligible=True,rasterEastNm=0,rasterNorthNm=0)
def times(value):return dict(utc=a.iso(value),local=datetime.fromtimestamp(value,a.ZoneInfo('America/New_York')).isoformat())
def flight(**changes):
    value=dict(number='EX123',callSign='EXM123',status='EnRoute',codeshareStatus='IsOperator',lastUpdatedUtc=a.iso(NOW-100),
      aircraft=dict(modeS='ABC123',reg='G-TEST',registeredOwner='PRIVATE OWNER'),airline=dict(name='Example Air',icao='EXM',iata='EX',owner='PRIVATE AIRLINE OWNER'),
      departure=dict(airport=dict(iata='AAA',icao='KAAA',name='Origin Airport',municipalityName='Origin City',location=dict(lat=11,lon=22)),quality=['Basic','Live'],scheduledTime=times(NOW-1200),runwayTime=times(NOW-600)),
      arrival=dict(airport=dict(iata='BBB',icao='KBBB',name='Destination Airport',municipalityName='Destination City',location=dict(lat=33,lon=44)),quality=['Live'],revisedTime=times(NOW+3600)),
      location=dict(lat=0,lon=0,altitude=dict(feet=5000),groundSpeed=dict(kt=400),reportedAtUtc=a.iso(NOW-5)),flightPlan=dict(route='PRIVATE FLIGHT PLAN'))
    value.update(changes);return value

class MatchingTests(unittest.TestCase):
    def setUp(self):self.key=a.candidate_key(ROW,NOW,a.ZoneInfo('America/New_York'))
    def match(self,payload,row=None,observer=None):return a.select_current_flight(payload,row or ROW,self.key,NOW,observer)
    def test_unique_current_match_sanitizes_and_dates(self):
        value=self.match([flight()]);route=value['route']
        self.assertTrue(route['verified']);self.assertEqual(route['quality'],'current-flight-match')
        self.assertEqual(route['sourceUrl'],a.DOCS);self.assertEqual(route['date'],'2026-12-22')
        self.assertEqual((route['origin'],route['destination']),('AAA','BBB'));self.assertEqual(route['destinationCity'],'Destination City')
        self.assertLessEqual(a.timestamp(route['expiresAt'])-NOW,300)
        self.assertEqual(route['matchedAt'],a.iso(NOW));self.assertEqual(route['status'],'EnRoute')
        text=json.dumps(value)
        for secret in ('PRIVATE','flightPlan','latitude','longitude','"lat"','"lon"','api.aerodatabox.com','X-Api-Key',KEY):self.assertNotIn(secret,text)
    def test_not_first_result_and_ambiguous_current_flights_hidden(self):
        old=flight();old['location']['reportedAtUtc']=a.iso(NOW-400)
        self.assertIsNotNone(self.match([old,flight()]))
        self.assertIsNone(self.match([flight(),flight(number='EX124')]))
        self.assertIsNone(self.match([flight(),flight()]))
    def test_reused_callsign_different_hex_or_registration_hidden(self):
        for craft in (dict(modeS='DEF456',reg='G-TEST'),dict(modeS='ABC123',reg='G-OTHER')):
            self.assertIsNone(self.match([flight(aircraft=craft)]))
        self.assertIsNone(self.match([flight(callSign='EXM999')]))
        self.assertIsNone(self.match([flight(callSign=None)]))
    def test_missing_old_future_or_ground_position_hidden(self):
        for location in (None,{},dict(lat=0,lon=0,altitude={'feet':0},reportedAtUtc=a.iso(NOW-1)),dict(lat=0,lon=0,altitude={'feet':5000},reportedAtUtc=a.iso(NOW-301)),dict(lat=0,lon=0,altitude={'feet':5000},reportedAtUtc=a.iso(NOW+30))):
            self.assertIsNone(self.match([flight(location=location)]))
    def test_past_future_cancelled_or_marketing_trip_hidden(self):
        for status in ('Expected','Arrived','Canceled','Unknown'):
            self.assertIsNone(self.match([flight(status=status)]))
        self.assertIsNone(self.match([flight(codeshareStatus='IsCodeshared')]))
        old=flight();old['departure']['runwayTime']=times(NOW-80000);old['arrival']['revisedTime']=times(NOW-70000)
        self.assertIsNone(self.match([old]))
        future=flight();future['departure']['runwayTime']=times(NOW+3600)
        self.assertIsNone(self.match([future]))
    def test_departed_and_approaching_can_be_current(self):
        for status in ('Departed','Approaching'):self.assertIsNotNone(self.match([flight(status=status)]))
    def test_dated_local_day_required_while_basic_quality_needs_fresh_position(self):
        wrong=flight();wrong['departure']['scheduledTime']['local']='2026-12-21T10:00-05:00';wrong['departure']['runwayTime']['local']='2026-12-21T10:30-05:00';wrong['arrival']['revisedTime']['local']='2026-12-21T12:00-05:00'
        self.assertIsNone(self.match([wrong]))
        basic=flight();basic['departure']['quality']=['Basic'];basic['arrival']['quality']=['Basic']
        self.assertIsNotNone(self.match([basic]))
        basic['location']=None;self.assertIsNone(self.match([basic]))
    def test_private_position_comparison_rejects_distant_match(self):
        self.assertIsNotNone(self.match([flight()],observer=(0,0)))
        wrong=flight();wrong['location']['lat']=40;wrong['location']['lon']=50
        self.assertIsNone(self.match([wrong],observer=(0,0)))
    def test_no_callsign_needs_spatial_evidence(self):
        row=dict(ROW,callsign=None);key=a.candidate_key(row,NOW,a.ZoneInfo('America/New_York'))
        self.assertIsNone(a.select_current_flight([flight()],row,key,NOW))
        self.assertIsNotNone(a.select_current_flight([flight()],row,key,NOW,(0,0)))
    def test_caller_identity_age_ground_and_demo_gates(self):
        for changes in ({'seenSeconds':31},{'observedAt':a.iso(NOW-60)},{'id':'DEMO-1'},{'altitudeFt':0},{'ground':True},{'hex':'../x'},{'trafficEligible':False}):
            self.assertIsNone(a.candidate_key(dict(ROW,**changes),NOW,a.ZoneInfo('America/New_York')))
    def test_utc_parser_accepts_offsets_and_space_not_naive(self):
        self.assertEqual(a.timestamp('2026-12-22 12:00:00-05:00'),NOW)
        self.assertIsNone(a.timestamp('2026-12-22 12:00:00'))
    def test_provider_utc_fields_accept_real_minute_precision_without_offset(self):
        expected=datetime(2026,12,23,2,32,tzinfo=timezone.utc).timestamp()
        self.assertEqual(a.provider_utc_timestamp('2026-12-23 02:32'),expected)
        self.assertIsNone(a.timestamp('2026-12-23 02:32'))
        self.assertEqual(a.provider_utc_timestamp('2026-12-23T02:32:15.125'),expected+15.125)
        self.assertEqual(a.provider_utc_timestamp('2026-12-22 21:32:00-05:00'),expected)
        for value in ('2026-12-23','2026-12-23 25:32','2026/12/23 02:32','tomorrow',None):
            self.assertIsNone(a.provider_utc_timestamp(value))
    def test_naive_utc_provider_trip_matches_and_expires_from_observation(self):
        value=flight(lastUpdatedUtc='2026-12-22 14:46')
        value['location']['reportedAtUtc']='2026-12-22 16:59'
        value['departure']['runwayTime']['utc']='2026-12-22 16:54'
        value['arrival']['revisedTime']['utc']='2026-12-22 18:50'
        result=self.match([value],observer=(0,0))
        self.assertIsNotNone(result)
        self.assertEqual(result['route']['departureAt'],'2026-12-22T16:54:00Z')
        self.assertEqual(result['route']['expiresAt'],'2026-12-22T17:04:00Z')
        self.assertEqual(result['route']['arrivalAt'],'2026-12-22T18:50:00Z')
        value['location']['lat']=1
        self.assertIsNone(self.match([value],observer=(0,0)))
    def test_naive_utc_provider_old_future_and_invalid_times_still_rejected(self):
        for reported in ('2026-12-22 16:54','2026-12-22 17:02','2026-12-22'):
            value=flight();value['location']['reportedAtUtc']=reported
            self.assertIsNone(self.match([value]))
        self.assertIsNone(self.match([flight(lastUpdatedUtc='2026-12-22 17:02')]))
        value=flight();value['departure']['runwayTime']['utc']='2026-12-22 18:00'
        self.assertIsNone(self.match([value]))
    def test_zero_adjusted_altitude_uses_valid_positive_pressure_altitude(self):
        value=flight();value['location']['altitude']={'feet':0.0}
        value['location']['pressureAltitude']={'feet':13400.0}
        value['location']['reportedAtUtc']='2026-12-22 16:59'
        self.assertIsNotNone(self.match([value],observer=(0,0)))
        value['location'].pop('altitude')
        self.assertIsNotNone(self.match([value],observer=(0,0)))
        value['status']='Arrived'
        self.assertIsNone(self.match([value],observer=(0,0)))
    def test_both_invalid_or_ground_provider_altitudes_still_rejected(self):
        for adjusted,pressure in ((0,0),(0,-5),(float('nan'),float('inf')),(100001,100002),(None,None)):
            value=flight();value['location']['altitude']={'feet':adjusted};value['location']['pressureAltitude']={'feet':pressure}
            self.assertIsNone(self.match([value]))
        value=flight();value['location']['pressureAltitude']={'feet':0}
        self.assertIsNotNone(self.match([value]))

class PrivateStateTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory();self.addCleanup(self.tmp.cleanup);self.state=Path(self.tmp.name);self.clock=[NOW];self.ledger=a.UsageLedger(self.state,lambda:self.clock[0])
    def key_file(self,value=KEY):
        path=self.state/a.KEY_NAME;path.write_text(value);path.chmod(0o600);return path
    def test_key_contract_env_and_permissions(self):
        self.assertIsNone(a.read_key(self.state,{}));path=self.key_file(' \n'+KEY+'\n');self.assertEqual(a.read_key(self.state,{}),KEY)
        self.assertEqual(a.read_key(self.state,{a.KEY_ENV:KEY+'-new'}),KEY+'-new');path.chmod(0o644)
        with self.assertRaises(a.Blocked):a.read_key(self.state,{})
        for value in ('short','x'*513,KEY+'\x00',KEY+' inside',KEY+'é'):
            with self.assertRaises(a.Blocked):a.validate_key(value)
    def test_symlink_oversize_and_hardlinked_key_rejected(self):
        path=self.key_file();other=self.state/'other';path.rename(other);path.symlink_to(other)
        with self.assertRaises(a.Blocked):a.read_key(self.state,{})
        path.unlink();os.link(other,path)
        with self.assertRaises(a.Blocked):a.read_key(self.state,{})
        path.unlink();other.unlink();self.key_file('x'*1025)
        with self.assertRaises(a.Blocked):a.read_key(self.state,{})
    def test_budget_reserved_and_survives_restart(self):
        first=self.ledger.reserve(TAG);second=a.UsageLedger(self.state,lambda:self.clock[0]).reserve(TAG)
        self.assertEqual(first['dailyUsed'],1);self.assertEqual(second['monthlyUsed'],2);self.assertEqual(second['reservedUnits'],4)
        self.assertEqual(self.ledger.path.stat().st_mode&0o777,0o600)
        self.assertEqual(json.loads(self.ledger.path.read_text())['lifetime'],2);self.assertNotIn(KEY,self.ledger.path.read_text())
    @patch.object(a,'PACING_INTERVAL_SECONDS',1)
    @patch.object(a,'PACING_BURST',6)
    def test_rolling_minute_limit_survives_new_instance(self):
        for _ in range(6):self.ledger.reserve(TAG)
        with self.assertRaisesRegex(a.Blocked,'request-rate-limited'):a.UsageLedger(self.state,lambda:self.clock[0]).reserve(TAG)
        self.clock[0]+=61;self.assertEqual(self.ledger.reserve(TAG)['dailyUsed'],7)
    def test_day_and_month_limits_and_rollover(self):
        self.ledger.reserve(TAG);data=json.loads(self.ledger.path.read_text());data.update(daily=500,monthly=500,lifetime=500);self.ledger.path.write_text(json.dumps(data))
        with self.assertRaisesRegex(a.Blocked,'usage-budget-exhausted'):self.ledger.reserve(TAG)
        self.clock[0]+=86400;self.assertEqual(self.ledger.reserve(TAG)['dailyUsed'],1)
        data=json.loads(self.ledger.path.read_text());data.update(monthly=16000,lifetime=16000);self.ledger.path.write_text(json.dumps(data))
        with self.assertRaisesRegex(a.Blocked,'usage-budget-exhausted'):self.ledger.reserve(TAG)
        self.clock[0]=datetime(2027,1,1,tzinfo=timezone.utc).timestamp();result=self.ledger.reserve(TAG)
        self.assertEqual(result['monthlyUsed'],1);self.assertEqual(result['dailyUsed'],1)
    def test_invalid_missing_and_unwritable_ledger_fail_closed(self):
        self.ledger.reserve(TAG);self.ledger.path.write_text('{broken')
        with self.assertRaises(a.Blocked):self.ledger.reserve(TAG)
        self.ledger.path.unlink()
        with self.assertRaisesRegex(a.Blocked,'missing-usage-ledger'):self.ledger.reserve(TAG)
        with tempfile.TemporaryDirectory() as second:
            ledger=a.UsageLedger(Path(second),lambda:NOW)
            with patch.object(a,'atomic',side_effect=OSError('PRIVATE ERROR')):
                with self.assertRaises(a.Blocked):ledger.reserve(TAG)
    def test_auth_pause_persists_and_key_rotation_preserves_counts(self):
        self.ledger.reserve(TAG);self.ledger.pause(TAG,401)
        with self.assertRaisesRegex(a.Blocked,'paused'):a.UsageLedger(self.state,lambda:self.clock[0]).reserve(TAG)
        value=self.ledger.reserve(hashlib.sha256((KEY+'new').encode()).hexdigest())
        self.assertEqual(value['dailyUsed'],2);self.assertIsNone(json.loads(self.ledger.path.read_text())['paused'])
    def test_ledger_symlink_and_clock_rollback_rejected(self):
        self.ledger.reserve(TAG);self.clock[0]-=10
        with self.assertRaises(a.Blocked):self.ledger.reserve(TAG)
        self.clock[0]=NOW;outside=self.state/'outside';self.ledger.path.rename(outside);self.ledger.path.symlink_to(outside)
        with self.assertRaises(a.Blocked):self.ledger.reserve(TAG)

class EngineTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory();self.state=Path(self.tmp.name);self.clock=[NOW]
        self.env={a.KEY_ENV:KEY};self.calls=[]
        self.engine=a.AeroDataBox(self.state,lambda:self.clock[0],self.fake,self.env)
        self.addCleanup(self.cleanup_engine)
        # Initialize the credential tag before a test sets _defer_until: first
        # credential discovery intentionally resets that deadline in production.
        self.engine._credential()
    def cleanup_engine(self):
        with self.engine._lock:
            self.engine._lookup_keys.clear();self.engine._pending.clear();self.engine._focus_until=0
            worker=self.engine._worker
        if worker:
            worker.join(3)
            self.assertFalse(worker.is_alive(),'Provider fixture worker did not stop before state cleanup')
        self.tmp.cleanup()
    def row(self,hex_code='ABC123'):
        return dict(ROW,id=hex_code.lower(),hex=hex_code,callsign='EXM'+hex_code[-3:],observedAt=a.iso(self.clock[0]-2))
    def fake(self,url,secret):
        self.assertEqual(secret,self.env[a.KEY_ENV]);self.assertNotIn(secret,url)
        self.assertTrue(self.engine.ledger.path.is_file())
        reserved=json.loads(self.engine.ledger.path.read_text());self.assertGreaterEqual(reserved['daily'],len(self.calls)+1)
        self.assertEqual(reserved['version'],2);self.assertGreater(reserved['paceTat'],self.clock[0])
        self.calls.append(url);hex_code=url.split('/')[5] if False else a.urllib.parse.urlsplit(url).path.split('/')[3]
        value=flight(callSign='EXM'+hex_code[-3:],aircraft={'modeS':hex_code,'reg':'G-TEST'})
        value['location']['reportedAtUtc']=a.iso(self.clock[0]-5)
        return [value]
    def step(self,rows=None,lookup_ids=None):
        rows=rows or [self.row()];ids=[r['id'] for r in rows]
        self.engine.enrich(rows,ids,lookup_ids)
        if self.engine._worker:self.engine._worker.join(3)
        return self.engine.enrich(rows,ids,lookup_ids)
    def test_reserved_current_route_and_no_route_files(self):
        result,status=self.step();self.assertTrue(result[0]['route']['verified']);self.assertEqual(status['status'],'current')
        self.assertEqual(len(self.calls),1)
        for path in self.state.iterdir():
            if path.is_file():
                body=path.read_bytes()
                for secret in (KEY.encode(),b'EX123',b'Origin City',b'PRIVATE OWNER',b'flightPlan'):self.assertNotIn(secret,body)
        self.assertEqual(json.loads(self.engine.ledger.path.read_text())['monthly'],1)
    def test_cleanup_joins_inflight_worker_before_removing_state(self):
        started=threading.Event();release=threading.Event();original=self.fake
        def slow(url,key):started.set();release.wait(2);return original(url,key)
        self.engine.fetcher=slow;row=self.row();self.engine.enrich([row],[row['id']],[row['id']])
        timer=threading.Timer(.03,release.set)
        try:
            self.assertTrue(started.wait(.5));timer.start();self.cleanup_engine()
            self.assertFalse(self.engine._worker.is_alive());self.assertFalse(self.state.exists())
            self.assertEqual(len(self.calls),1)
        finally:release.set();timer.cancel()
    def test_missing_key_recognizes_new_file_without_restart(self):
        self.env.clear();result,status=self.step();self.assertEqual(status['status'],'not-configured');self.assertFalse(self.calls)
        path=self.state/a.KEY_NAME;path.write_text(KEY);path.chmod(0o600)
        original=self.engine.fetcher
        def source(url,secret):
            self.env[a.KEY_ENV]=KEY
            return original(url,secret)
        self.engine.fetcher=source
        result,status=self.step();self.assertEqual(status['status'],'current');self.assertEqual(len(self.calls),1)
    def test_failures_redact_and_bad_ledger_prevents_transport(self):
        self.engine.fetcher=lambda url,key:(_ for _ in ()).throw(OSError(KEY+' https://private.example/secret'))
        result,status=self.step();self.assertNotIn(KEY,json.dumps(status));self.assertNotIn('private.example',json.dumps(status))
        self.assertNotIn('current-flight-match',json.dumps(result))
        self.engine.ledger.path.write_text('invalid');self.clock[0]+=601;self.engine.fetcher=self.fake
        result,status=self.step();self.assertFalse(self.calls);self.assertEqual(status['error'],'invalid-usage-ledger')
    def test_auth_pause_restart_and_rotation_preserve_budget(self):
        def rejected(url,key):self.calls.append('auth');raise HTTPError(url,401,KEY,{},None)
        self.engine.fetcher=rejected;self.step();self.assertEqual(len(self.calls),1)
        self.engine=a.AeroDataBox(self.state,lambda:self.clock[0],self.fake,self.env)
        result,status=self.step();self.assertEqual(status['status'],'paused');self.assertEqual(len(self.calls),1)
        self.env[a.KEY_ENV]=KEY+'-rotated'
        # The fake validates total reservations, including the failed first call.
        result,status=self.step();self.assertEqual(status['status'],'current');self.assertEqual(len(self.calls),2)
        self.assertEqual(json.loads(self.engine.ledger.path.read_text())['daily'],2)
    def test_inflight_deduplication_and_input_unchanged(self):
        started=threading.Event();release=threading.Event();row=self.row();before=copy.deepcopy(row)
        def slow(url,key):started.set();release.wait(2);return self.fake(url,key)
        self.engine.fetcher=slow
        self.engine.enrich([row],[row['id']])
        try:
            self.assertTrue(started.wait(.5))
            for _ in range(4):self.engine.enrich([row],[row['id']])
            self.assertFalse(self.engine._pending)
        finally:release.set();self.engine._worker.join(3)
        self.assertEqual(len(self.calls),1);self.assertEqual(row,before);self.assertFalse(self.engine._inflight)
    @patch.object(a,'PACING_INTERVAL_SECONDS',1)
    @patch.object(a,'PACING_BURST',6)
    def test_local_rate_limit_leaves_unrequested_candidates_due(self):
        rows=[self.row('%06X'%i) for i in range(0x100,0x108)]
        result,status=self.step(rows);self.assertEqual(len(self.calls),6)
        self.assertEqual(len(self.engine._cache),6)
        self.assertTrue(all(self.engine._due(key,self.clock[0]) for key in list(self.engine._wanted)[6:]))
        self.clock[0]+=61;rows=[dict(r,observedAt=a.iso(self.clock[0]-2)) for r in rows]
        result,status=self.step(rows);self.assertEqual(len(self.calls),8);self.assertTrue(all(r['route']['verified'] for r in result))
    def test_451_is_per_flight_not_auth_pause(self):
        original=self.fake
        def source(url,key):
            if '/ABC123/' in url:self.calls.append('legal');raise HTTPError(url,451,'restricted',{},None)
            return original(url,key)
        self.engine.fetcher=source;rows=[self.row(),self.row('ABC124')]
        result,status=self.step(rows)
        self.assertNotIn('current-flight-match',json.dumps(result[0]));self.assertTrue(result[1]['route']['verified'])
        self.assertIsNone(json.loads(self.engine.ledger.path.read_text())['paused'])
    def test_429_defers_without_per_aircraft_negative_cache(self):
        def limited(url,key):self.calls.append('rate');raise HTTPError(url,429,'limited',{'Retry-After':'120'},None)
        self.engine.fetcher=limited;self.step();self.assertEqual(len(self.calls),1);self.assertFalse(self.engine._cache)
        self.assertIsNone(json.loads(self.engine.ledger.path.read_text())['paused'])
        self.clock[0]+=60;self.step();self.assertEqual(len(self.calls),1)
        self.clock[0]+=61;self.engine.fetcher=self.fake;result,status=self.step()
        self.assertEqual(status['status'],'current');self.assertEqual(len(self.calls),2)
    def test_expired_and_identity_conflicting_cache_never_attaches(self):
        result,status=self.step();cached=copy.deepcopy(result[0]);self.clock[0]+=296
        result,status=self.engine.enrich([dict(cached,observedAt=a.iso(self.clock[0]-2))],[cached['id']])
        self.assertNotIn('route',result[0])
        conflict=self.row();conflict['registration']='G-OTHER'
        result,status=self.step([conflict]);self.assertNotIn('current-flight-match',json.dumps(result))
    def test_memory_cache_bound_and_demo_does_not_reserve(self):
        with patch.object(a,'MAX_CACHE',2):
            for hex_code in ('ABC123','ABC124','ABC125'):self.step([self.row(hex_code)])
        self.assertEqual(len(self.engine._cache),2)
        before=len(self.calls);row=dict(self.row('ABC126'),id='DEMO-1')
        result,status=self.engine.enrich([row],['DEMO-1']);self.assertEqual(len(self.calls),before)
    def test_success_refresh_follows_provider_expiry(self):
        original=self.fake
        def aged(url,key):
            value=original(url,key);value[0]['location']['reportedAtUtc']=a.iso(self.clock[0]-240)
            return value
        self.engine.fetcher=aged
        result,status=self.step();entry=next(iter(self.engine._cache.values()))
        self.assertEqual(entry['nextAt'],NOW+60)
        self.assertEqual(a.timestamp(result[0]['route']['expiresAt']),NOW+60)
        self.clock[0]+=61;result,status=self.step()
        self.assertEqual(len(self.calls),2);self.assertTrue(result[0]['route']['verified'])
    def test_almost_stale_success_has_one_minute_retry_floor(self):
        original=self.fake
        def aged(url,key):
            value=original(url,key);value[0]['location']['reportedAtUtc']=a.iso(self.clock[0]-299)
            return value
        self.engine.fetcher=aged
        result,status=self.step();entry=next(iter(self.engine._cache.values()))
        self.assertEqual(entry['nextAt'],NOW+60)
        self.assertEqual(a.timestamp(result[0]['route']['expiresAt']),NOW+1)
        self.clock[0]+=2;result,status=self.step()
        self.assertNotIn('route',result[0]);self.assertEqual(len(self.calls),1)
        self.clock[0]+=58;self.step();self.assertEqual(len(self.calls),2)
    @patch.object(a,'PACING_INTERVAL_SECONDS',1)
    @patch.object(a,'PACING_BURST',6)
    def test_new_sourced_commercial_callsigns_precede_tail_numbers_and_military(self):
        ga=[dict(self.row('%06X'%i),callsign='N'+str(i)) for i in range(0x100,0x106)]
        operator=dict(name='Example Air',sourceUrl='https://api.adsbdb.com/v0/callsign/EXM123')
        commercial=[dict(self.row('%06X'%i),operator=operator) for i in range(0x200,0x202)]
        military=dict(self.row('000300'),operator=dict(name='US Air Force',sourceUrl=operator['sourceUrl']))
        self.step(ga+[military]+commercial)
        looked_up=[a.urllib.parse.urlsplit(url).path.split('/')[3] for url in self.calls]
        self.assertEqual(looked_up[:2],['000200','000201']);self.assertEqual(len(looked_up),6)
        self.assertEqual(a.request_priority(dict(commercial[0],operator={'name':'Unattributed Air'})),1)
        self.assertEqual(a.request_priority(military),2)
    @patch.object(a,'PACING_INTERVAL_SECONDS',1)
    @patch.object(a,'PACING_BURST',6)
    def test_waiting_fifo_survives_throttle_ahead_of_new_priority_aircraft(self):
        rows=[dict(self.row('%06X'%i),callsign='N'+str(i)) for i in range(0x100,0x108)]
        self.step(rows);self.assertEqual(len(self.engine._pending),2)
        self.clock[0]+=61
        rows=[dict(row,observedAt=a.iso(self.clock[0]-2)) for row in rows]
        priority=dict(self.row('000200'),operator=dict(name='Example Air',sourceUrl='https://api.adsbdb.com/v0/callsign/EXM200'))
        self.step([priority]+rows)
        looked_up=[a.urllib.parse.urlsplit(url).path.split('/')[3] for url in self.calls]
        self.assertEqual(looked_up[6:9],['000106','000107','000200'])
    def test_focused_lookups_retain_both_regional_current_routes(self):
        rows=[self.row('ABC123'),self.row('ABC124')]
        result,status=self.step(rows,[rows[0]['id']])
        self.assertEqual(len(self.calls),1);self.assertIn('route',result[0]);self.assertNotIn('route',result[1])
        result,status=self.step(rows,[rows[1]['id']])
        self.assertEqual(len(self.calls),2);self.assertEqual(status['matchedCount'],2)
        self.assertTrue(all(row['route']['verified'] for row in result))
        result,status=self.step(rows,[])
        self.assertEqual(len(self.calls),2);self.assertEqual(status['matchedCount'],2)
    def test_empty_and_unknown_focus_do_not_reserve_paid_calls(self):
        rows=[self.row()]
        for focus in ([],['unknown'],['DEMO-1']):
            result,status=self.step(rows,focus)
            self.assertFalse(self.calls);self.assertFalse(self.engine._pending)
            self.assertFalse(self.engine.ledger.path.exists())
        self.assertEqual(len(self.engine._wanted),1)
    def test_focus_change_prunes_waiting_work_but_inflight_can_finish(self):
        started=threading.Event();release=threading.Event();original=self.fake
        rows=[self.row('ABC123'),self.row('ABC124')];ids=[row['id'] for row in rows]
        def slow(url,key):started.set();release.wait(2);return original(url,key)
        self.engine.fetcher=slow
        self.engine.enrich(rows,ids,ids)
        try:
            self.assertTrue(started.wait(.5));self.assertEqual(len(self.engine._pending),1)
            self.engine.enrich(rows,ids,[ids[0]])
            self.assertFalse(self.engine._pending)
        finally:release.set();self.engine._worker.join(3)
        result,status=self.engine.enrich(rows,ids,[])
        self.assertEqual(len(self.calls),1);self.assertIn('route',result[0]);self.assertNotIn('route',result[1])
        self.assertEqual(status['matchedCount'],1)
    def test_neutral_reads_preserve_another_viewers_pending_focus_and_do_not_renew(self):
        started=threading.Event();release=threading.Event();original=self.fake
        rows=[self.row('ABC123'),self.row('ABC124')];ids=[row['id'] for row in rows]
        def slow(url,key):started.set();release.wait(2);return original(url,key)
        self.engine.fetcher=slow;self.engine.enrich(rows,ids,ids)
        try:
            self.assertTrue(started.wait(.5));expires=self.engine._focus_until
            self.engine.enrich([],[],[])
            self.assertEqual(self.engine._focus_until,expires)
            self.assertEqual(len(self.engine._pending),1)
            self.assertEqual(len(self.engine._lookup_keys),2)
            self.engine.enrich(rows,ids,[])
            self.assertEqual(self.engine._focus_until,expires)
            self.assertEqual(len(self.engine._pending),1)
        finally:release.set();self.engine._worker.join(3)
        result,status=self.engine.enrich(rows,ids,[])
        self.assertEqual(len(self.calls),2);self.assertEqual(status['matchedCount'],2)
        self.assertTrue(all(row['route']['verified'] for row in result))
    def test_passive_and_unknown_focus_cannot_extend_expired_lease(self):
        self.engine._defer_until=NOW+60
        rows=[self.row()];ids=[rows[0]['id']]
        self.engine.enrich(rows,ids,ids);expires=self.engine._focus_until
        self.assertIsNone(self.engine._worker,'The deferred fixture must not start a writer')
        self.assertEqual(expires,NOW+35)
        for elapsed,focus in ((15,[]),(20,['unknown']),(35,[])):
            self.clock[0]=NOW+elapsed;rows=[self.row()]
            _,status=self.engine.enrich(rows,ids,focus)
            self.assertEqual(self.engine._focus_until,expires)
        self.assertFalse(self.engine._lookup_keys);self.assertFalse(self.engine._pending)
        self.assertIsNone(status['focusLeaseExpiresAt'])
        self.clock[0]=NOW+61;self.engine._run()
        self.assertFalse(self.calls);self.assertFalse(self.engine.ledger.path.exists())
    def test_active_valid_focus_renews_lease_without_relaxing_freshness(self):
        self.engine._defer_until=NOW+30
        row=self.row();ids=[row['id']]
        self.engine.enrich([row],ids,ids)
        self.clock[0]=NOW+20;row=self.row()
        self.engine.enrich([row],ids,ids)
        self.assertEqual(self.engine._focus_until,NOW+55)
        self.clock[0]=NOW+40;row=self.row()
        self.engine.enrich([row],ids,[]);self.engine._worker.join(3)
        self.assertEqual(len(self.calls),1)
    def test_lease_checked_again_after_reservation_before_transport(self):
        original=self.engine.ledger.reserve
        def delayed(tag):
            usage=original(tag);self.clock[0]+=35;return usage
        self.engine.ledger.reserve=delayed
        row=self.row();self.engine.enrich([row],[row['id']],[row['id']]);self.engine._worker.join(3)
        self.assertFalse(self.calls);self.assertFalse(self.engine._cache)
        self.assertEqual(json.loads(self.engine.ledger.path.read_text())['daily'],1)
        self.assertIsNone(self.engine._error)
    def test_stale_or_identity_conflicting_position_cannot_use_remaining_lease(self):
        self.engine._defer_until=NOW+31
        row=self.row();ids=[row['id']]
        self.engine.enrich([row],ids,ids)
        self.clock[0]=NOW+31
        self.engine.enrich([],[],[])
        self.assertFalse(self.engine._pending);self.engine._run();self.assertFalse(self.calls)
        self.clock[0]=NOW+40;row=self.row();self.engine._defer_until=NOW+50
        self.engine.enrich([row],ids,ids)
        changed=dict(self.row(),registration='G-OTHER')
        self.engine.enrich([changed],ids,[])
        self.assertFalse(self.engine._pending);self.engine._run();self.assertFalse(self.calls)
    def test_inflight_can_finish_after_lease_expiry_but_queued_work_cannot_start(self):
        started=threading.Event();release=threading.Event();original=self.fake
        rows=[self.row('ABC123'),self.row('ABC124')];ids=[row['id'] for row in rows]
        def slow(url,key):started.set();release.wait(2);return original(url,key)
        self.engine.fetcher=slow;self.engine.enrich(rows,ids,ids)
        try:
            self.assertTrue(started.wait(.5));self.clock[0]+=36
            rows=[self.row('ABC123'),self.row('ABC124')]
            self.engine.enrich(rows,ids,[])
            self.assertFalse(self.engine._pending)
        finally:release.set();self.engine._worker.join(3)
        result,status=self.engine.enrich(rows,ids,[])
        self.assertEqual(len(self.calls),1);self.assertEqual(status['matchedCount'],1)
        self.assertIn('route',result[0]);self.assertNotIn('route',result[1])
    def test_focused_lookup_cannot_bypass_auth_pause_or_daily_budget(self):
        row=self.row();focus=[row['id']]
        self.engine.ledger.reserve(TAG);self.engine.ledger.pause(TAG,401)
        result,status=self.step([row],focus)
        self.assertFalse(self.calls);self.assertEqual(status['status'],'paused')
        self.engine.ledger.reserve(hashlib.sha256((KEY+'-new').encode()).hexdigest())
        data=json.loads(self.engine.ledger.path.read_text());data.update(daily=500,monthly=500,lifetime=500)
        self.engine.ledger.path.write_text(json.dumps(data))
        self.env[a.KEY_ENV]=KEY+'-new'
        result,status=self.step([row],focus)
        self.assertFalse(self.calls);self.assertEqual(status['error'],'usage-budget-exhausted')
    def test_global_pacing_defers_without_negative_cache_and_keeps_waiting_fifo(self):
        rows=[self.row('%06X'%i) for i in range(0x100,0x108)]
        result,status=self.step(rows)
        self.assertEqual(len(self.calls),3);self.assertEqual(len(self.engine._cache),3)
        self.assertEqual(len(self.engine._pending),5);self.assertEqual(status['error'],'usage-paced')
        self.assertEqual(status['retryAt'],a.iso(NOW+180));self.assertEqual(status['pacingBurst'],3)
        self.clock[0]+=179;rows=[dict(row,observedAt=a.iso(self.clock[0]-2)) for row in rows]
        self.step(rows);self.assertEqual(len(self.calls),3)
        self.clock[0]+=1;rows=[dict(row,observedAt=a.iso(self.clock[0]-2)) for row in rows]
        priority=dict(self.row('000200'),operator=dict(name='Example Air',sourceUrl='https://api.adsbdb.com/v0/callsign/EXM200'))
        self.step([priority]+rows)
        self.assertEqual(len(self.calls),4)
        self.assertEqual(a.urllib.parse.urlsplit(self.calls[-1]).path.split('/')[3],'000103')
    def test_failed_http_attempts_also_consume_pacing_before_transport(self):
        def failed(url,key):
            self.fake(url,key)
            raise OSError('synthetic network failure')
        self.engine.fetcher=failed
        rows=[self.row('%06X'%i) for i in range(0x100,0x105)]
        result,status=self.step(rows)
        self.assertEqual(len(self.calls),3);self.assertEqual(status['error'],'usage-paced')
        data=json.loads(self.engine.ledger.path.read_text())
        self.assertEqual(data['daily'],3);self.assertEqual(data['paceTat'],NOW+540)

class DurablePacingTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory();self.addCleanup(self.tmp.cleanup)
        self.state=Path(self.tmp.name);self.clock=[NOW];self.ledger=a.UsageLedger(self.state,lambda:self.clock[0])
    def test_three_startup_calls_then_one_every_three_minutes(self):
        for _ in range(3):self.ledger.reserve(TAG)
        with self.assertRaises(a.Blocked) as blocked:self.ledger.reserve(TAG)
        self.assertEqual(str(blocked.exception),'usage-paced');self.assertEqual(blocked.exception.retry_at,NOW+180)
        data=json.loads(self.ledger.path.read_text());self.assertEqual((data['version'],data['daily'],data['paceTat']),(2,3,NOW+540))
        self.clock[0]+=179.99
        with self.assertRaisesRegex(a.Blocked,'usage-paced'):self.ledger.reserve(TAG)
        self.clock[0]=NOW+180;self.assertEqual(self.ledger.reserve(TAG)['dailyUsed'],4)
        with self.assertRaisesRegex(a.Blocked,'usage-paced'):self.ledger.reserve(TAG)
    def test_idle_refill_is_capped_at_three_and_sustained_rate_is_twenty_per_hour(self):
        for _ in range(3):self.ledger.reserve(TAG)
        for tick in range(1,21):
            self.clock[0]=NOW+tick*180;self.ledger.reserve(TAG)
            with self.assertRaisesRegex(a.Blocked,'usage-paced'):self.ledger.reserve(TAG)
        self.assertEqual(json.loads(self.ledger.path.read_text())['daily'],23)
        self.clock[0]+=36000
        for _ in range(3):self.ledger.reserve(TAG)
        with self.assertRaisesRegex(a.Blocked,'usage-paced'):self.ledger.reserve(TAG)
    def test_restart_and_key_rotation_do_not_reset_pacing(self):
        for _ in range(3):a.UsageLedger(self.state,lambda:self.clock[0]).reserve(TAG)
        other_tag=hashlib.sha256((KEY+'-rotated').encode()).hexdigest()
        with self.assertRaisesRegex(a.Blocked,'usage-paced'):a.UsageLedger(self.state,lambda:self.clock[0]).reserve(other_tag)
        self.clock[0]+=180
        self.assertEqual(a.UsageLedger(self.state,lambda:self.clock[0]).reserve(other_tag)['dailyUsed'],4)
    def test_v1_migration_preserves_counts_and_does_not_grant_a_new_burst(self):
        self.ledger.reserve(TAG);data=json.loads(self.ledger.path.read_text());data['version']=1;data.pop('paceTat')
        self.ledger.path.write_text(json.dumps(data))
        with self.assertRaisesRegex(a.Blocked,'usage-paced'):self.ledger.reserve(TAG)
        self.clock[0]+=180;self.assertEqual(self.ledger.reserve(TAG)['dailyUsed'],2)
        migrated=json.loads(self.ledger.path.read_text())
        self.assertEqual(migrated['version'],2);self.assertEqual(migrated['lifetime'],2)
        with self.assertRaisesRegex(a.Blocked,'usage-paced'):self.ledger.reserve(TAG)
    def test_invalid_pacing_state_fails_closed(self):
        self.ledger.reserve(TAG);good=json.loads(self.ledger.path.read_text())
        for tat in (float('nan'),float('inf'),True,'123',NOW-1,NOW+10000):
            bad=dict(good,paceTat=tat);self.ledger.path.write_text(json.dumps(bad))
            with self.assertRaisesRegex(a.Blocked,'invalid-usage-ledger'):self.ledger.reserve(TAG)
        self.ledger.path.write_text(json.dumps(good));self.clock[0]-=1
        with self.assertRaisesRegex(a.Blocked,'invalid-usage-ledger'):self.ledger.reserve(TAG)
    def test_cross_instance_lock_and_atomic_reservation_do_not_double_spend(self):
        entered=threading.Event();release=threading.Event();outcome=[];original=a.atomic
        def held(path,body):
            if path==self.ledger.path:entered.set();release.wait(2)
            return original(path,body)
        def reserve():
            try:outcome.append(self.ledger.reserve(TAG))
            except Exception as exc:outcome.append(exc)
        with patch.object(a,'atomic',side_effect=held):
            worker=threading.Thread(target=reserve);worker.start()
            try:
                self.assertTrue(entered.wait(.5))
                with self.assertRaisesRegex(a.Blocked,'usage-ledger-busy'):
                    a.UsageLedger(self.state,lambda:self.clock[0]).reserve(TAG)
            finally:release.set();worker.join(3)
        self.assertEqual(outcome[0]['dailyUsed'],1)
        for _ in range(2):a.UsageLedger(self.state,lambda:self.clock[0]).reserve(TAG)
        with self.assertRaisesRegex(a.Blocked,'usage-paced'):self.ledger.reserve(TAG)
        data=json.loads(self.ledger.path.read_text());self.assertEqual(data['daily'],3);self.assertEqual(data['paceTat'],NOW+540)
