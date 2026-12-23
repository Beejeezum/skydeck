"""Bounded keyless NASA discovery; build_nasa() never waits for network.

Whole caption sentences supply facts. No keys, generated science, or location.
Private cache: SKY_DECK_STATE_DIR/nasa-discovery. Image routes resolve by safe ID.
"""
from __future__ import annotations
from concurrent.futures import ThreadPoolExecutor, as_completed
import copy
from datetime import datetime, timezone
import hashlib
import html
import json
import os
from pathlib import Path
import re
import struct
import threading
import time
import urllib.parse
import urllib.request

MODULE_DIR = Path(__file__).resolve().parent
PROJECT = MODULE_DIR.parents[2]
STATE = Path(os.environ.get('SKY_DECK_STATE_DIR', str(PROJECT / 'work' / 'living-room-lab'))).expanduser().resolve()
API = 'https://images-api.nasa.gov'
DOCS = 'https://images.nasa.gov/docs/images.nasa.gov_api_docs.pdf'
USAGE = 'https://www.nasa.gov/nasa-brand-center/images-and-media/'
HOSTS = frozenset(('images-api.nasa.gov', 'images-assets.nasa.gov'))
REFRESH_SECONDS, RETRY_SECONDS = 3600, 900
INITIAL_TARGET, QUEUE_LIMIT, NEW_PER_REFRESH = 18, 20, 4
MAX_IMAGE_BYTES, MAX_JSON_BYTES = 8 * 1024**2, 3 * 1024**2
CACHE_FILES, CACHE_BYTES = 40, 150 * 1024**2
ID_RE = re.compile(r'^nasa-[a-f0-9]{20}$')
INVENTORY_TITLE = re.compile(r'^(?:(?:KSC|JSC|MSFC|GSFC|ARC|GRC|SSC|DFRC|AFRC)[-_ ]?[0-9][A-Z0-9_. -]*|PIA[0-9]+|ISS[0-9]+[A-Z0-9_. -]*)$', re.I)
SCIENCE = re.compile(r'\b(nebula|galax\w*|star\w*|planet\w*|jupiter|saturn|mars|moon|lunar|sun|solar|aurora\w*|earth|ocean|cloud\w*|volcano\w*|ice|comet\w*|asteroid\w*|crater\w*|lightning|ring\w*)\b', re.I)
INTEREST = re.compile(r'\d|\b(light.year\w*|million|billion|thousand|magnetic|gravity|radiation|infrared|ultraviolet|hydrogen|oxygen|gas|dust|storm\w*|volcan\w*|crater\w*|ocean\w*|ice|water|forms?|forming|formed|temperature\w*|orbit\w*|erupt\w*|collision\w*|collid\w*|eclipse\w*|aurora\w*|remains|dying|birth|wind\w*)\b', re.I)
BOILER = re.compile(r'https?://|www\.|read more|learn more|image use|usage policy|follow us|social media|facebook|twitter|instagram|copyright|all rights reserved|press conference|news conference|media briefing|credits?:|contacts?:|for more information|download|click here|subscribe|music|view full|managed by|manages .* for NASA|jet propulsion laboratory.*division|image scale|per pixel|phase angle|ring ?plane|view looks|view was (acquired|obtained|taken)|image was acquired|see PIA|Figure [0-9]|shown above|previously released|coordinates|degrees (east|west|north|south)|command module pilot|Command and Service Module|at the moment|last week|this week|yesterday|tomorrow|journey is nearing its end|current solar cycle|\bwill\b|(?:expected|scheduled) (?:in|for) (?:late |early )?20[0-9]{2}', re.I)
UNSUITABLE = re.compile(r'\b(blood|gore|corpse|autopsy|sexual|nude|nudity|surgery|surgical|cancer|medical|warfare|weapon|portrait|group photo|award ceremony|funeral|fatal|killed|press conference|news conference)\b', re.I)
STRONG = re.compile(r'\b(light[- ]years?|million|billion|thousand|kilometers?|kilometres?|miles?|meters?|metres?|percent|temperature|magnetic|gravity|atoms?|hydrogen|oxygen|gas|dust|ice|water|ultraviolet|infrared|aurora|particles|resonance|radiation|volcanic)\b', re.I)
ILLUSTRATION = re.compile(r'\b(artist.?s? (concept|impression|illustration)|illustration|simulation|animation|rendering|not to scale)\b', re.I)
QUERIES = (('Stars & nebulae','nebula'),('Galaxies','galaxy'),('Jupiter','Jupiter clouds'),('Saturn','Saturn rings Cassini'),('Mars','Mars landscape'),('Our Moon','Moon crater'),('Earth from space','Earth aurora'),('Our star','solar flare'))


def utc_iso(value=None):
    return datetime.fromtimestamp(time.time() if value is None else value, timezone.utc).isoformat(timespec='seconds').replace('+00:00','Z')


def timestamp(value):
    try:return datetime.fromisoformat(str(value).replace('Z','+00:00')).timestamp()
    except (ValueError, TypeError, OverflowError):return None


def official_url(url):
    p = urllib.parse.urlsplit(str(url))
    if p.scheme not in ('http','https') or p.hostname not in HOSTS or p.username or p.password or p.port not in (None,80,443):
        raise ValueError('Unapproved NASA endpoint')
    return urllib.parse.urlunsplit(('https',p.hostname,p.path,p.query,''))


class SafeRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return super().redirect_request(req,fp,code,msg,headers,official_url(newurl))


def fetch(url, limit, accept):
    req = urllib.request.Request(official_url(url),headers={'User-Agent':'FamilySkyDeck-NASA/1.0 (personal educational viewer)','Accept':accept})
    with urllib.request.build_opener(SafeRedirect()).open(req,timeout=7) as response:
        official_url(response.geturl());body=response.read(limit+1)
    if len(body)>limit:raise ValueError('Source response too large')
    return body


def request_json(url):return json.loads(fetch(url,MAX_JSON_BYTES,'application/json'))


def clean_text(value):
    text=re.sub(r'(?is)<(script|style)\b.*?</\1>',' ',str(value or ''))
    text=re.sub(r'(?i)<br\s*/?>|</p>|</div>','\n',text)
    return re.sub(r'[ \t]+',' ',html.unescape(re.sub(r'<[^>]*>',' ',text))).strip()



def science_score(sentence):
    """Prefer an object's scale and physical processes to acquisition metadata."""
    scale=bool(re.search(r'light[- ]years?|\b(million|billion|thousand|kilomet(?:er|re)s?|miles?|percent|temperature|diameter|radius|width|height)\b',sentence,re.I))
    physics=bool(re.search(r'\b(form(?:ed|ing)?|formation|birth|dying|remains|magnetic|gravity|atoms?|hydrogen|oxygen|gas|dust|ice|water|storm|particles|resonance|radiation|spiral arms|larger)\b|star.forming',sentence,re.I))
    acquisition=bool(re.search(r'\b(exposure|camera)\b|(?:image|view)\b.{0,90}\b(?:taken|captured|acquired|obtained)\b',sentence,re.I))
    dependent=bool(re.match(r'^(?:Combining that|With that|This star|At this location)\b',sentence))
    return 4*scale+3*physics+bool(re.search(r'\d',sentence))-5*acquisition-8*dependent


def extract_facts(description, source_url):
    """Complete sentences preserve source qualifiers, negations and quantities."""
    text=clean_text(description)
    text=re.sub(r'\b(U\.S|Dr|Mr|Ms|Prof|Jan|Feb|Mar|Apr|Jun|Jul|Aug|Sep|Sept|Oct|Nov|Dec)\.',lambda m:m[0].replace('.','\u2024'),text)
    text=re.sub(r'\b([ap]\.m)\.',lambda m:m[0].replace('.','\u2024'),text)
    text=re.sub(r'\b([A-Z]|No|Fig)\.',lambda m:m[0].replace('.','\u2024'),text)
    scored=[]
    for index,sentence in enumerate(re.split(r'(?<=[.!?])\s+(?=[A-Z0-9“\"])|\n+',text)):
        sentence=sentence.replace('\u2024','.').strip(' \t-*')
        sentence=re.sub(r'^(?:Caption|More info)\s*:\s*','',sentence,flags=re.I)
        sentence=re.sub(r'^[A-Za-z0-9_-]+\s*\([^)]{4,65}\)\s*(?:---|[-–])\s*','',sentence)
        words=sentence.split()
        if not 9<=len(words)<=55 or BOILER.search(sentence) or UNSUITABLE.search(sentence):continue
        if any(c in sentence for c in ('"','“','”')) or re.match(r'^(It|They|These|Those|He|She|His|Her|Their|However|But|And|Also|Meanwhile|For example|Both|A previously)\b',sentence):continue
        if not INTEREST.search(sentence) or not SCIENCE.search(sentence):continue
        score=science_score(sentence)
        scored.append((score,index,sentence))
    chosen=[];used=0;seen=set()
    for score,index,sentence in sorted(scored,key=lambda x:(-x[0],x[1])):
        key=re.sub(r'\W+','',sentence).lower();count=len(sentence.split())
        if key in seen or used+count>115:continue
        chosen.append((score,index,sentence));used+=count;seen.add(key)
        if len(chosen)==4:break
    return [{'text':s,'sourceUrl':source_url,'kind':'NASA source excerpt'} for _,_,s in sorted(chosen,key=lambda x:(-x[0],x[1]))]


def credit_and_usage(data, metadata, description):
    # A coarse NASA-only credit cannot establish full attribution for an
    # explicitly joint NASA/ESA source. Skip it rather than invent a credit.
    if re.search(r'NASA\s*[/,]\s*ESA|ESA/(?:Hubble|Webb)',clean_text(description),re.I):return None
    # ICC_Profile copyright concerns camera color profiles, not image rights.
    for key in ('AVAIL:UseRestrictions','IPTC:CopyrightNotice','XMP:Rights','EXIF:Copyright','XMP:UsageTerms'):
        value=clean_text(metadata.get(key))
        if value and value.lower() not in ('none','no restrictions','public domain','nasa','unrestricted'):return None
    credit=next((clean_text(metadata.get(k)) for k in ('IPTC:Credit','XMP:Credit','XMP:Source','AVAIL:SecondaryCreator') if metadata.get(k)),'') or clean_text(data.get('secondary_creator'))
    match=re.search(r'(?:Image\s+)?Credit\s*:\s*([^\n]+)',clean_text(description),re.I)
    if match:
        full=re.split(r'\s+-{2,}|https?://|NASA image use',match[1],flags=re.I)[0].strip()
        if 'nasa' in full.lower() and len(full)<450:credit=full
    if not credit and data.get('center') in ('JSC','GSFC','KSC','MSFC','ARC','LARC') and re.match(r'^(iss\d|s\d|as\d|GSFC_)',str(data.get('nasa_id','')),re.I):
        credit='NASA'+(' / '+clean_text(data['photographer']) if data.get('photographer') else '')
    if not credit or 'nasa' not in credit.lower() or len(credit)>500:return None
    if re.search(r'\b(ESA|STScI|ESO|CfA|Harvard|Cornell|SwRI|ASI|INAF|citizen|amateur|Getty|Reuters|copyright)\b|©',credit,re.I):return None
    return credit,{'name':'NASA media usage guidelines; factual educational use with credit','url':USAGE,'basis':'NASA-origin credit, no stated media-use restriction','endorsement':False}


def explicit_observation(description):
    pattern=r'(?:captured|taken|photographed|acquired|obtained|recorded)(?:[^.!?\n]{0,110}?)\bon\s+((?:January|February|March|April|May|June|July|August|September|October|November|December)\s+\d{1,2},?\s+\d{4})'
    match=re.search(pattern,clean_text(description),re.I)
    if match:
        try:return datetime.strptime(match[1].replace(',',''),'%B %d %Y').date().isoformat()
        except ValueError:pass
    return None


def prepare_item(item, category):
    data=(item.get('data') or [{}])[0];nid=str(data.get('nasa_id',''))
    title=clean_text(data.get('title'));desc=clean_text(data.get('description') or data.get('description_508'))
    if data.get('media_type')!='image' or not re.fullmatch(r'[A-Za-z0-9_. -]{1,180}',nid) or not 5<=len(title)<=180:return None
    # A collection number is not a useful living-room discovery headline.
    # Keep named astronomical objects such as NGC1300 and Messier31.
    if INVENTORY_TITLE.fullmatch(title):return None
    if len(desc)<100 or UNSUITABLE.search(title+' '+desc[:300]) or ILLUSTRATION.search(title) or not SCIENCE.search(title+' '+desc):return None
    source='https://images.nasa.gov/details/'+urllib.parse.quote(nid,safe='');facts=extract_facts(desc,source)
    if len(facts)<2 or not any(STRONG.search(f['text']) for f in facts):return None
    score=sum(bool(re.search(r'\d|million|billion',f['text'],re.I)) for f in facts)*3+min(len(facts),3)
    return dict(data=data,nasa_id=nid,title=title,description=desc,source_url=source,facts=facts,category=category,score=score)


def image_dimensions(body):
    if body.startswith(b'\x89PNG\r\n\x1a\n') and len(body)>=24:return struct.unpack('>II',body[16:24]),'png'
    if not body.startswith(b'\xff\xd8'):raise ValueError('Not JPEG/PNG')
    pos=2
    while pos+9<len(body):
        if body[pos]!=255:pos+=1;continue
        while pos<len(body) and body[pos]==255:pos+=1
        if pos>=len(body):break
        marker=body[pos];pos+=1
        if marker in (216,217) or 208<=marker<=215:continue
        length=struct.unpack('>H',body[pos:pos+2])[0]
        if length<2:break
        if marker in (192,193,194,195,197,198,199,201,202,203,205,206,207):
            height,width=struct.unpack('>HH',body[pos+3:pos+7]);return (width,height),'jpg'
        pos+=length
    raise ValueError('No image dimensions')


def atomic_json(path,value):
    temp=path.with_name(path.name+'.tmp');temp.write_text(json.dumps(value,ensure_ascii=False,indent=2)+'\n');temp.replace(path)


class NasaDiscovery:
    def __init__(self,state_dir=None,clock=time.time):
        self.root=(Path(state_dir) if state_dir is not None else STATE)/'nasa-discovery'
        self.images=self.root/'images';self.manifest=self.root/'queue.json';self.clock=clock
        self._lock=threading.RLock();self._image_lock=threading.Lock();self._refresh_lock=threading.Lock();self._worker=None
        self._state=dict(stories=[],refreshedAt=None,attemptedAt=None,error=None,generation=0,cursor=0,seenIds=[],graceImages=[])
        self._load()

    def _load(self):
        try:
            d=json.loads(self.manifest.read_text())
            if d.get('version')!=1:return
            stories=[];seen=set()
            for s in d.get('stories',[])[:QUEUE_LIMIT]:
                sid=s.get('id','');name=s.get('_file','')
                if INVENTORY_TITLE.fullmatch(clean_text(s.get('title'))):continue
                if not ID_RE.fullmatch(sid) or sid in seen or name not in (sid+'.jpg',sid+'.png'):continue
                path=self.images/name
                if path.is_symlink() or not path.is_file() or path.stat().st_size>MAX_IMAGE_BYTES:continue
                if hashlib.sha256(path.read_bytes()).hexdigest()!=s.get('imageSha256') or not 2<=len(s.get('facts',[]))<=4:continue
                stories.append(s);seen.add(sid)
            self._state.update({k:d.get(k) for k in ('refreshedAt','attemptedAt','error')})
            self._state.update(stories=stories,generation=int(d.get('generation',0)),cursor=int(d.get('cursor',0)),seenIds=d.get('seenIds',[])[:2000],graceImages=d.get('graceImages',[])[:20])
        except (OSError,ValueError,TypeError,KeyError):pass

    def _due(self):
        ref=timestamp(self._state.get('attemptedAt'));interval=RETRY_SECONDS if self._state.get('error') else REFRESH_SECONDS
        return ref is None or self.clock()-ref>=interval

    def snapshot(self,start_refresh=True):
        with self._lock:
            if start_refresh and self._due() and not(self._worker and self._worker.is_alive()):
                self._worker=threading.Thread(target=self.refresh_now,name='NASA-discovery',daemon=True);self._worker.start()
            state=copy.deepcopy(self._state);refreshing=bool(self._worker and self._worker.is_alive())
        fetched=timestamp(state.get('refreshedAt'));age=max(0,self.clock()-fetched) if fetched is not None else None
        status='unavailable' if not state['stories'] else ('stale' if state.get('error') or age is None or age>REFRESH_SECONDS else 'current')
        if not state['stories'] and refreshing:status='loading'
        attempted=timestamp(state.get('attemptedAt'));interval=RETRY_SECONDS if state.get('error') else REFRESH_SECONDS
        return dict(status=status,refreshing=refreshing,generatedAt=utc_iso(self.clock()),refreshedAt=state.get('refreshedAt'),attemptedAt=state.get('attemptedAt'),nextRefreshAt=utc_iso(attempted+interval) if attempted is not None else None,sourceAgeSeconds=round(age) if age is not None else None,source='NASA Image and Video Library',sourceUrl='https://images.nasa.gov/',stories=[{k:v for k,v in s.items() if not k.startswith('_')} for s in state['stories']],count=len(state['stories']),generation=state.get('generation',0),refreshIntervalSeconds=REFRESH_SECONDS,error=state.get('error'),factMethod='Whole factual sentences selected from the NASA source description.')

    def get_image_path(self,story_id):
        if not isinstance(story_id,str) or not ID_RE.fullmatch(story_id):return None
        with self._lock:
            s=next((s for s in self._state['stories'] if s['id']==story_id),None)
            if s is None:
                grace=next((g for g in self._state.get('graceImages',[]) if g.get('id')==story_id and (timestamp(g.get('expiresAt')) or 0)>self.clock()),None)
                if grace:s={'_file':grace.get('file')}
            if s is None or s.get('_file') not in (story_id+'.jpg',story_id+'.png'):return None
            path=self.images/s['_file']
        if self.images.is_symlink() or path.is_symlink() or not path.is_file() or path.resolve().parent!=self.images.resolve():return None
        return path

    def _discover(self):
        with self._lock:cursor=int(self._state.get('cursor',0))
        year=datetime.fromtimestamp(self.clock(),timezone.utc).year
        selected=[QUERIES[(cursor+i)%len(QUERIES)] for i in range(2)]+[QUERIES[(cursor+i)%len(QUERIES)] for i in range(len(QUERIES))];searches=[]
        for i,(category,query) in enumerate(selected):
            params=dict(q=query,media_type='image',page_size=50,page=1+(cursor//len(QUERIES) if i>=2 else 0))
            if i<2:params.update(year_start=year-1,year_end=year)
            searches.append((category,API+'/search?'+urllib.parse.urlencode(params)))
        candidates=[];seen=set();successes=0
        with ThreadPoolExecutor(max_workers=4) as pool:
            futures={pool.submit(request_json,url):category for category,url in searches}
            for future in as_completed(futures):
                try:
                    d=future.result();successes+=1
                    for item in d.get('collection',{}).get('items',[]):
                        c=prepare_item(item,futures[future])
                        if c and c['nasa_id'] not in seen:candidates.append(c);seen.add(c['nasa_id'])
                except Exception:continue
        if not successes:raise OSError('NASA searches unavailable')
        groups={}
        for c in sorted(candidates,key=lambda c:(-c['score'],c['nasa_id'])):groups.setdefault(c['category'],[]).append(c)
        ordered=[]
        while groups and len(ordered)<96:
            for category in list(groups):
                ordered.append(groups[category].pop(0))
                if not groups[category]:del groups[category]
        return ordered[:96]

    def _materialize(self,c):
        nid=c['nasa_id'];encoded=urllib.parse.quote(nid,safe='')
        metadata=request_json(request_json(API+'/metadata/'+encoded).get('location'))
        desc=clean_text(metadata.get('AVAIL:Description') or metadata.get('XMP:Description') or c['description'])
        usage=credit_and_usage(c['data'],metadata,desc);facts=extract_facts(desc,c['source_url'])
        if usage is None or len(facts)<2 or not any(STRONG.search(f['text']) for f in facts) or UNSUITABLE.search(c['title']+' '+desc[:300]):raise ValueError('Unsuited caption or reuse rights')
        assets=request_json(API+'/asset/'+encoded).get('collection',{}).get('items',[])
        urls=[a.get('href','') for a in assets]
        urls=[u for u in urls if re.search(r'\.(jpe?g|png)(?:\?|$)',u,re.I) and not re.search(r'~(thumb|small)',u)]
        urls.sort(key=lambda u:(0 if '~large.' in u else 1 if '~medium.' in u else 2 if '~orig.' in u else 3,u))
        chosen=None
        for url in urls[:3]:
            try:
                body=fetch(url,MAX_IMAGE_BYTES,'image/jpeg,image/png');(width,height),ext=image_dimensions(body)
                if width<960 or height<540 or not .8<=width/height<=2.8 or width*height>40000000:continue
                chosen=(body,width,height,ext,official_url(url));break
            except Exception:continue
        if chosen is None:raise ValueError('No suitable image variant')
        body,width,height,ext,image_url=chosen;sid='nasa-'+hashlib.sha256(nid.encode()).hexdigest()[:20];name=sid+'.'+ext
        self.images.mkdir(parents=True,exist_ok=True);path=self.images/name
        if self.images.is_symlink() or path.is_symlink():raise ValueError('Unexpected cache symlink')
        with self._image_lock:
            files=[p for p in self.images.iterdir() if p.is_file()]
            extra=0 if path.exists() else 1
            old_size=path.stat().st_size if path.exists() else 0
            if len(files)+extra>CACHE_FILES or sum(p.stat().st_size for p in files)-old_size+len(body)>CACHE_BYTES:
                raise ValueError('NASA cache capacity reached')
            temp=path.with_name(name+'.tmp');temp.write_bytes(body);temp.replace(path)
        observed=explicit_observation(desc);record=str(c['data'].get('date_created') or '')[:10]
        if not re.fullmatch(r'\d{4}-\d{2}-\d{2}',record):record=None
        kind='Archival science image'
        if ILLUSTRATION.search(desc):kind='Archival illustration / artist concept'
        elif re.search(r'\bcomposite|mosaic|combined\b',desc,re.I):kind='Archival composite / mosaic science image'
        elif re.search(r'infrared|ultraviolet|colorized|colourized|false.color|assigned color',desc,re.I):kind='Archival science image · instrument/assigned colors'
        if ILLUSTRATION.search(kind):observed=None
        story=dict(id=sid,type='space',title=c['title'],subtitle=c['category']+' · NASA discoveries',kicker='NASA / DISCOVERIES · ARCHIVE',description=facts[0]['text'],image='/api/nasa/image/'+sid,imageCredit=usage[0],imageSourceUrl=c['source_url'],imageUrl=image_url,imageWidth=width,imageHeight=height,imageBytes=len(body),imageSha256=hashlib.sha256(body).hexdigest(),facts=facts,source='NASA Image and Video Library',sourceId=nid,cataloguedAt=record,dateKind='observation' if observed else 'source-record',dateLabel='Observed '+observed if observed else ('NASA record · '+record if record else 'Archive · capture date not specified'),photoKind=kind,isLive=False,usage=usage[1],discoveredAt=utc_iso(self.clock()),_file=name,_category=c['category'])
        if observed and not ILLUSTRATION.search(kind):story.update(observedAt=observed,capturedAt=observed,observationSourceUrl=c['source_url'])
        return story

    def _prune_after_commit(self, previous):
        """Only unreferenced files are eligible, after a durable good manifest.

        Keep the immediately preceding queue for in-flight client image requests
        when budget permits. Reserve room for the next small refresh.
        """
        current={s['_file'] for s in self._state['stories']}
        grace={s['_file'] for s in previous}
        files=[p for p in self.images.glob('*') if p.is_file() and not p.is_symlink()]
        files.sort(key=lambda p:(p.name in grace,p.stat().st_mtime))
        total=sum(p.stat().st_size for p in files);count=len(files)
        for p in files:
            if p.name in current:continue
            old=self.clock()-p.stat().st_mtime>86400
            if (old and p.name not in grace) or count>32 or total>120*1024**2:
                size=p.stat().st_size;p.unlink();total-=size;count-=1

    def refresh_now(self):
        if not self._refresh_lock.acquire(blocking=False):return self.snapshot(False)
        try:
            with self._lock:old=copy.deepcopy(self._state);self._state['attemptedAt']=utc_iso(self.clock())
            self.root.mkdir(parents=True,exist_ok=True);candidates=self._discover()
            ids=set(old.get('seenIds',[]))|{s.get('sourceId') for s in old['stories']}
            titles={re.sub(r'\W+','',s['title']).lower() for s in old['stories']};hashes={s['imageSha256'] for s in old['stories']}
            candidates=[c for c in candidates if c['nasa_id'] not in ids and re.sub(r'\W+','',c['title']).lower() not in titles]
            target=INITIAL_TARGET-len(old['stories']) if len(old['stories'])<12 else NEW_PER_REFRESH;added=[];categories={}
            for offset in range(0,len(candidates),4):
                if len(added)>=target:break
                with ThreadPoolExecutor(max_workers=4) as pool:
                    futures=[pool.submit(self._materialize,c) for c in candidates[offset:offset+4]]
                    for future in futures:
                        try:
                            s=future.result();key=re.sub(r'\W+','',s['title']).lower()
                            if s['sourceId'] in ids or s['imageSha256'] in hashes or key in titles:continue
                            if not old['stories'] and categories.get(s.get('_category'),0)>=4:continue
                            if len(added)<target:
                                added.append(s);ids.add(s['sourceId']);titles.add(key);hashes.add(s['imageSha256']);categories[s.get('_category')]=categories.get(s.get('_category'),0)+1
                        except Exception:continue
            if not added and not old['stories']:raise ValueError('No suitable NASA scenes')
            # Cursor and historical IDs persist beyond queue eviction, preventing
            # a repeating loop through the same fixed search results.
            state=dict(version=1,stories=(added+old['stories'])[:QUEUE_LIMIT],refreshedAt=utc_iso(self.clock()),attemptedAt=utc_iso(self.clock()),error=None,generation=int(old.get('generation',0))+bool(added),addedLastRefresh=len(added),cursor=int(old.get('cursor',0))+1,seenIds=list(dict.fromkeys([s['sourceId'] for s in added]+old.get('seenIds',[])+[s['sourceId'] for s in old['stories']]))[:2000],graceImages=[{'id':s['id'],'file':s['_file'],'expiresAt':utc_iso(self.clock()+3600)} for s in old['stories']])
            atomic_json(self.manifest,state)
            with self._lock:self._state=state
            self._prune_after_commit(old['stories'])
        except Exception:
            with self._lock:self._state['error']='NASA refresh unavailable; keeping the last good image queue.';state=dict(self._state,version=1)
            try:atomic_json(self.manifest,state)
            except OSError:pass
        finally:self._refresh_lock.release()
        return self.snapshot(False)


_singleton=None
_singleton_lock=threading.Lock()

def engine():
    global _singleton
    with _singleton_lock:
        if _singleton is None:_singleton=NasaDiscovery()
        return _singleton


def build_nasa():return engine().snapshot()

def get_image_path(story_id):return engine().get_image_path(story_id)


if __name__=='__main__':
    result=engine().refresh_now()
    print(json.dumps({k:v for k,v in result.items() if k!='stories'},indent=2))
    for s in result['stories']:print(s['sourceId'],'|',s['title'],'|',len(s['facts']),'facts')
