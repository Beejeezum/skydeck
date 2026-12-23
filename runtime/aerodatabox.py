"""Direct AeroDataBox current-trip adapter; no account purchase or host fallback.

Match only one dated flight with exact ModeS/callsign, no registration
conflict, active airborne status, fresh location and a plausible UTC trip window.
Movement times can be estimates and are never labelled actual. Routes are RAM
only, at most five minutes; raw responses/locations/ownership are never emitted.
Every Tier2 lookup reserves two units BEFORE transport in an external atomic
ledger: 20 calls/hour average (burst 3), <=500 calls/UTC day,
<=16000/UTC month, <=6/rolling minute. Invalid or
unwritable ledgers fail closed. Credential rotation preserves reserved totals.
Official spec: https://doc.aerodatabox.com/docs/openapi-direct-v1.json
Pricing/terms: https://aerodatabox.com/pricing / https://aerodatabox.com/terms
"""
from __future__ import annotations
from collections import OrderedDict
import copy
from datetime import date,datetime,timezone
import fcntl,hashlib,json,math,os,re,stat,threading,time,urllib.error,urllib.parse,urllib.request,uuid
from pathlib import Path
from zoneinfo import ZoneInfo
MODULE=Path(__file__).resolve().parent
APP_ROOT=MODULE.parent
STATE=Path(os.environ.get('SKY_DECK_STATE_DIR',str(MODULE.parents[2]/'work/living-room-lab'))).expanduser()
DOCS='https://aerodatabox.com/docs'
KEY_ENV='SKY_DECK_AERODATABOX_KEY'
KEY_NAME='aerodatabox-key.txt'
DAILY_LIMIT,MONTHLY_LIMIT,REQUESTS_PER_MINUTE=500,16000,6
PACING_INTERVAL_SECONDS,PACING_BURST=180,3
MAX_PENDING,MAX_CACHE,CACHE_SECONDS,ERROR_SECONDS=12,256,300,600
MIN_SUCCESS_REFRESH_SECONDS=60
FOCUS_LEASE_SECONDS=35
MAX_RESPONSE=2*1024*1024
ACTIVE_STATUSES=('EnRoute','Departed','Approaching')
PAUSE_HTTP={401,402,403}
HEX=re.compile(r'^[0-9A-F]{6}$')
TAG=re.compile(r'^[0-9a-f]{64}$')
class Blocked(RuntimeError):
    # Fixed safe codes only, never provider text. Retry time is a local ledger value.
    def __init__(self,code,retry_at=None):
        super().__init__(code);self.retry_at=retry_at

def iso(value=None):return datetime.fromtimestamp(time.time() if value is None else value,timezone.utc).isoformat(timespec='seconds').replace('+00:00','Z')
def timestamp(value):
    if not isinstance(value,str):return None
    try:
        value=datetime.fromisoformat(value.replace('Z','+00:00'))
        return value.timestamp() if value.tzinfo is not None else None
    except (ValueError,OverflowError):return None

def provider_utc_timestamp(value):
    """Parse only provider fields explicitly documented as UTC.

    AeroDataBox also returns offset-free UTC values at minute precision.
    Generic dashboard/caller timestamps continue to require an offset.
    """
    aware=timestamp(value)
    if aware is not None:return aware
    if not isinstance(value,str) or not re.fullmatch(r'\d{4}-\d{2}-\d{2}[T ]\d{2}:\d{2}(?::\d{2}(?:\.\d{1,6})?)?',value):return None
    try:return datetime.fromisoformat(value).replace(tzinfo=timezone.utc).timestamp()
    except (ValueError,OverflowError):return None

def number(value):
    if isinstance(value,bool):return None
    try:
        value=float(value);return value if math.isfinite(value) else None
    except (ValueError,TypeError,OverflowError):return None

def clean(value,limit=120):
    if not isinstance(value,str):return None
    value=' '.join(value.split())
    if not value or len(value)>limit or any(ord(c)<32 for c in value) or '<' in value or '>' in value:return None
    return value

def registration(value):
    if value is None or value=='':return ''
    if not isinstance(value,str):return None
    value=re.sub(r'[ -]','',value.upper())
    return value if re.fullmatch(r'[A-Z0-9]{2,15}',value) else None

def callsign(value):
    if value is None or value=='':return ''
    if not isinstance(value,str):return None
    value=''.join(value.upper().split())
    return value if re.fullmatch(r'[A-Z0-9]{2,12}',value) else None

def private_file(path,maximum,allow_empty=False):
    before=path.lstat()
    if not stat.S_ISREG(before.st_mode) or stat.S_IMODE(before.st_mode)!=0o600 or before.st_nlink!=1:raise Blocked('unsafe-private-file')
    if hasattr(os,'geteuid') and before.st_uid!=os.geteuid():raise Blocked('unsafe-private-file')
    if before.st_size>maximum or (not allow_empty and before.st_size==0):raise Blocked('invalid-private-file')
    fd=os.open(path,os.O_RDONLY|getattr(os,'O_NOFOLLOW',0)|getattr(os,'O_NONBLOCK',0))
    with os.fdopen(fd,'rb') as stream:
        actual=os.fstat(stream.fileno())
        if (actual.st_ino,actual.st_dev)!=(before.st_ino,before.st_dev) or not stat.S_ISREG(actual.st_mode):raise Blocked('unsafe-private-file')
        body=stream.read(maximum+1)
    if len(body)>maximum:raise Blocked('invalid-private-file')
    return body

def validate_key(value):
    if not isinstance(value,str):raise Blocked('invalid-key')
    value=value.strip(' \t\r\n')
    if not 16<=len(value)<=512 or any(not 33<=ord(c)<=126 for c in value):raise Blocked('invalid-key')
    return value

def read_key(state,environ=None):
    environ=os.environ if environ is None else environ
    if KEY_ENV in environ:return validate_key(environ[KEY_ENV])
    try:return validate_key(private_file(Path(state)/KEY_NAME,1024).decode('ascii'))
    except FileNotFoundError:return None
    except (OSError,UnicodeError,Blocked):raise Blocked('invalid-key') from None

def unique(pairs):
    result={}
    for key,value in pairs:
        if key in result:raise ValueError('duplicate')
        result[key]=value
    return result

def reject_constant(value):raise ValueError('nonfinite')

def atomic(path,body):
    if path.is_symlink():raise Blocked('invalid-usage-ledger')
    temp=path.with_name('.'+path.name+'-'+uuid.uuid4().hex)
    fd=os.open(temp,os.O_WRONLY|os.O_CREAT|os.O_EXCL|getattr(os,'O_NOFOLLOW',0),0o600)
    try:
        with os.fdopen(fd,'wb') as stream:stream.write(body);stream.flush();os.fsync(stream.fileno())
        os.replace(temp,path)
        directory=os.open(path.parent,os.O_RDONLY|getattr(os,'O_DIRECTORY',0))
        try:os.fsync(directory)
        finally:os.close(directory)
    finally:temp.unlink(missing_ok=True)

class UsageLedger:
    def __init__(self,state,clock=time.time):
        self.state=Path(state);self.clock=clock
        self.path=self.state/'aerodatabox-usage.json';self.marker=self.state/'aerodatabox-usage.started';self.lock_path=self.state/'.aerodatabox-usage.lock'
    def _open_lock(self):
        if self.state.is_symlink():raise Blocked('invalid-usage-ledger')
        resolved=self.state.resolve()
        if resolved==APP_ROOT or APP_ROOT in resolved.parents:raise Blocked('invalid-usage-ledger')
        self.state.mkdir(parents=True,exist_ok=True,mode=0o700)
        info=self.state.stat()
        if not stat.S_ISDIR(info.st_mode) or stat.S_IMODE(info.st_mode)!=0o700:raise Blocked('invalid-usage-ledger')
        fd=os.open(self.lock_path,os.O_RDWR|os.O_CREAT|getattr(os,'O_NOFOLLOW',0),0o600);info=os.fstat(fd)
        if not stat.S_ISREG(info.st_mode) or stat.S_IMODE(info.st_mode)!=0o600 or info.st_nlink!=1:
            os.close(fd);raise Blocked('invalid-usage-ledger')
        try:fcntl.flock(fd,fcntl.LOCK_EX|fcntl.LOCK_NB)
        except BlockingIOError:
            os.close(fd);raise Blocked('usage-ledger-busy') from None
        return fd
    def _load(self,now):
        day=iso(now)[:10];month=day[:7]
        marker=self.marker.exists() or self.marker.is_symlink()
        if marker and private_file(self.marker,16)!=b'1\n':raise Blocked('invalid-usage-ledger')
        if not self.path.exists() and not self.path.is_symlink():
            if marker:raise Blocked('missing-usage-ledger')
            return dict(version=2,day=day,month=month,daily=0,monthly=0,lifetime=0,lastReservedAt=iso(now),recent=[],credentialId='',paused=None,paceTat=now)
        data=json.loads(private_file(self.path,65536),object_pairs_hook=unique,parse_constant=reject_constant)
        fields={'version','day','month','daily','monthly','lifetime','lastReservedAt','recent','credentialId','paused'}
        if not isinstance(data,dict) or type(data.get('version')) is not int or data['version'] not in (1,2):raise Blocked('invalid-usage-ledger')
        if set(data)!=(fields if data['version']==1 else fields|{'paceTat'}):raise Blocked('invalid-usage-ledger')
        if date.fromisoformat(data['day']).isoformat()!=data['day'] or data['month']!=data['day'][:7]:raise Blocked('invalid-usage-ledger')
        if any(isinstance(data[k],bool) or not isinstance(data[k],int) for k in ('daily','monthly','lifetime')):raise Blocked('invalid-usage-ledger')
        if not 0<=data['daily']<=DAILY_LIMIT or not data['daily']<=data['monthly']<=MONTHLY_LIMIT or data['lifetime']<data['monthly']:raise Blocked('invalid-usage-ledger')
        last=timestamp(data['lastReservedAt'])
        if last is None or iso(last)[:10]!=data['day'] or now<last or day<data['day']:raise Blocked('invalid-usage-ledger')
        if data['version']==1:
            # Old callers already spent units: do not grant a new burst on upgrade.
            data.update(version=2,paceTat=last+PACING_BURST*PACING_INTERVAL_SECONDS)
        tat=data['paceTat']
        if type(tat) not in (int,float) or number(tat) is None or not last<=tat<=last+PACING_BURST*PACING_INTERVAL_SECONDS+1:raise Blocked('invalid-usage-ledger')
        if not TAG.fullmatch(data['credentialId']):raise Blocked('invalid-usage-ledger')
        recent=data['recent']
        if not isinstance(recent,list) or len(recent)>REQUESTS_PER_MINUTE or any(number(v) is None or v>last+1 or v<last-61 for v in recent):raise Blocked('invalid-usage-ledger')
        pause=data['paused']
        if pause is not None and (not isinstance(pause,dict) or set(pause)!={'credentialId','httpStatus','at'} or pause['credentialId']!=data['credentialId'] or pause['httpStatus'] not in PAUSE_HTTP or timestamp(pause['at']) is None):raise Blocked('invalid-usage-ledger')
        return data
    def _save(self,data):
        if not self.marker.exists():atomic(self.marker,b'1\n')
        atomic(self.path,(json.dumps(data,sort_keys=True,allow_nan=False)+'\n').encode())
    def reserve(self,tag):
        fd=None
        try:
            fd=self._open_lock();now=self.clock();data=self._load(now)
            if data['credentialId']!=tag:data.update(credentialId=tag,paused=None)
            if data['paused'] is not None:raise Blocked('authentication-or-billing-paused')
            day=iso(now)[:10];month=day[:7]
            if month!=data['month']:data.update(month=month,monthly=0)
            if day!=data['day']:data.update(day=day,daily=0)
            recent=[v for v in data['recent'] if now-v<60]
            if data['daily']>=DAILY_LIMIT or data['monthly']>=MONTHLY_LIMIT:raise Blocked('usage-budget-exhausted')
            if len(recent)>=REQUESTS_PER_MINUTE:raise Blocked('request-rate-limited')
            retry_at=data['paceTat']-(PACING_BURST-1)*PACING_INTERVAL_SECONDS
            if now<retry_at:raise Blocked('usage-paced',retry_at=retry_at)
            data.update(daily=data['daily']+1,monthly=data['monthly']+1,lifetime=data['lifetime']+1,lastReservedAt=iso(now),recent=recent+[now],paceTat=max(now,data['paceTat'])+PACING_INTERVAL_SECONDS)
            self._save(data)
            return dict(dailyUsed=data['daily'],monthlyUsed=data['monthly'],reservedUnits=data['monthly']*2,dailyLimit=DAILY_LIMIT,monthlyLimit=MONTHLY_LIMIT)
        except Blocked:raise
        except (OSError,ValueError,TypeError,KeyError,OverflowError):raise Blocked('invalid-usage-ledger') from None
        finally:
            if fd is not None:fcntl.flock(fd,fcntl.LOCK_UN);os.close(fd)
    def pause(self,tag,status):
        fd=None
        try:
            fd=self._open_lock();data=self._load(self.clock())
            if data['credentialId']==tag:
                data['paused']=dict(credentialId=tag,httpStatus=status,at=iso(self.clock()));self._save(data)
        except (OSError,ValueError,TypeError,KeyError):raise Blocked('invalid-usage-ledger') from None
        finally:
            if fd is not None:fcntl.flock(fd,fcntl.LOCK_UN);os.close(fd)


def query_url(hex_code,local_day):
    if not HEX.fullmatch(hex_code) or date.fromisoformat(local_day).isoformat()!=local_day:raise Blocked('invalid-request')
    # OpenAPI enum spelling is Icao24; prose also uses the lowercase alias.
    query=urllib.parse.urlencode(dict(dateLocalRole='Both',withLocation='true',withAircraftImage='false',withFlightPlan='false'))
    return 'https://api.aerodatabox.com/flights/Icao24/'+hex_code+'/'+local_day+'?'+query

class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self,*args,**kwargs):return None

def request_json(url,key):
    parsed=urllib.parse.urlsplit(url)
    if parsed.scheme!='https' or parsed.hostname!='api.aerodatabox.com' or parsed.port not in (None,443) or parsed.username or parsed.password or parsed.fragment:raise Blocked('invalid-request')
    match=re.fullmatch(r'/flights/Icao24/([0-9A-F]{6})/(\d{4}-\d{2}-\d{2})',parsed.path)
    if not match or url!=query_url(match[1],match[2]):raise Blocked('invalid-request')
    req=urllib.request.Request(url,headers={'X-Api-Key':validate_key(key),'Accept':'application/json','User-Agent':'SkyDeck-CurrentFlight/1.0'})
    opener=urllib.request.build_opener(urllib.request.ProxyHandler({}),NoRedirect())
    with opener.open(req,timeout=6) as response:
        if response.geturl()!=url:raise Blocked('unexpected-redirect')
        if response.status==204:return []
        body=response.read(MAX_RESPONSE+1)
    if len(body)>MAX_RESPONSE:raise Blocked('invalid-provider-response')
    value=json.loads(body,parse_constant=reject_constant)
    if not isinstance(value,list) or len(value)>200:raise Blocked('invalid-provider-response')
    return value


def candidate_key(row,now,zone):
    marker=' '.join(str(row.get(k) or '') for k in ('id','source','positionKind')).upper()
    if any(row.get(k) for k in ('isDemo','demo','isSample','sample')) or any(word in marker for word in ('DEMO','SAMPLE','FIXTURE','SIMULAT','SYNTHETIC')):return None
    age=number(row.get('seenSeconds'));observed=timestamp(row.get('observedAt'))
    if age is None or not 0<=age<=30 or observed is None or not -5<=now-observed<=30:return None
    if row.get('trafficEligible') is False or row.get('isGround') or row.get('ground'):return None
    altitude=number(row.get('altitudeFt'))
    if altitude is not None and altitude<=0:return None
    hex_code=str(row.get('hex') or '').upper();call=callsign(row.get('callsign'));reg=registration(row.get('registration'))
    if not HEX.fullmatch(hex_code) or call is None or reg is None:return None
    day=datetime.fromtimestamp(now,zone).date().isoformat()
    return hex_code,day,call,reg

def mapping(value):return value if isinstance(value,dict) else {}

def request_priority(row):
    """Rank new work only; an already waiting aircraft keeps its queue place."""
    call=callsign(row.get('callsign')) or ''
    operator=mapping(row.get('operator'))
    name=clean(operator.get('name'))
    source=clean(operator.get('sourceUrl'),500)
    military=bool(row.get('military') or row.get('isMilitary'))
    if name and re.search(r'\b(army|navy|military|air force|usaf|marines)\b',name,re.I):military=True
    tail_number=bool(re.fullmatch(r'N[0-9]{1,5}[A-Z]{0,2}',call))
    commercial=bool(re.fullmatch(r'[A-Z]{2,3}[0-9][A-Z0-9]{0,5}',call)) and not tail_number and not military
    sourced=False
    if name and source:
        try:
            parsed=urllib.parse.urlsplit(source)
            sourced=parsed.scheme=='https' and bool(parsed.hostname) and not parsed.username and not parsed.password
        except ValueError:pass
    return 0 if commercial and sourced else 1 if commercial else 2

def movement_time(movement):
    if not isinstance(movement,dict):return None
    for kind in ('runwayTime','revisedTime','scheduledTime'):
        contract=movement.get(kind)
        if isinstance(contract,dict):
            instant=provider_utc_timestamp(contract.get('utc'))
            if instant is not None:return instant,kind
    return None

def local_dates(movement):
    result=set()
    if not isinstance(movement,dict):return result
    for name in ('runwayTime','revisedTime','scheduledTime'):
        contract=movement.get(name);value=contract.get('local') if isinstance(contract,dict) else None
        if isinstance(value,str) and len(value)>10 and value[10] in ('T',' '):
            try:result.add(date.fromisoformat(value[:10]).isoformat())
            except ValueError:pass
    return result

def airport(movement):
    value=movement.get('airport') if isinstance(movement,dict) else None
    if not isinstance(value,dict):return None
    for kind,pattern in (('iata',r'[A-Z0-9]{3}'),('icao',r'[A-Z0-9]{4}')):
        code=clean(value.get(kind),4)
        if code and re.fullmatch(pattern,code.upper()):
            return code.upper(),clean(value.get('name')),clean(value.get('municipalityName'),80)
    return None

def observer_location(state):
    try:
        data=json.loads(private_file(Path(state)/'home-location.json',8192))
        lat,lon=number(data.get('latitude')),number(data.get('longitude'))
        if lat is not None and lon is not None and -85<lat<85 and -180<=lon<=180:return lat,lon
    except (OSError,ValueError,TypeError,AttributeError,Blocked):pass
    return None

def position_consistent(location,row,observer):
    east,north=number(row.get('rasterEastNm')),number(row.get('rasterNorthNm'))
    if observer is None or east is None or north is None:return None
    lat,lon=number(location.get('lat')),number(location.get('lon'))
    if lat is None or lon is None or not -85<lat<85:return False
    home_lat,home_lon=observer;radius=6378137.0;cosine=math.cos(math.radians(home_lat))
    px=radius*math.radians(lon-home_lon)*cosine/1852
    py=radius*(math.log(math.tan(math.pi/4+math.radians(lat)/2))-math.log(math.tan(math.pi/4+math.radians(home_lat)/2)))*cosine/1852
    speed=number(row.get('speedMph'))
    if speed is not None:speed/=1.150779448
    if speed is None:speed=number(mapping(location.get('groundSpeed')).get('kt'))
    if speed is None:speed=650
    if not 0<=speed<=800:return False
    delta=abs((timestamp(row.get('observedAt')) or 0)-(provider_utc_timestamp(location.get('reportedAtUtc')) or 0))
    allowed=3+max(100,speed)*delta/3600
    return math.hypot(px-east,py-north)<=allowed

def select_current_flight(payload,row,key,now,observer=None):
    """Never choose the first result; exactly one qualified flight is required."""
    if not isinstance(payload,list) or len(payload)>200:return None
    matches=[]
    for flight in payload:
        if not isinstance(flight,dict):continue
        craft=flight.get('aircraft');location=flight.get('location')
        if not isinstance(craft,dict) or str(craft.get('modeS') or '').upper()!=key[0]:continue
        reg=registration(craft.get('reg'));call=callsign(flight.get('callSign'))
        if reg is None or call is None or (key[3] and reg and key[3]!=reg) or (key[2] and call!=key[2]):continue
        if flight.get('codeshareStatus') not in ('IsOperator','Unknown') or flight.get('status') not in ACTIVE_STATUSES:continue
        if not isinstance(location,dict):continue
        lat,lon=number(location.get('lat')),number(location.get('lon'))
        reported=provider_utc_timestamp(location.get('reportedAtUtc'))
        heights=(number(mapping(location.get(name)).get('feet')) for name in ('altitude','pressureAltitude'))
        # QNH-adjusted altitude may be a zero placeholder while pressure altitude
        # correctly reports the airborne aircraft. Require one valid positive value.
        height=next((value for value in heights if value is not None and 0<value<=100000),None)
        if lat is None or lon is None or not -90<=lat<=90 or not -180<=lon<=180:continue
        if reported is None or not -5<=now-reported<CACHE_SECONDS or height is None or not 0<height<=100000:continue
        spatial=position_consistent(location,row,observer)
        if spatial is False or (not key[2] and spatial is not True):continue
        departure,arrival=flight.get('departure'),flight.get('arrival')
        dep,arr=movement_time(departure),movement_time(arrival)
        if dep is None or arr is None or not 0<arr[0]-dep[0]<=24*3600:continue
        if not now-24*3600<=dep[0]<=now+120 or not arr[0]>=now-600:continue
        if key[1] not in local_dates(departure)|local_dates(arrival):continue
        updated=provider_utc_timestamp(flight.get('lastUpdatedUtc'))
        if updated is None or updated>now+30:continue
        origin,destination=airport(departure),airport(arrival)
        flight_number=clean(flight.get('number'),20)
        if origin is None or destination is None or not flight_number:continue
        operator=flight.get('airline')
        prior=row.get('operator')
        if isinstance(prior,dict) and prior.get('verified') is True and isinstance(operator,dict):
            old_code=clean(prior.get('icao'),3);new_code=clean(operator.get('icao'),3)
            if old_code and new_code and old_code.upper()!=new_code.upper():continue
        method='dated-modeS+callsign+fresh-airborne-position+trip-window+unique'
        if not key[2]:method=method.replace('+callsign','')
        if spatial is True:method+='+position-consistency'
        expires=min(now+CACHE_SECONDS,reported+CACHE_SECONDS,arr[0]+600)
        common=dict(source='AeroDataBox',sourceUrl=DOCS,quality='current-flight-match',verified=True,
                    fetchedAt=iso(now),matchedAt=iso(now),expiresAt=iso(expires),matchMethod=method)
        route=dict(common,origin=origin[0],destination=destination[0],flightId=flight_number+'@'+iso(dep[0]),
                   flightIdKind='number-and-departure-time',flightNumber=flight_number,date=key[1],status=flight['status'],
                   departureAt=iso(dep[0]),arrivalAt=iso(arr[0]),departureTimeKind=dep[1],arrivalTimeKind=arr[1])
        for label,item in (('origin',origin),('destination',destination)):
            if item[1]:route[label+'Name']=item[1]
            if item[2]:route[label+'City']=item[2]
        result=dict(route=route)
        if flight.get('codeshareStatus')=='IsOperator' and isinstance(operator,dict) and clean(operator.get('name')):
            result['operator']=dict(common,name=clean(operator['name']))
            for code in ('icao','iata'):
                value=clean(operator.get(code),3)
                if value and re.fullmatch(r'[A-Z0-9]{2,3}',value.upper()):result['operator'][code]=value.upper()
        matches.append(result)
    return matches[0] if len(matches)==1 else None

class AeroDataBox:
    def __init__(self,state_dir=None,clock=time.time,fetcher=None,environ=None):
        self.state=Path(state_dir) if state_dir is not None else STATE
        self.clock=clock;self.fetcher=fetcher or request_json;self.environ=os.environ if environ is None else environ
        self.zone=ZoneInfo(self.environ.get('SKY_DECK_TIME_ZONE','America/New_York'))
        self.ledger=UsageLedger(self.state,clock)
        self._lock=threading.RLock();self._worker=None;self._pending=OrderedDict();self._inflight=set()
        self._cache=OrderedDict();self._wanted={};self._lookup_keys=set();self._focus_until=0;self._tag=None;self._error=None;self._usage={};self._configured=False;self._defer_until=0
    def _credential(self):
        key=read_key(self.state,self.environ)
        tag=hashlib.sha256(key.encode()).hexdigest() if key else None
        with self._lock:
            if tag!=self._tag:
                self._cache.clear();self._pending.clear();self._wanted.clear();self._lookup_keys.clear();self._focus_until=0;self._error=None;self._defer_until=0;self._tag=tag
            self._configured=bool(key)
        return key,tag
    def _due(self,key,now):
        entry=self._cache.get(key)
        return entry is None or now>=entry['nextAt']
    def _expire_focus(self,now):
        if now>=self._focus_until:
            self._lookup_keys.clear()
    def _may_lookup(self,key,now):
        self._expire_focus(now)
        row=self._wanted.get(key)
        return key in self._lookup_keys and row is not None and candidate_key(row,now,self.zone)==key
    def _run(self):
        while True:
            with self._lock:
                self._expire_focus(self.clock())
                if not self._pending or self.clock()<self._defer_until:return
                key=next(iter(self._pending));self._pending.pop(key)
                row=self._wanted.get(key);now=self.clock()
                if key in self._inflight or not self._due(key,now) or not self._may_lookup(key,now):continue
                self._inflight.add(key)
            tag=None;result=None;error=None;usage=None;defer=0;attempted=False;cancelled=False
            try:
                secret=read_key(self.state,self.environ)
                if not secret:raise Blocked('not-configured')
                tag=hashlib.sha256(secret.encode()).hexdigest()
                with self._lock:
                    if tag!=self._tag:raise Blocked('credential-changed')
                    if not self._may_lookup(key,self.clock()):raise Blocked('focus-expired')
                usage=self.ledger.reserve(tag)  # Durable reservation BEFORE any transport.
                with self._lock:
                    if not self._may_lookup(key,self.clock()):raise Blocked('focus-expired')
                attempted=True
                payload=self.fetcher(query_url(key[0],key[1]),secret)
                now=self.clock()
                with self._lock:latest=copy.deepcopy(self._wanted.get(key))
                if latest is not None and candidate_key(latest,now,self.zone)==key:
                    result=select_current_flight(payload,latest,key,now,observer_location(self.state))
            except urllib.error.HTTPError as exc:
                if exc.code in PAUSE_HTTP:
                    error='authentication-or-billing-paused'
                    try:self.ledger.pause(tag,exc.code)
                    except (Blocked,OSError):error='invalid-usage-ledger'
                elif exc.code==429:
                    delay=number((exc.headers or {}).get('Retry-After'))
                    defer=max(60,min(600,delay if delay is not None else 60));error='provider-rate-limited'
                elif exc.code not in (204,404,451):error='upstream-unavailable'
            except Blocked as exc:
                if str(exc)=='focus-expired':cancelled=True
                else:
                    safe={'invalid-key','not-configured','credential-changed','invalid-usage-ledger','missing-usage-ledger','usage-ledger-busy','usage-budget-exhausted','request-rate-limited','usage-paced','authentication-or-billing-paused','invalid-request','unexpected-redirect','invalid-provider-response','unsafe-private-file','invalid-private-file'}
                    error=str(exc) if str(exc) in safe else 'upstream-unavailable'
                    if error=='request-rate-limited':defer=60
                    elif error=='usage-paced':defer=max(1,min(PACING_INTERVAL_SECONDS,(exc.retry_at or self.clock()+PACING_INTERVAL_SECONDS)-self.clock()))
                    elif error=='usage-ledger-busy':defer=5
                    elif not attempted:defer=ERROR_SECONDS
            except Exception:error='upstream-unavailable'
            finally:
                with self._lock:
                    self._inflight.discard(key)
                    if tag==self._tag:
                        now=self.clock()
                        if attempted and error!='provider-rate-limited':
                            self._cache.pop(key,None)
                            next_at=now+ERROR_SECONDS
                            if result:
                                expires=timestamp(result['route'].get('expiresAt')) or now
                                # Provider positions can already be several minutes old.
                                # Retry at expiry, with a one-minute floor for almost-stale data.
                                next_at=max(now+MIN_SUCCESS_REFRESH_SECONDS,min(now+CACHE_SECONDS,expires))
                            self._cache[key]=dict(value=result,attemptedAt=now,nextAt=next_at)
                            while len(self._cache)>MAX_CACHE:self._cache.popitem(last=False)
                        if defer:self._defer_until=max(self._defer_until,now+defer)
                        if error in ('request-rate-limited','usage-paced','usage-ledger-busy','provider-rate-limited'):
                            # A deferred lookup has not earned a negative cache entry.
                            # Keep it and the remaining FIFO ahead of newly arriving work.
                            self._pending=OrderedDict.fromkeys(([key] if self._may_lookup(key,now) else [])+list(self._pending))
                            while len(self._pending)>MAX_PENDING:self._pending.popitem(last=True)
                        if not cancelled:self._error=error
                        if usage:self._usage=usage
                        if error=='authentication-or-billing-paused':
                            for entry in self._cache.values():entry['value']=None
                            self._pending.clear()
                    if error in ('usage-budget-exhausted','invalid-usage-ledger','missing-usage-ledger','authentication-or-billing-paused'):
                        self._pending.clear()
            if error in ('request-rate-limited','usage-paced','usage-budget-exhausted','invalid-usage-ledger','missing-usage-ledger','usage-ledger-busy','authentication-or-billing-paused','provider-rate-limited'):return
    def enrich(self,rows,selected_ids,lookup_ids=None):
        """Retain selected regional routes; only focused lookup IDs may spend units.

        Nonempty eligible focus renews a short spend lease. [] is a neutral
        cache-only read: it neither renews nor cancels another viewer's lease.
        None retains the internal all-selected behavior. Inflight responses may
        finish for a fresh selected aircraft even after its focus changes.
        """
        result=copy.deepcopy(rows);now=self.clock();by_id={}
        for row in result:
            for field in ('route','operator'):
                value=row.get(field)
                if isinstance(value,dict) and value.get('source')=='AeroDataBox':row.pop(field)
            identifier=str(row.get('id') or '')
            old=by_id.get(identifier)
            if old is None or (number(row.get('seenSeconds')) if number(row.get('seenSeconds')) is not None else math.inf)<(number(old.get('seenSeconds')) if number(old.get('seenSeconds')) is not None else math.inf):by_id[identifier]=row
        config_error=None
        try:self._credential()
        except (OSError,Blocked):
            config_error='invalid-key'
            with self._lock:self._configured=False;self._cache.clear();self._pending.clear();self._wanted.clear();self._lookup_keys.clear();self._focus_until=0
        selected=list(dict.fromkeys(str(value) for value in selected_ids));wanted={};matched=0
        lookup_identifiers=set(selected if lookup_ids is None else (str(value) for value in lookup_ids))
        with self._lock:
            self._expire_focus(now)
            for identifier in selected:
                row=by_id.get(identifier)
                key=candidate_key(row,now,self.zone) if row is not None else None
                if key is not None:wanted[key]=row
            focus={key for key,row in wanted.items() if str(row.get('id') or '') in lookup_identifiers}
            if focus and self._configured and not config_error:
                self._lookup_keys=focus;self._focus_until=now+FOCUS_LEASE_SECONDS
            # A passive viewer can have an empty/partial snapshot. Keep the last
            # focused or inflight row only while still fresh and uncontradicted.
            retained={key:row for key,row in self._wanted.items()
                      if key in self._lookup_keys|self._inflight
                      and candidate_key(row,now,self.zone)==key
                      and (str(row.get('id') or '') not in by_id
                           or candidate_key(by_id[str(row.get('id') or '')],now,self.zone)==key)}
            retained.update(wanted);self._wanted=copy.deepcopy(retained)
            for key,entry in self._cache.items():
                value=entry.get('value')
                if key not in self._wanted or (value is not None and (timestamp(value['route'].get('expiresAt')) or 0)<=now):entry['value']=None
            for key,row in wanted.items():
                entry=self._cache.get(key);value=copy.deepcopy(entry.get('value')) if entry else None
                if value and self._configured and not config_error and self._error!='authentication-or-billing-paused':
                    for field in ('route','operator'):
                        if field in value:row[field]=value[field]
                    matched+=1
            if self._configured and not config_error:
                existing=[key for key in self._pending if self._may_lookup(key,now) and self._due(key,now) and key not in self._inflight]
                desired=[key for key in self._wanted if self._may_lookup(key,now) and self._due(key,now) and key not in self._inflight]
                desired.sort(key=lambda key:request_priority(self._wanted[key]))
                self._pending=OrderedDict.fromkeys(list(dict.fromkeys(existing+desired))[:MAX_PENDING])
                if self._pending and now>=self._defer_until and not(self._worker and self._worker.is_alive()):
                    self._worker=threading.Thread(target=self._run,name='aerodatabox-current-trip',daemon=True);self._worker.start()
            refreshing=bool(self._worker and self._worker.is_alive())
            error=config_error or self._error
            if not self._configured:status='unavailable' if config_error else 'not-configured'
            elif error:status='paused' if error=='authentication-or-billing-paused' else 'limited' if error in ('usage-budget-exhausted','request-rate-limited','usage-paced','provider-rate-limited') else 'unavailable'
            else:status='current' if matched else 'loading' if refreshing or self._pending else 'unconfirmed'
            state=dict(status=status,source='AeroDataBox',sourceUrl=DOCS,configured=self._configured,
                       refreshing=refreshing,matchedCount=matched,selectedCount=len(wanted),pendingCount=len(self._pending),
                       pendingLimit=MAX_PENDING,cacheTtlSeconds=CACHE_SECONDS,errorCooldownSeconds=ERROR_SECONDS,
                       focusLeaseSeconds=FOCUS_LEASE_SECONDS,focusLeaseExpiresAt=iso(self._focus_until) if self._focus_until>now and self._lookup_keys else None,
                       dailyLimit=DAILY_LIMIT,monthlyLimit=MONTHLY_LIMIT,requestBudgetPerMinute=REQUESTS_PER_MINUTE,
                       pacingCallsPerHour=3600/PACING_INTERVAL_SECONDS,pacingBurst=PACING_BURST,
                       error=error,retryAt=iso(self._defer_until) if self._defer_until>now else None,fetchedAt=max((entry['value']['route']['fetchedAt'] for entry in self._cache.values() if entry.get('value')),default=None))
            state.update(self._usage)
        return result,state

_singleton=None
_singleton_lock=threading.Lock()
def engine():
    global _singleton
    with _singleton_lock:
        if _singleton is None:_singleton=AeroDataBox()
        return _singleton

def enrich_aircraft(rows,selected_ids,lookup_ids=None):return engine().enrich(rows,selected_ids,lookup_ids)
