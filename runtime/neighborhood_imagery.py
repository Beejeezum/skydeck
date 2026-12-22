"""Detailed public-domain USDA/USGS aerial basemap, cached only in private state."""
from __future__ import annotations
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime,timezone
from pathlib import Path
import hashlib,json,math,os,re,threading,time,urllib.parse,urllib.request

MODULE=Path(__file__).resolve().parent
STATE=Path(os.environ.get('SKY_DECK_STATE_DIR',str(MODULE.parents[2]/'work/living-room-lab'))).expanduser().resolve()
CACHE=STATE/'home-imagery'
SERVICE='https://imagery.nationalmap.gov/arcgis/rest/services/USGSNAIPImagery/ImageServer'
SOURCE='USDA / USGS NAIP'
CREDIT='USDA / USGS NAIP aerial imagery'
VARIANTS={'near':3.0,'wide':6.0}
MAX_BYTES=25*1024*1024
_lock=threading.RLock()
_worker=None
_last_attempt=0.0
_error=None


def _home():
    data=json.loads((STATE/'home-location.json').read_text())
    latitude,longitude=float(data['latitude']),float(data['longitude'])
    if not(math.isfinite(latitude) and math.isfinite(longitude) and -85<latitude<85 and -180<=longitude<=180):
        raise ValueError('Invalid configured location')
    return latitude,longitude


def _manifest():
    try:
        manifest=CACHE/'manifest.json'
        if CACHE.is_symlink() or manifest.is_symlink():return None
        data=json.loads(manifest.read_text())
        latitude,longitude=_home()
        cached_latitude,cached_longitude=float(data['_home']['latitude']),float(data['_home']['longitude'])
        if not(math.isfinite(cached_latitude) and math.isfinite(cached_longitude)):return None
        if abs(cached_latitude-latitude)>1e-7 or abs(cached_longitude-longitude)>1e-7:return None
        for key,radius in VARIANTS.items():
            path=CACHE/(key+'.jpg')
            if path.is_symlink() or not path.is_file() or path.stat().st_size>MAX_BYTES:return None
            if key not in data['variants']:return None
            image=data['variants'][key]
            if not isinstance(image,dict):return None
            if any(type(image.get(dimension)) is not int or not 960<=image[dimension]<=4000 for dimension in ('width','height')):return None
            if type(image.get('bytes')) is not int or image['bytes']!=path.stat().st_size:return None
            if not re.fullmatch(r'[a-f0-9]{64}',str(image.get('sha256',''))):return None
            bounds=image.get('bounds',{})
            for direction,expected in dict(west=-radius,east=radius,south=-radius,north=radius).items():
                number=float(bounds[direction])
                if not math.isfinite(number) or abs(number-expected)>1e-7:return None
        return data
    except (OSError,ValueError,TypeError,KeyError,OverflowError):return None


def _download(url,limit,timeout=45):
    if urllib.parse.urlsplit(url).hostname!='imagery.nationalmap.gov':raise ValueError('Unexpected imagery source')
    request=urllib.request.Request(url,headers={'User-Agent':'FamilySkyDeckLocal/1.0 personal educational overhead viewer'})
    with urllib.request.urlopen(request,timeout=timeout) as response:
        if urllib.parse.urlsplit(response.geturl()).hostname!='imagery.nationalmap.gov':raise ValueError('Unexpected imagery redirect')
        body=response.read(limit+1)
    if len(body)>limit:raise ValueError('Imagery response exceeds size limit')
    return body


def prepare_cache():
    """Explicitly callable; build_imagery only launches it on a daemon thread."""
    global _last_attempt,_error
    with _lock:_last_attempt=time.time()
    try:
        latitude,longitude=_home();radius=6378137.0
        center_x=radius*math.radians(longitude)
        center_y=radius*math.log(math.tan(math.pi/4+math.radians(latitude)/2))
        cosine=math.cos(math.radians(latitude));CACHE.mkdir(mode=0o700,parents=True,exist_ok=True)
        def export(item):
            name,range_nm=item;half=range_nm*1852/cosine
            bounds=[center_x-half,center_y-half,center_x+half,center_y+half]
            parameters={'bbox':','.join(str(v) for v in bounds),'bboxSR':'3857','imageSR':'3857','size':'4000,4000','format':'jpg','compressionQuality':'88','renderingRule':json.dumps({'rasterFunction':'NaturalColor'}),'f':'json'}
            url=SERVICE+'/exportImage?'+urllib.parse.urlencode(parameters)
            response=json.loads(_download(url,1024*1024))
            if response.get('error'):raise ValueError('Imagery service unavailable')
            raw=_download(response['href'],MAX_BYTES,30)
            if not raw.startswith(b'\xff\xd8'):raise ValueError('Imagery response is not JPEG')
            temporary=CACHE/(name+'.tmp');temporary.write_bytes(raw);temporary.replace(CACHE/(name+'.jpg'))
            return name,dict(url='/api/map/imagery/'+name,bounds=dict(west=-range_nm,east=range_nm,south=-range_nm,north=range_nm),width=response['width'],height=response['height'],bytes=len(raw),sha256=hashlib.sha256(raw).hexdigest(),_exportUrl=url,_providerImageUrl=response['href'],_extent=response['extent'])
        with ThreadPoolExecutor(max_workers=2) as pool:variants=dict(pool.map(export,VARIANTS.items()))
        data=dict(preparedAt=datetime.now(timezone.utc).isoformat(),source=SOURCE,sourceUrl=SERVICE,credit=CREDIT,license='Public-domain USDA NAIP orthoimagery',projection='local-web-mercator-nm',isLive=False,_home=dict(latitude=latitude,longitude=longitude),variants=variants)
        temporary=CACHE/'manifest.tmp';temporary.write_text(json.dumps(data,indent=2)+'\n');temporary.replace(CACHE/'manifest.json')
        with _lock:_error=None
        return True
    except Exception:
        with _lock:_error='Overhead imagery is temporarily unavailable.'
        return False


def build_imagery():
    global _worker
    data=_manifest()
    with _lock:
        if data is None and time.time()-_last_attempt>600 and not(_worker and _worker.is_alive()):
            _worker=threading.Thread(target=prepare_cache,name='neighborhood-imagery',daemon=True);_worker.start()
        loading=bool(_worker and _worker.is_alive());error=_error
    result=dict(status='current' if data else 'loading' if loading else 'unavailable',source=SOURCE,sourceUrl=SERVICE,credit=CREDIT,projection='local-web-mercator-nm',isLive=False,variants={})
    if data:
        result['preparedAt']=data.get('preparedAt')
        for name in VARIANTS:
            image=data['variants'][name]
            result['variants'][name]={key:image[key] for key in ('bounds','width','height','bytes','sha256')}
            result['variants'][name]['url']='/api/map/imagery/'+name+'?v='+image['sha256'][:12]
    elif error:result['error']=error
    return result


def get_imagery_path(name):
    if name not in VARIANTS or _manifest() is None:return None
    path=CACHE/(name+'.jpg')
    if path.is_symlink() or path.resolve().parent!=CACHE.resolve():return None
    return path


if __name__=='__main__':
    print('Neighborhood imagery ready.' if prepare_cache() else 'Neighborhood imagery unavailable.')
