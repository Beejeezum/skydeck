"""Small, keyless city previews; network work runs only in one background worker.

Airport codes select curated Wikipedia titles, never arbitrary URLs. A card is
published only after its Commons image has usable free-license metadata and a
bounded local raster. Missing or unsupported cities simply have no card.
"""
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
import copy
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
import zlib

CITY_AIRPORTS = {
    'JFK': ('new-york', 'New York City', 'New_York_City'),
    'LGA': ('new-york', 'New York City', 'New_York_City'),
    'EWR': ('new-york', 'New York City', 'New_York_City'),
    'ATL': ('atlanta', 'Atlanta', 'Atlanta'),
    'BOS': ('boston', 'Boston', 'Boston'),
    'ORD': ('chicago', 'Chicago', 'Chicago'),
    'MDW': ('chicago', 'Chicago', 'Chicago'),
    'DCA': ('washington', 'Washington, D.C.', 'Washington,_D.C.'),
    'IAD': ('washington', 'Washington, D.C.', 'Washington,_D.C.'),
    'LAX': ('los-angeles', 'Los Angeles', 'Los_Angeles'),
    'SFO': ('san-francisco', 'San Francisco', 'San_Francisco'),
    'DEN': ('denver', 'Denver', 'Denver'),
    'DFW': ('dallas', 'Dallas', 'Dallas'),
    'DAL': ('dallas', 'Dallas', 'Dallas'),
    'SEA': ('seattle', 'Seattle', 'Seattle'),
    'CLT': ('charlotte', 'Charlotte', 'Charlotte,_North_Carolina'),
    'PHL': ('philadelphia', 'Philadelphia', 'Philadelphia'),
    'DTW': ('detroit', 'Detroit', 'Detroit'),
    'BNA': ('nashville', 'Nashville', 'Nashville,_Tennessee'),
    'SJU': ('san-juan', 'San Juan', 'San_Juan,_Puerto_Rico'),
    'YYZ': ('toronto', 'Toronto', 'Toronto'),
    'LHR': ('london', 'London', 'London'),
    'CDG': ('paris', 'Paris', 'Paris'),
}
LOCAL_AIRPORTS = frozenset(('MIA', 'FLL', 'PBI', 'BCT', 'FXE', 'OPF', 'HWO', 'TMB'))
CITY_IDS = frozenset(value[0] for value in CITY_AIRPORTS.values())
HOSTS = frozenset(('en.wikipedia.org', 'commons.wikimedia.org', 'upload.wikimedia.org', 'thumb.wikimedia.org'))
ID_RE = re.compile(r'^city-[a-f0-9]{20}$')
TTL, RETRY = 7 * 86400, 3600
MAX_JSON, MAX_IMAGE = 1024 * 1024, 2 * 1024 * 1024
USER_AGENT = 'SkyDeck-CityPreview/1.0 (https://github.com/Beejeezum/skydeck)'
CURATED_FACTS = {
    'new-york': ('Five boroughs, each also a county.', 'NYC311', 'https://portal.311.nyc.gov/article/?kanumber=KA-02877'),
    'atlanta': ('Hosted the centennial Olympics in 1996.', 'Australian Olympic Committee', 'https://www.olympics.com.au/games/atlanta-1996/'),
    'boston': ('A 2.5-mile trail links 16 historic sites.', 'Freedom Trail Foundation', 'https://www.thefreedomtrail.org/visit'),
    'denver': ('The Mile High City: 5,280 feet up.', 'Visit Denver', 'https://visitdenver.com/discover/international-visitors-guide/'),
    'chicago': ('26 miles of Lake Michigan shoreline.', 'Choose Chicago', 'https://www.choosechicago.com/things-to-do/parks-outdoors/'),
    'san-francisco': ('Its famous bridge is International Orange.', 'Presidio Trust', 'https://presidio.gov/explore/attractions/golden-gate-bridge'),
}


def stamp(now=None):
    return datetime.fromtimestamp(time.time() if now is None else now, timezone.utc).isoformat(timespec='seconds').replace('+00:00', 'Z')


def clean(value, maximum=1200):
    value = re.sub(r'(?is)<(script|style)\b.*?</\1>', ' ', str(value or ''))
    return re.sub(r'\s+', ' ', html.unescape(re.sub(r'<[^>]+>', ' ', value))).strip()[:maximum]


def codes_from_query(query):
    values = urllib.parse.parse_qs(query, keep_blank_values=True, max_num_fields=2)
    if set(values) != {'airports'} or len(values['airports']) != 1:
        raise ValueError('Expected airport codes')
    codes = values['airports'][0].split(',')
    if not 1 <= len(codes) <= 2 or any(not re.fullmatch(r'[A-Z]{3}', code) for code in codes):
        raise ValueError('Expected up to two IATA codes')
    return list(dict.fromkeys(code for code in codes if code in CITY_AIRPORTS))


def approved_url(url):
    parsed = urllib.parse.urlsplit(str(url))
    if parsed.scheme != 'https' or parsed.hostname not in HOSTS or parsed.username or parsed.password or parsed.port not in (None, 443):
        raise ValueError('Unapproved city source')
    if parsed.hostname in ('upload.wikimedia.org', 'thumb.wikimedia.org') and not parsed.path.startswith('/wikipedia/commons/'):
        raise ValueError('Image is not a Commons file')
    return urllib.parse.urlunsplit(('https', parsed.hostname, parsed.path, parsed.query, ''))


class SafeRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return super().redirect_request(req, fp, code, msg, headers, approved_url(newurl))


def fetch(url, limit, accept):
    request = urllib.request.Request(approved_url(url), headers={'User-Agent': USER_AGENT, 'Accept': accept})
    with urllib.request.build_opener(SafeRedirect()).open(request, timeout=7) as response:
        approved_url(response.geturl())
        mime = response.headers.get_content_type()
        if ('image/' in accept and mime not in ('image/jpeg', 'image/png')) or ('application/json' in accept and mime != 'application/json'):
            raise ValueError('Unexpected city response type')
        data = response.read(limit + 1)
    if len(data) > limit:
        raise ValueError('City response exceeds budget')
    return data


def read_json(url):
    return json.loads(fetch(url, MAX_JSON, 'application/json'))


def summary_fact(extract):
    """Return an intact source sentence, rather than generating a travel claim."""
    text = clean(extract, 5000)
    # Avoid splitting standard abbreviations or a decimal population figure.
    protected = re.sub(r'\b(U\.S|D\.C|St|Dr|Mt)\.', lambda match: match[0].replace('.', '\u2024'), text)
    sentences = [part.replace('\u2024', '.').strip() for part in re.split(r'(?<=[.!?])\s+(?=[A-Z0-9])', protected)]
    candidates = [part for part in sentences if 35 <= len(part) <= 240 and 7 <= len(part.split()) <= 42
                  and not re.match(r'^(It|They|This|These|Those|Its|However|As of)\b', part)
                  and not re.search(r'https?://|\[\d+\]', part)]
    return next((part for part in candidates if re.search(r'\d|\b(harbor|island|river|mountain|lake|borough|bridge|founded|Olympic)', part, re.I)), None)


def raster_suffix(data):
    """Bound bytes and decoded dimensions before a thumbnail can be published."""
    if len(data) > MAX_IMAGE or len(data) < 64:
        raise ValueError('Invalid city raster budget')
    if data.startswith(b'\xff\xd8\xff') and data.endswith(b'\xff\xd9'):
        from regional_imagery import jpeg_dimensions
        width, height = jpeg_dimensions(data)
        suffix = '.jpg'
    elif data.startswith(b'\x89PNG\r\n\x1a\n') and data[12:16] == b'IHDR' and data.endswith(b'IEND\xaeB`\x82'):
        width, height = struct.unpack('>II', data[16:24])
        suffix = '.png'
    else:
        raise ValueError('City preview is not a complete raster')
    if not (80 <= width <= 1024 and 60 <= height <= 1024 and width * height <= 1024 * 1024):
        raise ValueError('City preview dimensions exceed budget')
    if suffix == '.png':
        offset, compressed, ended = 8, bytearray(), False
        while offset + 12 <= len(data):
            size = struct.unpack('>I', data[offset:offset+4])[0]
            kind, body = data[offset+4:offset+8], data[offset+8:offset+8+size]
            end = offset + 12 + size
            if end > len(data) or zlib.crc32(kind + body) & 0xffffffff != struct.unpack('>I', data[end-4:end])[0]:
                raise ValueError('Corrupt PNG chunk')
            if kind == b'IDAT': compressed.extend(body)
            if kind == b'IEND': ended = end == len(data); break
            offset = end
        depth, color, compression, filtering, interlace = data[24:29]
        if not ended or not compressed or depth != 8 or color not in (0, 2, 4, 6) or compression or filtering or interlace:
            raise ValueError('Unsupported PNG encoding')
        expected = (width * {0: 1, 2: 3, 4: 2, 6: 4}[color] + 1) * height
        decoder = zlib.decompressobj()
        decoded = decoder.decompress(bytes(compressed), expected + 1)
        if len(decoded) != expected or not decoder.eof or decoder.unused_data:
            raise ValueError('Truncated PNG pixels')
    return suffix


def license_details(metadata):
    field = lambda name: clean((metadata.get(name) or {}).get('value'), 200)
    name, url, artist = field('LicenseShortName'), field('LicenseUrl'), field('Artist')
    if not artist or field('Restrictions') not in ('', 'none', 'None'):
        raise ValueError('Incomplete image attribution')
    if name == 'Public domain':
        expected = '/publicdomain/mark/1.0/'
    elif name == 'CC0':
        expected = '/publicdomain/zero/1.0/'
    else:
        match = re.fullmatch(r'CC (BY(?:-SA)?) ([1234]\.0|2\.5)', name)
        if not match: raise ValueError('Unsupported image license')
        expected = '/licenses/' + match[1].lower() + '/' + match[2] + '/'
    url = url or ('https://creativecommons.org' + expected if name in ('Public domain', 'CC0') else '')
    if url.startswith('//'):
        url = 'https:' + url
    parsed = urllib.parse.urlsplit(url)
    if parsed.scheme != 'https' or parsed.hostname != 'creativecommons.org' or parsed.username or parsed.password:
        raise ValueError('Unapproved image license')
    if parsed.path.rstrip('/') != expected.rstrip('/'):
        raise ValueError('Image license name and URL disagree')
    return {'name': name, 'url': url, 'artist': artist}


def build_card(city, name, title, json_fetch=read_json, image_fetch=fetch):
    summary = json_fetch('https://en.wikipedia.org/api/rest_v1/page/summary/' + urllib.parse.quote(title, safe=''))
    if summary.get('type') == 'disambiguation':
        raise ValueError('Ambiguous city')
    curated = CURATED_FACTS.get(city)
    fact = curated[0] if curated else summary_fact(summary.get('extract'))
    original = approved_url((summary.get('originalimage') or {}).get('source'))
    parsed = urllib.parse.urlsplit(original)
    match = re.fullmatch(r'/wikipedia/commons/(?:thumb/)?([a-f0-9]/[a-f0-9]{2}/([^/]+\.(?:jpe?g|png)))(?:/[^/]+)?', parsed.path, re.I)
    if not fact or parsed.hostname not in ('upload.wikimedia.org', 'thumb.wikimedia.org') or not match:
        raise ValueError('No usable city preview')
    original_path = '/wikipedia/commons/' + match[1]
    filename = urllib.parse.unquote(match[2])
    if re.search(r'montage|collage|composite', filename, re.I):
        raise ValueError('City montage unsuitable for a small preview')
    query = urllib.parse.urlencode({'action': 'query', 'format': 'json', 'formatversion': '2', 'prop': 'imageinfo',
                                   'titles': 'File:' + filename, 'iiprop': 'url|extmetadata', 'iiurlwidth': '480'})
    pages = json_fetch('https://commons.wikimedia.org/w/api.php?' + query).get('query', {}).get('pages', [])
    infos = pages[0].get('imageinfo', []) if pages else []
    if len(infos) != 1:
        raise ValueError('Missing Commons image metadata')
    info = infos[0]
    info_url = urllib.parse.urlsplit(approved_url(info.get('url')))
    if info_url.hostname != 'upload.wikimedia.org' or urllib.parse.unquote(info_url.path) != urllib.parse.unquote(original_path):
        raise ValueError('Commons metadata does not match the image')
    license = license_details(info.get('extmetadata') or {})
    image_url = approved_url(info.get('thumburl'))
    if urllib.parse.urlsplit(image_url).hostname not in ('upload.wikimedia.org', 'thumb.wikimedia.org'):
        raise ValueError('Unapproved image host')
    data = image_fetch(image_url, MAX_IMAGE, 'image/jpeg,image/png')
    suffix = raster_suffix(data)
    identifier = 'city-' + hashlib.sha256(data).hexdigest()[:20]
    source = 'https://en.wikipedia.org/wiki/' + urllib.parse.quote(title, safe='')
    card = {'id': city, 'city': name, 'fact': fact, 'source': 'Wikipedia', 'sourceUrl': source,
            'textLicense': 'CC BY-SA 4.0', 'textLicenseUrl': 'https://creativecommons.org/licenses/by-sa/4.0/',
            'textAttribution': 'Wikipedia contributors', 'image': '/api/destinations/image/' + identifier,
            'imageId': identifier, 'imageCredit': license['artist'] + ' · ' + license['name'],
            'imageLicense': license['name'], 'imageLicenseUrl': license['url'],
            'imageSourceUrl': 'https://commons.wikimedia.org/wiki/' + urllib.parse.quote('File:' + filename, safe=''),
            'imageChanges': 'Displayed as a cropped thumbnail; source file unmodified.', 'fetchedAt': stamp(),
            '_file': identifier + suffix, '_fetched': time.time()}
    if curated:
        card.update(source=curated[1], sourceUrl=curated[2], articleUrl=source,
                    textAttribution=curated[1], textLicense=None, textLicenseUrl=None)
    return card, data


class DestinationCards:
    def __init__(self, state_dir=None, builder=build_card, executor=None, clock=time.time):
        if state_dir is None:
            state_dir = Path(os.environ.get('SKY_DECK_STATE_DIR', str(Path(__file__).resolve().parents[3] / 'work/living-room-lab'))).expanduser()
        self.root = Path(state_dir) / 'destination-cards'
        self.images = self.root / 'images'
        self.cache = self.root / 'cards.json'
        self.builder, self.clock = builder, clock
        self.pool = executor or ThreadPoolExecutor(max_workers=1, thread_name_prefix='skydeck-city')
        self.lock = threading.Lock()
        self._cards, self._attempts, self._pending = {}, {}, set()
        if not self.root.is_symlink() and self.cache.is_file() and not self.cache.is_symlink():
            try:
                if self.cache.stat().st_size <= MAX_JSON:
                    data = json.loads(self.cache.read_text('utf-8'))
                    self._cards = {key: value for key, value in data.items() if key in CITY_IDS and isinstance(value, dict)}
            except (OSError, ValueError):
                pass

    def snapshot(self, codes):
        codes = list(dict.fromkeys(code for code in codes if code in CITY_AIRPORTS))[:2]
        now, tasks = self.clock(), []
        with self.lock:
            for code in codes:
                city, name, title = CITY_AIRPORTS[code]
                card = self._cards.get(city)
                age = now - card.get('_fetched', 0) if card else TTL + 1
                if age >= TTL and city not in self._pending and now - self._attempts.get(city, -RETRY) >= RETRY:
                    self._pending.add(city)
                    self._attempts[city] = now
                    tasks.append((city, name, title))
            cards = {}
            for code in codes:
                card = self._cards.get(CITY_AIRPORTS[code][0])
                if card and self.image_path(card.get('imageId')) is not None:
                    cards[code] = {key: value for key, value in copy.deepcopy(card).items() if not key.startswith('_')}
            refreshing = any(CITY_AIRPORTS[code][0] in self._pending for code in codes)
        for task in tasks:
            try:
                self.pool.submit(self._load, *task)
            except RuntimeError:
                with self.lock:
                    self._pending.discard(task[0])
        return {'status': 'current' if cards else 'loading' if refreshing else 'unavailable', 'cards': cards, 'refreshing': refreshing}

    def _load(self, city, name, title):
        temporaries, image_path, image_existed, committed = [], None, False, False
        try:
            card, body = self.builder(city, name, title)
            if self.root.is_symlink() or self.images.is_symlink():
                raise ValueError('Unsafe city cache')
            self.images.mkdir(parents=True, exist_ok=True)
            path = self.images / card['_file']
            image_path, image_existed = path, path.exists()
            if path.is_symlink():
                raise ValueError('Unsafe city image')
            temporary = path.with_suffix(path.suffix + '.tmp')
            temporaries.append(temporary)
            if temporary.is_symlink():
                raise ValueError('Unsafe city temporary file')
            with temporary.open('wb') as stream:
                stream.write(body)
            temporary.replace(path)
            card['_fetched'] = self.clock()
            with self.lock:
                if self.cache.is_symlink() or self.cache.with_suffix('.tmp').is_symlink():
                    raise ValueError('Unsafe city metadata')
                updated = dict(self._cards, **{city: card})
                temporary = self.cache.with_suffix('.tmp')
                temporaries.append(temporary)
                temporary.write_text(json.dumps(updated, ensure_ascii=False), encoding='utf-8')
                temporary.replace(self.cache)
                self._cards = updated
                committed = True
                retained = {entry.get('_file') for entry in updated.values()}
                for stale in self.images.iterdir():
                    if stale.is_file() and not stale.is_symlink() and re.fullmatch(r'city-[a-f0-9]{20}\.(jpg|png)', stale.name) and stale.name not in retained:
                        stale.unlink()
        except Exception:
            # Provider errors are isolated; raw URLs/errors never reach the UI.
            pass
        finally:
            for temporary in temporaries:
                if temporary.is_file() and not temporary.is_symlink():
                    try: temporary.unlink()
                    except OSError: pass
            if image_path is not None and not committed and not image_existed and image_path.is_file() and not image_path.is_symlink():
                try: image_path.unlink()
                except OSError: pass
            with self.lock:
                self._pending.discard(city)

    def image_path(self, identifier):
        if not ID_RE.fullmatch(str(identifier)) or self.root.is_symlink() or self.images.is_symlink():
            return None
        card = next((value for value in self._cards.values() if value.get('imageId') == identifier), None)
        if not card or not re.fullmatch(r'city-[a-f0-9]{20}\.(jpg|png)', str(card.get('_file'))):
            return None
        path = self.images / card['_file']
        try:
            return path if path.is_file() and not path.is_symlink() and path.stat().st_size <= MAX_IMAGE else None
        except OSError:
            return None


_ENGINE, _LOCK = None, threading.Lock()


def engine():
    global _ENGINE
    with _LOCK:
        if _ENGINE is None:
            _ENGINE = DestinationCards()
        return _ENGINE


def build_destinations(codes):
    return engine().snapshot(codes)


def get_image_path(identifier):
    return engine().image_path(identifier)
