"""Regional map geometry and bounded observed trails; no network requests.

The unserved state directory supplies public WGS84 basemap features. Only
projected east/north nautical miles are returned. No observer coordinates are
serialized. The map is a local tangent-plane ground projection, north-up.
"""
from __future__ import annotations

import copy
import hashlib
import json
import math
from pathlib import Path
import threading

METRES_PER_NM = 1852.0
BOUNDS = {'west': -25.0, 'east': 25.0, 'south': -25.0, 'north': 25.0}
SOURCE_URL = 'https://www.naturalearthdata.com/downloads/10m-physical-vectors/'
LICENSE_URL = 'https://www.naturalearthdata.com/about/terms-of-use/'


def normalized_angle(value):
    if isinstance(value, bool):
        return None
    try:
        angle = float(value)
        return angle % 360.0 if math.isfinite(angle) else None
    except (TypeError, ValueError, OverflowError):
        return None


class LocalProjection:
    def __init__(self, latitude, longitude):
        self.latitude = math.radians(latitude)
        self.longitude = math.radians(longitude)
        self.origin = self.ecef(latitude, longitude)

    @staticmethod
    def ecef(latitude, longitude):
        lat, lon = math.radians(latitude), math.radians(longitude)
        a, e2 = 6378137.0, 6.69437999014e-3
        normal = a / math.sqrt(1.0 - e2 * math.sin(lat) ** 2)
        return (normal * math.cos(lat) * math.cos(lon),
                normal * math.cos(lat) * math.sin(lon),
                normal * (1.0 - e2) * math.sin(lat))

    def project(self, latitude, longitude):
        """Project a ground position; aircraft height is deliberately excluded."""
        target = self.ecef(latitude, longitude)
        dx, dy, dz = [b - a for a, b in zip(self.origin, target)]
        lat, lon = self.latitude, self.longitude
        east = -math.sin(lon) * dx + math.cos(lon) * dy
        north = -math.sin(lat) * math.cos(lon) * dx - math.sin(lat) * math.sin(lon) * dy + math.cos(lat) * dz
        return east / METRES_PER_NM, north / METRES_PER_NM

    def raster_project(self, latitude, longitude):
        """Match a home-centred EPSG:3857 raster export, in local scaled NM."""
        radius = 6378137.0
        latitude = math.radians(latitude)
        longitude = math.radians(longitude)
        scale = math.cos(self.latitude) / METRES_PER_NM
        east = radius * (longitude - self.longitude) * scale
        north = radius * (math.log(math.tan(math.pi / 4 + latitude / 2))
                          - math.log(math.tan(math.pi / 4 + self.latitude / 2))) * scale
        return east, north


def inside(point, bounds=BOUNDS):
    return bounds['west'] <= point[0] <= bounds['east'] and bounds['south'] <= point[1] <= bounds['north']


def clip_segment(start, end, bounds=BOUNDS):
    """Liang-Barsky line clipping against the map rectangle."""
    dx, dy = end[0] - start[0], end[1] - start[1]
    low, high = 0.0, 1.0
    for p, q in [(-dx, start[0] - bounds['west']), (dx, bounds['east'] - start[0]),
                 (-dy, start[1] - bounds['south']), (dy, bounds['north'] - start[1])]:
        if abs(p) < 1e-14:
            if q < 0:
                return None
        else:
            ratio = q / p
            if p < 0:
                low = max(low, ratio)
            else:
                high = min(high, ratio)
            if low > high:
                return None
    return [(start[0] + low * dx, start[1] + low * dy),
            (start[0] + high * dx, start[1] + high * dy)]


def clip_line(points, bounds=BOUNDS):
    output, current = [], []
    for start, end in zip(points, points[1:]):
        segment = clip_segment(start, end, bounds)
        if segment is None:
            if len(current) > 1:
                output.append(current)
            current = []
        elif current and all(abs(a - b) < 1e-8 for a, b in zip(current[-1], segment[0])):
            current.append(segment[1])
        else:
            if len(current) > 1:
                output.append(current)
            current = list(segment)
    if len(current) > 1:
        output.append(current)
    return output


def clip_ring(points, bounds=BOUNDS):
    """Clip a polygon ring to a convex rectangle, preserving vertex order."""
    points = list(points)
    if points and points[0] == points[-1]:
        points.pop()
    for axis, limit, keep_greater in [(0, bounds['west'], True), (0, bounds['east'], False),
                                       (1, bounds['south'], True), (1, bounds['north'], False)]:
        if not points:
            break
        output = []
        previous = points[-1]
        previous_inside = previous[axis] >= limit if keep_greater else previous[axis] <= limit
        for point in points:
            point_inside = point[axis] >= limit if keep_greater else point[axis] <= limit
            if point_inside != previous_inside:
                ratio = (limit - previous[axis]) / (point[axis] - previous[axis])
                crossing = (previous[0] + ratio * (point[0] - previous[0]),
                            previous[1] + ratio * (point[1] - previous[1]))
                output.append(crossing)
            if point_inside:
                output.append(tuple(point))
            previous, previous_inside = point, point_inside
        points = output
    if len(points) < 3:
        return []
    points.append(points[0])
    area = sum(a[0] * b[1] - b[0] * a[1] for a, b in zip(points, points[1:])) / 2
    return points if abs(area) > 1e-10 else []


class RegionalMap:
    def __init__(self, latitude, longitude, source_file, bounds=None):
        self.projection = LocalProjection(latitude, longitude)
        self.bounds = dict(BOUNDS if bounds is None else bounds)
        self.source_file = Path(source_file)
        self.metadata_file = (self.source_file.with_name('region-basemap-provenance.json')
                              if self.source_file.name == 'region-basemap.geojson'
                              else self.source_file.with_suffix('.metadata.json'))
        self._lock = threading.Lock()
        self._stamp, self._cached = None, None

    def _point(self, coordinate):
        # GeoJSON uses longitude, latitude order; output uses east, north NM.
        if len(coordinate) < 2:
            raise ValueError('Invalid source coordinate')
        lon, lat = float(coordinate[0]), float(coordinate[1])
        if not (math.isfinite(lon) and math.isfinite(lat) and -180 <= lon <= 180 and -90 <= lat <= 90):
            raise ValueError('Invalid source coordinate')
        return self.projection.project(lat, lon)

    def _geometry(self, geometry):
        kind, coordinates = geometry.get('type'), geometry.get('coordinates')
        if kind == 'Point':
            point = self._point(coordinates)
            return {'type': kind, 'coordinates': point} if inside(point, self.bounds) else None
        if kind in ('LineString', 'MultiLineString'):
            lines = [coordinates] if kind == 'LineString' else coordinates
            parts = []
            for line in lines:
                parts.extend(clip_line([self._point(p) for p in line], self.bounds))
            if not parts:
                return None
            return {'type': 'LineString', 'coordinates': parts[0]} if len(parts) == 1 else {'type': 'MultiLineString', 'coordinates': parts}
        if kind in ('Polygon', 'MultiPolygon'):
            polygons = [coordinates] if kind == 'Polygon' else coordinates
            output = []
            for polygon in polygons:
                if not polygon:
                    continue
                exterior = clip_ring([self._point(p) for p in polygon[0]], self.bounds)
                if not exterior:
                    continue
                rings = [exterior]
                for hole in polygon[1:]:
                    clipped = clip_ring([self._point(p) for p in hole], self.bounds)
                    if clipped:
                        rings.append(clipped)
                output.append(rings)
            if not output:
                return None
            return {'type': 'Polygon', 'coordinates': output[0]} if len(output) == 1 else {'type': 'MultiPolygon', 'coordinates': output}
        return None

    def build(self):
        base = dict(projection='local-east-north-nm', units='nautical miles', northUp=True,
                    bounds=dict(self.bounds), radiusNm=max(abs(v) for v in self.bounds.values()),
                    scaleNm=1 if max(abs(v) for v in self.bounds.values()) <= 6 else 5,
                    originLabel='Boca Raton area', features=[], status='unavailable',
                    source='Natural Earth 1:10m / OurAirports', sourceUrl=SOURCE_URL,
                    attribution='Made with Natural Earth. Airports from OurAirports. Public domain.', license='Public domain', licenseUrl=LICENSE_URL,
                    geometryNote='WGS84 local tangent-plane ground projection; coastline is generalized cartographic data.')
        with self._lock:
            try:
                stamp = (self.source_file.stat().st_mtime_ns,
                         self.metadata_file.stat().st_mtime_ns if self.metadata_file.exists() else None)
                if self._cached is not None and stamp == self._stamp:
                    return copy.deepcopy(self._cached)
                raw = self.source_file.read_bytes()
                data = json.loads(raw)
                if data.get('type') != 'FeatureCollection':
                    raise ValueError('Expected geographic FeatureCollection')
                for feature in data.get('features', []):
                    geometry = self._geometry(feature.get('geometry') or {})
                    if geometry:
                        properties = feature.get('properties') or {}
                        safe_properties = {key: value for key, value in properties.items()
                                           if key in ('name', 'kind', 'code', 'municipality', 'iata', 'icao', 'source', 'sourceUrl', 'label')
                                           and isinstance(value, (str, int, float, bool))}
                        base['features'].append({'type': 'Feature', 'geometry': geometry, 'properties': safe_properties})
                base.update(status='current', sourceSha256=hashlib.sha256(raw).hexdigest())
                if self.metadata_file.exists():
                    metadata = json.loads(self.metadata_file.read_text())
                    for key in ('sourceVersion', 'preparedAt', 'sourceFiles', 'retrievedAt', 'sources', 'sourceURLs'):
                        if key in metadata:
                            base[key] = metadata[key]
                self._stamp, self._cached = stamp, base
            except (OSError, ValueError, TypeError, KeyError, OverflowError):
                base['warning'] = 'Regional basemap is unavailable; aircraft coordinates remain usable on the NM grid.'
            return copy.deepcopy(base)


class ObservedTrails:
    """Only actual position reports, capped by elapsed age, count and entities."""
    def __init__(self, retention_seconds=60, max_points=8, max_aircraft=256):
        self.retention = retention_seconds
        self.max_points, self.max_aircraft = max_points, max_aircraft
        self._points = {}
        self._lock = threading.RLock()

    def _prune(self, now):
        for key in list(self._points):
            self._points[key] = [p for p in self._points[key] if now - self.retention <= p['timestamp'] <= now + 5]
            if not self._points[key]:
                del self._points[key]
        while len(self._points) > self.max_aircraft:
            oldest = min(self._points, key=lambda key: self._points[key][-1]['timestamp'])
            del self._points[oldest]

    def add(self, key, east_nm, north_nm, observed_at, timestamp, now):
        with self._lock:
            self._prune(now)
            if not key or timestamp < now - self.retention or timestamp > now + 5:
                return []
            points = self._points.setdefault(key, [])
            if not points or timestamp > points[-1]['timestamp'] + 0.001:
                points.append(dict(eastNm=round(east_nm, 4), northNm=round(north_nm, 4),
                                   observedAt=observed_at, timestamp=timestamp))
                self._points[key] = points[-self.max_points:]
            self._prune(now)
            return [{k: v for k, v in p.items() if k != 'timestamp'} for p in self._points.get(key, [])]

    def prune(self, now):
        with self._lock:
            self._prune(now)
