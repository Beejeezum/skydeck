"""Regional map membership is separate from optional close viewing quality."""
import copy,json,sys,tempfile,unittest
from pathlib import Path
from unittest.mock import patch
ROOT=Path(__file__).resolve().parents[1];sys.path.insert(0,str(ROOT/'runtime'))
import companion
from spotting import select_regional_traffic,select_spotting,SM_TO_NM

def plane(identifier,nm=10,elevation=3,age=2,altitude=1000):
    return dict(id=identifier,hex=identifier,callsign='EXM123',distanceMi=nm/SM_TO_NM,groundDistanceNm=nm,eastNm=nm,northNm=0,elevation=elevation,altitudeFt=altitude,altitudeBaroFt=altitude,seenSeconds=age,observedAt=companion.utc_iso(2000000000-age),source='adsb.fi')

class RegionalTrafficTests(unittest.TestCase):
    def test_far_low_and_cloud_screened_aircraft_remain_on_map(self):
        rows=[plane('far',nm=20,elevation=2,altitude=30000),plane('near',nm=2,elevation=50,altitude=5000)]
        self.assertEqual(select_spotting(rows,dict(usable=True,ceilingFtMsl=500,visibilityNm=1))['ids'],[])
        regional=select_regional_traffic(rows)
        self.assertEqual(set(regional['ids']),{'far','near'})
        self.assertTrue(all(r['trafficEligible'] for r in rows));self.assertFalse(any(r['viewEligible'] for r in rows))
        self.assertIn('not assessed',regional['visibilityClaim'])
    def test_complete_nontruncated_tour(self):
        rows=[plane('p'+str(i),nm=1+i/3,elevation=i%80) for i in range(40)]
        regional=select_regional_traffic(rows)
        self.assertEqual(regional['count'],40);self.assertEqual(len(regional['tourIds']),40)
        self.assertEqual(set(regional['ids']),set(regional['tourIds']))
        self.assertEqual(len(set(regional['tourIds'])),40);self.assertIn(regional['heroId'],regional['ids'])
        self.assertEqual(sorted(r['trafficRank'] for r in rows),list(range(40)))
    def test_freshness_ground_missing_and_range_rules(self):
        rows=[plane('fresh',nm=25,age=30),plane('delayed',age=31),plane('expired',age=61),plane('outside',nm=25.1),plane('ground'),plane('missing'),plane('DEMO-1'),dict(plane('labelled'),source='Design sample')]
        rows[4]['ground']=True;rows[5]['eastNm']=None
        regional=select_regional_traffic(rows)
        self.assertEqual(regional['ids'],['fresh']);self.assertEqual(regional['delayedIds'],['delayed'])
        self.assertEqual(regional['maxAgeSeconds'],30);self.assertEqual(regional['rangeNm'],25)
        for r in rows[1:]:self.assertFalse(r['trafficEligible'])
    def test_unknown_altitude_not_fabricated_or_hidden(self):
        rows=[plane('unknown',elevation=None,altitude=None)]
        self.assertEqual(select_regional_traffic(rows)['ids'],['unknown']);self.assertFalse(rows[0]['trafficAltitudeKnown'])
        self.assertIsNone(rows[0]['elevation']);self.assertIsNone(rows[0]['altitudeFt'])
    def test_stable_ranking_does_not_exclude_far_aircraft(self):
        rows=[plane('low',nm=20,elevation=1),plane('close',nm=1,elevation=20),plane('high',nm=10,elevation=80)]
        first=select_regional_traffic(copy.deepcopy(rows));second=select_regional_traffic(copy.deepcopy(list(reversed(rows))))
        self.assertEqual(first['tourIds'],second['tourIds']);self.assertEqual(set(first['tourIds']),{'low','close','high'})
        self.assertEqual(first['heroId'],'close')
    def test_nonfinite_missing_and_duplicate_positions(self):
        rows=[plane('one'),plane('one'),plane('nan'),plane('badage'),plane('nocoords')]
        rows[2]['groundDistanceNm']=float('nan');rows[2]['distanceMi']=None
        rows[3]['seenSeconds']=float('nan');rows[4].pop('eastNm')
        self.assertEqual(select_regional_traffic(rows)['ids'],['one'])
    def test_freshest_duplicate_wins_independently_of_input_order(self):
        for ages in ((35,2),(2,35),(5,2),(2,5)):
            with self.subTest(ages=ages):
                rows=[plane('same',nm=age/2,age=age) for age in ages]
                result=select_regional_traffic(rows)
                self.assertEqual(result['ids'],['same']);self.assertEqual(result['tourIds'],['same'])
                self.assertEqual(result['delayedIds'],[])
                chosen=[row for row in rows if row['trafficEligible']]
                self.assertEqual(len(chosen),1);self.assertEqual(chosen[0]['seenSeconds'],2)
                self.assertEqual(chosen[0]['regionalDistanceNm'],1)
    def test_newer_ground_record_does_not_resurrect_older_airborne_duplicate(self):
        rows=[plane('same',age=5),dict(plane('same',age=2),ground=True)]
        result=select_regional_traffic(rows)
        self.assertEqual(result['ids'],[]);self.assertEqual(result['delayedIds'],[])
        self.assertFalse(any(row['trafficEligible'] for row in rows))
    def test_freshest_duplicate_selection_accepts_iterator_input(self):
        rows=(plane('same',age=age) for age in (35,2))
        result=select_regional_traffic(rows)
        self.assertEqual(result['ids'],['same']);self.assertEqual(result['delayedIds'],[])
    def test_repeated_reference_does_not_clear_selected_record(self):
        row=plane('same',age=2)
        result=select_regional_traffic([row,row])
        self.assertEqual(result['ids'],['same']);self.assertTrue(row['trafficEligible'])
        self.assertIsNone(row['trafficExclusionReason'])

class MapImageryMergeTests(unittest.TestCase):
    def test_independent_attribution_and_proxy_paths(self):
        near={'status':'current','credit':'NAIP','sourceUrl':'https://example.com/near','variants':{'near':{'url':'/api/map/imagery/near','bounds':{'west':-3}}}}
        regional={'status':'current','credit':'EOX','licenseUrl':'https://example.com/license','variants':{'regional':{'url':'/api/map/imagery/regional','bounds':{'west':-100}}}}
        merged=companion.merge_map_imagery(near,regional)
        self.assertEqual(merged['credit'],'EOX')
        self.assertEqual(merged['variants']['near']['credit'],'NAIP')
        self.assertEqual(merged['variants']['regional']['licenseUrl'],'https://example.com/license')
        self.assertEqual(companion.merge_map_imagery(near,{'status':'loading','variants':{}})['credit'],'NAIP')

class DashboardRegionalTests(unittest.TestCase):
    def test_all_region_positions_metadata_order_and_privacy(self):
        now=2000000000;seen_ids=[]
        with tempfile.TemporaryDirectory() as tmp:
            home=Path(tmp)/'home.json';home.write_text(json.dumps(dict(latitude=0,longitude=0,label='PRIVATE HOME ADDRESS')))
            def metadata(rows,ids):seen_ids.extend(ids);return rows,{'status':'unavailable'}
            service=companion.DashboardService(home_file=home,nasa_provider=lambda:{'status':'unavailable','stories':[]},imagery_provider=lambda:{'status':'unavailable','variants':{}},cloud_provider=lambda:{'status':'unavailable'},metadata_provider=metadata)
            self.addCleanup(lambda:service.pool.shutdown(wait=True))
            base=dict(t='A320',flight='EXM123',lat=.01,lon=.01,alt_baro=5000,seen_pos=1,ownOp='PRIVATE OWNER')
            records=[dict(base,hex='abc001'),dict(base,hex='abc002',lat=.2,lon=.2,alt_baro=30000),dict(base,hex='abc003',lat=.05,lon=.1,alt_baro=1000),dict(base,hex='abc004',lat=.02,lon=.02,alt_baro=None),dict(base,hex='abc005',seen_pos=35),dict(base,hex='abc006',seen_pos=61),dict(base,hex='abc007',alt_baro='ground'),dict(base,hex='abc008',lat=None)]
            service.weather=lambda:({'temperature':75},{'status':'current'})
            service.sky=lambda:({'sunAltitude':20},{'status':'current'})
            service.spotting_weather=lambda:({'usable':True,'ceilingFtMsl':500,'visibilityNm':1},{'status':'current'})
            with patch.object(companion.time,'time',return_value=now),patch.object(companion,'request_json',return_value={'now':now,'ac':records}):result=service.dashboard()
        traffic=result['map']['traffic']
        self.assertEqual(set(traffic['ids']),{'abc001','abc002','abc003','abc004'})
        self.assertEqual(result['map']['spotting']['ids'],[])
        self.assertEqual(traffic['delayedIds'],['abc005']);self.assertEqual(seen_ids,traffic['tourIds'])
        unknown=next(r for r in result['aircraft'] if r['id']=='abc004')
        self.assertIsNone(unknown['altitudeFt']);self.assertIsNone(unknown['elevation']);self.assertEqual(unknown['airborneStatus'],'not-ground-reported')
        for r in result['aircraft']:
            for key in ('lat','lon','latitude','longitude','ownOp'):self.assertNotIn(key,r)
        self.assertNotIn('PRIVATE',json.dumps(result))

if __name__=='__main__':unittest.main(verbosity=2)
