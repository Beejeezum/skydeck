"""Observed GOES19 cloud classifications as a transparent flat-map overlay.

No GeoColor land pixels, synthetic cloud texture or observer coordinates in
provider requests/public snapshots. Optional h5py; NumPy and stdlib PNG writer.
"""
from __future__ import annotations
from datetime import datetime, timedelta, timezone
from pathlib import Path
import hashlib, json, math, os, re, struct, threading, urllib.parse, urllib.request, xml.etree.ElementTree as ET, zlib
try:
    import numpy as np
except ImportError:
    np = None
try:
    import h5py
except (ImportError, OSError, ValueError):
    h5py = None
UTC = timezone.utc
RADIUS = 6378137.0
BUCKET = 'https://noaa-goes19.s3.amazonaws.com/'
SOURCE_URL = 'https://www.ncei.noaa.gov/access/metadata/landing-page/bin/iso?id=gov.noaa.ncdc:C01503'
KEY_RE = re.compile(r'^ABI-L2-ACMC/\d{4}/\d{3}/\d{2}/OR_ABI-L2-ACMC-M6_G19_s(\d{14})_e(\d{14})_c\d{14}\.nc$')
IMAGE_RE = re.compile(r'^cloudmask-[0-9a-f]{24}$')
MAX_SOURCE, REFRESH_SECONDS, FRESH_SECONDS, MAX_AGE_SECONDS = 12*1024**2, 600, 900, 1800
RENDER_VERSION = 2
REGION_WGS84 = (-82.2, 24.8, -78.2, 28.3)
STATE = Path(os.environ.get('SKY_DECK_STATE_DIR', str(Path(__file__).resolve().parent.parents[2]/'work/living-room-lab'))).expanduser()
def utcnow(): return datetime.now(UTC)
def stamp(value): return value.astimezone(UTC).isoformat().replace('+00:00','Z')
def parse_time(value):
    # Python 3.9's fromisoformat rejects NOAA's one-digit fractional seconds.
    if not isinstance(value,str) or not re.fullmatch(r'\d{4}-\d\d-\d\dT\d\d:\d\d:\d\d(?:\.\d{1,6})?(?:Z|[+-]\d\d:\d\d)',value):raise ValueError('Invalid UTC observation timestamp')
    fmt='%Y-%m-%dT%H:%M:%S'+('.%f' if '.' in value else '')+'%z'
    return datetime.strptime(value.replace('Z','+0000'),fmt).astimezone(UTC)
def scan_time(value): return datetime.strptime(value[:13],'%Y%j%H%M%S').replace(tzinfo=UTC)+timedelta(seconds=int(value[13:])/10.0)
def mercator(latitude,longitude):
    if not(math.isfinite(latitude) and math.isfinite(longitude) and -85<latitude<85 and -180<=longitude<=180): raise ValueError('Invalid private observer location')
    return RADIUS*math.radians(longitude),RADIUS*math.log(math.tan(math.pi/4+math.radians(latitude)/2))
def region_extent():
    w,s,e,n=REGION_WGS84; xmin,ymin=mercator(s,w);xmax,ymax=mercator(n,e)
    return dict(xmin=xmin,ymin=ymin,xmax=xmax,ymax=ymax)
def relative_bounds(extent,latitude,longitude):
    x,y=mercator(latitude,longitude);scale=math.cos(math.radians(latitude))/1852.0
    return dict(west=(extent['xmin']-x)*scale,east=(extent['xmax']-x)*scale,south=(extent['ymin']-y)*scale,north=(extent['ymax']-y)*scale)
def scan_angles(latitude,longitude,projection):
    """Forward ellipsoid->ABI fixed-grid geometry, using file projection attrs."""
    lat,lon=np.deg2rad(latitude),np.deg2rad(longitude)
    a,b=projection['semi_major_axis'],projection['semi_minor_axis'];height=projection['perspective_point_height']+a
    lat_c=np.arctan(b*b/(a*a)*np.tan(lat));radius=b/np.sqrt(1-(1-b*b/(a*a))*np.cos(lat_c)**2)
    delta=lon-math.radians(projection['longitude_of_projection_origin'])
    px=radius*np.cos(lat_c)*np.cos(delta);py=radius*np.cos(lat_c)*np.sin(delta);pz=radius*np.sin(lat_c)
    sx,sy,sz=height-px,-py,pz
    return np.arctan2(-sy,np.sqrt(sx*sx+sz*sz)),np.arctan2(sz,sx),height*px>a*a
def encode_png(rgba):
    rgba=np.asarray(rgba,dtype=np.uint8)
    if rgba.ndim!=3 or rgba.shape[2]!=4 or max(rgba.shape[:2])>1024:raise ValueError('Invalid bounded RGBA raster')
    height,width=rgba.shape[:2]
    def chunk(kind,body):return struct.pack('>I',len(body))+kind+body+struct.pack('>I',zlib.crc32(kind+body)&0xffffffff)
    rows=b''.join(b'\0'+rgba[row].tobytes() for row in range(height))
    return b'\x89PNG\r\n\x1a\n'+chunk(b'IHDR',struct.pack('>IIBBBBB',width,height,8,6,0,0,0))+chunk(b'IDAT',zlib.compress(rows,6))+chunk(b'IEND',b'')
def _text(value):return value.decode('ascii') if isinstance(value,bytes) else str(value)
def class_alpha(classes,quality,inside):
    """Confidence styling, not measured cloud optical opacity."""
    return np.where(inside & (quality==0),np.where(classes==3,180,np.where(classes==2,96,0)),0).astype(np.uint8)

def bilinear_alpha(classes,quality,x,y,inside):
    """Interpolate styled cell-centre alpha, never categorical weather data."""
    native=class_alpha(classes,quality,np.ones(classes.shape,dtype=bool))
    height,width=native.shape
    finite=np.isfinite(x)&np.isfinite(y)
    x=np.where(finite,x,0);y=np.where(finite,y,0)
    valid=inside&finite&(x>=0)&(x<=width-1)&(y>=0)&(y<=height-1)
    x0=np.clip(np.floor(x).astype(int),0,width-1);y0=np.clip(np.floor(y).astype(int),0,height-1)
    x1=np.minimum(x0+1,width-1);y1=np.minimum(y0+1,height-1)
    wx=np.clip(x-x0,0,1);wy=np.clip(y-y0,0,1)
    mixed=(native[y0,x0]*(1-wx)*(1-wy)+native[y0,x1]*wx*(1-wy)+native[y1,x0]*(1-wx)*wy+native[y1,x1]*wx*wy)
    nearest_x=np.clip(np.rint(x).astype(int),0,width-1);nearest_y=np.clip(np.rint(y).astype(int),0,height-1)
    valid=valid&(quality[nearest_y,nearest_x]==0)&(classes[nearest_y,nearest_x]<=3)
    return np.where(valid,np.clip(np.rint(mixed),0,180),0).astype(np.uint8)

def render_netcdf(path,extent=None,size=1024):
    if np is None or h5py is None:raise RuntimeError('Optional cloud dependencies unavailable')
    if not isinstance(size,int) or not 16<=size<=1024:raise ValueError('Invalid output size')
    extent=extent or region_extent()
    with h5py.File(str(path),'r') as data:
        source_classes,source_quality=data['ACM'],data['DQF']
        if source_classes.ndim!=2 or source_classes.shape!=source_quality.shape or source_classes.size>12000000 or source_classes.dtype.kind!='u' or source_quality.dtype.kind!='u':raise ValueError('Unexpected cloud grid')
        if _text(source_classes.attrs.get('flag_meanings',''))!='clear probably_clear probably_cloudy cloudy' or not _text(source_quality.attrs.get('flag_meanings','')).startswith('good_quality_qf '):raise ValueError('Unexpected cloud classification semantics')
        classes=np.asarray(source_classes);quality=np.asarray(source_quality)
        attrs=data['goes_imager_projection'].attrs
        if _text(attrs['sweep_angle_axis'])!='x':raise ValueError('Unexpected satellite projection')
        projection={k:float(np.asarray(attrs[k]).reshape(-1)[0]) for k in ('semi_major_axis','semi_minor_axis','perspective_point_height','longitude_of_projection_origin')}
        if not all(math.isfinite(v) for v in projection.values()) or not 6300000<projection['semi_minor_axis']<=projection['semi_major_axis']<6400000 or not 35000000<projection['perspective_point_height']<37000000:raise ValueError('Invalid satellite projection')
        axes=[]
        for key,count in (('x',classes.shape[1]),('y',classes.shape[0])):
            axis=data[key];values=np.asarray(axis,dtype=float)*float(np.asarray(axis.attrs.get('scale_factor',1)).reshape(-1)[0])+float(np.asarray(axis.attrs.get('add_offset',0)).reshape(-1)[0])
            if values.shape!=(count,) or count<2 or not np.all(np.isfinite(values)) or not np.allclose(np.diff(values),values[1]-values[0],rtol=1e-4,atol=1e-9) or abs(values[1]-values[0])<1e-10:raise ValueError('Unexpected fixed grid axis')
            axes.append(values)
        started=parse_time(_text(data.attrs['time_coverage_start']));observed=parse_time(_text(data.attrs['time_coverage_end']))
    x=extent['xmin']+(np.arange(size)+.5)*(extent['xmax']-extent['xmin'])/size
    y=extent['ymax']-(np.arange(size)+.5)*(extent['ymax']-extent['ymin'])/size
    lat=np.rad2deg(np.arctan(np.sinh(y/RADIUS)))[:,None];lon=np.rad2deg(x/RADIUS)[None,:]
    sx,sy,visible=scan_angles(lat,lon,projection)
    fx=(sx-axes[0][0])/(axes[0][1]-axes[0][0]);fy=(sy-axes[1][0])/(axes[1][1]-axes[1][0])
    alpha=bilinear_alpha(classes,quality,fx,fy,visible)
    rgba=np.full((size,size,4),255,dtype=np.uint8);rgba[:,:,3]=alpha
    return encode_png(rgba),dict(width=size,height=size,observedAt=stamp(observed),scanStartedAt=stamp(started),cloudPixelFraction=float(np.count_nonzero(alpha))/alpha.size,renderVersion=RENDER_VERSION,displayResampling='bilinear styled alpha; native classification unchanged')

class _NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self,*args,**kwargs):raise ValueError('Unexpected NOAA redirect')

def download(url,limit):
    parsed=urllib.parse.urlsplit(url)
    if parsed.scheme!='https' or parsed.hostname!='noaa-goes19.s3.amazonaws.com' or parsed.username or parsed.password:raise ValueError('Unexpected cloud provider')
    request=urllib.request.Request(url,headers={'User-Agent':'SkyDeck personal educational cloud viewer/1.0'})
    with urllib.request.build_opener(_NoRedirect()).open(request,timeout=20) as response:raw=response.read(limit+1)
    if len(raw)>limit:raise ValueError('Cloud response exceeds size limit')
    return raw

def latest_source(now=None):
    now=now or utcnow();candidates=[]
    for hour in (now,now-timedelta(hours=1)):
        prefix=hour.strftime('ABI-L2-ACMC/%Y/%j/%H/')
        listing=ET.fromstring(download(BUCKET+'?'+urllib.parse.urlencode({'list-type':'2','prefix':prefix}),1024**2))
        for item in listing.iter():
            if item.tag.rsplit('}',1)[-1]=='Key' and item.text:
                match=KEY_RE.fullmatch(item.text)
                if match:
                    end=scan_time(match.group(2));age=(now-end).total_seconds()
                    if -60<=age<=MAX_AGE_SECONDS:candidates.append((end,item.text))
        if candidates:break
    if not candidates:raise ValueError('No recent NOAA cloud observation')
    return max(candidates)[1]

def atomic_write(path,body):
    if path.is_symlink() or path.parent.is_symlink():raise ValueError('Unsafe cloud cache path')
    temporary=path.with_name(path.name+'.'+str(os.getpid())+'.'+str(threading.get_ident())+'.tmp')
    try:
        with open(str(temporary),'xb') as stream:
            os.chmod(str(temporary),0o600);stream.write(body);stream.flush();os.fsync(stream.fileno())
        os.replace(str(temporary),str(path))
    finally:
        if temporary.exists():temporary.unlink()

class CloudOverlay:
    def __init__(self,home_file=None,cache=None):
        self.home_file=Path(home_file) if home_file else STATE/'home-location.json'
        self.cache=Path(cache) if cache else STATE/'cloud-overlay'
        self.lock=threading.RLock();self.worker=None;self.last_attempt=None;self.error=None

    def home(self):
        data=json.loads(self.home_file.read_text());lat,lon=float(data['latitude']),float(data['longitude']);mercator(lat,lon)
        signature=hashlib.sha256((repr(lat)+','+repr(lon)).encode('ascii')).hexdigest()
        return lat,lon,signature

    def image_path(self,image_id):
        if not isinstance(image_id,str) or not IMAGE_RE.fullmatch(image_id) or self.cache.is_symlink():return None
        path=self.cache/(image_id+'.png')
        try:
            if path.is_symlink() or not path.is_file() or path.stat().st_size>6*1024**2:return None
            raw=path.read_bytes()
            if not raw.startswith(b'\x89PNG\r\n\x1a\n') or 'cloudmask-'+hashlib.sha256(raw).hexdigest()[:24]!=image_id:return None
            return path
        except OSError:return None

    def manifest(self):
        path=self.cache/'manifest.json'
        try:
            if self.cache.is_symlink() or path.is_symlink() or path.stat().st_size>16384:return None
            data=json.loads(path.read_text())
            if data['_homeSignature']!=self.home()[2] or self.image_path(data['imageId']) is None:return None
            return data
        except (OSError,ValueError,TypeError,KeyError):return None

    def cached_source(self,key,existing):
        """Reuse at most two hash-validated files for the exact manifested scan."""
        if not existing or existing.get('_sourceKey')!=key:return None
        match=KEY_RE.fullmatch(key)
        if not match:return None
        expected=scan_time(match.group(2))
        paths=sorted(self.cache.glob('source-*.nc'),key=lambda p:p.stat().st_mtime,reverse=True)[:2]
        for path in paths:
            if path.is_symlink() or not path.is_file() or path.stat().st_size>MAX_SOURCE:continue
            raw=path.read_bytes()
            if path.name!='source-'+hashlib.sha256(raw).hexdigest()[:16]+'.nc':continue
            try:
                with h5py.File(str(path),'r') as data:observed=parse_time(_text(data.attrs['time_coverage_end']))
                if observed==expected:return path,parse_time(existing['fetchedAt'])
            except (OSError,ValueError,KeyError):continue
        return None

    def prepare_cache(self):
        with self.lock:self.last_attempt=utcnow()
        try:
            if np is None or h5py is None:raise RuntimeError('Optional dependencies unavailable')
            lat,lon,signature=self.home()
            if self.cache.is_symlink():raise ValueError('Unsafe cache')
            self.cache.mkdir(mode=0o700,parents=True,exist_ok=True)
            key=latest_source();existing=self.manifest()
            if existing and existing.get('_sourceKey')==key and existing.get('renderVersion')==RENDER_VERSION:
                with self.lock:self.error=None
                return True
            cached=self.cached_source(key,existing)
            if cached:source,fetched=cached
            else:
                raw=download(BUCKET+key,MAX_SOURCE);fetched=utcnow()
                if not raw.startswith(b'\x89HDF\r\n\x1a\n'):raise ValueError('Unexpected cloud file')
                source=self.cache/('source-'+hashlib.sha256(raw).hexdigest()[:16]+'.nc');atomic_write(source,raw)
            png,metadata=render_netcdf(source)
            age=(utcnow()-parse_time(metadata['observedAt'])).total_seconds()
            if age < -60 or age>MAX_AGE_SECONDS:raise ValueError('Cloud observation is not recent')
            image_id='cloudmask-'+hashlib.sha256(png).hexdigest()[:24]
            atomic_write(self.cache/(image_id+'.png'),png)
            data=dict(metadata,imageId=image_id,url='/api/map/clouds/image/'+image_id,bounds=relative_bounds(region_extent(),lat,lon),projection='local-web-mercator-nm',source='NOAA GOES19 ABI cloud mask',sourceUrl=SOURCE_URL,credit='NOAA / NESDIS GOES19 ABI',license='U.S. government data; credit requested',fetchedAt=stamp(fetched),nominalResolutionKm=2,nearRealTime=True,isLive=False,opacityHint=0.75,qualityGoodOnly=True,_homeSignature=signature,_sourceKey=key)
            atomic_write(self.cache/'manifest.json',(json.dumps(data,sort_keys=True)+'\n').encode('utf-8'))
            for pattern in ('source-*.nc','cloudmask-*.png'):
                keep=source if pattern.endswith('.nc') else self.cache/(image_id+'.png')
                others=sorted((p for p in self.cache.glob(pattern) if p!=keep and not p.is_symlink()),key=lambda p:p.stat().st_mtime,reverse=True)
                for old in others[1:]:old.unlink()
            with self.lock:self.error=None
            return True
        except Exception:
            with self.lock:self.error='Cloud observations temporarily unavailable.'
            return False

    def snapshot(self,now=None,start_refresh=True):
        now=now or utcnow();data=self.manifest()
        if data and data.get('renderVersion')!=RENDER_VERSION:data=None
        with self.lock:
            ready=np is not None and h5py is not None
            due=self.last_attempt is None or (now-self.last_attempt).total_seconds()>=REFRESH_SECONDS
            if start_refresh and ready and due and not(self.worker and self.worker.is_alive()):
                self.last_attempt=now;self.worker=threading.Thread(target=self.prepare_cache,name='noaa-cloud-overlay',daemon=True);self.worker.start()
            if data:
                try:age=(now-parse_time(data['observedAt'])).total_seconds()
                except (KeyError,ValueError,TypeError):age=MAX_AGE_SECONDS+1
                if -60<=age<=MAX_AGE_SECONDS:
                    result={k:v for k,v in data.items() if not k.startswith('_')};result.update(status='current' if age<=FRESH_SECONDS else 'stale',ageSeconds=max(0,round(age)),refreshSeconds=REFRESH_SECONDS)
                    return result
            return dict(status='loading' if ready and self.worker and self.worker.is_alive() else 'unavailable',source='NOAA GOES19 ABI cloud mask',sourceUrl=SOURCE_URL,reason='Cloud observations temporarily unavailable.' if ready else 'Optional cloud decoder is unavailable.')

_services={}
_services_lock=threading.Lock()
def _service(home_file=None):
    key=str(Path(home_file)) if home_file else ''
    with _services_lock:
        if key not in _services:_services[key]=CloudOverlay(home_file)
        return _services[key]
def build_cloud_overlay(home_file=None):return _service(home_file).snapshot()
def get_image_path(image_id):return _service().image_path(image_id)
