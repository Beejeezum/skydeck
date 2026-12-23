"""Source metadata, directories and out-of-root links are never browser assets."""
import sys
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'runtime'))
import tempfile,threading,unittest
from unittest.mock import patch
from urllib.request import urlopen,Request
from urllib.error import HTTPError
from http.server import ThreadingHTTPServer
import companion

class StaticServingTests(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory();self.addCleanup(self.temp.cleanup)
        self.base=Path(self.temp.name);self.root=self.base/'app';self.root.mkdir()
        (self.root/'sky-deck-demo.html').write_text('<h1>Sky Deck</h1>')
        (self.root/'assets').mkdir();(self.root/'assets'/'style.css').write_text('body{color:white}')
        (self.root/'.git').mkdir();(self.root/'.git'/'config').write_text('private metadata')
        (self.root/'.env').write_text('private settings')
        (self.base/'outside.txt').write_text('outside')
        (self.root/'assets'/'escape.txt').symlink_to(self.base/'outside.txt')
        self.patch=patch.object(companion,'STATIC',self.root);self.patch.start();self.addCleanup(self.patch.stop)
        self.server=ThreadingHTTPServer(('127.0.0.1',0),companion.SkyDeckHandler)
        self.thread=threading.Thread(target=self.server.serve_forever,daemon=True);self.thread.start()
        self.addCleanup(self.close);self.url='http://127.0.0.1:'+str(self.server.server_port)
    def close(self):
        self.server.shutdown();self.server.server_close();self.thread.join(timeout=2)
    def denied(self,path,method='GET'):
        with self.assertRaises(HTTPError) as context:urlopen(Request(self.url+path,method=method),timeout=3)
        self.assertEqual(context.exception.code,404)
    def test_metadata_and_encoded_dotfiles(self):
        for path in ('/.git/config','/%2Egit/config','/.env'):
            self.denied(path);self.denied(path,'HEAD')
    def test_no_directory_listing_or_symlink_escape(self):
        self.denied('/assets/');self.denied('/assets/escape.txt')
    def test_paid_lookups_require_the_local_app_header(self):
        from types import SimpleNamespace
        self.server.dashboard_service = SimpleNamespace(dashboard=lambda flight_lookup_ids=None: {'lookups': flight_lookup_ids})
        import json
        url = self.url + '/api/dashboard?flightView=aircraft&focus=abc123'
        for headers, expected in [({}, []), ({'X-Sky-Deck-Client': 'tv'}, ['abc123']),
                ({'X-Sky-Deck-Client': 'tv', 'Sec-Fetch-Site': 'cross-site'}, [])]:
            with urlopen(Request(url, headers=headers), timeout=3) as response:
                self.assertEqual(json.load(response)['lookups'], expected)

    def test_normal_assets_and_root(self):
        with urlopen(self.url+'/',timeout=3) as r:self.assertIn(b'Sky Deck',r.read())
        with urlopen(self.url+'/assets/style.css?v=version',timeout=3) as r:
            self.assertIn(b'white',r.read());self.assertEqual(r.headers.get('Cache-Control'),'no-cache')

if __name__=='__main__':unittest.main()
