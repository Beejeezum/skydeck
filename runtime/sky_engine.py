"""Actual local sky calculations for the Mac companion; never contacts the Pi.

Public entry point: build_sky() -> JSON-safe dict. Import has no network effects.
The first call caches JPL DE421 via Skyfield's official Loader. Timescale tables
are Skyfield's bundled data. Home coordinates stay in the private state directory and
are not included in the response. Observer height is assumed 0 m (approximate).

ISS cache policy: read the existing OMM JSON; refresh only when its retrieval
mtime is >4 hours old, and never retry a refresh within 2 hours. Epoch age is a
separate accuracy indicator. Visibility means a geometric opportunity at the
pass peak, NOT clear clouds, an unobstructed horizon, or guaranteed visibility.
"""
from __future__ import annotations

import copy
from datetime import datetime, timedelta, timezone
import json
import math
import os
from pathlib import Path
import tempfile
import threading
import time
import urllib.request

from skyfield import almanac
from skyfield.api import EarthSatellite, Loader, wgs84

MODULE_DIR = Path(__file__).resolve().parent
DEFAULT_STATE = MODULE_DIR.parents[2] / 'work' / 'living-room-lab'
BASE = Path(os.environ.get('SKY_DECK_STATE_DIR', str(DEFAULT_STATE))).expanduser().resolve()
CACHE = BASE / 'astro-cache'
HOME_FILE = BASE / 'home-location.json'
ISS_FILE = BASE / 'iss_elements-snapshot.json'
REFRESH_STATE = CACHE / 'iss-refresh-state.json'
ISS_URL = 'https://celestrak.org/NORAD/elements/gp.php?CATNR=25544&FORMAT=JSON'
REFRESH_AFTER_SECONDS = 4 * 3600
MIN_REFRESH_INTERVAL_SECONDS = 2 * 3600
RESULT_TTL_SECONDS = 55
STALE_EPOCH_HOURS = 48
_LOCK = threading.RLock()
_CONTEXT = None
_LAST_RESULT = None
_LAST_RESULT_MONOTONIC = 0.0


def _iso(value):
    return value.astimezone(timezone.utc).isoformat(timespec='seconds').replace('+00:00', 'Z')


def _parse_utc(value):
    parsed = datetime.fromisoformat(str(value).replace('Z', '+00:00'))
    return parsed.replace(tzinfo=timezone.utc) if parsed.tzinfo is None else parsed.astimezone(timezone.utc)


def _atomic_json(path, value):
    path.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile('w', encoding='utf-8', dir=path.parent, delete=False) as stream:
        temporary = Path(stream.name)
        json.dump(value, stream, indent=2, allow_nan=False)
        stream.write('\n')
    try:
        temporary.replace(path)
    finally:
        temporary.unlink(missing_ok=True)


def _initialise():
    global _CONTEXT
    home_stamp = HOME_FILE.stat().st_mtime_ns
    if _CONTEXT is not None and _CONTEXT['home_stamp'] == home_stamp:
        return _CONTEXT
    home = json.loads(HOME_FILE.read_text(encoding='utf-8'))
    latitude, longitude = float(home['latitude']), float(home['longitude'])
    if not (math.isfinite(latitude) and math.isfinite(longitude) and -90 <= latitude <= 90 and -180 <= longitude <= 180):
        raise ValueError('Private home location requires valid latitude and longitude')
    CACHE.mkdir(parents=True, exist_ok=True)
    loader = Loader(str(CACHE), verbose=False)
    # DE421 covers 1899-2053. Loader downloads only if not already present.
    ephemeris = loader('de421.bsp') if _CONTEXT is None else _CONTEXT['eph']
    timescale = loader.timescale(builtin=True) if _CONTEXT is None else _CONTEXT['ts']
    geographic = wgs84.latlon(latitude, longitude, elevation_m=0.0)
    _CONTEXT = dict(eph=ephemeris, ts=timescale, geographic=geographic,
                    observer=ephemeris['earth'] + geographic, home_stamp=home_stamp)
    return _CONTEXT


def _iss_record(data):
    rows = data if isinstance(data, list) else [data]
    for row in rows:
        if int(row.get('NORAD_CAT_ID', 0)) == 25544:
            required = ('EPOCH', 'MEAN_MOTION', 'ECCENTRICITY', 'INCLINATION',
                        'RA_OF_ASC_NODE', 'ARG_OF_PERICENTER', 'MEAN_ANOMALY')
            if not all(key in row for key in required):
                raise ValueError('ISS OMM record is incomplete')
            _parse_utc(row['EPOCH'])
            return row
    raise ValueError('ISS OMM snapshot does not contain NORAD 25544')


def _load_iss(now):
    """Return (record, status); preserve good cached data on refresh failure."""
    status = {'sourceURL': ISS_URL, 'refreshAfterHours': 4, 'minimumRefreshIntervalHours': 2}
    record = None
    fetched = None
    try:
        record = _iss_record(json.loads(ISS_FILE.read_text(encoding='utf-8')))
        fetched = datetime.fromtimestamp(ISS_FILE.stat().st_mtime, timezone.utc)
    except (OSError, ValueError, TypeError, KeyError):
        status['warning'] = 'ISS snapshot missing or invalid; ISS passes unavailable until valid elements are supplied.'
    # This project already has a snapshot. Never silently fetch if that input is missing.
    if record is None:
        status['status'] = 'unavailable'
        return None, status
    age = max(0.0, (now - fetched).total_seconds())
    last_attempt = None
    try:
        last_attempt = _parse_utc(json.loads(REFRESH_STATE.read_text())['lastAttemptAt'])
    except (OSError, ValueError, TypeError, KeyError):
        pass
    retry_allowed = last_attempt is None or (now - last_attempt).total_seconds() >= MIN_REFRESH_INTERVAL_SECONDS
    if age > REFRESH_AFTER_SECONDS and retry_allowed:
        _atomic_json(REFRESH_STATE, {'lastAttemptAt': _iso(now)})
        try:
            request = urllib.request.Request(ISS_URL, headers={'User-Agent': 'FamilySkyDeck/1.0 personal sky display'})
            with urllib.request.urlopen(request, timeout=12) as response:
                payload = json.load(response)
            refreshed = _iss_record(payload)
            _atomic_json(ISS_FILE, payload)
            record, fetched, age = refreshed, now, 0.0
            status['status'] = 'refreshed'
        except (OSError, ValueError, TypeError, KeyError):
            status['status'] = 'cached-refresh-failed'
            status['warning'] = 'Element refresh failed; predictions use the preserved cached elements.'
    else:
        status['status'] = 'cached' if age <= REFRESH_AFTER_SECONDS else 'cached-refresh-backoff'
    epoch = _parse_utc(record['EPOCH'])
    epoch_age = (now - epoch).total_seconds() / 3600
    status.update(retrievedAt=_iso(fetched), cacheAgeHours=round(age / 3600, 3),
                  epoch=_iso(epoch), epochAgeHours=round(epoch_age, 3),
                  epochStale=abs(epoch_age) > STALE_EPOCH_HOURS,
                  staleEpochThresholdHours=STALE_EPOCH_HOURS)
    if status['epochStale']:
        status['accuracyWarning'] = 'ISS elements are more than 48 hours from their epoch; pass predictions may be less accurate.'
    return record, status


def _altaz(observer, body, instant):
    altitude, azimuth, _ = observer.at(instant).observe(body).apparent().altaz()
    return float(altitude.degrees), float(azimuth.degrees) % 360


def _moon_phase_name(degrees):
    names = ('New Moon', 'Waxing Crescent', 'First Quarter', 'Waxing Gibbous',
             'Full Moon', 'Waning Gibbous', 'Last Quarter', 'Waning Crescent')
    return names[int(((degrees % 360) + 22.5) // 45) % 8]


def _passes(context, record, now):
    if record is None:
        return []
    ts, eph, geographic, observer = (context[k] for k in ('ts', 'eph', 'geographic', 'observer'))
    satellite = EarthSatellite.from_omm(ts, record)
    start, stop = ts.from_datetime(now), ts.from_datetime(now + timedelta(hours=24))
    times, events = satellite.find_events(geographic, start, stop, altitude_degrees=10.0)
    difference = satellite - geographic
    output, current = [], None
    for instant, event in zip(times, events):
        event = int(event)
        if event == 0:
            current = {'rise': instant, 'peak': None, 'elevation': -90.0}
        elif event == 1 and current is not None:
            elevation = float(difference.at(instant).altaz()[0].degrees)
            if elevation > current['elevation']:
                current.update(peak=instant, elevation=elevation)
        elif event == 2:
            if current is not None and current['peak'] is not None:
                peak = current['peak']
                sun_altitude, _ = _altaz(observer, eph['sun'], peak)
                sunlit = bool(satellite.at(peak).is_sunlit(eph))
                rise_az = float(difference.at(current['rise']).altaz()[1].degrees) % 360
                set_az = float(difference.at(instant).altaz()[1].degrees) % 360
                output.append(dict(riseAt=_iso(current['rise'].utc_datetime()), maxAt=_iso(peak.utc_datetime()),
                                   setAt=_iso(instant.utc_datetime()), peakElevation=round(current['elevation'], 3),
                                   riseAzimuth=round(rise_az, 3), setAzimuth=round(set_az, 3),
                                   potentiallyVisible=bool(sun_altitude < -6.0 and sunlit),
                                   observerSunAltitudeAtPeak=round(sun_altitude, 3), satelliteSunlitAtPeak=sunlit))
            current = None
    return output


def _compute(now, context):
    ts, eph, observer = (context[k] for k in ('ts', 'eph', 'observer'))
    instant = ts.from_datetime(now)
    sun_altitude, sun_azimuth = _altaz(observer, eph['sun'], instant)
    moon_altitude, moon_azimuth = _altaz(observer, eph['moon'], instant)
    phase_degrees = float(almanac.moon_phase(eph, instant).degrees) % 360
    fraction = float(eph['earth'].at(instant).observe(eph['moon']).fraction_illuminated(eph['sun']))
    planets = []
    for name, key in [('Venus', 'venus'), ('Mars', 'mars'), ('Jupiter', 'jupiter barycenter'), ('Saturn', 'saturn barycenter')]:
        altitude, azimuth = _altaz(observer, eph[key], instant)
        planets.append(dict(name=name, azimuth=round(azimuth, 3), elevation=round(altitude, 3)))
    record, iss_status = _load_iss(now)
    passes = _passes(context, record, now)
    result = dict(sunAltitude=round(sun_altitude, 3), sunAzimuth=round(sun_azimuth, 3), isNight=bool(sun_altitude < -6.0),
                  moon=dict(name='Moon', azimuth=round(moon_azimuth, 3), elevation=round(moon_altitude, 3),
                            illuminationPct=round(100 * fraction, 2), phase=_moon_phase_name(phase_degrees), phaseAngleDeg=round(phase_degrees, 3)),
                  planets=planets, passes=passes,
                  source='Skyfield 1.55 / JPL DE421; CelesTrak ISS OMM with SGP4',
                  sourceEpoch=iss_status.get('epoch'), generatedAt=_iso(now), issElements=iss_status,
                  observerHeightM=0, observerHeightApproximate=True,
                  positionConvention='Apparent topocentric altitude/azimuth; no atmospheric refraction. Azimuth clockwise from true north.',
                  nightDefinition='Sun altitude below -6 degrees (end of civil twilight).',
                  passWindow=dict(startAt=_iso(now), endAt=_iso(now + timedelta(hours=24)), minimumElevation=10,
                                  completePassesOnly=True),
                  visibilityNote='Potential visibility is checked at pass peak: observer Sun below -6 degrees and ISS sunlit. Clouds, haze, light pollution and horizon obstructions are not assessed. Passes crossing the 24-hour window endpoints are omitted.')
    json.dumps(result, allow_nan=False)
    return result


def build_sky() -> dict:
    """Return actual current sky and next complete 24-hour ISS passes, JSON-safe.

    Initialization/calculation/cache access are serialized. A defensive copy of
    the result is cached for 55 seconds, preventing cross-request mutation.
    """
    global _LAST_RESULT, _LAST_RESULT_MONOTONIC
    with _LOCK:
        now_mono = time.monotonic()
        if _LAST_RESULT is not None and now_mono - _LAST_RESULT_MONOTONIC < RESULT_TTL_SECONDS:
            return copy.deepcopy(_LAST_RESULT)
        context = _initialise()
        result = _compute(datetime.now(timezone.utc), context)
        _LAST_RESULT, _LAST_RESULT_MONOTONIC = result, time.monotonic()
        return copy.deepcopy(result)
