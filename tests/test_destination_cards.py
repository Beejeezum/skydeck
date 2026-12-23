"""City sources, license integrity, bounded cache and HTTP fixtures; no internet."""
import copy, json, struct, sys, tempfile, threading, unittest, zlib
from pathlib import Path
from unittest.mock import patch
from urllib.error import HTTPError
from urllib.request import Request, urlopen
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'runtime'))
import companion
import destination_cards as dc

def png(width=480, height=240):
    def chunk(kind, data): return struct.pack('>I', len(data))+kind+data+struct.pack('>I', zlib.crc32(kind+data)&0xffffffff)
    return b'\x89PNG\r\n\x1a\n'+chunk(b'IHDR', struct.pack('>IIBBBBB',width,height,8,2,0,0,0))+chunk(b'IDAT',zlib.compress((b'\0'+b'\xff\xff\xff'*width)*height))+chunk(b'IEND',b'')

class Sources(unittest.TestCase):
    def setUp(self):
        self.summary={'type':'standard','extract':'Atlanta is a city in Georgia.','originalimage':{'source':'https://upload.wikimedia.org/wikipedia/commons/a/ab/Atlanta.jpg'}}
        self.info={'url':self.summary['originalimage']['source'],'thumburl':'https://upload.wikimedia.org/wikipedia/commons/thumb/a/ab/Atlanta.jpg/480px-Atlanta.jpg','extmetadata':{'Artist':{'value':'<a href="/user">Example photographer</a>'},'LicenseShortName':{'value':'CC BY-SA 4.0'},'LicenseUrl':{'value':'https://creativecommons.org/licenses/by-sa/4.0/'}}}
        self.calls=[]
    def source(self,url):
        self.calls.append(url)
        return copy.deepcopy(self.summary) if '/page/summary/' in url else {'query':{'pages':[{'imageinfo':[copy.deepcopy(self.info)]}]}}
    def build(self,image=None): return dc.build_card('atlanta','Atlanta','Atlanta',self.source,lambda *args:png() if image is None else image)
    def test_curated_fact_and_complete_image_attribution(self):
        card,body=self.build();self.assertIn('1996',card['fact']);self.assertEqual(card['sourceUrl'],dc.CURATED_FACTS['atlanta'][2]);self.assertEqual(card['imageCredit'],'Example photographer · CC BY-SA 4.0');self.assertRegex(card['image'],r'^/api/destinations/image/city-[a-f0-9]{20}$');self.assertEqual(body,png());self.assertEqual(len(self.calls),2)
    def test_query_excludes_local_unknown_and_arbitrary_titles(self):
        self.assertEqual(dc.codes_from_query('airports=FLL,PBI'),[]);self.assertEqual(dc.codes_from_query('airports=JFK,JFK'),['JFK']);self.assertEqual(dc.codes_from_query('airports=ZZZ'),[])
        for value in ('','airports=ATL&airports=JFK','airports=ATL,JFK,BOS','airports=http://localhost','airports=atl','airports=ATL&url=https://example.com'):
            with self.subTest(value=value),self.assertRaises(ValueError):dc.codes_from_query(value)
    def test_ssrf_and_redirect_hosts_are_bounded(self):
        for url in ('http://en.wikipedia.org/wiki/Atlanta','https://127.0.0.1/x','https://en.wikipedia.org.evil.test/x','https://user@commons.wikimedia.org/x','https://upload.wikimedia.org/private.jpg','https://upload.wikimedia.org:8443/wikipedia/commons/x'):
            with self.subTest(url=url),self.assertRaises(ValueError):dc.approved_url(url)
    def test_current_thumbnail_host_and_tracking_query_normalize(self):
        self.summary['originalimage']['source']='https://thumb.wikimedia.org/wikipedia/commons/thumb/a/ab/Atlanta.jpg/3840px-Atlanta.jpg?utm_source=en.wikipedia.org'
        self.info['url']+='?utm_campaign=api'
        self.info['thumburl']=self.info['thumburl'].replace('upload.wikimedia.org','thumb.wikimedia.org')
        card,_=self.build();self.assertEqual(card['city'],'Atlanta')
    def test_nonfree_missing_attribution_and_mismatched_image_rejected(self):
        for field,value in [('LicenseShortName','Fair use'),('Artist',''),('Restrictions','Noncommercial only'),('LicenseUrl','https://evil.example/license'),('LicenseShortName','CC0'),('LicenseShortName','CC BY 3.0')]:
            before=copy.deepcopy(self.info);self.info['extmetadata'][field]={'value':value}
            with self.subTest(field=field,value=value),self.assertRaises(ValueError):self.build()
            self.info=before
        self.info['url']='https://upload.wikimedia.org/wikipedia/commons/a/ab/Other.jpg'
        with self.assertRaises(ValueError):self.build()
    def test_corrupt_truncated_and_giant_rasters_rejected(self):
        corrupt=bytearray(png());corrupt[45]^=1
        for image in (b'<svg></svg>',b'\xff\xd8\xff',png()[:-12],png(2000,4),bytes(corrupt),b'x'*(dc.MAX_IMAGE+1)):
            with self.subTest(length=len(image)),self.assertRaises(ValueError):self.build(image)
    def test_complete_interesting_fact_not_generic_city_filler(self):
        self.assertIsNone(dc.summary_fact('Atlanta is a city in Georgia. It is very big.'))
        text='Example is a city. The city lies on three islands connected by several bridges.'
        self.assertEqual(dc.summary_fact(text),'The city lies on three islands connected by several bridges.')
    def test_response_mime_is_checked_before_publication(self):
        class Response:
            headers=type('Headers',(),{'get_content_type':lambda self:'text/html'})()
            def __enter__(self):return self
            def __exit__(self,*args):pass
            def geturl(self):return 'https://upload.wikimedia.org/wikipedia/commons/a/ab/Atlanta.jpg'
            def read(self,*args):return png()
        opener=type('Opener',(),{'open':lambda self,*args,**kwargs:Response()})()
        with patch.object(dc.urllib.request,'build_opener',return_value=opener),self.assertRaises(ValueError):dc.fetch(Response().geturl(),dc.MAX_IMAGE,'image/jpeg,image/png')

class Queue:
    def __init__(self):self.calls=[]
    def submit(self,callback,*args):self.calls.append((callback,args))
    def finish(self):
        pending,self.calls=self.calls,[]
        for callback,args in pending:callback(*args)

class Cache(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory();self.addCleanup(self.temp.cleanup);self.now=2000000000;self.queue=Queue();self.source=Sources();self.source.setUp()
        self.engine=dc.DestinationCards(self.temp.name,builder=lambda *args:self.source.build(),executor=self.queue,clock=lambda:self.now)
    def test_background_dedup_local_cache_and_restart(self):
        self.assertEqual(self.engine.snapshot(['ATL'])['status'],'loading');self.engine.snapshot(['ATL']);self.assertEqual(len(self.queue.calls),1);self.queue.finish();result=self.engine.snapshot(['ATL']);self.assertEqual(result['status'],'current');self.assertNotIn('_file',result['cards']['ATL']);self.assertEqual(len(self.queue.calls),0)
        restored=dc.DestinationCards(self.temp.name,executor=self.queue,clock=lambda:self.now);self.assertEqual(restored.snapshot(['ATL'])['cards']['ATL']['city'],'Atlanta');self.assertEqual(len(self.queue.calls),0)
    def test_failure_preserves_previous_card_and_backoff(self):
        self.engine.snapshot(['ATL']);self.queue.finish();before=self.engine.snapshot(['ATL'])['cards']['ATL'];self.now+=dc.TTL+1;self.engine.builder=lambda *args:(_ for _ in ()).throw(OSError('private diagnostic'));self.engine.snapshot(['ATL']);self.queue.finish();after=self.engine.snapshot(['ATL']);self.assertEqual(after['cards']['ATL'],before);self.assertNotIn('private diagnostic',json.dumps(after));self.assertEqual(len(self.queue.calls),0);self.now+=dc.RETRY;self.engine.snapshot(['ATL']);self.assertEqual(len(self.queue.calls),1)
    def test_failed_metadata_commit_cleans_new_image_and_temp(self):
        self.engine.snapshot(['ATL'])
        original=Path.replace
        def fail_metadata(path,target):
            if str(target).endswith('cards.json'):raise OSError('fixture disk failure')
            return original(path,target)
        with patch.object(Path,'replace',fail_metadata):self.queue.finish()
        self.assertEqual(list(self.engine.images.iterdir()),[]);self.assertEqual(self.engine._cards,{})
    def test_traversal_unknown_and_symlink_image_denied(self):
        self.engine.snapshot(['ATL']);self.queue.finish();card=self.engine.snapshot(['ATL'])['cards']['ATL'];identifier=card['imageId'];path=self.engine.image_path(identifier);path.unlink();outside=Path(self.temp.name)/'private.txt';outside.write_text('private');path.symlink_to(outside)
        for identifier in (identifier,'../../private.txt','city-not-real'):self.assertIsNone(self.engine.image_path(identifier))

class Http(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory();self.addCleanup(self.temp.cleanup);self.queue=Queue();source=Sources();source.setUp();self.engine=dc.DestinationCards(self.temp.name,builder=lambda *args:source.build(),executor=self.queue);self.engine.snapshot(['ATL']);self.queue.finish();self.patch=patch.object(dc,'engine',return_value=self.engine);self.patch.start();self.addCleanup(self.patch.stop)
        self.server=companion.ThreadingHTTPServer(('127.0.0.1',0),companion.SkyDeckHandler);self.worker=threading.Thread(target=self.server.serve_forever,daemon=True);self.worker.start();self.addCleanup(self.stop);self.base='http://127.0.0.1:'+str(self.server.server_port)
    def stop(self):self.server.shutdown();self.server.server_close();self.worker.join(timeout=2)
    def test_guarded_endpoint_and_local_image(self):
        for headers in ({},{'X-Sky-Deck-Client':'tv','Sec-Fetch-Site':'cross-site'}):
            with self.assertRaises(HTTPError) as raised:urlopen(Request(self.base+'/api/destinations?airports=ATL',headers=headers),timeout=3)
            self.assertEqual(raised.exception.code,403)
        with urlopen(Request(self.base+'/api/destinations?airports=ATL',headers={'X-Sky-Deck-Client':'tv'}),timeout=3) as response:card=json.load(response)['cards']['ATL']
        with urlopen(self.base+card['image'],timeout=3) as response:self.assertEqual(response.headers['Content-Type'],'image/png');self.assertEqual(response.headers['X-Content-Type-Options'],'nosniff');self.assertEqual(response.read(),png())
        with self.assertRaises(HTTPError) as raised:urlopen(self.base+'/api/destinations/image/..%2Fprivate',timeout=3)
        self.assertEqual(raised.exception.code,404)

if __name__=='__main__':unittest.main()
