import sys as _sys
from pathlib import Path as _RuntimePath
_sys.path.insert(0,str(_RuntimePath(__file__).resolve().parents[1]/'runtime'))
"""Local HTTP integration: NASA cache serving and failure isolation. No web calls."""
from pathlib import Path
import json
import tempfile
import threading
import unittest
from unittest.mock import patch
from urllib.error import HTTPError
from urllib.request import urlopen

import companion
import nasa_discovery


class NasaRouteTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.engine = nasa_discovery.NasaDiscovery(state_dir=Path(self.temp.name))
        self.identifier = 'nasa-0123456789abcdef0123'
        self.engine.images.mkdir(parents=True)
        self.path = self.engine.images / (self.identifier + '.jpg')
        self.fixture = (companion.STATIC / 'assets/nasa-webb-cosmic-cliffs.jpg').read_bytes()
        self.path.write_bytes(self.fixture)
        self.engine._state['stories'] = [{'id': self.identifier, '_file': self.path.name}]
        self.patch = patch.object(nasa_discovery, 'engine', return_value=self.engine)
        self.patch.start()
        self.addCleanup(self.patch.stop)
        self.server = companion.ThreadingHTTPServer(('127.0.0.1', 0), companion.SkyDeckHandler)
        self.server.daemon_threads = True
        self.worker = threading.Thread(target=self.server.serve_forever, daemon=True)
        self.worker.start()
        self.addCleanup(self.stop_server)
        self.base = 'http://127.0.0.1:' + str(self.server.server_port)

    def stop_server(self):
        self.server.shutdown()
        self.server.server_close()
        self.worker.join(timeout=2)

    def test_cached_image_is_served_with_correct_type_and_bytes(self):
        with urlopen(self.base + '/api/nasa/image/' + self.identifier, timeout=3) as response:
            self.assertEqual(response.status, 200)
            self.assertEqual(response.headers['Content-Type'], 'image/jpeg')
            self.assertEqual(response.headers['X-Content-Type-Options'], 'nosniff')
            self.assertEqual(response.read(), self.fixture)

    def test_unknown_and_traversal_identifiers_are_not_served(self):
        for identifier in ['unknown', '..%2F..%2Fhome-location.json', self.identifier + '/..']:
            with self.assertRaises(HTTPError) as raised:
                urlopen(self.base + '/api/nasa/image/' + identifier, timeout=3)
            self.assertEqual(raised.exception.code, 404)

    def test_symlink_cannot_serve_an_external_file(self):
        external = Path(self.temp.name) / 'private.json'
        external.write_text('private fixture')
        self.path.unlink()
        self.path.symlink_to(external)
        with self.assertRaises(HTTPError) as raised:
            urlopen(self.base + '/api/nasa/image/' + self.identifier, timeout=3)
        self.assertEqual(raised.exception.code, 404)


class NasaFailureIsolationTests(unittest.TestCase):
    def test_discovery_error_leaves_other_sources_available(self):
        with tempfile.TemporaryDirectory() as directory:
            home = Path(directory) / 'home.json'
            home.write_text(json.dumps({'latitude': 0, 'longitude': 0}))
            def unavailable():
                raise OSError('private diagnostic fixture')
            service = companion.DashboardService(home_file=home, nasa_provider=unavailable, imagery_provider=lambda: {'status': 'unavailable', 'variants': {}}, cloud_provider=lambda: {'status':'unavailable'}, metadata_provider=lambda rows,ids:(rows,{'status':'unavailable'}))
            try:
                service.weather = lambda: ({'temperature': 75}, {'status': 'current'})
                service.aircraft = lambda: ([], {'status': 'current'})
                service.sky = lambda: ({'sunAltitude': 20}, {'status': 'current'})
                response = service.dashboard()
            finally:
                service.pool.shutdown(wait=True)
            self.assertEqual(response['weather']['temperature'], 75)
            self.assertEqual(response['sourceStatus']['nasa']['status'], 'unavailable')
            self.assertEqual(response['nasa']['stories'], [])
            self.assertNotIn('private diagnostic fixture', json.dumps(response))


if __name__ == '__main__':
    unittest.main()
