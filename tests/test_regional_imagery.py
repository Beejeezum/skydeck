"""Temporary-state fixtures; no network, real home, or active server access."""
import hashlib
import importlib.util
import json
import math
from pathlib import Path
import struct
import tempfile
import threading
import time
import unittest
from unittest.mock import patch
import urllib.parse
import urllib.request

SPEC = importlib.util.spec_from_file_location('regional_imagery_test_target', Path(__file__).resolve().parents[1] / 'runtime/regional_imagery.py')
n = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(n)


def jpeg(width=4000, height=4000, suffix=b''):
    return b'\xff\xd8\xff\xc0\x00\x11\x08' + struct.pack('>HH', height, width) + b'\x03\x01\x11\x00\x02\x11\x00\x03\x11\x00\xff\xd9' + suffix


class RegionalImageryTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.state = Path(self.tmp.name)
        self.cache = self.state / 'regional-imagery'
        self.cache.mkdir()
        self.home = dict(latitude=26.41234567, longitude=-80.11234567)
        (self.state / 'home-location.json').write_text(json.dumps(self.home))
        self.patches = [patch.object(n, 'STATE', self.state), patch.object(n, 'CACHE', self.cache),
                        patch.object(n, '_worker', None), patch.object(n, '_last_attempt', time.time()), patch.object(n, '_error', None),
                        patch.object(n, '_download', side_effect=AssertionError('HTTP forbidden in test'))]
        for item in self.patches:
            item.start()
            self.addCleanup(item.stop)
        self.addCleanup(self.tmp.cleanup)

    def seed(self, provider='eox-2025', raw=None):
        raw = jpeg() if raw is None else raw
        digest = hashlib.sha256(raw).hexdigest()
        filename = 'regional-' + digest[:16] + '.jpg'
        (self.cache / filename).write_bytes(raw)
        data = dict(schemaVersion=1, provider=provider, filename=filename, sha256=digest, bytes=len(raw),
                    width=4000, height=4000, _extent=n.region_extent(), preparedAt='2026-12-22T00:00:00+00:00',
                    _requestUrl='https://provider.example/PRIVATE_PROVIDER_URL')
        (self.cache / 'manifest.json').write_text(json.dumps(data))
        return data

    def test_payload_is_georeferenced_without_private_coordinates_or_urls(self):
        self.seed()
        result = n.build_imagery()
        self.assertEqual(result['status'], 'current')
        self.assertFalse(result['isLive'])
        self.assertIsNone(result['captureDate'])
        image = result['variants']['regional']
        self.assertEqual(image['bounds'], n.relative_bounds(n.region_extent(), **self.home))
        serialized = json.dumps(result)
        for forbidden in ('latitude', 'longitude', '_extent', '_requestUrl', 'PRIVATE_PROVIDER_URL', str(self.home['latitude']), str(self.home['longitude']), 'BBOX='):
            self.assertNotIn(forbidden, serialized)
        self.assertEqual(result['imageryYear'], 2025)
        self.assertIn('EOX', result['credit'])
        self.assertIn('NC-SA', result['license'])

    def test_fixed_request_never_depends_on_observer(self):
        provider = n.PROVIDERS['eox-2025']
        before = n.request_url(provider)
        (self.state / 'home-location.json').write_text(json.dumps(dict(latitude=27.9876543, longitude=-81.9876543)))
        self.assertEqual(before, n.request_url(provider))
        query = urllib.parse.parse_qs(urllib.parse.urlsplit(before).query)
        self.assertEqual(query['SRS'], ['EPSG:3857'])
        self.assertEqual(query['VERSION'], ['1.1.1'])
        self.assertEqual(query['WIDTH'], ['4000'])
        self.assertNotIn(str(self.home['latitude']), before)

    def test_exact_projection_cardinals_and_aspect_three_coverage(self):
        x, y = n.mercator_xy(**self.home)
        scale = math.cos(math.radians(self.home['latitude'])) / 1852.0
        box = dict(xmin=x-90/scale, xmax=x+90/scale, ymin=y-30/scale, ymax=y+30/scale)
        bounds = n.relative_bounds(box, **self.home)
        for name, expected in dict(west=-90, east=90, south=-30, north=30).items():
            self.assertAlmostEqual(bounds[name], expected, places=8)
        actual = n.relative_bounds(n.region_extent(), **self.home)
        self.assertLessEqual(actual['west'], -90)
        self.assertGreaterEqual(actual['east'], 90)
        self.assertLessEqual(actual['south'], -30)
        self.assertGreaterEqual(actual['north'], 30)

    def test_only_valid_proxy_id_and_regular_cache_file_can_be_served(self):
        data = self.seed()
        self.assertEqual(n.get_imagery_path('regional'), self.cache / data['filename'])
        for name in (None, '../home-location.json', 'manifest.json', 'regional.jpg', '/etc/passwd', 'regional?x=1'):
            self.assertIsNone(n.get_imagery_path(name))
        image = self.cache / data['filename']
        image.unlink(); image.symlink_to(self.state / 'home-location.json')
        self.assertIsNone(n.get_imagery_path('regional'))

    def test_manifest_symlink_and_cache_directory_symlink_are_rejected(self):
        self.seed()
        manifest = self.cache / 'manifest.json'
        saved = self.state / 'saved.json'; manifest.rename(saved); manifest.symlink_to(saved)
        self.assertIsNone(n.get_imagery_path('regional'))
        manifest.unlink(); saved.rename(manifest)
        outside = self.state / 'other'; self.cache.rename(outside); self.cache.symlink_to(outside, target_is_directory=True)
        self.assertIsNone(n.get_imagery_path('regional'))

    def test_corrupt_hash_extent_and_dimensions_fail_closed(self):
        for mutation in ('content', 'extent', 'dimensions'):
            data = self.seed()
            if mutation == 'content':
                (self.cache / data['filename']).write_bytes(jpeg(suffix=b'tamper'))
            elif mutation == 'extent':
                data['_extent']['xmin'] = float('nan')
            else:
                data['height'] = 2000
            (self.cache / 'manifest.json').write_text(json.dumps(data))
            self.assertIsNone(n.get_imagery_path('regional'))

    def test_invalid_or_unsupported_observer_never_exposes_relative_image(self):
        self.seed()
        for text in ('not JSON', json.dumps(dict(latitude=0, longitude=0)), json.dumps(dict(latitude=float('nan'), longitude=-80.1))):
            (self.state / 'home-location.json').write_text(text)
            self.assertEqual(n.build_imagery()['variants'], {})

    def test_provider_fallback_and_cache_commit_keep_actual_source(self):
        with patch.object(n, '_download', side_effect=[OSError('EOX unavailable'), jpeg()]):
            self.assertTrue(n.prepare_cache())
        result = n.build_imagery()
        self.assertIn('NASA', result['source'])
        self.assertEqual(result['imageryYear'], 2004)
        self.assertFalse(result['isLive'])

    def test_failed_refresh_preserves_current_cache(self):
        data = self.seed()
        self.assertFalse(n.prepare_cache())
        self.assertEqual(n.get_imagery_path('regional'), self.cache / data['filename'])
        self.assertEqual(n.build_imagery()['status'], 'current')

    def test_atomic_manifest_failure_rolls_back_new_image(self):
        data = self.seed()
        original = n._atomic_write
        def fail_manifest(path, raw):
            if path.name == 'manifest.json':
                raise OSError('injected write failure')
            return original(path, raw)
        with patch.object(n, '_download', return_value=jpeg(suffix=b'new')), patch.object(n, '_atomic_write', side_effect=fail_manifest):
            self.assertFalse(n.prepare_cache())
        self.assertEqual(n.get_imagery_path('regional'), self.cache / data['filename'])
        self.assertEqual(len(list(self.cache.glob('regional-*.jpg'))), 1)

    def test_background_startup_does_not_block_or_duplicate_worker(self):
        started, release = threading.Event(), threading.Event()
        def slow_prepare():
            started.set(); release.wait(2)
        with patch.object(n, '_last_attempt', 0), patch.object(n, 'prepare_cache', side_effect=slow_prepare) as worker:
            beginning = time.monotonic()
            self.assertEqual(n.build_imagery()['status'], 'loading')
            self.assertLess(time.monotonic()-beginning, .2)
            self.assertTrue(started.wait(1))
            n.build_imagery(); worker.assert_called_once()
            release.set(); n._worker.join(2)

    def test_jpeg_frame_validation_and_unexpected_provider_redirect(self):
        self.assertEqual(n.jpeg_dimensions(jpeg()), (4000,4000))
        for raw in (b'HTML', b'\xff\xd8', b'\xff\xd8\xff\xc0\x00\x02'):
            with self.assertRaises(ValueError):
                n.jpeg_dimensions(raw)
        handler = n._ProviderRedirect()
        request = urllib.request.Request('https://tiles.maps.eox.at/wms')
        for url in ('http://tiles.maps.eox.at/wms', 'https://unapproved.example/map', 'https://gibs.earthdata.nasa.gov/map'):
            with self.assertRaises(ValueError):
                handler.redirect_request(request, None, 302, 'redirect', {}, url)


if __name__ == '__main__':
    unittest.main(verbosity=2)
