import sys as _sys
from pathlib import Path as _RuntimePath
_sys.path.insert(0,str(_RuntimePath(__file__).resolve().parents[1]/'runtime'))
"""Focused local tests: geometry, age expiry, cache failure and privacy."""
import copy
import json
import math
from pathlib import Path
import tempfile
import threading
import time
import unittest
from unittest.mock import patch

import companion


class CompanionTests(unittest.TestCase):
    def service(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        home = Path(temporary.name) / 'home.json'
        home.write_text(json.dumps({'latitude': 0, 'longitude': 0, 'label': 'PRIVATE ADDRESS'}))
        service = companion.DashboardService(home_file=home, nasa_provider=lambda: {'status': 'unavailable', 'stories': []}, imagery_provider=lambda: {'status': 'unavailable', 'variants': {}}, cloud_provider=lambda: {'status':'unavailable'}, metadata_provider=lambda rows,ids:(rows,{'status':'unavailable'}))
        self.addCleanup(lambda: service.pool.shutdown(wait=True))
        return service

    def test_room_directions(self):
        for azimuth, expected in [(0, 'front'), (90, 'right'), (180, 'behind'), (270, 'left'), (135, 'rear-right')]:
            self.assertEqual(companion.room_direction(azimuth, 20), expected)
        self.assertEqual(companion.room_direction(240, 80), 'overhead')
        self.assertEqual(companion.room_direction(90, 20, 90), 'front')

    def test_wgs84_ecef_enu_and_overhead(self):
        for lat, lon, expected in [(0.01, 0, 0), (0, 0.01, 90), (-0.01, 0, 180), (0, -0.01, 270)]:
            azimuth, elevation, miles = companion.look_direction(0, 0, lat, lon, 1000)
            self.assertAlmostEqual(azimuth, expected, places=4)
            self.assertGreater(elevation, 30)
            self.assertGreater(miles, 0.6)
            self.assertLess(miles, 0.8)
        self.assertAlmostEqual(companion.look_direction(0, 0, 0, 0, 1000)[1], 90)

    def test_cache_preserves_time_and_cools_down_failed_refresh(self):
        cache = companion.SourceCache()
        with patch.object(companion.time, 'time', return_value=1000), patch.object(companion.time, 'monotonic', return_value=10):
            value, first = cache.get('test', 15, lambda: {'answer': 42}, retry_after=15)
        with patch.object(companion.time, 'time', return_value=1020), patch.object(companion.time, 'monotonic', return_value=30):
            def fail():
                raise OSError('URL CONTAINING PRIVATE COORDINATES')
            value, failed = cache.get('test', 15, fail, retry_after=15)
        self.assertEqual(value, {'answer': 42})
        self.assertEqual(failed['status'], 'stale')
        self.assertEqual(failed['fetchedAt'], first['fetchedAt'])
        self.assertNotIn('PRIVATE', failed['error'])
        with patch.object(companion.time, 'time', return_value=1021), patch.object(companion.time, 'monotonic', return_value=31):
            value, backoff = cache.get('test', 15, lambda: self.fail('backoff should avoid a request'), retry_after=15)
        self.assertTrue(backoff['cacheHit'])

    def test_per_key_lock_fetches_only_once(self):
        cache, count = companion.SourceCache(), [0]
        def fetch():
            count[0] += 1
            time.sleep(0.02)
            return {'ok': True}
        with companion.ThreadPoolExecutor(max_workers=4) as pool:
            results = list(pool.map(lambda unused: cache.get('same', 15, fetch), range(4)))
        self.assertEqual(count[0], 1)
        self.assertTrue(all(result[0] == {'ok': True} for result in results))

    def test_aircraft_age_ground_filter_profiles_units_and_privacy(self):
        service = self.service()
        current = {'hex': 'abc001', 'flight': 'TEST1 ', 't': 'A320', 'lat': 0.01, 'lon': 0.01,
                   'alt_baro': 10000, 'alt_geom': 11000, 'gs': 100, 'seen_pos': 5, 'ownOp': 'PRIVATE OWNER'}
        delayed = dict(current, hex='abc002', t='UNKNOWN', seen_pos=35)
        old = dict(current, hex='abc003', seen_pos=65)
        ground = dict(current, hex='abc004', alt_baro='ground')
        no_position_age = dict(current, hex='abc005')
        del no_position_age['seen_pos']
        payload = {'now': 2000000000000, 'ac': [current, delayed, old, ground, no_position_age]}
        with patch.object(companion.time, 'time', return_value=2000000005), patch.object(companion, 'request_json', return_value=payload):
            aircraft, status = service.aircraft()
        self.assertEqual(len(aircraft), 2)
        self.assertEqual(aircraft[0]['seenSeconds'], 10)
        self.assertEqual(aircraft[0]['status'], 'current')
        self.assertEqual(aircraft[0]['altitudeFt'], 11000)
        self.assertAlmostEqual(aircraft[0]['speedMph'], 115.1)
        self.assertEqual(aircraft[0]['photoKind'], 'Type portrait')
        self.assertEqual(aircraft[1]['status'], 'delayed')
        self.assertEqual(aircraft[1]['photoKind'], 'Reference atmosphere')
        self.assertNotIn('PRIVATE', json.dumps(aircraft))
        for row in aircraft:
            self.assertNotIn('lat', row)
            self.assertNotIn('lon', row)
            self.assertEqual(row['route'], {'origin': None, 'destination': None, 'verified': False})
        with patch.object(companion.time, 'time', return_value=2000000061), patch.object(companion, 'request_json', side_effect=OSError('offline')):
            aircraft, status = service.aircraft()
        self.assertEqual(aircraft, [])

    def test_final_dashboard_age_check_after_slow_parallel_source(self):
        service = self.service()
        service.weather = lambda: ({'hours': []}, {'status': 'current'})
        service.sky = lambda: ({}, {'status': 'current'})
        service.aircraft = lambda: ([{'observedAt': companion.utc_iso(2000000000), 'seenSeconds': 10}], {'status': 'current'})
        with patch.object(companion.time, 'time', return_value=2000000061):
            dashboard = service.dashboard()
        self.assertEqual(dashboard['aircraft'], [])
        self.assertEqual(dashboard['sourceStatus']['aircraft']['expiredPositionCount'], 1)
        self.assertNotIn('PRIVATE ADDRESS', json.dumps(dashboard))

    def test_hourly_units_and_nullable_probability(self):
        hour = companion.normalize_hour({'temperature': {'value': 20, 'unitCode': 'wmoUnit:degC'},
            'windSpeed': {'value': 10, 'unitCode': 'wmoUnit:km_h-1'}, 'windDirection': 90,
            'probabilityOfPrecipitation': {'value': None}})
        self.assertEqual(hour['temperature'], 68)
        self.assertEqual(hour['windDirection'], 'E')
        self.assertEqual(hour['windSpeed'], '6.2 mph')
        self.assertIsNone(hour['precipProbability'])


if __name__ == '__main__':
    unittest.main()
