"""Local Sky Deck companion. Serves only outputs/living-room-lab on loopback.

Run with Python from the project's virtual environment. Port defaults to 8765.
Location is read privately from SKY_DECK_STATE_DIR/home-location.json. Source requests
use rounded coordinates; dashboard responses omit geographic home/aircraft coordinates,
addresses, ownership records, and coordinate-bearing upstream URLs.
"""
from __future__ import annotations

import copy
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
import json
import math
import os
import re
from pathlib import Path
import threading
import time
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
import urllib.error
import urllib.parse
import urllib.request

from regional_map import ObservedTrails, RegionalMap, normalized_angle
from spotting import (METAR_URL, METAR_LEGACY_URL, needs_weather, normalize_metar, select_spotting, select_regional_traffic)
from tv_preferences import read_tv_preferences

MODULE_DIR = Path(__file__).resolve().parent
PROJECT = MODULE_DIR.parents[2]
STATE = Path(os.environ.get('SKY_DECK_STATE_DIR', str(PROJECT / 'work' / 'living-room-lab'))).expanduser().resolve()
STATIC = Path(os.environ.get('SKY_DECK_STATIC_DIR', str(MODULE_DIR.parent))).expanduser().resolve()
HOME_FILE = STATE / 'home-location.json'
PROFILE_FILE = STATIC / 'assets' / 'aircraft-profiles.json'
USER_AGENT = 'FamilySkyDeckLocalCompanion/1.0 (private household prototype)'
AIR_SOURCE_URL = 'https://adsb.fi/'
WEATHER_SOURCE_URL = 'https://www.weather.gov/documentation/services-web-api'
SKY_SOURCE_URL = 'https://rhodesmill.org/skyfield/'
ROOM_HEADING_DEGREES = 0.0
PROCESS_STARTED_MONOTONIC = time.monotonic()
METRES_PER_FOOT = 0.3048
METRES_PER_MILE = 1609.344
KNOTS_TO_MPH = 1.150779448



def merge_map_imagery(neighborhood, regional):
    """Preserve each raster's own attribution while offering both map scales."""
    fields = ('source', 'sourceUrl', 'credit', 'license', 'licenseUrl', 'termsUrl',
              'imageryYear', 'isLive', 'captureDate', 'preparedAt', 'projection')
    variants = {}
    for info in (neighborhood, regional):
        for name, variant in info.get('variants', {}).items():
            variants[name] = {**{key: info[key] for key in fields if key in info}, **variant}
    preferred = regional if 'regional' in variants else neighborhood
    return {**preferred, 'variants': variants}



def flight_lookup_request(query, authorized=False):
    """Only the local app may request paid work, for its visible flight."""
    if not authorized:
        return []
    values = urllib.parse.parse_qs(query, keep_blank_values=True)
    if values.get('flightView') != ['aircraft']:
        return []
    focus = values.get('focus', [])
    if not focus:
        return 'auto'
    if len(focus) == 1 and re.fullmatch(r'[0-9a-fA-F]{6}', focus[0]):
        return [focus[0].lower()]
    return []


def utc_iso(timestamp=None):
    instant = datetime.now(timezone.utc) if timestamp is None else datetime.fromtimestamp(timestamp, timezone.utc)
    return instant.isoformat(timespec='milliseconds').replace('+00:00', 'Z')


def parse_timestamp(value):
    if not value:
        return None
    try:
        instant = datetime.fromisoformat(str(value).replace('Z', '+00:00'))
        return instant.replace(tzinfo=timezone.utc).timestamp() if instant.tzinfo is None else instant.timestamp()
    except (TypeError, ValueError, OverflowError):
        return None


def finite_number(value):
    if isinstance(value, bool):
        return None
    try:
        number = float(value)
        return number if math.isfinite(number) else None
    except (TypeError, ValueError, OverflowError):
        return None


def safe_error(exc):
    # Never return exception text: HTTP/network exceptions may contain the home
    # coordinates from an upstream URL.
    if isinstance(exc, urllib.error.HTTPError):
        return 'Source returned HTTP {}'.format(exc.code)
    if isinstance(exc, (OSError, TimeoutError)):
        return 'Source request failed or timed out'
    return 'Source data unavailable ({})'.format(type(exc).__name__)


def request_json(url, allowed_hosts, timeout=8):
    parsed = urllib.parse.urlsplit(url)
    if parsed.scheme != 'https' or parsed.hostname not in allowed_hosts:
        raise ValueError('Unexpected upstream endpoint')
    request = urllib.request.Request(url, headers={
        'User-Agent': USER_AGENT,
        'Accept': 'application/geo+json, application/json',
    })
    with urllib.request.urlopen(request, timeout=timeout) as response:
        body = response.read(8 * 1024 * 1024 + 1)
    if len(body) > 8 * 1024 * 1024:
        raise ValueError('Source response too large')
    return json.loads(body)


class SourceCache:
    """Independent per-key locks prevent duplicate requests and cache stampedes.

    Failed refreshes retain the last successful value and its actual retrieval
    time. A short failure cooldown prevents failed requests from hammering a
    source. Values are copied before returning to prevent cross-request edits.
    """
    def __init__(self):
        self._entries = {}
        self._guard = threading.Lock()

    def get(self, key, ttl, loader, retry_after=60):
        with self._guard:
            entry = self._entries.setdefault(key, {
                'lock': threading.Lock(), 'value': None, 'fetched': None,
                'fetched_mono': None, 'attempted': None, 'attempted_mono': None,
                'error': None,
            })
        with entry['lock']:
            now_mono = time.monotonic()
            fresh = entry['fetched_mono'] is not None and now_mono - entry['fetched_mono'] < ttl
            backoff = (entry['error'] is not None and entry['attempted_mono'] is not None
                       and now_mono - entry['attempted_mono'] < retry_after)
            cache_hit = fresh or backoff
            if not cache_hit:
                entry['attempted'] = time.time()
                entry['attempted_mono'] = now_mono
                try:
                    value = loader()
                    if value is None:
                        raise ValueError('Empty source response')
                    entry.update(value=value, fetched=time.time(),
                                 fetched_mono=time.monotonic(), error=None)
                except Exception as exc:
                    entry['error'] = safe_error(exc)
            now = time.time()
            status = 'unavailable' if entry['value'] is None else ('stale' if entry['error'] else 'current')
            meta = dict(status=status, fetchedAt=utc_iso(entry['fetched']) if entry['fetched'] is not None else None,
                        attemptedAt=utc_iso(entry['attempted']) if entry['attempted'] is not None else None,
                        cacheAgeSeconds=round(max(0, now - entry['fetched']), 3) if entry['fetched'] is not None else None,
                        cacheHit=bool(cache_hit), cacheTtlSeconds=ttl, error=entry['error'])
            return copy.deepcopy(entry['value']), meta


def ecef(latitude, longitude, height_m):
    """WGS84 geodetic coordinate to Earth-centred Earth-fixed metres."""
    latitude, longitude = math.radians(latitude), math.radians(longitude)
    a, eccentricity_squared = 6378137.0, 6.69437999014e-3
    normal = a / math.sqrt(1 - eccentricity_squared * math.sin(latitude) ** 2)
    return ((normal + height_m) * math.cos(latitude) * math.cos(longitude),
            (normal + height_m) * math.cos(latitude) * math.sin(longitude),
            (normal * (1 - eccentricity_squared) + height_m) * math.sin(latitude))


def look_direction(home_latitude, home_longitude, latitude, longitude, height_m):
    """Approximate topocentric true-north bearing/elevation; observer at 0 m."""
    origin, target = ecef(home_latitude, home_longitude, 0.0), ecef(latitude, longitude, height_m)
    dx, dy, dz = [b - a for a, b in zip(origin, target)]
    lat, lon = math.radians(home_latitude), math.radians(home_longitude)
    east = -math.sin(lon) * dx + math.cos(lon) * dy
    north = -math.sin(lat) * math.cos(lon) * dx - math.sin(lat) * math.sin(lon) * dy + math.cos(lat) * dz
    up = math.cos(lat) * math.cos(lon) * dx + math.cos(lat) * math.sin(lon) * dy + math.sin(lat) * dz
    horizontal = math.hypot(east, north)
    azimuth = math.degrees(math.atan2(east, north)) % 360
    elevation = math.degrees(math.atan2(up, horizontal))
    dlat, dlon = math.radians(latitude - home_latitude), math.radians(longitude - home_longitude)
    haversine = math.sin(dlat / 2) ** 2 + math.cos(lat) * math.cos(math.radians(latitude)) * math.sin(dlon / 2) ** 2
    ground_m = 2 * 6371008.8 * math.asin(math.sqrt(min(1.0, max(0.0, haversine))))
    return azimuth, elevation, ground_m / METRES_PER_MILE


def room_direction(azimuth, elevation, heading=ROOM_HEADING_DEGREES):
    if elevation >= 80:
        return 'overhead'
    directions = ('front', 'front-right', 'right', 'rear-right', 'behind', 'rear-left', 'left', 'front-left')
    return directions[int((((azimuth - heading) % 360) + 22.5) // 45) % 8]


def compass_direction(degrees):
    labels = ('N', 'NNE', 'NE', 'ENE', 'E', 'ESE', 'SE', 'SSE', 'S', 'SSW', 'SW', 'WSW', 'W', 'WNW', 'NW', 'NNW')
    return labels[int(((degrees % 360) + 11.25) // 22.5) % 16]


def temperature_f(period):
    value = period.get('temperature')
    unit = period.get('temperatureUnit', 'F')
    if isinstance(value, dict):
        unit, value = value.get('unitCode', ''), value.get('value')
    value = finite_number(value)
    if value is None:
        return None
    if unit in ('C', 'wmoUnit:degC'):
        value = value * 9 / 5 + 32
    elif unit not in ('F', 'wmoUnit:degF'):
        return None
    return round(value, 1)


def wind_speed(period):
    value = period.get('windSpeed')
    if isinstance(value, str):
        return value
    if isinstance(value, dict):
        number, unit = finite_number(value.get('value')), value.get('unitCode')
        multipliers = {'wmoUnit:km_h-1': 0.621371192, 'wmoUnit:kt': KNOTS_TO_MPH,
                       'wmoUnit:m_s-1': 2.236936292, 'wmoUnit:mi_h-1': 1}
        if number is not None and unit in multipliers:
            return '{:g} mph'.format(round(number * multipliers[unit], 1))
    return None


def normalize_hour(period):
    probability = period.get('probabilityOfPrecipitation')
    if isinstance(probability, dict):
        probability = probability.get('value')
    probability = finite_number(probability)
    if probability is not None and not 0 <= probability <= 100:
        probability = None
    direction = period.get('windDirection')
    if isinstance(direction, (int, float)):
        direction = compass_direction(direction)
    return dict(temperature=temperature_f(period), temperatureUnit='F', shortForecast=period.get('shortForecast'),
                windSpeed=wind_speed(period), windDirection=direction, precipProbability=probability,
                validAt=period.get('startTime'), startTime=period.get('startTime'), endTime=period.get('endTime'),
                isDaytime=period.get('isDaytime'), isForecast=True)


class DashboardService:
    def __init__(self, home_file=HOME_FILE, profile_file=PROFILE_FILE, map_file=None, nasa_provider=None, imagery_provider=None, cloud_provider=None, metadata_provider=None, flight_provider=None, cloud_overlay_provider=None):
        home = json.loads(Path(home_file).read_text(encoding='utf-8'))
        self.latitude, self.longitude = finite_number(home.get('latitude')), finite_number(home.get('longitude'))
        if self.latitude is None or self.longitude is None or not (-90 <= self.latitude <= 90 and -180 <= self.longitude <= 180):
            raise ValueError('Private location configuration is invalid')
        self.profiles = json.loads(Path(profile_file).read_text(encoding='utf-8'))
        self.cache = SourceCache()
        default_map = STATIC / 'assets' / 'region-basemap.geojson'
        if not default_map.exists():
            default_map = STATE / 'map-cache' / 'south-florida-basemap.geojson'
        map_file = map_file or os.environ.get('SKY_DECK_MAP_FILE', str(default_map))
        self.regional_map = RegionalMap(self.latitude, self.longitude, map_file,
                                       bounds={'west': -3.0, 'east': 3.0, 'south': -3.0, 'north': 3.0})
        self.trails = ObservedTrails(retention_seconds=60, max_points=8, max_aircraft=256)
        self._metar_endpoint = METAR_URL
        self.nasa_provider = nasa_provider
        self.imagery_provider = imagery_provider
        self.cloud_provider = cloud_provider
        # Opt in only at the real entrypoint; offline fixtures never fetch NOAA.
        self.cloud_overlay_provider = cloud_overlay_provider
        self.metadata_provider = metadata_provider
        # Paid data is opt-in at the real server entrypoint, never a test default.
        self.flight_provider = flight_provider
        self._health_source_status = {}
        self.pool = ThreadPoolExecutor(max_workers=6, thread_name_prefix='sky-deck-source')

    def weather(self):
        def load_hourly():
            point_url = 'https://api.weather.gov/points/{:.4f},{:.4f}'.format(self.latitude, self.longitude)
            point, point_status = self.cache.get('nws-point', 86400,
                lambda: request_json(point_url, {'api.weather.gov'}))
            if not point or point_status['status'] == 'unavailable':
                raise ValueError('NWS point discovery unavailable')
            hourly_url = point.get('properties', {}).get('forecastHourly')
            if not hourly_url:
                raise ValueError('NWS hourly endpoint unavailable')
            data = request_json(hourly_url, {'api.weather.gov'})
            if not isinstance(data.get('properties', {}).get('periods'), list):
                raise ValueError('NWS hourly periods unavailable')
            return data

        payload, status = self.cache.get('nws-hourly', 900, load_hourly)
        now = time.time()
        properties = (payload or {}).get('properties', {})
        valid_periods = []
        for period in properties.get('periods', []):
            start, end = parse_timestamp(period.get('startTime')), parse_timestamp(period.get('endTime'))
            if start is not None and end is not None and end > now:
                valid_periods.append((start, period))
        hours = [normalize_hour(period) for start, period in sorted(valid_periods, key=lambda row: row[0])[:12]]
        issued = properties.get('updateTime') or properties.get('generatedAt')
        issued_timestamp = parse_timestamp(issued)
        if not hours:
            status['status'] = 'unavailable'
            status['error'] = status['error'] or 'No unexpired hourly forecast periods'
        elif (parse_timestamp(hours[0]['startTime']) or now) > now + 3600:
            status['status'] = 'stale'
            status['warning'] = 'Hourly forecast does not cover the current hour'
        status.update(source='National Weather Service', sourceUrl=WEATHER_SOURCE_URL,
                      forecastIssuedAt=issued,
                      forecastAgeSeconds=round(max(0, now - issued_timestamp), 3) if issued_timestamp is not None else None,
                      isForecast=True)
        weather = dict(hours[0]) if hours else normalize_hour({})
        weather.update(hours=hours, forecastIssuedAt=issued, fetchedAt=status['fetchedAt'],
                       source='National Weather Service hourly forecast', sourceUrl=WEATHER_SOURCE_URL,
                       status=status['status'], isForecast=True,
                       precisionNote='Hourly forecast for the NWS grid near home, not a roof observation or an exact rain-arrival estimate.')
        return weather, status

    def aircraft(self):
        url = 'https://opendata.adsb.fi/api/v3/lat/{:.4f}/lon/{:.4f}/dist/25'.format(self.latitude, self.longitude)
        def load_aircraft():
            data = request_json(url, {'opendata.adsb.fi'})
            if not isinstance(data.get('ac'), list) or finite_number(data.get('now')) is None:
                raise ValueError('Aircraft response missing source time or records')
            return data
        payload, status = self.cache.get('adsb-fi', 15, load_aircraft, retry_after=15)
        now = time.time()
        self.trails.prune(now)
        rows, expired = [], 0
        source_time = finite_number((payload or {}).get('now'))
        if source_time is not None and source_time > 100000000000:
            source_time /= 1000.0
        if source_time is not None and source_time > now + 5:
            status.update(status='unavailable', error='Aircraft source clock is ahead of the local clock')
            source_time = None
        for record in (payload or {}).get('ac', []) if source_time is not None else []:
            if record.get('alt_baro') == 'ground' or record.get('alt_geom') == 'ground':
                continue
            lat, lon, seen_pos = (finite_number(record.get(key)) for key in ('lat', 'lon', 'seen_pos'))
            if lat is None or lon is None or seen_pos is None or seen_pos < 0 or not (-90 <= lat <= 90 and -180 <= lon <= 180):
                continue
            age = max(0.0, now - source_time) + seen_pos
            if age > 60:
                expired += 1
                continue
            altitude = finite_number(record.get('alt_geom'))
            reported_baro = finite_number(record.get('alt_baro'))
            altitude_field = 'alt_geom'
            if altitude is None:
                altitude, altitude_field = finite_number(record.get('alt_baro')), 'alt_baro'
            altitude_known = altitude is not None
            if not altitude_known:
                altitude_field = 'unavailable'
            azimuth, elevation, distance = look_direction(self.latitude, self.longitude, lat, lon, (altitude or 0) * METRES_PER_FOOT)
            if distance > 25 * 1.150779448:
                continue
            code = str(record.get('t') or '').strip().upper()
            profile = copy.deepcopy(self.profiles.get(code, {}))
            hex_code = str(record.get('hex') or '').strip()
            callsign = str(record.get('flight') or '').strip() or None
            east_nm, north_nm = self.regional_map.projection.project(lat, lon)
            raster_east, raster_north = self.regional_map.projection.raster_project(lat, lon)
            observed_timestamp = source_time - seen_pos
            observed_at = utc_iso(observed_timestamp)
            trail_key = hex_code.lower() if len(hex_code) == 6 and all(c in '0123456789abcdef' for c in hex_code.lower()) else None
            trail = self.trails.add(trail_key, east_nm, north_nm, observed_at, observed_timestamp, now)
            aircraft = dict(profile)
            if not profile:
                aircraft.update(name=str(record.get('desc') or code or 'Aircraft type unavailable'),
                    typeName=str(record.get('desc') or code or 'Aircraft type unavailable'),
                    image='assets/earth-milky-way.jpg', imageCredit='NASA',
                    imageSourceUrl='https://www.nasa.gov/image-article/milky-way-pictured-above-earths-atmospheric-glow/',
                    photoKind='Reference atmosphere', facts=[], rangeNm=None, rangeKm=None,
                    imageNote='Historical NASA atmosphere background, not a photograph of this aircraft.')
            else:
                aircraft['imageNote'] = 'Representative type photograph, not this exact airframe.'
            speed = finite_number(record.get('gs'))
            registration = str(record.get('r') or '').strip().upper()
            if not 2 <= len(registration) <= 15 or any(c not in 'ABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789-' for c in registration):
                registration = None
            aircraft.update(id=hex_code or callsign or 'unidentified', hex=hex_code or None,
                callsign=callsign, registration=registration,
                icaoType=code or None, type='aircraft', title=aircraft['name'],
                azimuth=round(azimuth, 2), elevation=round(elevation, 2) if altitude_known else None, direction=compass_direction(azimuth),
                roomDirection=room_direction(azimuth, elevation) if altitude_known else None, roomRelativeAzimuth=round((azimuth - ROOM_HEADING_DEGREES) % 360, 2),
                distanceMi=round(distance, 2), groundDistanceNm=round(distance / 1.150779448, 6), altitudeFt=round(altitude) if altitude_known else None, altitudeSource=altitude_field,
                airborneStatus='not-ground-reported' if not altitude_known else 'airborne',
                altitudeBaroFt=round(reported_baro) if reported_baro is not None else None,
                speedMph=round(speed * KNOTS_TO_MPH, 1) if speed is not None else None,
                speedKind='Observed groundspeed', seenSeconds=round(age, 2),
                observedAt=observed_at, fetchedAt=status['fetchedAt'], sourceTime=utc_iso(source_time),
                eastNm=round(east_nm, 4), northNm=round(north_nm, 4),
                rasterEastNm=round(raster_east, 4), rasterNorthNm=round(raster_north, 4),
                trackDeg=normalized_angle(record.get('track')), headingDeg=normalized_angle(record.get('true_heading')),
                motionSourceTime=utc_iso(source_time),
                motionTimestampKind='Feed snapshot time; individual speed, track and heading timestamps are not supplied.',
                recentTrail=trail, trailKind='Observed position samples only; no projected route or future path.',
                status='current' if age <= 30 else 'delayed', positionKind='Reported ADS-B position',
                route={'origin': None, 'destination': None, 'verified': False},
                source='adsb.fi', sourceUrl=AIR_SOURCE_URL,
                guidanceApproximate=True, observerHeightM=0,
                guidanceNote='Approximate WGS84/ECEF/ENU direction; observer height assumed 0 m. Aircraft altitude reference and terrain introduce additional error.')
            rows.append(aircraft)
        rows.sort(key=lambda row: (row['distanceMi'], row['id']))
        if source_time is not None and now - source_time > 30:
            status['status'] = 'stale'
        status.update(source='adsb.fi', sourceUrl=AIR_SOURCE_URL,
                      sourceTime=utc_iso(source_time) if source_time is not None else None,
                      sourceAgeSeconds=round(max(0, now - source_time), 3) if source_time is not None else None,
                      radiusNm=25, retainedCount=len(rows), expiredPositionCount=expired,
                      currentThroughSeconds=30, delayedThroughSeconds=60,
                      guidanceNote='Positions older than 60 seconds are removed, including after a failed refresh.')
        return rows, status

    def spotting_weather(self):
        def load():
            endpoint = self._metar_endpoint
            try:
                reports = request_json(endpoint, {'aviationweather.gov'}, timeout=4)
            except urllib.error.HTTPError as exc:
                if endpoint != METAR_URL or exc.code not in (404, 405):
                    raise
                endpoint = METAR_LEGACY_URL
                reports = request_json(endpoint, {'aviationweather.gov'}, timeout=4)
                self._metar_endpoint = endpoint
            if not isinstance(reports, list):
                raise ValueError('METAR response is not a report list')
            return {'reports': reports, 'endpoint': endpoint}
        payload, status = self.cache.get('awc-kbct', 300, load, retry_after=60)
        payload = payload or {}
        reports = payload.get('reports', [])
        matching = [r for r in reports if isinstance(r, dict) and r.get('icaoId') == 'KBCT']
        station_distance = None
        if matching:
            lat, lon = finite_number(matching[0].get('lat')), finite_number(matching[0].get('lon'))
            if lat is not None and lon is not None:
                east, north = self.regional_map.projection.project(lat, lon)
                station_distance = math.hypot(east, north)
        observation = normalize_metar(reports, time.time(), status.get('fetchedAt'), station_distance,
                                      payload.get('endpoint', self._metar_endpoint))
        status.update(source=observation['source'], sourceUrl=observation['sourceUrl'],
                      observedAt=observation['observedAt'], observationAgeSeconds=observation['ageSeconds'],
                      observationUsable=observation['usable'])
        return observation, status

    def sky(self):
        def calculate():
            from sky_engine import build_sky
            return build_sky()
        sky, status = self.cache.get('sky', 60, calculate)
        if sky is None:
            sky = {'moon': None, 'planets': [], 'passes': [], 'generatedAt': None,
                   'source': 'Skyfield / JPL DE421 / CelesTrak', 'status': 'unavailable'}
        status.update(source=sky.get('source', 'Skyfield / JPL DE421 / CelesTrak'), sourceUrl=SKY_SOURCE_URL,
                      calculatedAt=sky.get('generatedAt'), sourceEpoch=sky.get('sourceEpoch'))
        sky.update(status=status['status'], fetchedAt=status['fetchedAt'])
        return sky, status

    def dashboard(self, flight_lookup_ids=None):
        futures = {name: self.pool.submit(method) for name, method in
                   [('weather', self.weather), ('aircraft', self.aircraft), ('sky', self.sky)]}
        values, statuses = {}, {}
        for name, future in futures.items():
            try:
                values[name], statuses[name] = future.result()
            except Exception as exc:
                values[name] = [] if name == 'aircraft' else {}
                statuses[name] = dict(status='unavailable', fetchedAt=None, error=safe_error(exc))
        # Discovery returns its last-good local queue immediately. Network and
        # image downloads run in its own background worker, outside this request.
        try:
            if self.nasa_provider is None:
                from nasa_discovery import build_nasa
                nasa = build_nasa()
            else:
                nasa = self.nasa_provider()
            statuses['nasa'] = dict(status=nasa.get('status', 'unavailable'),
                                   source=nasa.get('source'), sourceUrl=nasa.get('sourceUrl'),
                                   fetchedAt=nasa.get('refreshedAt'),
                                   nextRefreshAt=nasa.get('nextRefreshAt'),
                                   refreshing=nasa.get('refreshing', False))
        except Exception as exc:
            nasa = dict(status='unavailable', stories=[])
            statuses['nasa'] = dict(status='unavailable', error=safe_error(exc), fetchedAt=None)
        # Hourly cloud images return a cached frame without network waits.
        try:
            if self.cloud_provider is None:
                from cloud_imagery import build_clouds
                clouds = build_clouds()
            else:
                clouds = self.cloud_provider()
            statuses['clouds'] = dict(status=clouds.get('status', 'unavailable'),
                                     source=clouds.get('source'), sourceUrl=clouds.get('sourceUrl'),
                                     fetchedAt=clouds.get('fetchedAt'), observedAt=clouds.get('observedAt'),
                                     nextRefreshAt=clouds.get('nextRefreshAt'),
                                     computedAgeSeconds=clouds.get('computedAgeSeconds'),
                                     refreshing=clouds.get('refreshing', False))
        except Exception as exc:
            clouds = dict(status='unavailable', isLive=False)
            statuses['clouds'] = dict(status='unavailable', error=safe_error(exc), fetchedAt=None)
        map_data = self.regional_map.build()
        # All three sources run concurrently. Recheck aircraft ages after the
        # slowest source finishes rather than returning an early worker's ages.
        now = time.time()
        aircraft = []
        additionally_expired = 0
        for row in values['aircraft']:
            observed = parse_timestamp(row.get('observedAt'))
            age = max(0.0, now - observed) if observed is not None else 61.0
            if age > 60:
                additionally_expired += 1
                continue
            row.update(seenSeconds=round(age, 2), status='current' if age <= 30 else 'delayed')
            row['recentTrail'] = [point for point in row.get('recentTrail', [])
                                  if (parse_timestamp(point.get('observedAt')) is not None
                                      and now - 60 <= parse_timestamp(point['observedAt']) <= now + 5)]
            aircraft.append(row)
        values['aircraft'] = aircraft
        observation = {'status': 'not-requested', 'usable': False, 'station': 'KBCT'}
        if needs_weather(aircraft):
            try:
                observation, statuses['spottingWeather'] = self.spotting_weather()
            except Exception as exc:
                observation = {'status': 'unavailable', 'usable': False, 'station': 'KBCT'}
                statuses['spottingWeather'] = dict(status='unavailable', fetchedAt=None, error=safe_error(exc))
        # A source request can consume a few seconds. Re-age the shortlist so it
        # cannot turn a delayed report into an apparent current viewing target.
        now = time.time()
        for row in aircraft:
            observed = parse_timestamp(row.get('observedAt'))
            row['seenSeconds'] = round(max(0, now - observed), 2) if observed is not None else 61
            row['status'] = 'current' if row['seenSeconds'] <= 30 else 'delayed'
            row['recentTrail'] = [point for point in row.get('recentTrail', [])
                                  if (parse_timestamp(point.get('observedAt')) is not None
                                      and now - 60 <= parse_timestamp(point['observedAt']) <= now + 5)]
        additionally_expired += sum(row['seenSeconds'] > 60 for row in aircraft)
        values['aircraft'] = [row for row in aircraft if row['seenSeconds'] <= 60]
        map_data.update(view='regional-traffic', imageryProjection='local-web-mercator-nm',
                        spotting=select_spotting(values['aircraft'], observation, values['sky'], statuses['aircraft']),
                        traffic=select_regional_traffic(values['aircraft'], statuses['aircraft']))
        # Optional registry/callsign context never blocks or changes ADS-B age.
        try:
            if self.metadata_provider is None:
                from aircraft_metadata import enrich_aircraft
                provider = enrich_aircraft
            else:
                provider = self.metadata_provider
            values['aircraft'], statuses['aircraftMetadata'] = provider(values['aircraft'], map_data['traffic']['tourIds'])
        except Exception as exc:
            statuses['aircraftMetadata'] = dict(status='unavailable', fetchedAt=None, error=safe_error(exc))
        # Dated trip matching is separate from both ADS-B positions and callsign references.
        # Provider errors never alter the aircraft position cache or observation ages.
        try:
            if self.flight_provider is None:
                statuses['flightData'] = dict(status='unavailable', configured=False,
                    source='AeroDataBox', sourceUrl='https://aerodatabox.com/docs',
                    fetchedAt=None, reason='not-configured')
            else:
                selected = map_data['traffic']['tourIds']
                lookups = flight_lookup_ids
                if lookups == 'auto':
                    # Automatic requests use the default sky-view threshold. Explicit
                    # UI focus has already used the user's chosen threshold.
                    candidates = [row for row in values['aircraft'] if row['id'] in selected
                                  and finite_number(row.get('elevation')) is not None
                                  and 10 <= finite_number(row.get('elevation')) <= 90]
                    candidates.sort(key=lambda row: (not re.fullmatch(r'[A-Z]{3}[0-9][A-Z0-9]{0,5}', str(row.get('callsign') or '').strip()), selected.index(row['id'])))
                    lookups = [candidates[0]['id']] if candidates else []
                args = (copy.deepcopy(values['aircraft']), selected)
                values['aircraft'], statuses['flightData'] = self.flight_provider(
                    *args, **({'lookup_ids': lookups} if lookups is not None else {}))
        except Exception as exc:
            statuses['flightData'] = dict(status='unavailable', source='AeroDataBox',
                sourceUrl='https://aerodatabox.com/docs', fetchedAt=None, error=safe_error(exc))
        try:
            if self.imagery_provider is None:
                from neighborhood_imagery import build_imagery as neighborhood_imagery
                from regional_imagery import build_imagery as regional_imagery
                imagery = merge_map_imagery(neighborhood_imagery(), regional_imagery())
            else:
                imagery = self.imagery_provider()
            map_data['imagery'] = imagery
            statuses['imagery'] = dict(status=imagery.get('status', 'unavailable'),
                                      source=imagery.get('source'), sourceUrl=imagery.get('sourceUrl'),
                                      fetchedAt=imagery.get('preparedAt'))
        except Exception as exc:
            map_data['imagery'] = dict(status='unavailable', variants={})
            statuses['imagery'] = dict(status='unavailable', fetchedAt=None, error=safe_error(exc))
        try:
            overlay = (self.cloud_overlay_provider() if self.cloud_overlay_provider is not None
                       else dict(status='not-configured', nearRealTime=False))
            if not isinstance(overlay, dict):
                raise ValueError('Invalid cloud overlay snapshot')
            map_data['cloudOverlay'] = overlay
            statuses['cloudOverlay'] = dict(status=overlay.get('status', 'unavailable'),
                source=overlay.get('source'), sourceUrl=overlay.get('sourceUrl'),
                observedAt=overlay.get('observedAt'), fetchedAt=overlay.get('fetchedAt'))
        except Exception as exc:
            map_data['cloudOverlay'] = dict(status='unavailable', nearRealTime=False)
            statuses['cloudOverlay'] = dict(status='unavailable', fetchedAt=None, error=safe_error(exc))
        air_status = statuses['aircraft']
        air_status['retainedCount'] = len(values['aircraft'])
        air_status['expiredPositionCount'] = air_status.get('expiredPositionCount', 0) + additionally_expired
        source_time = parse_timestamp(air_status.get('sourceTime'))
        if source_time is not None:
            air_status['sourceAgeSeconds'] = round(max(0, now - source_time), 3)
            if now - source_time > 30:
                air_status['status'] = 'stale'
        for status in statuses.values():
            fetched = parse_timestamp(status.get('fetchedAt'))
            if fetched is not None:
                status['cacheAgeSeconds'] = round(max(0, now - fetched), 3)
        self._health_source_status = {name: {key: value for key, value in status.items()
                                            if key in ('status', 'fetchedAt', 'observedAt', 'sourceTime')}
                                      for name, status in statuses.items()}
        return dict(generatedAt=utc_iso(), location='Boca Raton home', timeZone='America/New_York',
                    roomHeadingDegrees=ROOM_HEADING_DEGREES, weather=values['weather'], aircraft=values['aircraft'],
                    sky=values['sky'], sourceStatus=statuses, map=map_data, nasa=nasa, clouds=clouds,
                    tvPreferences=read_tv_preferences(STATE))


def health_payload(server):
    """Process health only; cached source summaries never invoke providers."""
    now = time.time()
    service = getattr(server, 'dashboard_service', None)
    cached = getattr(service, '_health_source_status', {})
    sources = {}
    for name in ('weather', 'aircraft', 'sky', 'nasa', 'imagery', 'spottingWeather', 'clouds', 'cloudOverlay', 'aircraftMetadata', 'flightData'):
        value = cached.get(name)
        if not isinstance(value, dict):
            continue
        state = value.get('status')
        entry = {'status': state if state in ('current', 'stale', 'unavailable', 'loading', 'delayed', 'not-configured', 'unconfirmed', 'paused', 'limited') else 'unknown'}
        fetched = parse_timestamp(value.get('fetchedAt'))
        if fetched is not None:
            entry['fetchedAt'] = value['fetchedAt']
            entry['cacheAgeSeconds'] = round(max(0, now-fetched), 3)
        observed = parse_timestamp(value.get('observedAt') or value.get('sourceTime'))
        if observed is not None:
            entry['sourceAgeSeconds'] = round(max(0, now-observed), 3)
        sources[name] = entry
    started = getattr(server, 'started_monotonic', PROCESS_STARTED_MONOTONIC)
    return dict(service='sky-deck', status='ok',
                version=os.environ.get('SKY_DECK_RELEASE_VERSION', 'development')[:128],
                uptimeSeconds=round(max(0, time.monotonic()-started), 3),
                generatedAt=utc_iso(), bind='127.0.0.1', sources=sources)


class SkyDeckHandler(SimpleHTTPRequestHandler):
    server_version = 'SkyDeckLocal/1.0'

    def __init__(self, *args, **kwargs):
        super().__init__(*args, directory=str(STATIC), **kwargs)

    def log_message(self, format, *args):
        # Deliberately omit request URLs and query strings from logs.
        print('{} {}'.format(self.log_date_time_string(), args[1] if len(args) > 1 else 'request'), flush=True)

    def end_headers(self):
        path = urllib.parse.urlsplit(self.path).path
        if not path.startswith('/api/') and (path in ('', '/') or Path(path).suffix.lower() in ('.html', '.js', '.mjs', '.css', '.json')):
            self.send_header('Cache-Control', 'no-cache')
        super().end_headers()

    def send_json(self, value, status=200):
        body = json.dumps(value, ensure_ascii=False, allow_nan=False).encode('utf-8')
        self.send_response(status)
        self.send_header('Content-Type', 'application/json; charset=utf-8')
        self.send_header('Content-Length', str(len(body)))
        self.send_header('Cache-Control', 'no-store')
        self.send_header('X-Content-Type-Options', 'nosniff')
        self.end_headers()
        self.wfile.write(body)

    def send_head(self):
        # Source control and device secrets must never become browser assets.
        path = urllib.parse.unquote(urllib.parse.urlsplit(self.path).path)
        if any(part.startswith('.') for part in path.split('/') if part):
            self.send_error(404)
            return None
        target = Path(self.translate_path(self.path)).resolve()
        try:
            target.relative_to(STATIC.resolve())
        except ValueError:
            self.send_error(404)
            return None
        if target.is_dir():
            self.send_error(404)
            return None
        return super().send_head()

    def do_GET(self):
        path = urllib.parse.urlsplit(self.path).path
        if path == '/api/health':
            self.send_json(health_payload(self.server))
        elif path == '/api/dashboard':
            # A non-simple header prevents cross-origin pages from spending local
            # API allowance via image/navigation requests. No CORS proxy exists.
            authorized = (self.headers.get('X-Sky-Deck-Client') == 'tv'
                          and self.headers.get('Sec-Fetch-Site', 'none') in ('same-origin', 'none'))
            lookups = flight_lookup_request(urllib.parse.urlsplit(self.path).query, authorized)
            self.send_json(self.server.dashboard_service.dashboard(flight_lookup_ids=lookups))
        elif path == '/api/destinations':
            authorized = (self.headers.get('X-Sky-Deck-Client') == 'tv'
                          and self.headers.get('Sec-Fetch-Site', 'none') in ('same-origin', 'none'))
            if not authorized:
                self.send_json({'error': 'Local app request required'}, 403)
                return
            try:
                from destination_cards import build_destinations, codes_from_query
                codes = codes_from_query(urllib.parse.urlsplit(self.path).query)
                self.send_json(build_destinations(codes))
            except (OSError, ValueError):
                self.send_json({'error': 'City preview unavailable'}, 400)
        elif path.startswith('/api/destinations/image/'):
            identifier = path[len('/api/destinations/image/'):]
            try:
                from destination_cards import get_image_path
                image_file = get_image_path(identifier)
                if image_file is None:
                    self.send_json({'error': 'City image unavailable'}, 404)
                    return
                body = image_file.read_bytes()
                if len(body) > 2 * 1024 * 1024:
                    raise ValueError('City image exceeds budget')
            except (OSError, ValueError):
                self.send_json({'error': 'City image unavailable'}, 404)
                return
            self.send_response(200)
            self.send_header('Content-Type', 'image/png' if image_file.suffix == '.png' else 'image/jpeg')
            self.send_header('Content-Length', str(len(body)))
            self.send_header('Cache-Control', 'private, max-age=86400')
            self.send_header('X-Content-Type-Options', 'nosniff')
            self.end_headers()
            self.wfile.write(body)
        elif path.startswith('/api/map/imagery/'):
            variant = path[len('/api/map/imagery/'):]
            try:
                if variant == 'regional':
                    from regional_imagery import get_imagery_path
                else:
                    from neighborhood_imagery import get_imagery_path
                image_file = get_imagery_path(variant)
                if image_file is None:
                    self.send_json({'error': 'Overhead image unavailable'}, 404)
                    return
                body = image_file.read_bytes()
            except (OSError, ValueError):
                self.send_json({'error': 'Overhead image unavailable'}, 404)
                return
            self.send_response(200)
            self.send_header('Content-Type', 'image/jpeg')
            self.send_header('Content-Length', str(len(body)))
            self.send_header('Cache-Control', 'private, max-age=86400')
            self.send_header('X-Content-Type-Options', 'nosniff')
            self.end_headers()
            self.wfile.write(body)
        elif path.startswith('/api/map/clouds/image/'):
            identifier = path[len('/api/map/clouds/image/'):]
            if not re.fullmatch(r'[a-z0-9][a-z0-9_-]{0,79}', identifier):
                self.send_json({'error': 'Cloud overlay unavailable'}, 404)
                return
            try:
                from cloud_overlay import get_image_path
                image_file = get_image_path(identifier)
                if image_file is None:
                    self.send_json({'error': 'Cloud overlay unavailable'}, 404)
                    return
                body = image_file.read_bytes()
                if len(body) > 4 * 1024 * 1024:
                    raise ValueError('Cloud overlay exceeds image budget')
            except (OSError, ValueError):
                self.send_json({'error': 'Cloud overlay unavailable'}, 404)
                return
            self.send_response(200)
            self.send_header('Content-Type', 'image/png')
            self.send_header('Content-Length', str(len(body)))
            self.send_header('Cache-Control', 'private, max-age=600')
            self.send_header('X-Content-Type-Options', 'nosniff')
            self.end_headers()
            self.wfile.write(body)
        elif path.startswith('/api/clouds/image/'):
            identifier = path[len('/api/clouds/image/'):]
            try:
                from cloud_imagery import get_image_path
                image_file = get_image_path(identifier)
                if image_file is None:
                    self.send_json({'error': 'Cloud image unavailable'}, 404)
                    return
                body = image_file.read_bytes()
            except (OSError, ValueError):
                self.send_json({'error': 'Cloud image unavailable'}, 404)
                return
            self.send_response(200)
            self.send_header('Content-Type', 'image/jpeg')
            self.send_header('Content-Length', str(len(body)))
            self.send_header('Cache-Control', 'private, max-age=3600')
            self.send_header('X-Content-Type-Options', 'nosniff')
            self.end_headers()
            self.wfile.write(body)
        elif path.startswith('/api/nasa/image/'):
            identifier = path[len('/api/nasa/image/'):]
            try:
                from nasa_discovery import get_image_path
                image_file = get_image_path(identifier)
                if image_file is None:
                    self.send_json({'error': 'NASA image unavailable'}, 404)
                    return
                body = image_file.read_bytes()
            except (OSError, ValueError):
                self.send_json({'error': 'NASA image unavailable'}, 404)
                return
            content_type = 'image/png' if image_file.suffix == '.png' else 'image/jpeg'
            self.send_response(200)
            self.send_header('Content-Type', content_type)
            self.send_header('Content-Length', str(len(body)))
            self.send_header('Cache-Control', 'private, max-age=21600')
            self.send_header('X-Content-Type-Options', 'nosniff')
            self.end_headers()
            self.wfile.write(body)
        elif path.startswith('/api/'):
            self.send_json({'error': 'Unknown API endpoint'}, 404)
        else:
            if path == '/' and not (STATIC / 'index.html').exists():
                self.path = '/sky-deck-demo.html'
            super().do_GET()


def main():
    port = int(os.environ.get('SKY_DECK_PORT', '8765'))
    if not 1 <= port <= 65535:
        raise ValueError('SKY_DECK_PORT must be a valid TCP port')
    server = ThreadingHTTPServer(('127.0.0.1', port), SkyDeckHandler)
    server.daemon_threads = True
    server.started_monotonic = time.monotonic()
    from aerodatabox import enrich_aircraft as current_flights
    from cloud_overlay import build_cloud_overlay
    server.dashboard_service = DashboardService(flight_provider=current_flights,
        cloud_overlay_provider=lambda: build_cloud_overlay(home_file=HOME_FILE))
    print('Sky Deck local companion: http://127.0.0.1:{}/'.format(port), flush=True)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        server.server_close()
        server.dashboard_service.pool.shutdown(wait=False, cancel_futures=True)


if __name__ == '__main__':
    main()
