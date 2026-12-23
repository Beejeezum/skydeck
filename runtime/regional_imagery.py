"""Regional satellite mosaics. Provider requests use a fixed public rectangle.

Observer coordinates remain in private state; the API exposes only relative NM.
"""
from __future__ import annotations
from datetime import datetime, timezone
import hashlib
import json
import math
import os
from pathlib import Path
import re
import struct
import threading
import time
import urllib.parse
import urllib.request
import uuid

MODULE = Path(__file__).resolve().parent
STATE = Path(os.environ.get('SKY_DECK_STATE_DIR', str(MODULE.parents[2] / 'work/living-room-lab'))).expanduser().resolve()
CACHE = STATE / 'regional-imagery'
REGION_WGS84 = (-82.2, 24.8, -78.2, 28.3)
IMAGE_SIZE = (4000, 4000)
MAX_BYTES = 20 * 1024 * 1024
RETRY_SECONDS = 600
RADIUS = 6378137.0
PROVIDERS = {
    'eox-2025': dict(endpoint='https://tiles.maps.eox.at/wms', layer='s2cloudless-2025_3857',
        source='EOxCloudless 2025 satellite mosaic', sourceUrl='https://maps.eox.at/',
        credit='EOxCloudless by EOX IT Services GmbH (Contains modified Copernicus Sentinel data 2025)',
        license='CC BY-NC-SA 4.0 — personal/non-commercial use', licenseUrl='https://creativecommons.org/licenses/by-nc-sa/4.0/',
        termsUrl='https://cloudless.eox.at/documentation/license', imageryYear=2025),
    'nasa-blue-marble': dict(endpoint='https://gibs.earthdata.nasa.gov/wms/epsg3857/best/wms.cgi', layer='BlueMarble_NextGeneration',
        source='NASA Blue Marble satellite mosaic', sourceUrl='https://nasa-gibs.github.io/gibs-api-docs/',
        credit='NASA Earth Observatory / Blue Marble Next Generation', license='NASA public-domain imagery; credit requested',
        licenseUrl='https://www.nasa.gov/nasa-brand-center/images-and-media/', termsUrl='https://nasa-gibs.github.io/gibs-api-docs/', imageryYear=2004),
}
_lock = threading.RLock()
_prepare_lock = threading.Lock()
_worker = None
_last_attempt = 0.0
_error = None


def mercator_xy(latitude, longitude):
    latitude, longitude = float(latitude), float(longitude)
    if not (math.isfinite(latitude) and math.isfinite(longitude) and -85 < latitude < 85 and -180 <= longitude <= 180):
        raise ValueError('Invalid map location')
    return RADIUS * math.radians(longitude), RADIUS * math.log(math.tan(math.pi / 4 + math.radians(latitude) / 2))


def region_extent():
    west, south, east, north = REGION_WGS84
    xmin, ymin = mercator_xy(south, west)
    xmax, ymax = mercator_xy(north, east)
    return dict(xmin=xmin, ymin=ymin, xmax=xmax, ymax=ymax)


def relative_bounds(extent, latitude, longitude):
    """Matches aircraft.rasterEastNm/NorthNm, with no ENU approximation."""
    x, y = mercator_xy(latitude, longitude)
    scale = math.cos(math.radians(float(latitude))) / 1852.0
    return dict(west=(extent['xmin'] - x) * scale, east=(extent['xmax'] - x) * scale,
                south=(extent['ymin'] - y) * scale, north=(extent['ymax'] - y) * scale)


def _home():
    data = json.loads((STATE / 'home-location.json').read_text())
    latitude, longitude = float(data['latitude']), float(data['longitude'])
    mercator_xy(latitude, longitude)
    return latitude, longitude


def request_url(provider):
    """Takes no observer position: exact home location is never sent."""
    extent = region_extent()
    values = [extent[key] for key in ('xmin', 'ymin', 'xmax', 'ymax')]
    parameters = dict(SERVICE='WMS', REQUEST='GetMap', VERSION='1.1.1', LAYERS=provider['layer'], STYLES='',
                      SRS='EPSG:3857', BBOX=','.join(format(value, '.6f') for value in values),
                      WIDTH=str(IMAGE_SIZE[0]), HEIGHT=str(IMAGE_SIZE[1]), FORMAT='image/jpeg')
    return provider['endpoint'] + '?' + urllib.parse.urlencode(parameters)


def _allowed_url(url):
    parsed = urllib.parse.urlsplit(url)
    return parsed.scheme == 'https' and parsed.hostname in ('tiles.maps.eox.at', 'gibs.earthdata.nasa.gov') and not parsed.username and not parsed.password


class _ProviderRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, request, response, code, message, headers, newurl):
        if not _allowed_url(newurl) or urllib.parse.urlsplit(newurl).hostname != urllib.parse.urlsplit(request.full_url).hostname:
            raise ValueError('Unexpected imagery redirect')
        return super().redirect_request(request, response, code, message, headers, newurl)


def _download(url):
    if not _allowed_url(url):
        raise ValueError('Unexpected imagery provider')
    request = urllib.request.Request(url, headers={'User-Agent': 'FamilySkyDeckLocal/1.0 personal educational regional map'})
    with urllib.request.build_opener(_ProviderRedirect()).open(request, timeout=25) as response:
        if not _allowed_url(response.geturl()) or response.headers.get_content_type() not in ('image/jpeg', 'image/jpg'):
            raise ValueError('Unexpected imagery response')
        raw = response.read(MAX_BYTES + 1)
    if len(raw) > MAX_BYTES:
        raise ValueError('Imagery response exceeds limit')
    return raw


def jpeg_dimensions(raw):
    if not raw.startswith(b'\xff\xd8'):
        raise ValueError('Invalid JPEG')
    offset = 2
    while offset + 4 <= len(raw):
        if raw[offset] != 255:
            raise ValueError('Invalid JPEG marker')
        while offset < len(raw) and raw[offset] == 255:
            offset += 1
        marker = raw[offset]; offset += 1
        if marker in (216, 217) or 208 <= marker <= 215:
            continue
        length = struct.unpack('>H', raw[offset:offset + 2])[0]
        if length < 2 or offset + length > len(raw):
            raise ValueError('Truncated JPEG')
        if marker in (192, 193, 194, 195, 197, 198, 199, 201, 202, 203, 205, 206, 207):
            if length < 7:
                raise ValueError('Invalid JPEG dimensions')
            height, width = struct.unpack('>HH', raw[offset + 3:offset + 7])
            return width, height
        if marker == 218:
            break
        offset += length
    raise ValueError('JPEG has no supported frame header')


def _safe_cache():
    return not CACHE.is_symlink() and CACHE.resolve().parent == STATE.resolve()


def _manifest():
    try:
        path = CACHE / 'manifest.json'
        if not _safe_cache() or path.is_symlink() or path.stat().st_size > 32768:
            return None
        data = json.loads(path.read_text())
        if data.get('schemaVersion') != 1 or data.get('provider') not in PROVIDERS:
            return None
        digest = data['sha256']
        if not re.fullmatch(r'[a-f0-9]{64}', digest) or data['filename'] != 'regional-' + digest[:16] + '.jpg':
            return None
        image = CACHE / data['filename']
        if image.is_symlink() or not image.is_file() or image.resolve().parent != CACHE.resolve():
            return None
        if not 0 < image.stat().st_size <= MAX_BYTES or data['bytes'] != image.stat().st_size:
            return None
        raw = image.read_bytes()
        if hashlib.sha256(raw).hexdigest() != digest or jpeg_dimensions(raw) != IMAGE_SIZE:
            return None
        if (data['width'], data['height']) != IMAGE_SIZE:
            return None
        for key, value in region_extent().items():
            if not math.isfinite(float(data['_extent'][key])) or abs(float(data['_extent'][key]) - value) > .01:
                return None
        return data
    except (OSError, ValueError, TypeError, KeyError, OverflowError, struct.error, IndexError):
        return None


def _atomic_write(path, raw):
    if path.is_symlink():
        raise ValueError('Symlink cache target')
    temporary = path.with_name('.' + path.name + '-' + uuid.uuid4().hex + '.tmp')
    try:
        with open(temporary, 'xb') as stream:
            os.chmod(temporary, 0o600)
            stream.write(raw)
        os.replace(temporary, path)
    finally:
        if temporary.exists():
            temporary.unlink()


def prepare_cache():
    """Fetch one fixed regional image; a valid old cache survives failures."""
    global _last_attempt, _error
    with _prepare_lock:
        created_image = None
        with _lock:
            _last_attempt = time.time()
        try:
            if not _safe_cache():
                raise ValueError('Unsafe cache directory')
            CACHE.mkdir(mode=0o700, parents=True, exist_ok=True)
            selected, raw = None, None
            for key, provider in PROVIDERS.items():
                try:
                    candidate = _download(request_url(provider))
                    if jpeg_dimensions(candidate) != IMAGE_SIZE:
                        raise ValueError('Unexpected image dimensions')
                    selected, raw = key, candidate
                    break
                except Exception:
                    continue
            if raw is None:
                raise ValueError('No regional imagery available')
            digest = hashlib.sha256(raw).hexdigest()
            filename = 'regional-' + digest[:16] + '.jpg'
            if not (CACHE / filename).exists():
                created_image = CACHE / filename
            _atomic_write(CACHE / filename, raw)
            data = dict(schemaVersion=1, provider=selected, filename=filename, sha256=digest, bytes=len(raw),
                        width=IMAGE_SIZE[0], height=IMAGE_SIZE[1], _extent=region_extent(),
                        preparedAt=datetime.now(timezone.utc).isoformat(), _requestUrl=request_url(PROVIDERS[selected]))
            previous = CACHE / 'manifest.json'
            if previous.is_file() and not previous.is_symlink() and previous.stat().st_size <= 32768:
                _atomic_write(CACHE / 'previous-manifest.json', previous.read_bytes())
            _atomic_write(previous, (json.dumps(data, indent=2) + '\n').encode('utf-8'))
            older = sorted((p for p in CACHE.glob('regional-*.jpg') if p.name != filename and not p.is_symlink()), key=lambda p: p.stat().st_mtime, reverse=True)
            for path in older[1:]:
                if re.fullmatch(r'regional-[a-f0-9]{16}\.jpg', path.name):
                    path.unlink()
            with _lock:
                _error = None
            return True
        except Exception:
            if created_image is not None:
                committed = _manifest()
                if not committed or committed['filename'] != created_image.name:
                    try:
                        if created_image.is_file() and not created_image.is_symlink():
                            created_image.unlink()
                    except OSError:
                        pass
            with _lock:
                _error = 'Regional imagery is temporarily unavailable.'
            return False


def build_imagery():
    global _worker
    data = _manifest()
    with _lock:
        if data is None and time.time() - _last_attempt > RETRY_SECONDS and not (_worker and _worker.is_alive()):
            _worker = threading.Thread(target=prepare_cache, name='regional-imagery', daemon=True)
            _worker.start()
        loading, error = bool(_worker and _worker.is_alive()), _error
    provider = PROVIDERS[data['provider']] if data else next(iter(PROVIDERS.values()))
    result = {key: provider[key] for key in ('source', 'sourceUrl', 'credit', 'license', 'licenseUrl', 'termsUrl', 'imageryYear')}
    result.update(status='current' if data else 'loading' if loading else 'unavailable', isLive=False,
                  projection='local-web-mercator-nm', captureDate=None, variants={})
    if data:
        try:
            latitude, longitude = _home()
            bounds = relative_bounds(data['_extent'], latitude, longitude)
            if not (bounds['west'] <= -90 and bounds['east'] >= 90 and bounds['south'] <= -30 and bounds['north'] >= 30):
                raise ValueError('Observer outside supported region')
            image = {key: data[key] for key in ('width', 'height', 'bytes', 'sha256')}
            image.update(bounds=bounds, url='/api/map/imagery/regional?v=' + data['sha256'][:12])
            result.update(preparedAt=data['preparedAt'], variants=dict(regional=image))
        except (OSError, ValueError, TypeError, KeyError, OverflowError):
            result.update(status='unavailable', error='Regional imagery requires a valid supported observer location.')
    elif error:
        result['error'] = error
    return result


def get_imagery_path(name):
    if name != 'regional':
        return None
    data = _manifest()
    return CACHE / data['filename'] if data else None


get_image_path = get_imagery_path


if __name__ == '__main__':
    print('Regional imagery ready.' if prepare_cache() else 'Regional imagery unavailable.')
