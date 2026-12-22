"""Small, conservative aircraft shortlist for someone looking outside.

This is an entertainment viewing heuristic, not a visibility guarantee. Nearby
station observations screen obvious cloud/visibility mismatches; geometry never
claims to assess trees, roofs, glare, cloud gaps or an aircraft's actual lights.
"""
from __future__ import annotations

from collections import Counter
from datetime import datetime, timezone
from fractions import Fraction
import math

METAR_URL = 'https://aviationweather.gov/api/site/metar?ids=KBCT&format=json'
METAR_LEGACY_URL = 'https://aviationweather.gov/api/data/metar?ids=KBCT&format=json'
METAR_DOCS = 'https://aviationweather.gov/data/api/'
MAX_GROUND_NM, MIN_ELEVATION, MAX_POSITION_AGE = 6.0, 15.0, 30.0
MAX_CANDIDATES, MAX_METAR_AGE = 3, 90 * 60
SM_TO_NM, FEET_PER_NM = 0.8689762419, 6076.1154856


def number(value):
    if isinstance(value, bool):
        return None
    try:
        result = float(value)
        return result if math.isfinite(result) else None
    except (TypeError, ValueError, OverflowError):
        return None


def iso(timestamp):
    return datetime.fromtimestamp(timestamp, timezone.utc).isoformat(timespec='seconds').replace('+00:00', 'Z')


def visibility_sm(value):
    """AWC statute miles, including 10+, fractions and less-than reports."""
    if value is None or isinstance(value, bool):
        return None
    text = str(value).strip().upper().replace('SM', '')
    if not text:
        return None
    if text.startswith(('<', 'M')):
        return 0.0  # Unknown distance below this bound: do not promise a view.
    text = text.rstrip('+').lstrip('P>')
    try:
        result = sum(float(Fraction(part)) for part in text.split())
        return result if math.isfinite(result) and result >= 0 else None
    except (ValueError, ZeroDivisionError, OverflowError):
        return None


def normalize_metar(reports, now, fetched_at=None, station_distance_nm=None, source_url=METAR_URL):
    result = dict(station='KBCT', source='NOAA Aviation Weather Center METAR', sourceUrl=source_url,
                  documentationUrl=METAR_DOCS, fetchedAt=fetched_at, status='unavailable', usable=False,
                  observedAt=None, ageSeconds=None, maxAgeSeconds=MAX_METAR_AGE,
                  stationDistanceNm=round(station_distance_nm, 1) if station_distance_nm is not None else None,
                  visibilitySm=None, visibilityNm=None, ceilingFtAgl=None, ceilingFtMsl=None,
                  clouds=[], ceilingUnknown=False)
    matching = [r for r in reports if isinstance(r, dict) and r.get('icaoId') == 'KBCT' and number(r.get('obsTime')) is not None] if isinstance(reports, list) else []
    if not matching:
        return result
    report = max(matching, key=lambda row: float(row['obsTime']))
    observed = float(report['obsTime'])
    if observed > 100000000000:
        observed /= 1000.0
    age = now - observed
    result.update(observedAt=iso(observed), ageSeconds=round(max(0, age), 1))
    if age < -300 or age > MAX_METAR_AGE or (station_distance_nm is not None and station_distance_nm > 10):
        result['status'] = 'stale' if age > MAX_METAR_AGE else 'unavailable'
        return result
    visibility = visibility_sm(report.get('visib'))
    result.update(visibilitySm=visibility, visibilityNm=round(visibility * SM_TO_NM, 4) if visibility is not None else None)
    ceilings = []
    for layer in report.get('clouds') or []:
        if not isinstance(layer, dict):
            continue
        cover, base = str(layer.get('cover') or '').upper(), number(layer.get('base'))
        base = base if base is not None and base >= 0 else None
        result['clouds'].append({'cover': cover, 'baseFtAgl': base})
        if cover in ('BKN', 'OVC', 'OVX', 'VV'):
            if base is None:
                result['ceilingUnknown'] = True
            else:
                ceilings.append(base)
    vertical = number(report.get('vertVis'))
    if vertical is not None and vertical >= 0:
        ceilings.append(vertical)
        result['ceilingUnknown'] = False
    elevation_m = number(report.get('elev'))
    if ceilings:
        result['ceilingFtAgl'] = min(ceilings)
        if elevation_m is not None:
            result['ceilingFtMsl'] = round(min(ceilings) + elevation_m * 3.280839895, 1)
        else:
            result['ceilingUnknown'] = True
    result.update(status='current', usable=True,
                  ceilingComparison='Cloud base AGL plus station elevation; aircraft altitude comparison is approximate.',
                  spatialScope='Nearby station observation; cloud gaps, local obstructions and glare are not assessed.')
    return result


def geometry_reasons(row):
    distance, elevation, age = (number(row.get(k)) for k in ('distanceMi', 'elevation', 'seenSeconds'))
    reasons = []
    if distance is None or elevation is None or age is None:
        return ['missing-geometry']
    if distance < 0 or distance * SM_TO_NM > MAX_GROUND_NM:
        reasons.append('too-far')
    if elevation < MIN_ELEVATION:
        reasons.append('too-low')
    if age < 0 or age > MAX_POSITION_AGE:
        reasons.append('position-not-fresh')
    return reasons


def needs_weather(aircraft):
    return any(not geometry_reasons(row) for row in aircraft)


def select_spotting(aircraft, weather=None, sky=None, aircraft_status=None):
    weather = weather or {}
    usable_weather = bool(weather.get('usable'))
    candidates, exclusions = [], Counter()
    for row in aircraft:
        reasons = geometry_reasons(row)
        distance_mi, altitude = number(row.get('distanceMi')), number(row.get('altitudeFt'))
        ground_nm = distance_mi * SM_TO_NM if distance_mi is not None else None
        slant_nm = math.hypot(ground_nm, altitude / FEET_PER_NM) if ground_nm is not None and altitude is not None else None
        if usable_weather:
            if weather.get('ceilingUnknown'):
                reasons.append('cloud-height-unknown')
            ceiling = number(weather.get('ceilingFtMsl'))
            compare_altitude = number(row.get('altitudeBaroFt'))
            if compare_altitude is None:
                compare_altitude = altitude
            if ceiling is not None and compare_altitude is not None and compare_altitude >= ceiling:
                reasons.append('above-observed-ceiling')
            visibility = number(weather.get('visibilityNm'))
            if visibility is not None and slant_nm is not None and slant_nm > visibility:
                reasons.append('beyond-observed-visibility')
        dimensions = [number(row.get(k)) for k in ('lengthM', 'wingspanM')]
        dimensions = [v for v in dimensions if v is not None and v > 0]
        angular_size = (math.degrees(2 * math.atan(max(dimensions) / (2 * slant_nm * 1852))) * 60
                        if dimensions and slant_nm is not None and slant_nm > 0 else None)
        row.update(viewEligible=False, viewCandidate=not reasons, viewExclusionReasons=reasons,
                   apparentSizeArcmin=round(angular_size, 2) if angular_size is not None else None,
                   apparentSizeKind='Type-dimension geometric size proxy; orientation is unknown.')
        if reasons:
            exclusions.update(reasons)
            continue
        elevation = float(row['elevation'])
        score = elevation + 12.0 / (1 + ground_nm) + min(angular_size or 0, 30) / 5
        row['viewScore'] = round(score, 3)
        candidates.append(row)
    candidates.sort(key=lambda row: (-row['viewScore'], row.get('distanceMi', 999), str(row.get('id', ''))))
    chosen = candidates[:MAX_CANDIDATES]
    for row in chosen:
        row.update(viewEligible=True, viewReason='Nearby and high in the sky')
    for row in candidates[MAX_CANDIDATES:]:
        row['viewExclusionReasons'].append('outside-quiet-shortlist')
    ids = [row['id'] for row in chosen]
    if ids:
        status, reason = 'eligible', 'Worth looking for'
    elif exclusions['above-observed-ceiling'] or exclusions['cloud-height-unknown']:
        status, reason = 'quiet', 'Clouds overhead'
    elif exclusions['beyond-observed-visibility']:
        status, reason = 'quiet', 'Visibility is limited'
    elif (aircraft_status or {}).get('status') == 'unavailable':
        status, reason = 'unavailable', 'Aircraft feed unavailable'
    else:
        status, reason = 'quiet', 'No nearby overhead aircraft'
    sun_altitude = number((sky or {}).get('sunAltitude'))
    light = 'unknown' if sun_altitude is None else ('night' if sun_altitude < -6 else ('twilight' if sun_altitude < 0 else 'day'))
    context = ('Clouds overhead' if usable_weather and (weather.get('ceilingFtMsl') is not None or weather.get('ceilingUnknown'))
               else ('Look for aircraft lights' if light == 'night' and ids else ''))
    quality = 'weather-screened' if usable_weather else 'geometry-only'
    return dict(ids=ids, heroId=ids[0] if ids else None, status=status, reason=reason, context=context,
                quality=quality, maxAgeSeconds=MAX_POSITION_AGE, maxCandidates=MAX_CANDIDATES,
                maxGroundDistanceNm=MAX_GROUND_NM, minElevationDegrees=MIN_ELEVATION,
                candidateCount=len(candidates), excludedCounts=dict(exclusions), light=light,
                weather=weather, visibilityClaim='Worth looking for, not guaranteed visible.',
                ranking='Higher elevation and closer distance, with a size bonus only for known type dimensions.')
