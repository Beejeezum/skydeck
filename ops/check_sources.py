#!/usr/bin/env python3
"""Explicit public-provider contract smoke; generic Denver/DC, never private home data."""
from __future__ import annotations
import argparse
import csv
from datetime import datetime, timezone
import io
import json
from pathlib import Path
import time
import urllib.error
import urllib.parse
import urllib.request

USER_AGENT='SkyDeckProviderSmoke/1.0 (generic public compatibility check)'
NWS_POINT='https://api.weather.gov/points/39.7392,-104.9903'
AIRCRAFT='https://opendata.adsb.fi/api/v3/lat/39.7392/lon/-104.9903/dist/25'
CLOUDS='https://cdn.star.nesdis.noaa.gov/GOES19/ABI/SECTOR/se/GEOCOLOR/latest.jpg'
NASA='https://images-api.nasa.gov/search?q=nebula&media_type=image&page_size=1'
NAIP='https://imagery.nationalmap.gov/arcgis/rest/services/USGSNAIPImagery/ImageServer'
ORBIT='https://celestrak.org/NORAD/elements/gp.php?CATNR=25544&FORMAT=CSV'
class CheckError(RuntimeError): pass
class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self,*args,**kwargs): return None

def fetch(url,limit=1024*1024,prefix=False):
    if urllib.parse.urlsplit(url).scheme!='https': raise CheckError('HTTPS provider required.')
    opener=urllib.request.build_opener(NoRedirect())
    request=urllib.request.Request(url,headers={'User-Agent':USER_AGENT,'Accept':'application/json,image/*,text/csv;q=0.8'})
    timeout=20 if urllib.parse.urlsplit(url).hostname=='imagery.nationalmap.gov' else 6
    with opener.open(request,timeout=timeout) as response:
        if response.status!=200: raise CheckError('Provider returned non200.')
        body=response.read(limit if prefix else limit+1)
        if not prefix and len(body)>limit: raise CheckError('Response exceeded budget.')
        return body,response.headers.get('Content-Type','')

def json_response(url,fetcher=fetch):
    body,kind=fetcher(url)
    if 'json' not in kind.lower(): raise CheckError('JSON content type changed.')
    try: value=json.loads(body)
    except (ValueError,UnicodeError) as exc: raise CheckError('Invalid provider JSON.') from exc
    if not isinstance(value,dict): raise CheckError('JSON object contract changed.')
    return value

def image_contract(body,kind):
    magic=(body.startswith(b'\xff\xd8\xff') or body.startswith(b'\x89PNG\r\n\x1a\n') or body.startswith((b'GIF87a',b'GIF89a')))
    if not kind.lower().startswith('image/') or not magic: raise CheckError('Image content/type contract changed.')
    return {'contentType':kind,'prefixBytes':len(body)}

def nws_contract(value):
    properties=value.get('properties');periods=properties.get('periods') if isinstance(properties,dict) else None
    if not isinstance(periods,list) or not periods: raise CheckError('NWS hourly periods missing.')
    for hour in periods[:6]:
        if not isinstance(hour,dict) or not {'startTime','temperature','shortForecast','windSpeed'}<=hour.keys(): raise CheckError('NWS hourly fields changed.')
        if not isinstance(hour['temperature'],(int,float)) or isinstance(hour['temperature'],bool): raise CheckError('NWS temperature type changed.')
    return {'periods':len(periods)}

def check_nws(fetcher=fetch):
    point=json_response(NWS_POINT,fetcher);properties=point.get('properties');url=properties.get('forecastHourly') if isinstance(properties,dict) else None
    if not isinstance(url,str) or urllib.parse.urlsplit(url).hostname!='api.weather.gov' or not url.startswith('https://'): raise CheckError('NWS forecast discovery changed.')
    return nws_contract(json_response(url,fetcher))

def aircraft_contract(value):
    records=value.get('aircraft',value.get('ac'))
    if not isinstance(records,list): raise CheckError('Aircraft list contract changed.')
    if records and not isinstance(records[0],dict): raise CheckError('Aircraft record contract changed.')
    return {'records':len(records),'area':'generic Denver25NM'}

def nasa_contract(value):
    collection=value.get('collection');items=collection.get('items') if isinstance(collection,dict) else None
    if not isinstance(items,list): raise CheckError('NASA collection contract changed.')
    if items:
        data=items[0].get('data') if isinstance(items[0],dict) else None
        if not isinstance(data,list) or not data or not isinstance(data[0],dict) or not {'nasa_id','title'}<=data[0].keys(): raise CheckError('NASA source-caption fields changed.')
    return {'items':len(items)}

def check_naip(fetcher=fetch):
    # Public WashingtonDC sample, 64px; no house-specific request or cached location read.
    params={'bbox':'-77.06,38.88,-77.02,38.92','bboxSR':'4326','imageSR':'3857','size':'64,64','format':'jpg','f':'json'}
    export=json_response(NAIP+'/exportImage?'+urllib.parse.urlencode(params),fetcher)
    url=export.get('href')
    if export.get('width')!=64 or export.get('height')!=64 or not isinstance(url,str) or urllib.parse.urlsplit(url).hostname!='imagery.nationalmap.gov': raise CheckError('NAIP export contract changed.')
    body,kind=fetcher(url,limit=65536,prefix=True)
    return image_contract(body,kind)

def orbit_contract(body):
    try: rows=list(csv.DictReader(io.StringIO(body.decode('utf-8-sig'))))
    except (UnicodeError,csv.Error) as exc: raise CheckError('Invalid orbital CSV.') from exc
    if not rows or not {'NORAD_CAT_ID','EPOCH','MEAN_MOTION'}<=rows[0].keys(): raise CheckError('Orbital CSV fields changed.')
    if str(rows[0]['NORAD_CAT_ID'])!='25544': raise CheckError('Unexpected orbital object.')
    try: datetime.fromisoformat(rows[0]['EPOCH'].replace('Z','+00:00'));float(rows[0]['MEAN_MOTION'])
    except ValueError as exc: raise CheckError('Orbital values changed.') from exc
    return {'objects':len(rows),'epoch':rows[0]['EPOCH']}

def check_orbit(cache_dir,fetcher=fetch):
    if cache_dir is None: raise CheckError('Orbit check needs an explicit cache directory; minimum2-hour cache.')
    cache=Path(cache_dir);cache.mkdir(parents=True,exist_ok=True,mode=0o700)
    paused=cache/'orbit-paused.json';file=cache/'iss.csv'
    if paused.exists(): raise CheckError('Orbit check paused after an error; investigate before removing orbit-paused.json.')
    if file.exists() and 0<=time.time()-file.stat().st_mtime<7200: return dict(orbit_contract(file.read_bytes()),cached=True)
    try: body,kind=fetcher(ORBIT);result=orbit_contract(body)
    except Exception as exc:
        paused.write_text(json.dumps({'pausedAt':datetime.now(timezone.utc).isoformat(),'errorType':type(exc).__name__}))
        raise
    temporary=cache/'iss.csv.new';temporary.write_bytes(body);temporary.replace(file)
    return dict(result,cached=False)

def run_checks(providers,fetcher=fetch,cache_dir=None):
    report={}
    for provider in providers:
        started=time.monotonic()
        try:
            if provider=='nws': details=check_nws(fetcher)
            elif provider=='aircraft': details=aircraft_contract(json_response(AIRCRAFT,fetcher))
            elif provider=='nasa': details=nasa_contract(json_response(NASA,fetcher))
            elif provider=='clouds':
                body,kind=fetcher(CLOUDS,limit=65536,prefix=True);details=image_contract(body,kind)
            elif provider=='imagery': details=check_naip(fetcher)
            elif provider=='orbit': details=check_orbit(cache_dir,fetcher)
            else: raise CheckError('Unknown provider.')
            report[provider]={'status':'ok',**details}
        except (OSError,ValueError,KeyError,TypeError,AttributeError,CheckError) as exc: report[provider]={'status':'failed','error':str(exc)}
        report[provider]['elapsedSeconds']=round(time.monotonic()-started,3)
    return report

def main(argv=None):
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--provider',action='append',choices=['nws','aircraft','nasa','clouds','imagery','orbit'])
    parser.add_argument('--cache-dir',help='Cache required for opt-in orbital check.')
    args=parser.parse_args(argv)
    report=run_checks(args.provider or ['nws','aircraft','nasa','clouds','imagery'],cache_dir=args.cache_dir)
    print(json.dumps({'checkedAt':datetime.now(timezone.utc).isoformat(),'scope':'generic public coordinates; no home configuration','providers':report},indent=2,sort_keys=True))
    return 1 if any(v['status']!='ok' for v in report.values()) else 0

if __name__=='__main__': raise SystemExit(main())
