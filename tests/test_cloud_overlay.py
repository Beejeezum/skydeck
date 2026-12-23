"""Offline GOES projection, alpha, cache and freshness regressions."""
from datetime import datetime, timedelta, timezone
from pathlib import Path
import hashlib, json, struct, sys, tempfile, unittest, zlib
from unittest.mock import patch
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'runtime'))
import cloud_overlay as clouds

@unittest.skipIf(clouds.np is None,'NumPy optional')
class CloudTests(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory();self.root=Path(self.temp.name)
        self.home=self.root/'home.json';self.home.write_text(json.dumps(dict(latitude=26,longitude=-80)))
        self.service=clouds.CloudOverlay(self.home,self.root/'cache');self.service.cache.mkdir()
        self.now=datetime(2026,12,23,4,30,tzinfo=timezone.utc)
    def tearDown(self):self.temp.cleanup()
    def cached(self,age=0):
        png=clouds.encode_png(clouds.np.zeros((16,16,4),dtype='uint8'))
        image_id='cloudmask-'+hashlib.sha256(png).hexdigest()[:24]
        (self.service.cache/(image_id+'.png')).write_bytes(png)
        data=dict(imageId=image_id,url='/api/map/clouds/image/'+image_id,observedAt=clouds.stamp(self.now-timedelta(seconds=age)),fetchedAt=clouds.stamp(self.now),width=16,height=16,bounds=dict(west=-1,east=1,south=-1,north=1),renderVersion=clouds.RENDER_VERSION,_homeSignature=self.service.home()[2],_sourceKey='private')
        (self.service.cache/'manifest.json').write_text(json.dumps(data));return image_id
    def test_official_pug_projection_anchor(self):
        projection=dict(semi_major_axis=6378137.,semi_minor_axis=6356752.31414,perspective_point_height=35786023.,longitude_of_projection_origin=-75.)
        x,y,visible=clouds.scan_angles(33.846162,-84.690932,projection)
        self.assertAlmostEqual(float(x),-.024052,delta=.00002);self.assertAlmostEqual(float(y),.095340,delta=.00002);self.assertTrue(visible)
        x,y,visible=clouds.scan_angles(0,-75,projection);self.assertEqual(float(x),0);self.assertEqual(float(y),0);self.assertTrue(visible)
        self.assertFalse(clouds.scan_angles(0,105,projection)[2])
    def test_confidence_alpha_and_quality(self):
        np=clouds.np
        actual=clouds.class_alpha(np.array([0,1,2,3,255,3,3]),np.array([0,0,0,0,0,1,0]),np.array([1,1,1,1,1,1,0],dtype=bool))
        self.assertEqual(actual.tolist(),[0,0,96,180,0,0,0])
    def test_bilinear_known_quarter_and_centre_weights(self):
        np=clouds.np;classes=np.array([[0,2],[3,0]],dtype='uint8');quality=np.zeros((2,2),dtype='uint8')
        actual=clouds.bilinear_alpha(classes,quality,np.array([0,.25,.5,1]),np.array([0,.25,.5,1]),np.ones(4,dtype=bool))
        self.assertEqual(actual.tolist(),[0,52,69,0])
    def test_bilinear_clear_invalid_off_limb_and_bounds(self):
        np=clouds.np;quality=np.zeros((2,2),dtype='uint8');inside=np.ones(4,dtype=bool)
        x=np.array([0,.2,.7,1]);y=np.array([0,.4,.8,1])
        self.assertEqual(clouds.bilinear_alpha(np.zeros((2,2),dtype='uint8'),quality,x,y,inside).tolist(),[0]*4)
        classes=np.full((2,2),3,dtype='uint8');quality[0,0]=1
        self.assertEqual(clouds.bilinear_alpha(classes,quality,np.array([.1,-.1,.8,.8]),np.array([.1,.8,.8,.8]),np.array([1,1,0,1],dtype=bool)).tolist(),[0,0,0,173])
        values=clouds.bilinear_alpha(classes,np.zeros((2,2),dtype='uint8'),np.linspace(0,1,100),np.linspace(1,0,100),np.ones(100,dtype=bool))
        self.assertTrue(np.all((values>=0)&(values<=180)));self.assertTrue(np.all(values==180))
    def test_old_render_version_is_not_exposed(self):
        self.cached();path=self.service.cache/'manifest.json';data=json.loads(path.read_text());data['renderVersion']=1;path.write_text(json.dumps(data))
        self.assertEqual(self.service.snapshot(self.now,start_refresh=False)['status'],'unavailable')
    def test_same_scan_old_render_is_rebuilt_from_cached_source(self):
        key=self.cached();path=self.service.cache/'manifest.json';data=json.loads(path.read_text());data.update(renderVersion=1,_sourceKey='same-scan');path.write_text(json.dumps(data))
        png=self.service.image_path(key).read_bytes();metadata=dict(width=16,height=16,observedAt=clouds.stamp(self.now),scanStartedAt=clouds.stamp(self.now),renderVersion=clouds.RENDER_VERSION)
        with patch.object(clouds,'latest_source',return_value='same-scan'),patch.object(self.service,'cached_source',return_value=(self.home,self.now-timedelta(seconds=10))),patch.object(clouds,'render_netcdf',return_value=(png,metadata)) as render,patch.object(clouds,'download',side_effect=AssertionError('no redownload')),patch.object(clouds,'utcnow',return_value=self.now):
            self.assertTrue(self.service.prepare_cache());render.assert_called_once()
        result=self.service.snapshot(self.now,start_refresh=False);self.assertEqual(result['renderVersion'],2);self.assertEqual(result['fetchedAt'],clouds.stamp(self.now-timedelta(seconds=10)))
    def test_png_is_true_rgba_without_background(self):
        np=clouds.np;rgba=np.full((16,16,4),255,dtype='uint8');rgba[:,:,3]=0;rgba[0,0,3]=180
        raw=clouds.encode_png(rgba);self.assertEqual(raw[:8],b'\x89PNG\r\n\x1a\n')
        self.assertEqual(struct.unpack('>IIBBBBB',raw[16:29]),(16,16,8,6,0,0,0))
        length=struct.unpack('>I',raw[33:37])[0];rows=zlib.decompress(raw[41:41+length]);self.assertEqual(rows[4],180);self.assertEqual(rows[8],0)
    def test_relative_map_bounds_match_raster(self):
        import regional_imagery
        self.assertEqual(clouds.relative_bounds(clouds.region_extent(),26,-80),regional_imagery.relative_bounds(regional_imagery.region_extent(),26,-80))
    def test_snapshot_fresh_stale_expired_and_private(self):
        for age,expected in ((0,'current'),(900,'current'),(901,'stale'),(1800,'stale'),(1801,'unavailable'),(-61,'unavailable')):
            self.cached(age);result=self.service.snapshot(self.now,start_refresh=False);self.assertEqual(result['status'],expected)
            serialized=json.dumps(result);self.assertNotIn('_home',serialized);self.assertNotIn('latitude',serialized);self.assertNotIn('longitude',serialized);self.assertNotIn('private',serialized)
    def test_cache_image_safe_id_hash_and_symlink(self):
        key=self.cached();self.assertIsNotNone(self.service.image_path(key));self.assertIsNone(self.service.image_path('../manifest'))
        path=self.service.cache/(key+'.png');path.write_bytes(b'wrong');self.assertIsNone(self.service.image_path(key))
        path.unlink();path.symlink_to(self.home);self.assertIsNone(self.service.image_path(key))
    def test_get_image_never_fetches(self):
        key=self.cached()
        with patch.object(clouds,'download',side_effect=AssertionError('network')):self.assertIsNotNone(self.service.image_path(key))
    def test_missing_decoder_stays_offline(self):
        with patch.object(clouds,'h5py',None),patch.object(clouds,'download',side_effect=AssertionError('network')):
            self.assertEqual(self.service.snapshot(self.now)['status'],'unavailable');self.assertIsNone(self.service.worker)
    def test_filename_scan_fraction(self):
        self.assertEqual(clouds.scan_time('20263570428545'),datetime(2026,12,23,4,28,54,500000,tzinfo=timezone.utc))
        self.assertEqual(clouds.parse_time('2026-12-23T04:28:54.5Z'),datetime(2026,12,23,4,28,54,500000,tzinfo=timezone.utc))
        with self.assertRaises(ValueError):clouds.parse_time('2026-12-23T04:28:54')
    @unittest.skipIf(clouds.h5py is None,'h5py optional')
    def test_real_netcdf_layout_and_scan_timestamp(self):
        path=self.root/'test.nc';np=clouds.np
        with clouds.h5py.File(str(path),'w') as f:
            f.attrs['time_coverage_start']='2026-12-23T04:26:17.2Z';f.attrs['time_coverage_end']='2026-12-23T04:28:54.5Z'
            acm=f.create_dataset('ACM',data=np.full((2,2),2,dtype='uint8'));acm.attrs['flag_meanings']='clear probably_clear probably_cloudy cloudy'
            dqf=f.create_dataset('DQF',data=np.zeros((2,2),dtype='uint8'));dqf.attrs['flag_meanings']='good_quality_qf bad_quality_qf'
            f.create_dataset('x',data=np.array([-.2,.2]));f.create_dataset('y',data=np.array([.2,-.2]))
            projection=f.create_dataset('goes_imager_projection',data=0)
            for key,value in dict(semi_major_axis=6378137.,semi_minor_axis=6356752.31414,perspective_point_height=35786023.,longitude_of_projection_origin=-75.,sweep_angle_axis='x').items():projection.attrs[key]=value
        png,metadata=clouds.render_netcdf(path,size=16)
        self.assertEqual(metadata['observedAt'],'2026-12-23T04:28:54.500000Z');self.assertEqual(metadata['cloudPixelFraction'],1)
        length=struct.unpack('>I',png[33:37])[0];rows=zlib.decompress(png[41:41+length]);self.assertEqual(rows[4],96)
    def test_fixed_provider_request_and_bounded_list(self):
        key='ABI-L2-ACMC/2026/357/04/OR_ABI-L2-ACMC-M6_G19_s20263570426172_e20263570428545_c20263570429270.nc'
        body=('<ListBucketResult><Contents><Key>'+key+'</Key></Contents></ListBucketResult>').encode()
        with patch.object(clouds,'download',return_value=body) as fetch:
            self.assertEqual(clouds.latest_source(self.now),key)
            self.assertNotIn('latitude',fetch.call_args[0][0]);self.assertEqual(fetch.call_args[0][1],1024**2)
    def test_invalid_projection_output_size(self):
        with self.assertRaises(ValueError):clouds.encode_png(clouds.np.zeros((1025,16,4),dtype='uint8'))

if __name__=='__main__':unittest.main()
