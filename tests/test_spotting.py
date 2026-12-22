import sys as _sys
from pathlib import Path as _RuntimePath
_sys.path.insert(0,str(_RuntimePath(__file__).resolve().parents[1]/'runtime'))
import copy
import json
import math
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

import companion
from regional_map import LocalProjection
from spotting import normalize_metar, select_spotting, visibility_sm


def plane(identifier, distance_nm=2, elevation=35, altitude=3000, age=2):
    return dict(id=identifier, distanceMi=distance_nm / 0.8689762419, elevation=elevation,
                altitudeFt=altitude, altitudeBaroFt=altitude, seenSeconds=age,
                observedAt=companion.utc_iso(2000000000 - age))


class SpottingTests(unittest.TestCase):
    def test_visibility_units_and_qualifiers(self):
        for value, expected in [('10+', 10), ('1 1/2', 1.5), ('1/4', .25), (3, 3), ('M1/4', 0)]:
            self.assertEqual(visibility_sm(value), expected)
        for value in [None, '', True, 'bad']:
            self.assertIsNone(visibility_sm(value))

    def test_observation_time_ceiling_agl_msl_and_age(self):
        reports = [dict(icaoId='KBCT', obsTime=1000, reportTime='FUTURE PRODUCT TIME',
                        visib='10+', elev=3, clouds=[{'cover':'SCT','base':3600},{'cover':'BKN','base':7000}])]
        metar = normalize_metar(reports, 1100, 'retrieved', 2)
        self.assertTrue(metar['usable'])
        self.assertEqual(metar['ageSeconds'], 100)
        self.assertEqual(metar['ceilingFtAgl'], 7000)
        self.assertAlmostEqual(metar['ceilingFtMsl'], 7009.8)
        self.assertAlmostEqual(metar['visibilityNm'], 8.6898)
        self.assertNotIn('reportTime', metar)
        self.assertFalse(normalize_metar(reports, 6401, station_distance_nm=2)['usable'])
        self.assertFalse(normalize_metar(reports, 1100, station_distance_nm=20)['usable'])

    def test_scattered_clouds_are_not_a_ceiling_and_obscuration_is_conservative(self):
        metar = normalize_metar([dict(icaoId='KBCT', obsTime=1000, visib=10, elev=3,
            clouds=[{'cover':'FEW','base':2000},{'cover':'SCT','base':4000}])], 1100)
        self.assertIsNone(metar['ceilingFtMsl'])
        self.assertFalse(metar['ceilingUnknown'])
        unknown = normalize_metar([dict(icaoId='KBCT', obsTime=1000, elev=3,
            clouds=[{'cover':'OVX','base':None}])], 1100)
        self.assertTrue(unknown['ceilingUnknown'])
        self.assertEqual(select_spotting([plane('x')], unknown)['ids'], [])
        vertical = normalize_metar([dict(icaoId='KBCT', obsTime=1000, elev=3, vertVis=500)], 1100)
        self.assertAlmostEqual(vertical['ceilingFtMsl'], 509.8)

    def test_near_high_fresh_only_and_at_most_three_without_padding(self):
        rows = [plane('a', elevation=70),plane('b', elevation=50),plane('c', elevation=35),plane('d', elevation=20),
                plane('far', distance_nm=7),plane('low', elevation=14),plane('old', age=31)]
        result = select_spotting(rows)
        self.assertEqual(result['ids'], ['a','b','c'])
        self.assertEqual(result['maxAgeSeconds'],30)
        self.assertEqual(sum(r['viewEligible'] for r in rows),3)
        self.assertIn('outside-quiet-shortlist',rows[3]['viewExclusionReasons'])
        empty=select_spotting([plane('far',distance_nm=7),plane('low',elevation=10)])
        self.assertEqual(empty['ids'],[])
        self.assertEqual(empty['reason'],'No nearby overhead aircraft')

    def test_actual_cloud_ceiling_and_visibility_screen(self):
        weather=dict(usable=True,ceilingFtMsl=4000,visibilityNm=6)
        rows=[plane('below',altitude=2500),plane('above',altitude=5000)]
        result=select_spotting(rows,weather)
        self.assertEqual(result['ids'],['below'])
        self.assertIn('above-observed-ceiling',rows[1]['viewExclusionReasons'])
        limited=select_spotting([plane('haze',distance_nm=3)],dict(usable=True,visibilityNm=1))
        self.assertEqual(limited['ids'],[])
        self.assertEqual(limited['reason'],'Visibility is limited')
        stale=normalize_metar([dict(icaoId='KBCT',obsTime=1000,elev=3,visib=0,clouds=[{'cover':'OVC','base':100}])],7000)
        self.assertEqual(select_spotting([plane('geometry')],stale)['ids'],['geometry'])

    def test_size_proxy_only_uses_known_dimensions(self):
        unknown=plane('unknown')
        known=dict(plane('known'),wingspanM=35.8,lengthM=37.57)
        result=select_spotting([unknown,known])
        self.assertIsNone(unknown['apparentSizeArcmin'])
        self.assertGreater(known['apparentSizeArcmin'],0)
        self.assertEqual(result['ids'][0],'known')

    def test_raster_projection_matches_one_nm_export_offsets(self):
        latitude,longitude=26.0,-80.0
        p=LocalProjection(latitude,longitude)
        self.assertEqual(p.raster_project(latitude,longitude),(0,0))
        phi=math.radians(latitude)
        delta=1852/(6378137*math.cos(phi))
        east_lat=latitude
        east_lon=longitude+math.degrees(delta)
        east,north=p.raster_project(east_lat,east_lon)
        self.assertAlmostEqual(east,1,places=8)
        self.assertAlmostEqual(north,0,places=8)
        north_lat=math.degrees(2*math.atan(math.exp(math.log(math.tan(math.pi/4+phi/2))+delta))-math.pi/2)
        east,north=p.raster_project(north_lat,longitude)
        self.assertAlmostEqual(east,0,places=8)
        self.assertAlmostEqual(north,1,places=8)

    def test_dashboard_keeps_raw_rows_but_shortlists_and_reages_after_weather(self):
        with tempfile.TemporaryDirectory() as temp:
            home=Path(temp)/'home.json'
            home.write_text(json.dumps({'latitude':26.12345678,'longitude':-80.23456789,'label':'PRIVATE HOME'}))
            service=companion.DashboardService(home_file=home,nasa_provider=lambda:{'status':'unavailable','stories':[]}, imagery_provider=lambda: {'status': 'unavailable', 'variants': {}}, cloud_provider=lambda: {'status':'unavailable'}, metadata_provider=lambda rows,ids:(rows,{'status':'unavailable'}))
            self.addCleanup(lambda:service.pool.shutdown(wait=True))
            service.weather=lambda:({}, {'status':'current'})
            service.sky=lambda:({'sunAltitude':20}, {'status':'current'})
            service.aircraft=lambda:([plane('near',age=29),plane('far',distance_nm=12)], {'status':'current'})
            clock=[2000000000.0]
            def slow_weather():
                clock[0]+=5
                return {'usable':False,'status':'unavailable'},{'status':'unavailable'}
            service.spotting_weather=slow_weather
            with patch.object(companion.time,'time',side_effect=lambda:clock[0]):result=service.dashboard()
            self.assertEqual(len(result['aircraft']),2)
            self.assertEqual(result['map']['spotting']['ids'],[])
            self.assertEqual(result['map']['bounds'],{'west':-3,'east':3,'south':-3,'north':3})
            self.assertEqual(result['aircraft'][0]['seenSeconds'],34)
            body=json.dumps(result)
            for private in ['26.12345678','-80.23456789','PRIVATE HOME']:
                self.assertNotIn(private,body)


if __name__=='__main__':unittest.main()
