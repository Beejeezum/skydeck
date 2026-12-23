"""Nonblocking, bounded metadata for the displayed regional aircraft, never DEMO rows.

Registry data has a small private disk cache. Individual documented callsign API
responses live only in short-lived memory: no persisted/bundled route dataset.
Route/operator lookup is published callsign context, not a verified actual trip.
"""
from __future__ import annotations
import copy
from collections import deque
from datetime import datetime, timezone
import json,os,re,threading,time,urllib.error,urllib.request
from pathlib import Path
MODULE=Path(__file__).resolve().parent
STATE=Path(os.environ.get('SKY_DECK_STATE_DIR',str(MODULE.parents[2]/'work/living-room-lab'))).expanduser().resolve()
BASE='https://api.adsbdb.com/v0/'
SOURCE='https://www.adsbdb.com/'
DOCS='https://github.com/mrjackwills/adsbdb#readme'
TTL=7*86400
ROUTE_TTL=900
RETRY_SECONDS=600
MAX_ENTRIES=256
MAX_PENDING=12
REQUESTS_PER_MINUTE=6
MAX_JSON_BYTES=1024*1024
REG_RE=re.compile(r'^[A-Z0-9][A-Z0-9-]{1,14}$')
KEY_RE=re.compile(r'^(aircraft:[0-9A-F]{6}|callsign:[A-Z]{2,3}[0-9][A-Z0-9]{0,5})$')

def iso(value=None):return datetime.fromtimestamp(time.time() if value is None else value,timezone.utc).isoformat(timespec='seconds').replace('+00:00','Z')
def stamp(value):
    try:return datetime.fromisoformat(str(value).replace('Z','+00:00')).timestamp()
    except (ValueError,TypeError,OverflowError):return None

def text(value,maximum=100):
    if not isinstance(value,str):return None
    value=' '.join(value.split())
    if not value or len(value)>maximum or any(ord(c)<32 for c in value) or '<' in value or '>' in value:return None
    return value

def key_url(key):
    if not isinstance(key,str) or not KEY_RE.fullmatch(key):raise ValueError('Invalid metadata identifier')
    kind,identifier=key.split(':');return BASE+kind+'/'+identifier

class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self,*args,**kwargs):return None

def request_json(key):
    url=key_url(key);req=urllib.request.Request(url,headers={'User-Agent':'FamilySkyDeck-Metadata/1.0 (private household display)','Accept':'application/json'})
    with urllib.request.build_opener(NoRedirect()).open(req,timeout=5) as response:
        if response.geturl()!=url:raise ValueError('Unexpected metadata redirect')
        body=response.read(256*1024+1)
    if len(body)>256*1024:raise ValueError('Metadata response too large')
    return json.loads(body)

def normalize(key,payload,looked_up_at):
    kind,identifier=key.split(':');response=payload.get('response') if isinstance(payload,dict) else None
    if kind=='aircraft':
        row=response.get('aircraft') if isinstance(response,dict) else None
        if not isinstance(row,dict) or str(row.get('mode_s','')).upper()!=identifier:return None
        reg=text(row.get('registration'),15)
        if not reg or not REG_RE.fullmatch(reg.upper()):return None
        result=dict(registration=reg.upper(),sourceUrl=key_url(key),lookedUpAt=looked_up_at,quality='aircraft-registry',verifiedPosition=False)
        for source,target in (('type','model'),('manufacturer','manufacturer'),('icao_type','icaoType')):
            value=text(row.get(source),80)
            if value:result[target]=value
        # Legal owners/trustees are not necessarily the operating airline.
        return result
    row=response.get('flightroute') if isinstance(response,dict) else None
    if not isinstance(row,dict) or identifier not in {str(row.get(k,'')).upper() for k in ('callsign','callsign_icao','callsign_iata')}:return None
    result={};source=key_url(key)
    airline=row.get('airline')
    if isinstance(airline,dict) and text(airline.get('name')):
        operator=dict(name=text(airline['name']),sourceUrl=source,lookedUpAt=looked_up_at,quality='published-callsign-airline',verified=False)
        for k in ('icao','iata'):
            value=text(airline.get(k),3)
            if value and re.fullmatch(r'[A-Z0-9]{2,3}',value.upper()):operator[k]=value.upper()
        result['operator']=operator
    airports=[]
    for side in ('origin','destination'):
        airport=row.get(side)
        if not isinstance(airport,dict):break
        code=text(airport.get('iata_code') or airport.get('icao_code'),5)
        if not code or not re.fullmatch(r'[A-Z0-9]{3,5}',code.upper()):break
        airports.append((code.upper(),text(airport.get('name'),120),text(airport.get('municipality'),60)))
    if len(airports)==2:
        route=dict(origin=airports[0][0],destination=airports[1][0],quality='published-callsign-route',verified=False,sourceUrl=source,lookedUpAt=looked_up_at)
        if airports[0][1]:route['originName']=airports[0][1]
        if airports[1][1]:route['destinationName']=airports[1][1]
        if airports[0][2]:route['originCity']=airports[0][2]
        if airports[1][2]:route['destinationCity']=airports[1][2]
        result['route']=route
    return result or None

def record_keys(row):
    marker=' '.join(str(row.get(k) or '') for k in ('id','hex','callsign','source','positionKind')).upper()
    if row.get('isDemo') or row.get('demo') or row.get('isSample') or row.get('sample') or re.search(r'\b(DEMO\w*|SAMPLE\w*|FIXTURE\w*)',marker):return []
    if row.get('seenSeconds') is not None:
        try:
            if not 0<=float(row['seenSeconds'])<=60:return []
        except (ValueError,TypeError):return []
    keys=[];hex_code=str(row.get('hex') or '').upper();callsign=str(row.get('callsign') or '').strip().upper()
    if re.fullmatch(r'[A-Z]{2,3}[0-9][A-Z0-9]{0,5}',callsign):keys.append('callsign:'+callsign)
    if re.fullmatch(r'[0-9A-F]{6}',hex_code):keys.append('aircraft:'+hex_code)
    return keys

class AircraftMetadata:
    def __init__(self,state_dir=None,clock=time.time):
        self.root=(Path(state_dir) if state_dir is not None else STATE)/'aircraft-metadata'
        self.path=self.root/'cache.json';self.clock=clock
        self._lock=threading.RLock();self._worker=None;self._pending={};self._inflight=set();self._entries={};self._routes={};self._requests=deque()
        self._load()
    def _load(self):
        try:
            if self.root.is_symlink() or self.path.is_symlink() or self.path.stat().st_size>MAX_JSON_BYTES:return
            data=json.loads(self.path.read_text())
            if data.get('version')!=1:return
            for key,entry in list(data.get('entries',{}).items())[:MAX_ENTRIES]:
                if not re.fullmatch(r'aircraft:[0-9A-F]{6}',key) or not isinstance(entry,dict) or stamp(entry.get('attemptedAt')) is None:continue
                value=entry.get('value')
                if value is not None:
                    if not isinstance(value,dict) or value.get('sourceUrl')!=key_url(key):continue
                    if not REG_RE.fullmatch(str(value.get('registration',''))) or stamp(value.get('lookedUpAt')) is None:continue
                    value={k:v for k,v in value.items() if k in ('registration','model','manufacturer','icaoType','sourceUrl','lookedUpAt','quality','verifiedPosition')}
                self._entries[key]=dict(value=value,attemptedAt=entry['attemptedAt'],lookedUpAt=entry.get('lookedUpAt'),error=bool(entry.get('error')))
        except (OSError,ValueError,TypeError,AttributeError):pass
    def _persist(self):
        if self.root.is_symlink():raise ValueError('Unexpected private metadata cache symlink')
        self.root.mkdir(parents=True,exist_ok=True,mode=0o700)
        with self._lock:
            entries=sorted(self._entries.items(),key=lambda kv:stamp(kv[1].get('attemptedAt')) or 0,reverse=True)[:MAX_ENTRIES]
            self._entries=dict(entries);body=json.dumps(dict(version=1,entries=self._entries),allow_nan=False).encode()
        if len(body)>MAX_JSON_BYTES:raise ValueError('Metadata cache exceeds budget')
        temp=self.path.with_name('cache.tmp')
        if temp.is_symlink():raise ValueError('Unexpected metadata cache symlink')
        fd=os.open(temp,os.O_WRONLY|os.O_CREAT|os.O_TRUNC|getattr(os,'O_NOFOLLOW',0),0o600)
        with os.fdopen(fd,'wb') as stream:stream.write(body)
        os.replace(temp,self.path)
    def _bucket(self,key):return self._routes if key.startswith('callsign:') else self._entries
    def _due(self,key):
        entry=self._bucket(key).get(key)
        if entry is None:return True
        ttl=RETRY_SECONDS if entry.get('error') else ROUTE_TTL if key.startswith('callsign:') else TTL if entry.get('value') else 6*3600
        return self.clock()-(stamp(entry.get('attemptedAt')) or 0)>=ttl
    def _run(self):
        while True:
            with self._lock:
                while self._requests and self.clock()-self._requests[0]>=60:self._requests.popleft()
                if not self._pending or len(self._requests)>=REQUESTS_PER_MINUTE:return
                key=next(iter(self._pending));self._pending.pop(key)
                if key in self._inflight or not self._due(key):continue
                self._inflight.add(key);self._requests.append(self.clock())
                old=copy.deepcopy(self._bucket(key).get(key,{}))
            now=iso(self.clock());error=False;value=old.get('value');looked=old.get('lookedUpAt')
            try:value=normalize(key,request_json(key),now);looked=now
            except urllib.error.HTTPError as exc:
                if exc.code==404:value=None;looked=now
                else:error=True
            except Exception:error=True
            with self._lock:
                self._bucket(key)[key]=dict(value=value,attemptedAt=now,lookedUpAt=looked,error=error)
                self._inflight.discard(key)
                self._routes={k:v for k,v in list(self._routes.items())[-MAX_ENTRIES:] if self.clock()-(stamp(v.get('attemptedAt')) or 0)<=2*ROUTE_TTL}
            # Route responses are intentionally never passed to persistence.
            if key.startswith('aircraft:'):
                try:self._persist()
                except (OSError,ValueError):pass
    def enrich(self,rows,selected_ids):
        result=copy.deepcopy(rows);by_id={str(r.get('id')):r for r in result}
        selected=[identifier for identifier in dict.fromkeys(str(i) for i in selected_ids) if identifier in by_id]
        used=[];pending=False;stale=False
        with self._lock:
            # Discard expired route payloads, rather than retaining a route history.
            for entry in self._routes.values():
                if self.clock()-(stamp(entry.get('lookedUpAt')) or 0)>=ROUTE_TTL:entry['value']=None
            # Prioritize each live callsign before optional registry work.
            # Reuse queued work for still-displayed planes, discard departed
            # IDs, and never collect a region-wide route dataset on disk.
            call_keys=[];registry_keys=[]
            for identifier in selected:
                row=by_id[identifier]
                for key in record_keys(row):
                    if key in self._inflight or not self._due(key):continue
                    if key.startswith('callsign:'):call_keys.append(key)
                    elif not row.get('registration') or not row.get('icaoType'):registry_keys.append(key)
            desired=list(dict.fromkeys(call_keys+registry_keys));allowed=set(desired)
            existing=[key for key in self._pending if key in allowed]
            priority=list(dict.fromkeys(call_keys))[:3]
            self._pending=dict.fromkeys(list(dict.fromkeys(priority+existing+desired))[:MAX_PENDING],True)
            for identifier in selected:
                row=by_id.get(identifier)
                if row is None:continue
                keys=record_keys(row)
                for key in keys:
                    entry=self._bucket(key).get(key);value=copy.deepcopy(entry.get('value')) if entry else None
                    if not value:continue
                    age=max(0,self.clock()-(stamp(entry.get('lookedUpAt')) or 0))
                    if key.startswith('callsign:') and age>=ROUTE_TTL:continue
                    status='stale' if entry.get('error') or age>TTL else 'current'
                    if key.startswith('aircraft:'):
                        observed_reg=str(row.get('registration') or '').strip().upper()
                        if observed_reg and observed_reg!=value.get('registration'):continue
                        if not observed_reg:row['registration']=value['registration']
                        if not row.get('icaoType') and value.get('icaoType'):row['icaoType']=value['icaoType']
                        row['aircraftMetadata']=dict(value,status=status,cacheAgeSeconds=round(age))
                    else:
                        for name in ('operator','route'):
                            if name in value:row[name]=dict(value[name],status=status,cacheAgeSeconds=round(age))
                    used.append(entry.get('lookedUpAt'));stale=stale or status=='stale'
                pending=pending or any(key in self._pending for key in keys)
            if self._pending and not(self._worker and self._worker.is_alive()):
                self._worker=threading.Thread(target=self._run,name='aircraft-metadata',daemon=True);self._worker.start()
            refreshing=bool(self._worker and self._worker.is_alive())
        looked=max((x for x in used if x),default=None)
        return result,dict(status=('stale' if stale else 'current') if used else 'loading' if pending or refreshing else 'unavailable',source='adsbdb aircraft / published callsign context',sourceUrl=SOURCE,fetchedAt=looked,refreshing=refreshing,selectedCount=len(selected),maxCandidates=None,pendingCount=len(self._pending),pendingLimit=MAX_PENDING,requestBudgetPerMinute=REQUESTS_PER_MINUTE,routeQuality='published-callsign-route',routeVerified=False,routeCache='15-minute in-memory only')

_singleton=None
_singleton_lock=threading.Lock()
def engine():
    global _singleton
    with _singleton_lock:
        if _singleton is None:_singleton=AircraftMetadata()
        return _singleton

def enrich_aircraft(rows,selected_ids):return engine().enrich(rows,selected_ids)
