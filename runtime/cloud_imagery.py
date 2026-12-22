"""Hourly GOES-19 regional GeoColor stills, downloaded on a background worker.

Observation time comes from NOAA's dated asset name, never HTTP retrieval time.
No coordinates, API keys, image generation, or live-at-the-house claim.
"""
from __future__ import annotations
import copy
from datetime import datetime, timezone
import hashlib
import json
import os
from pathlib import Path
import re
import struct
import threading
import time
import urllib.parse
import urllib.request

MODULE = Path(__file__).resolve().parent
STATE = Path(os.environ.get('SKY_DECK_STATE_DIR', str(MODULE.parents[2] / 'work/living-room-lab'))).expanduser().resolve()
BASE = 'https://cdn.star.nesdis.noaa.gov/GOES19/ABI/SECTOR/se/GEOCOLOR/'
SOURCE_URL = 'https://www.star.nesdis.noaa.gov/GOES/sector_band.php?sat=G19&sector=se&band=GEOCOLOR&length=48'
CREDIT = 'CIRA/NOAA; NOAA/NESDIS/STAR GOES-19'
REFRESH_SECONDS, RETRY_SECONDS, STALE_SECONDS = 3600, 600, 5400
MAX_INDEX_BYTES, MAX_IMAGE_BYTES = 4 * 1024**2, 10 * 1024**2
MAX_CACHE_FILES, MAX_CACHE_BYTES = 6, 60 * 1024**2
FILE_RE = re.compile(r'^(\d{11})_GOES19-ABI-se-GEOCOLOR-2400x2400\.jpg$')
ID_RE = re.compile(r'^cloud-\d{11}-[a-f0-9]{16}$')


def utc_iso(value=None):
    return datetime.fromtimestamp(time.time() if value is None else value, timezone.utc).isoformat(timespec='seconds').replace('+00:00', 'Z')


def timestamp(value):
    try:
        result = datetime.fromisoformat(str(value).replace('Z', '+00:00'))
        return result.replace(tzinfo=timezone.utc).timestamp() if result.tzinfo is None else result.timestamp()
    except (ValueError, TypeError, OverflowError):
        return None


def observation_from_filename(filename):
    match = FILE_RE.fullmatch(filename)
    if not match:
        raise ValueError('Unexpected NOAA asset filename')
    instant = datetime.strptime(match[1], '%Y%j%H%M').replace(tzinfo=timezone.utc)
    if instant.strftime('%Y%j%H%M') != match[1]:
        raise ValueError('Invalid NOAA observation date')
    return instant.timestamp()


def checked_url(url):
    parsed = urllib.parse.urlsplit(str(url))
    if (parsed.scheme != 'https' or parsed.hostname != 'cdn.star.nesdis.noaa.gov'
            or parsed.username or parsed.password or parsed.port not in (None, 443)
            or not parsed.path.startswith('/GOES19/ABI/SECTOR/se/GEOCOLOR/')
            or parsed.query or parsed.fragment):
        raise ValueError('Unapproved cloud imagery URL')
    if url != BASE and not FILE_RE.fullmatch(parsed.path.rsplit('/', 1)[-1]):
        raise ValueError('Unapproved cloud imagery asset')
    return str(url)


class SafeRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return super().redirect_request(req, fp, code, msg, headers, checked_url(newurl))


def request_bytes(url, maximum):
    request = urllib.request.Request(checked_url(url), headers={'User-Agent': 'FamilySkyDeck-Clouds/1.0 (personal informational display)'})
    with urllib.request.build_opener(SafeRedirect()).open(request, timeout=12) as response:
        checked_url(response.geturl())
        body = response.read(maximum + 1)
    if len(body) > maximum:
        raise ValueError('Cloud source response too large')
    return body


def jpeg_dimensions(body):
    if not body.startswith(b'\xff\xd8'):
        raise ValueError('Cloud asset is not JPEG')
    position = 2
    while position + 9 < len(body):
        if body[position] != 255:
            position += 1
            continue
        while position < len(body) and body[position] == 255:
            position += 1
        if position >= len(body):
            break
        marker = body[position]
        position += 1
        if marker in (216, 217) or 208 <= marker <= 215:
            continue
        length = struct.unpack('>H', body[position:position+2])[0]
        if length < 2:
            break
        if marker in (192, 193, 194):
            height, width = struct.unpack('>HH', body[position+3:position+7])
            return width, height
        position += length
    raise ValueError('Cloud JPEG dimensions unavailable')


def atomic_json(path, data):
    temporary = path.with_name(path.name + '.tmp')
    if temporary.is_symlink():
        raise ValueError('Unexpected cache symlink')
    temporary.write_text(json.dumps(data, indent=2, allow_nan=False) + '\n')
    temporary.replace(path)


class CloudImagery:
    def __init__(self, state_dir=None, clock=time.time):
        self.root = (Path(state_dir) if state_dir is not None else STATE) / 'cloud-imagery'
        self.manifest = self.root / 'manifest.json'
        self.clock = clock
        self._lock = threading.RLock()
        self._refresh_lock = threading.Lock()
        self._worker = None
        self._state = dict(current=None, history=[], attemptedAt=None, checkedAt=None, error=None, generation=0)
        self._load()

    def _valid_record(self, record, check_hash=False):
        if not isinstance(record, dict) or not ID_RE.fullmatch(str(record.get('id', ''))):
            return False
        if record.get('_file') != record['id'] + '.jpg' or timestamp(record.get('observedAt')) is None:
            return False
        if not re.fullmatch(r'[a-f0-9]{64}', str(record.get('imageSha256', ''))):
            return False
        stamp = record['id'].split('-')[1]
        if (timestamp(record.get('observedAt')) != observation_from_filename(stamp + '_GOES19-ABI-se-GEOCOLOR-2400x2400.jpg')
                or record['id'].rsplit('-', 1)[-1] != record['imageSha256'][:16]
                or record.get('imageWidth') != 2400 or record.get('imageHeight') != 2400
                or timestamp(record.get('fetchedAt')) is None):
            return False
        path = self.root / record['_file']
        if (self.root.is_symlink() or path.is_symlink() or not path.is_file()
                or path.resolve().parent != self.root.resolve() or path.stat().st_size > MAX_IMAGE_BYTES):
            return False
        if check_hash:
            body = path.read_bytes()
            if hashlib.sha256(body).hexdigest() != record['imageSha256'] or jpeg_dimensions(body) != (2400, 2400):
                return False
        return True

    def _load(self):
        try:
            if self.root.is_symlink() or self.manifest.is_symlink() or self.manifest.stat().st_size > 65536:
                return
            data = json.loads(self.manifest.read_text())
            if data.get('version') != 1 or not self._valid_record(data.get('current'), True):
                return
            self._state = dict(current=data['current'], history=[r for r in data.get('history', [])[:5] if self._valid_record(r, True)], attemptedAt=data.get('attemptedAt'), checkedAt=data.get('checkedAt'), error=data.get('error'), generation=int(data.get('generation', 0)))
        except (OSError, ValueError, TypeError, KeyError, struct.error):
            pass

    def _due(self):
        attempted = timestamp(self._state.get('attemptedAt'))
        interval = RETRY_SECONDS if self._state.get('error') else REFRESH_SECONDS
        return attempted is None or self.clock() - attempted >= interval

    def snapshot(self, start_refresh=True):
        with self._lock:
            if start_refresh and self._due() and not (self._worker and self._worker.is_alive()):
                self._worker = threading.Thread(target=self.refresh_now, name='hourly-cloud-imagery', daemon=True)
                self._worker.start()
            data = copy.deepcopy(self._state)
            refreshing = bool(self._worker and self._worker.is_alive())
        current = data['current']
        observed = timestamp(current.get('observedAt')) if current else None
        age = max(0, self.clock()-observed) if observed is not None else None
        status = ('stale' if data.get('error') or age is None or age > STALE_SECONDS else 'current') if current else ('loading' if refreshing else 'unavailable')
        attempted = timestamp(data.get('attemptedAt'))
        interval = RETRY_SECONDS if data.get('error') else REFRESH_SECONDS
        result = dict(status=status, refreshing=refreshing, generatedAt=utc_iso(self.clock()),
                      observedAt=current.get('observedAt') if current else None,
                      fetchedAt=current.get('fetchedAt') if current else None, checkedAt=data.get('checkedAt'),
                      computedAgeSeconds=round(age) if age is not None else None,
                      ageSeconds=round(age) if age is not None else None,
                      refreshIntervalSeconds=REFRESH_SECONDS,
                      nextRefreshAt=utc_iso(attempted+interval) if attempted is not None else None,
                      generation=data['generation'], source='GOES-19 GeoColor', sourceUrl=SOURCE_URL,
                      credit=CREDIT, coverage='Southeastern United States', isLive=False,
                      photoKind='Satellite GeoColor composite', error=data.get('error'))
        if current:
            result.update({k: current[k] for k in ('imageWidth', 'imageHeight', 'imageBytes', 'imageSha256')})
            result['image'] = '/api/clouds/image/' + current['id']
        return result

    def get_image_path(self, identifier):
        if not isinstance(identifier, str) or not ID_RE.fullmatch(identifier):
            return None
        with self._lock:
            records = ([self._state['current']] if self._state['current'] else []) + self._state['history']
            record = next((r for r in records if r['id'] == identifier), None)
            if record is None or not self._valid_record(record):
                return None
            if record != self._state['current'] and self.clock() - (timestamp(record.get('retainedAt')) or 0) > 7200:
                return None
            return self.root / record['_file']

    def refresh_now(self):
        if not self._refresh_lock.acquire(blocking=False):
            return self.snapshot(False)
        try:
            with self._lock:
                old = copy.deepcopy(self._state)
                self._state['attemptedAt'] = utc_iso(self.clock())
            if self.root.is_symlink():
                raise ValueError('Unexpected cache directory symlink')
            self.root.mkdir(parents=True, exist_ok=True)
            listing = request_bytes(BASE, MAX_INDEX_BYTES).decode('utf-8', errors='replace')
            names = set(re.findall(r'href=[\"\'](\d{11}_GOES19-ABI-se-GEOCOLOR-2400x2400\.jpg)[\"\']', listing))
            candidates = []
            for name in names:
                try:
                    instant = observation_from_filename(name)
                    if instant <= self.clock()+300:
                        candidates.append((instant, name))
                except ValueError:
                    continue
            if not candidates:
                raise ValueError('No dated NOAA cloud assets')
            observed, name = max(candidates)
            previous = old['current']
            previous_time = timestamp(previous.get('observedAt')) if previous else None
            if previous_time is not None and observed < previous_time:
                raise ValueError('Source observation moved backward')
            if previous is not None and observed == previous_time and self._valid_record(previous):
                current = previous
            else:
                body = request_bytes(BASE + name, MAX_IMAGE_BYTES)
                if jpeg_dimensions(body) != (2400, 2400):
                    raise ValueError('Unexpected NOAA cloud image dimensions')
                digest = hashlib.sha256(body).hexdigest()
                identifier = 'cloud-' + name[:11] + '-' + digest[:16]
                current = dict(id=identifier, observedAt=utc_iso(observed), fetchedAt=utc_iso(self.clock()),
                               imageWidth=2400, imageHeight=2400, imageBytes=len(body), imageSha256=digest,
                               _file=identifier+'.jpg', _providerUrl=BASE+name)
                path = self.root / current['_file']
                temporary = path.with_name(path.name + '.tmp')
                if path.is_symlink() or temporary.is_symlink():
                    raise ValueError('Unexpected cache image symlink')
                # Pruning is only after commit. Refuse a write that would exceed
                # the hard bounded cache, retaining the previous good frame.
                files = [p for p in self.root.glob('cloud-*.jpg') if p.is_file()]
                if (len(files) + (not path.exists()) > MAX_CACHE_FILES or
                        sum(p.stat().st_size for p in files) + (0 if path.exists() else len(body)) > MAX_CACHE_BYTES):
                    raise ValueError('Cloud cache capacity reached')
                temporary.write_bytes(body)
                temporary.replace(path)
            history = old['history']
            if previous and previous['id'] != current['id']:
                previous['retainedAt'] = utc_iso(self.clock())
                history = [previous] + history
            history = [r for r in history if r['id'] != current['id'] and self.clock()-(timestamp(r.get('retainedAt')) or 0) <= 7200][:2]
            state = dict(version=1, current=current, history=history, attemptedAt=utc_iso(self.clock()),
                         checkedAt=utc_iso(self.clock()), error=None,
                         generation=old['generation'] + (not previous or previous['id'] != current['id']))
            atomic_json(self.manifest, state)
            with self._lock:
                self._state = state
            retained = {r['_file'] for r in [current]+history}
            for path in self.root.glob('cloud-*.jpg'):
                if path.name not in retained and not path.is_symlink():
                    path.unlink()
        except Exception:
            with self._lock:
                self._state['error'] = 'Cloud source refresh unavailable; keeping the last good image.'
                state = dict(self._state, version=1)
            try:
                atomic_json(self.manifest, state)
            except (OSError, ValueError):
                pass
        finally:
            self._refresh_lock.release()
        return self.snapshot(False)


_singleton = None
_singleton_lock = threading.Lock()


def engine():
    global _singleton
    with _singleton_lock:
        if _singleton is None:
            _singleton = CloudImagery()
        return _singleton


def build_clouds():
    return engine().snapshot()


def get_image_path(identifier):
    return engine().get_image_path(identifier)


if __name__ == '__main__':
    print(json.dumps(engine().refresh_now(), indent=2))
