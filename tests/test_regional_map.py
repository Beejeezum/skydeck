import sys as _sys
from pathlib import Path as _RuntimePath
_sys.path.insert(0,str(_RuntimePath(__file__).resolve().parents[1]/'runtime'))
"""Map scale/orientation, source clipping, observed trails and API privacy."""
import json
import math
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

import companion
from regional_map import BOUNDS, LocalProjection, ObservedTrails, RegionalMap, clip_line, clip_ring, normalized_angle


def ring_contains(ring, point):
    x, y = point
    result = False
    for a, b in zip(ring, ring[1:]):
        if (a[1] > y) != (b[1] > y) and x < (b[0] - a[0]) * (y - a[1]) / (b[1] - a[1]) + a[0]:
            result = not result
    return result


def feature_contains(geometry, point):
    polygons = [geometry['coordinates']] if geometry['type'] == 'Polygon' else geometry['coordinates']
    return any(ring_contains(polygon[0], point) and not any(ring_contains(h, point) for h in polygon[1:]) for polygon in polygons)


class MapTests(unittest.TestCase):
    def test_projection_cardinals_and_nm_grid_scale(self):
        projection = LocalProjection(0, 0)
        self.assertEqual(projection.project(0, 0), (0, 0))
        east, north = projection.project(0, 1 / 60)
        self.assertAlmostEqual(north, 0, places=8)
        self.assertAlmostEqual(east, 1, delta=0.003)
        west, north = projection.project(0, -1 / 60)
        self.assertAlmostEqual(west, -east, places=8)
        east, north = projection.project(1 / 60, 0)
        self.assertAlmostEqual(east, 0, places=8)
        self.assertAlmostEqual(north, 1, delta=0.006)
        self.assertLess(projection.project(-1 / 60, 0)[1], 0)

    def test_track_wrap_null_and_nonfinite(self):
        self.assertEqual(normalized_angle(360), 0)
        self.assertEqual(normalized_angle(-10), 350)
        self.assertEqual(normalized_angle(725), 5)
        for bad in (None, True, '', 'bad', float('nan'), float('inf')):
            self.assertIsNone(normalized_angle(bad))

    def test_line_and_ring_clipping_use_identical_square_bounds(self):
        self.assertEqual(clip_line([(-30, 0), (30, 0)]), [[(-25, 0), (25, 0)]])
        self.assertEqual(clip_line([(-30, 30), (30, 30)]), [])
        ring = clip_ring([(-50, -50), (50, -50), (50, 50), (-50, 50), (-50, -50)])
        self.assertEqual(ring[0], ring[-1])
        self.assertTrue(all(-25 <= x <= 25 and -25 <= y <= 25 for x, y in ring))
        self.assertTrue(ring_contains(ring, (0, 0)))

    def test_geojson_projection_types_properties_and_source_hash(self):
        with tempfile.TemporaryDirectory() as temp:
            source = Path(temp) / 'fixture.geojson'
            source.write_text(json.dumps({'type': 'FeatureCollection', 'features': [
                {'type': 'Feature', 'properties': {'kind': 'land', 'name': 'Land'}, 'geometry': {'type': 'Polygon', 'coordinates': [[[-1, -1], [1, -1], [1, 1], [-1, 1], [-1, -1]]] }},
                {'type': 'Feature', 'properties': {'kind': 'airport', 'code': 'TEST', 'name': 'Airport', 'municipality': 'Town', 'latitude': 0.1}, 'geometry': {'type': 'Point', 'coordinates': [0.1, 0.1]}},
                {'type': 'Feature', 'properties': {'kind': 'coast'}, 'geometry': {'type': 'LineString', 'coordinates': [[-1, 0], [1, 0]]}},
            ]}))
            result = RegionalMap(0, 0, source).build()
        self.assertEqual(result['status'], 'current')
        self.assertEqual(result['bounds'], BOUNDS)
        self.assertEqual({f['geometry']['type'] for f in result['features']}, {'Polygon', 'Point', 'LineString'})
        airport = next(f for f in result['features'] if f['geometry']['type'] == 'Point')
        self.assertEqual(airport['properties']['code'], 'TEST')
        self.assertEqual(airport['properties']['municipality'], 'Town')
        self.assertNotIn('latitude', airport['properties'])
        self.assertEqual(len(result['sourceSha256']), 64)

    def test_real_basemap_land_ocean_controls(self):
        source = companion.STATIC / 'assets' / 'region-basemap.geojson'
        regional = RegionalMap(26.35, -80.10, source)  # Public city-area test origin.
        data = regional.build()
        self.assertEqual(data['status'], 'current')
        land = [f['geometry'] for f in data['features'] if f['properties'].get('kind') == 'land']
        inland = regional.projection.project(26.35, -80.30)
        ocean = regional.projection.project(26.35, -79.95)
        self.assertTrue(any(feature_contains(g, inland) for g in land))
        self.assertFalse(any(feature_contains(g, ocean) for g in land))
        airports = [f for f in data['features'] if f['properties'].get('kind') == 'airport']
        self.assertTrue(any(f['properties'].get('icao') == 'KBCT' for f in airports))

    def test_trails_are_observed_bounded_and_deduplicated(self):
        trails = ObservedTrails(retention_seconds=60, max_points=3, max_aircraft=2)
        for timestamp in (100, 110, 120, 130):
            points = trails.add('abc001', timestamp / 100, 2, str(timestamp), timestamp, 130)
        self.assertEqual([p['observedAt'] for p in points], ['110', '120', '130'])
        duplicate = trails.add('abc001', 999, 999, '130', 130, 130)
        self.assertEqual(duplicate, points)
        trails.prune(191)
        self.assertEqual(trails._points, {})
        self.assertEqual(trails.add('abc001', 0, 0, 'old', 100, 191), [])
        self.assertEqual(trails.add('abc001', 0, 0, 'future', 200, 191), [])

    def test_aircraft_map_fields_then_stale_eviction_and_private_origin(self):
        with tempfile.TemporaryDirectory() as temp:
            home = Path(temp) / 'home.json'
            lat, lon = 26.12345678, -80.23456789
            home.write_text(json.dumps({'latitude': lat, 'longitude': lon, 'label': 'PRIVATE STREET'}))
            service = companion.DashboardService(home_file=home, nasa_provider=lambda: {'status': 'unavailable', 'stories': []}, imagery_provider=lambda: {'status': 'unavailable', 'variants': {}}, cloud_provider=lambda: {'status':'unavailable'}, metadata_provider=lambda rows,ids:(rows,{'status':'unavailable'}))
            self.addCleanup(lambda: service.pool.shutdown(wait=True))
            payload = {'now': 2000000000000, 'ac': [{'hex': 'abc001', 'flight': 'TEST', 't': 'C172',
                'lat': lat + 0.01, 'lon': lon + 0.01, 'alt_baro': 1500, 'gs': 100, 'seen_pos': 1,
                'track': -10, 'true_heading': 725, 'mag_heading': 90, 'ownOp': 'PRIVATE OWNER'}]}
            with patch.object(companion.time, 'time', return_value=2000000002), patch.object(companion, 'request_json', return_value=payload):
                rows, status = service.aircraft()
            self.assertEqual(len(rows), 1)
            row = rows[0]
            self.assertGreater(row['eastNm'], 0)
            self.assertGreater(row['northNm'], 0)
            self.assertEqual(row['trackDeg'], 350)
            self.assertEqual(row['headingDeg'], 5)
            self.assertEqual(len(row['recentTrail']), 1)
            next_payload = json.loads(json.dumps(payload))
            next_payload['now'] += 15000
            next_payload['ac'][0].update(lat=lat + 0.012, lon=lon + 0.012, seen_pos=0, track=360)
            service.cache = companion.SourceCache()
            with patch.object(companion.time, 'time', return_value=2000000016), patch.object(companion, 'request_json', return_value=next_payload):
                rows, status = service.aircraft()
            self.assertEqual(rows[0]['trackDeg'], 0)
            self.assertEqual(len(rows[0]['recentTrail']), 2)
            self.assertEqual(rows[0]['recentTrail'][0]['eastNm'], row['eastNm'])
            self.assertGreater(rows[0]['recentTrail'][1]['eastNm'], row['eastNm'])
            body = json.dumps({'aircraft': rows, 'map': service.regional_map.build()})
            for secret in (str(lat), str(lon), 'PRIVATE STREET', 'PRIVATE OWNER'):
                self.assertNotIn(secret, body)
            for field in ('"lat"', '"lon"', '"latitude"', '"longitude"'):
                self.assertNotIn(field, body)
            with patch.object(companion.time, 'time', return_value=2000000076), patch.object(companion, 'request_json', side_effect=OSError('offline')):
                rows, status = service.aircraft()
            self.assertEqual(rows, [])
            self.assertEqual(service.trails._points, {})


if __name__ == '__main__':
    unittest.main()
