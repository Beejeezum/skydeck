import sys as _sys
from pathlib import Path as _RuntimePath
_sys.path.insert(0,str(_RuntimePath(__file__).resolve().parents[1]/'runtime'))
"""Focused offline checks; live warmup is recorded separately."""
import hashlib
import importlib.util
import json
import os
from pathlib import Path
import struct
import tempfile
import threading
import time
import unittest
from unittest.mock import patch

ROOT=Path(__file__).resolve().parents[1]
SPEC=importlib.util.spec_from_file_location('nasa_discovery',ROOT/'runtime/nasa_discovery.py')
n=importlib.util.module_from_spec(SPEC);SPEC.loader.exec_module(n)
CAPTION=('The Moon has craters that formed when asteroids struck its surface long ago. '
         'The lunar crater measures 42 kilometers across and contains ice in permanently shadowed regions. '
         'The measurements may indicate water ice, but they do not prove liquid water exists here.')

def candidate(nid='TEST_1',title='Moon crater ice'):
    return n.prepare_item({'data':[dict(nasa_id=nid,title=title,description=CAPTION,media_type='image',date_created='2026-12-21T00:00:00Z',secondary_creator='NASA/JPL-Caltech') ]},'Our Moon')


def fake_story(engine,nid,title=None,content=None):
    sid='nasa-'+hashlib.sha256(nid.encode()).hexdigest()[:20]
    body=content or (b'\x89PNG\r\n\x1a\n'+b'\0'*8+struct.pack('>II',1280,720)+nid.encode())
    engine.images.mkdir(parents=True,exist_ok=True)
    (engine.images/(sid+'.png')).write_bytes(body)
    return dict(id=sid,sourceId=nid,title=title or nid,image='/api/nasa/image/'+sid,imageSha256=hashlib.sha256(body).hexdigest(),facts=n.extract_facts(CAPTION,'https://images.nasa.gov/details/'+nid),_file=sid+'.png')


class DiscoveryTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory();self.clock=[time.time()]
        self.e=n.NasaDiscovery(self.tmp.name,clock=lambda:self.clock[0])
    def tearDown(self):self.tmp.cleanup()
    def test_facts_preserve_qualifiers_and_negation(self):
        facts=n.extract_facts(CAPTION,'https://images.nasa.gov/details/test')
        self.assertGreaterEqual(len(facts),2)
        text=' '.join(f['text'] for f in facts)
        self.assertIn('may indicate',text);self.assertIn('do not prove',text)
        self.assertLessEqual(sum(len(f['text'].split()) for f in facts),115)
    def test_reject_metadata_and_irrelevant_images(self):
        self.assertIsNone(n.prepare_item({'data':[dict(nasa_id='x',title='NASA news conference',description=CAPTION,media_type='image')]},'x'))
        self.assertIsNone(n.prepare_item({'data':[dict(nasa_id='../escape',title='Moon crater ice',description=CAPTION,media_type='image')]},'x'))
        self.assertIsNone(n.prepare_item({'data':[dict(nasa_id='safe',title='Moon image',description='Read more at https://nasa.gov. Follow us on social media.',media_type='image')]},'x'))
    def test_inventory_numbers_are_not_discovery_headlines(self):
        for title in ('KSC-2009-2991', 'PIA22587', 'ISS065E012345'):
            self.assertIsNone(candidate(title=title))
        for title in ('NGC1300', 'Messier31', 'Jamming with the Spiders from Mars'):
            self.assertIsNotNone(candidate(title=title))
    def test_reload_rejects_previously_cached_inventory_headlines(self):
        story=fake_story(self.e,'CACHE','KSC-2009-2991')
        self.e.manifest.write_text(json.dumps(dict(version=1,stories=[story])))
        loaded=n.NasaDiscovery(self.tmp.name,clock=lambda:self.clock[0]).snapshot(False)
        self.assertEqual(loaded['count'],0)
    def test_reuse_rights_restrictions_and_full_credit(self):
        data=dict(secondary_creator='NASA/JPL-Caltech')
        self.assertIsNone(n.credit_and_usage(data,{'AVAIL:UseRestrictions':'permission required'},CAPTION))
        self.assertIsNone(n.credit_and_usage({'secondary_creator':'NASA / Citizen Artist'},{},CAPTION))
        credit=n.credit_and_usage(data,{},CAPTION)
        self.assertEqual(credit[0],'NASA/JPL-Caltech')
        self.assertIsNotNone(n.credit_and_usage(data,{'ICC_Profile:ProfileCopyright':'Copyright camera manufacturer'},CAPTION))
    def test_dates_do_not_treat_record_creation_as_capture(self):
        self.assertIsNone(n.explicit_observation('NASA source record created on January 3, 2025.'))
        self.assertEqual(n.explicit_observation('This image of the Moon was captured on June 3, 2022.'),'2022-06-03')
    def test_only_official_hosts(self):
        for bad in ('https://evil.example/p.jpg','file:///etc/passwd','https://images-assets.nasa.gov.evil.example/x','https://user@images-assets.nasa.gov/x'):
            with self.assertRaises(ValueError):n.official_url(bad)
        self.assertEqual(n.official_url('http://images-assets.nasa.gov/image/a/a~large.jpg'),'https://images-assets.nasa.gov/image/a/a~large.jpg')
    def test_image_parser_rejects_html(self):
        with self.assertRaises(ValueError):n.image_dimensions(b'<html>wrong</html>')
        self.assertEqual(n.image_dimensions(b'\x89PNG\r\n\x1a\n'+b'\0'*8+struct.pack('>II',1280,720)),((1280,720),'png'))
    def test_initial_deduplication_and_reload(self):
        cs=[candidate('A','Moon Alpha'),candidate('A','Moon Alpha'),candidate('B','Moon Beta'),candidate('C','Moon Beta')]
        def materialize(c):return fake_story(self.e,c['nasa_id'],c['title'])
        with patch.object(self.e,'_discover',return_value=cs),patch.object(self.e,'_materialize',side_effect=materialize):out=self.e.refresh_now()
        self.assertEqual(out['count'],2)
        loaded=n.NasaDiscovery(self.tmp.name,clock=lambda:self.clock[0]).snapshot(False)
        self.assertEqual(loaded['count'],2)
        self.assertEqual(out['stories'][0]['id'],loaded['stories'][0]['id'])
        self.assertNotIn('_file',loaded['stories'][0])
    def test_last_good_fallback_and_retry_backoff(self):
        with patch.object(self.e,'_discover',return_value=[candidate()]),patch.object(self.e,'_materialize',side_effect=lambda c:fake_story(self.e,c['nasa_id'])):good=self.e.refresh_now()
        self.clock[0]+=n.REFRESH_SECONDS+1
        with patch.object(self.e,'_discover',side_effect=OSError('secret upstream detail')):bad=self.e.refresh_now()
        self.assertEqual(bad['stories'],good['stories']);self.assertEqual(bad['status'],'stale')
        self.assertNotIn('secret',bad['error']);self.assertFalse(self.e._due())
        self.clock[0]+=n.RETRY_SECONDS+1;self.assertTrue(self.e._due())
    def test_safe_image_paths_and_symlink_rejection(self):
        s=fake_story(self.e,'SAFE');self.e._state['stories']=[s]
        self.assertEqual(self.e.get_image_path(s['id']).parent,self.e.images)
        for bad in ('../queue.json','%2e%2e%2fsecret','nasa-'+'0'*20+'/x',s['id']+'.png','unknown',None):self.assertIsNone(self.e.get_image_path(bad))
        p=self.e.get_image_path(s['id']);p.unlink();p.symlink_to(Path(self.tmp.name)/'outside')
        self.assertIsNone(self.e.get_image_path(s['id']))
    def test_corrupt_file_cannot_reload(self):
        s=fake_story(self.e,'BROKEN');n.atomic_json(self.e.manifest,dict(version=1,stories=[s]))
        (self.e.images/s['_file']).write_bytes(b'changed')
        self.assertEqual(n.NasaDiscovery(self.tmp.name).snapshot(False)['count'],0)
    def test_snapshot_network_is_background(self):
        started=threading.Event();release=threading.Event()
        def blocked():started.set();release.wait(2);raise OSError('offline')
        with patch.object(self.e,'_discover',side_effect=blocked):
            began=time.monotonic();out=self.e.snapshot();elapsed=time.monotonic()-began
            self.assertLess(elapsed,.15);self.assertEqual(out['status'],'loading');self.assertTrue(started.wait(.5))
            release.set();self.e._worker.join(2)
    def test_cursor_and_old_ids_advance(self):
        cs=[candidate('FIRST')]
        with patch.object(self.e,'_discover',return_value=cs),patch.object(self.e,'_materialize',side_effect=lambda c:fake_story(self.e,c['nasa_id'])):self.e.refresh_now()
        self.assertEqual(self.e._state['cursor'],1);self.assertIn('FIRST',self.e._state['seenIds'])
        with patch.object(self.e,'_discover',return_value=cs),patch.object(self.e,'_materialize') as materialize:self.e.refresh_now()
        materialize.assert_not_called();self.assertEqual(self.e._state['cursor'],2)

    def test_abbreviations_do_not_create_fake_fact_fragments(self):
        text=('The Moon crater No. 302 contains a smaller crater near its inner edge. '
              "NASA's Solar Dynamics Observatory captured a solar flare at 1:30 p.m. EDT on May 3, 2013. "
              'The solar flare emitted ultraviolet light from extremely hot gas.')
        facts=n.extract_facts(text,'https://images.nasa.gov/details/test')
        self.assertTrue(any('1:30 p.m. EDT' in f['text'] for f in facts))
        self.assertTrue(any('No. 302' in f['text'] for f in facts))
        self.assertFalse(any(f['text'].startswith(('302','EDT')) for f in facts))
    def test_no_camera_geometry_or_relative_predictions(self):
        text=CAPTION+' This view looks toward the rings at a phase angle of 90 degrees. The sun is ramping up at the moment, with solar maximum expected in late 2013.'
        facts=n.extract_facts(text,'https://images.nasa.gov/details/test')
        self.assertFalse(any('phase angle' in f['text'] or 'at the moment' in f['text'] for f in facts))
    def test_four_new_max_queue_limit_and_previous_image_grace(self):
        old=[fake_story(self.e,'OLD'+str(i)) for i in range(20)]
        self.e._state.update(stories=old,seenIds=[x['sourceId'] for x in old])
        for x in old:os.utime(self.e.images/x['_file'],(self.clock[0]-172800,self.clock[0]-172800))
        cs=[candidate('NEW'+str(i),'Moon new '+str(i)) for i in range(8)]
        with patch.object(self.e,'_discover',return_value=cs),patch.object(self.e,'_materialize',side_effect=lambda c:fake_story(self.e,c['nasa_id'],c['title'])):
            result=self.e.refresh_now()
        self.assertEqual(result['count'],20)
        self.assertEqual(sum(s['sourceId'].startswith('NEW') for s in result['stories']),4)
        self.assertIsNotNone(self.e.get_image_path(old[-1]['id']))
        self.clock[0]+=3601
        self.assertIsNone(self.e.get_image_path(old[-1]['id']))
    def test_cache_budget_refuses_new_write(self):
        c=candidate();body=b'\x89PNG\r\n\x1a\n'+b'\0'*8+struct.pack('>II',1280,720)+b'x'*200
        def js(url):
            if '/metadata/TEST_1' in url:return {'location':'https://images-assets.nasa.gov/image/TEST_1/metadata.json'}
            if url.endswith('metadata.json'):return {'AVAIL:Description':CAPTION,'XMP:Source':'NASA/JPL-Caltech'}
            return {'collection':{'items':[{'href':'https://images-assets.nasa.gov/image/TEST_1/TEST_1~medium.png'}]}}
        with patch.object(n,'request_json',side_effect=js),patch.object(n,'fetch',return_value=body),patch.object(n,'CACHE_BYTES',100):
            with self.assertRaises(ValueError):self.e._materialize(c)
        self.assertEqual(list(self.e.images.glob('*.png')),[])
    def test_source_pagination_progresses(self):
        urls=[]
        def js(url):urls.append(url);return {'collection':{'items':[]}}
        with patch.object(n,'request_json',side_effect=js):
            self.e._state['cursor']=0;self.e._discover();first=list(urls);urls.clear()
            self.e._state['cursor']=8;self.e._discover();second=list(urls)
        self.assertTrue(any('page=1' in u for u in first))
        self.assertTrue(any('page=2' in u for u in second))

    def test_object_science_precedes_camera_metadata(self):
        text=("This image of the nearby spiral galaxy NGC 300 was taken by Galaxy Evolution Explorer in a single orbit exposure of 27 minutes on October 10, 2003. "
              "NGC 300 lies 7 million light years from our Milky Way galaxy and is one of a group of galaxies in the constellation Sculptor. "
              "The galaxy contains flowing spiral arms and a bright central region of older stars.")
        facts=n.extract_facts(text,'https://images.nasa.gov/details/PIA04924')
        self.assertIn('7 million light years',facts[0]['text'])
        self.assertNotIn('27 minutes',facts[0]['text'])
        self.assertIn('27 minutes',facts[-1]['text'])
    def test_joint_nasa_esa_asset_rejected_despite_nasa_only_credit(self):
        desc='This NASA/ESA Hubble Space Telescope image shows a planetary nebula named NGC 6153, located about 4,000 light-years away.'
        self.assertIsNone(n.credit_and_usage({'secondary_creator':'NASA'},{'AVAIL:UseRestrictions':'none'},desc))


if __name__=='__main__':unittest.main(verbosity=2)
