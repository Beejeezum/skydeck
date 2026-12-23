"""Offline cloud boundary checks; no production state, API keys or NOAA calls."""
import copy
import json
from pathlib import Path
import sys
import tempfile
import threading
from types import SimpleNamespace
import unittest
from unittest.mock import patch
import urllib.error
import urllib.request

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'runtime'))
import companion


class OverlayBoundaryTests(unittest.TestCase):
    def test_cloud_and_land_rasters_share_the_same_projection_contract(self):
        import cloud_overlay
        import regional_imagery
        self.assertEqual(cloud_overlay.region_extent(), regional_imagery.region_extent())
        for latitude, longitude in ((0, 0), (26, -80)):
            cloud = cloud_overlay.relative_bounds(cloud_overlay.region_extent(), latitude, longitude)
            land = regional_imagery.relative_bounds(regional_imagery.region_extent(), latitude, longitude)
            for edge in ('west', 'east', 'south', 'north'):
                self.assertAlmostEqual(cloud[edge], land[edge], places=9)

    def service(self, provider=None):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        home = Path(temporary.name) / 'home.json'
        home.write_text(json.dumps({'latitude': 0, 'longitude': 0}))
        service = companion.DashboardService(home_file=home,
            nasa_provider=lambda: {'status': 'unavailable', 'stories': []},
            imagery_provider=lambda: {'status': 'unavailable', 'variants': {}},
            cloud_provider=lambda: {'status': 'unavailable'},
            metadata_provider=lambda rows, ids: (rows, {'status': 'unavailable'}),
            cloud_overlay_provider=provider)
        self.addCleanup(lambda: service.pool.shutdown(wait=True))
        service.weather = lambda: ({'temperature': 75}, {'status': 'current'})
        service.aircraft = lambda: ([], {'status': 'current'})
        service.sky = lambda: ({'sunAltitude': 20}, {'status': 'current'})
        return service

    def test_default_is_disabled_and_health_never_starts_a_provider(self):
        service = self.service()
        with patch.dict(sys.modules, {'cloud_overlay': None}):
            result = service.dashboard()
        self.assertEqual(result['map']['cloudOverlay']['status'], 'not-configured')
        provider = unittest.mock.Mock(side_effect=AssertionError('No provider during health'))
        service.cloud_overlay_provider = provider
        companion.health_payload(SimpleNamespace(dashboard_service=service))
        provider.assert_not_called()

    def test_cloud_observation_age_stays_separate_from_other_sources(self):
        observed = companion.utc_iso(2000000000 - 600)
        fetched = companion.utc_iso(2000000000 - 3)
        overlay = dict(status='current', observedAt=observed, fetchedAt=fetched,
            url='/api/map/clouds/image/cloud-fixture', bounds=dict(west=-1, east=1, south=-1, north=1))
        service = self.service(lambda: copy.deepcopy(overlay))
        with patch.object(companion.time, 'time', return_value=2000000000):
            result = service.dashboard()
            health = companion.health_payload(SimpleNamespace(dashboard_service=service))
        self.assertEqual(result['map']['cloudOverlay'], overlay)
        self.assertEqual(result['weather']['temperature'], 75)
        self.assertEqual(result['sourceStatus']['cloudOverlay']['observedAt'], observed)
        self.assertEqual(health['sources']['cloudOverlay']['sourceAgeSeconds'], 600)
        self.assertEqual(health['sources']['cloudOverlay']['cacheAgeSeconds'], 3)

    def test_cloud_error_does_not_hide_weather_or_leak_provider_details(self):
        def failed():
            raise RuntimeError('PRIVATE location and upstream diagnostic')
        result = self.service(failed).dashboard()
        self.assertEqual(result['map']['cloudOverlay']['status'], 'unavailable')
        self.assertEqual(result['weather']['temperature'], 75)
        self.assertNotIn('PRIVATE', json.dumps(result))


class OverlayHttpTests(unittest.TestCase):
    def setUp(self):
        self.temporary = tempfile.TemporaryDirectory()
        self.addCleanup(self.temporary.cleanup)
        self.image = Path(self.temporary.name) / 'frame.png'
        self.body = b'\x89PNG\r\n\x1a\nOFFLINE-FIXTURE'
        self.image.write_bytes(self.body)
        self.get_path = unittest.mock.Mock(return_value=self.image)
        self.stub = patch.dict(sys.modules, {'cloud_overlay': SimpleNamespace(get_image_path=self.get_path)})
        self.stub.start()
        self.addCleanup(self.stub.stop)
        self.server = companion.ThreadingHTTPServer(('127.0.0.1', 0), companion.SkyDeckHandler)
        self.thread = threading.Thread(target=self.server.serve_forever, kwargs={'poll_interval': .01}, daemon=True)
        self.thread.start()
        self.addCleanup(self.close)
        self.base = 'http://127.0.0.1:' + str(self.server.server_port)

    def close(self):
        self.server.shutdown()
        self.server.server_close()
        self.thread.join(1)

    def test_cached_png_uses_local_route_without_provider_refresh(self):
        with urllib.request.urlopen(self.base + '/api/map/clouds/image/cloud-fixture') as response:
            self.assertEqual(response.headers['Content-Type'], 'image/png')
            self.assertEqual(response.headers['Cache-Control'], 'private, max-age=600')
            self.assertEqual(response.read(), self.body)
        self.get_path.assert_called_once_with('cloud-fixture')

    def test_unsafe_identifiers_are_rejected_before_cache_access(self):
        for identifier in ('../state', '%2e%2e%2fstate', 'https://elsewhere.example/image', 'a' * 81):
            with self.assertRaises(urllib.error.HTTPError) as caught:
                urllib.request.urlopen(self.base + '/api/map/clouds/image/' + identifier)
            self.assertEqual(caught.exception.code, 404)
        self.get_path.assert_not_called()

    def test_missing_cached_frame_is_a_quiet_404(self):
        self.get_path.return_value = None
        with self.assertRaises(urllib.error.HTTPError) as caught:
            urllib.request.urlopen(self.base + '/api/map/clouds/image/cloud-missing')
        self.assertEqual(caught.exception.code, 404)


if __name__ == '__main__':
    unittest.main()
