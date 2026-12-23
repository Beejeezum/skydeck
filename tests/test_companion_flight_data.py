"""Paid-provider injection, failure isolation and separate source ages (offline)."""
import copy
import json
from pathlib import Path
import sys
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import patch
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'runtime'))
import companion

NOW = 2000000000


class FlightDataIntegrationTests(unittest.TestCase):
    def service(self, provider=None):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        home = Path(temporary.name) / 'home.json'
        home.write_text(json.dumps({'latitude': 0, 'longitude': 0, 'label': 'PRIVATE ADDRESS'}))
        service = companion.DashboardService(home_file=home,
            nasa_provider=lambda: {'status': 'unavailable', 'stories': []},
            imagery_provider=lambda: {'status': 'unavailable', 'variants': {}},
            cloud_provider=lambda: {'status': 'unavailable'},
            metadata_provider=lambda rows, ids: (rows, {'status': 'unavailable'}),
            flight_provider=provider)
        self.addCleanup(lambda: service.pool.shutdown(wait=True))
        service.weather = lambda: ({'temperature': 75}, {'status': 'current'})
        service.sky = lambda: ({'sunAltitude': 20}, {'status': 'current'})
        service.spotting_weather = lambda: ({'usable': False}, {'status': 'unavailable'})
        self.rows = [dict(id=identifier, hex=identifier, callsign='EXM123',
            distanceMi=10, groundDistanceNm=8, eastNm=8, northNm=0,
            elevation=15, altitudeFt=10000, seenSeconds=age,
            observedAt=companion.utc_iso(NOW-age), source='adsb.fi',
            route={'origin': None, 'destination': None, 'verified': False})
            for identifier, age in [('abc001', 2), ('abc002', 35)]]
        service.aircraft = lambda: (copy.deepcopy(self.rows), {'status': 'current'})
        return service

    def dashboard(self, service):
        with patch.object(companion.time, 'time', return_value=NOW):
            return service.dashboard()

    def test_default_never_activates_paid_provider(self):
        service = self.service()
        with patch.dict(sys.modules, {'aerodatabox': None}):
            data = self.dashboard(service)
        self.assertFalse(data['sourceStatus']['flightData']['configured'])
        self.assertEqual(data['map']['traffic']['ids'], ['abc001'])
        self.assertEqual(data['aircraft'][0]['seenSeconds'], 2)

    def test_dated_provider_enriches_complete_tour_after_reference_metadata(self):
        received = []
        def reference(rows, ids):
            rows[0]['referencePresent'] = True
            return rows, {'status': 'current'}
        def flights(rows, ids):
            received.extend(ids)
            self.assertTrue(rows[0]['referencePresent'])
            rows[0]['route'] = {'origin': 'AAA', 'destination': 'BBB', 'verified': True,
                'quality': 'current-flight-match', 'matchedAt': companion.utc_iso(NOW),
                'expiresAt': companion.utc_iso(NOW+300)}
            return rows, {'status': 'current', 'source': 'AeroDataBox',
                'fetchedAt': companion.utc_iso(NOW-1)}
        service = self.service(flights)
        service.metadata_provider = reference
        data = self.dashboard(service)
        self.assertEqual(received, ['abc001'])
        self.assertTrue(data['aircraft'][0]['route']['verified'])
        self.assertEqual(data['aircraft'][0]['seenSeconds'], 2)
        self.assertEqual(data['aircraft'][0]['observedAt'], self.rows[0]['observedAt'])
        self.assertEqual(data['sourceStatus']['flightData']['cacheAgeSeconds'], 1)
        self.assertEqual(data['sourceStatus']['aircraft']['status'], 'current')
        self.assertNotIn('PRIVATE', json.dumps(data))
        health = companion.health_payload(SimpleNamespace(dashboard_service=service))
        self.assertEqual(health['sources']['flightData']['status'], 'current')
        self.assertEqual(health['sources']['aircraft']['status'], 'current')

    def test_paid_focus_retains_regional_scope(self):
        calls = []
        def flights(rows, ids, lookup_ids=None):
            calls.append((list(ids), lookup_ids))
            return rows, {'status': 'unconfirmed'}
        service = self.service(flights)
        with patch.object(companion.time, 'time', return_value=NOW):
            service.dashboard(flight_lookup_ids=[])
            service.dashboard(flight_lookup_ids=['abc001'])
            service.dashboard(flight_lookup_ids='auto')
        self.assertEqual(calls, [(['abc001'], []), (['abc001'], ['abc001']), (['abc001'], ['abc001'])])

    def test_auto_focus_skips_airport_traffic_and_unknown_elevation(self):
        calls = []
        def flights(rows, ids, lookup_ids=None):
            calls.append(lookup_ids)
            return rows, {'status': 'unconfirmed'}
        service = self.service(flights)
        self.rows = [dict(self.rows[0], id='abc%03d' % i, hex='abc%03d' % i,
                          elevation=elevation)
                     for i, elevation in enumerate((None, 0, 9.99, 91, 10, 20))]
        with patch.object(companion.time, 'time', return_value=NOW):
            service.dashboard(flight_lookup_ids='auto')
            self.rows = self.rows[:5]
            service.dashboard(flight_lookup_ids='auto')
            self.rows = self.rows[:4]
            service.dashboard(flight_lookup_ids='auto')
        self.assertEqual(calls, [['abc005'], ['abc004'], []])

    def test_lookup_query_requires_local_app_and_one_valid_focus(self):
        query = 'flightView=aircraft&focus=ABC123'
        self.assertEqual(companion.flight_lookup_request(query), [])
        self.assertEqual(companion.flight_lookup_request(query, True), ['abc123'])
        self.assertEqual(companion.flight_lookup_request('flightView=aircraft', True), 'auto')
        for invalid in ('', 'flightView=none&focus=abc123', 'flightView=aircraft&focus=../secret',
                        'flightView=aircraft&focus=abc123&focus=def456',
                        'flightView=aircraft&flightView=none&focus=abc123'):
            self.assertEqual(companion.flight_lookup_request(invalid, True), [])

    def test_provider_failure_cannot_leak_secret_or_mutate_positions(self):
        def failed(rows, ids):
            rows[0]['seenSeconds'] = 0
            rows[0]['route'] = {'origin': 'WRONG', 'destination': 'WRONG', 'verified': True}
            raise RuntimeError('PRIVATE API KEY or coordinate-bearing request URL')
        data = self.dashboard(self.service(failed))
        self.assertEqual(data['aircraft'][0]['seenSeconds'], 2)
        self.assertFalse(data['aircraft'][0]['route']['verified'])
        self.assertEqual(data['map']['traffic']['ids'], ['abc001'])
        self.assertEqual(data['sourceStatus']['flightData']['status'], 'unavailable')
        self.assertEqual(data['sourceStatus']['aircraft']['status'], 'current')
        self.assertNotIn('PRIVATE', json.dumps(data))


if __name__ == '__main__':
    unittest.main()
