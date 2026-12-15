# SPDX-License-Identifier: MIT
"""Geographic helpers.

Distances are geodesic on the WGS-84 ellipsoid (Vincenty's inverse formula, sub-millimetre for non-antipodal
points), falling back to the haversine great circle (error up to about 0.5 %) when Vincenty does not converge (nearly
antipodal points). Bearings are the initial great-circle bearing, true north, degrees 0..360.

Every function refuses invalid input (``GeoError``) instead of producing a number; a bearing from or to a pole, or
between identical points, is ``None`` because it is undefined.

These are *map measurements between reported coordinates*. They say nothing about radio range, terrain or
coverage, and the result is never more accurate than the coordinates it is given.
"""
from __future__ import annotations

import math

WGS84_A = 6378137.0
WGS84_F = 1 / 298.257223563
WGS84_B = WGS84_A * (1 - WGS84_F)
MEAN_RADIUS_M = 6371008.8


class GeoError(ValueError):
    pass


def check(lat: object, lon: object) -> tuple[float, float]:
    if isinstance(lat, bool) or isinstance(lon, bool) or not isinstance(lat, (int, float)) \
            or not isinstance(lon, (int, float)):
        raise GeoError("coordinates must be numbers")
    lat = float(lat)
    lon = float(lon)
    if not (math.isfinite(lat) and math.isfinite(lon)):
        raise GeoError("coordinates must be finite")
    if not -90.0 <= lat <= 90.0:
        raise GeoError("latitude must be within -90..90")
    if not -180.0 <= lon <= 180.0:
        raise GeoError("longitude must be within -180..180")
    return lat, lon


def normalize_lon(lon: float) -> float:
    """Wrap a longitude into [-180, 180)."""
    x = math.fmod(lon + 180.0, 360.0)
    if x < 0:
        x += 360.0
    return x - 180.0


def haversine_m(lat1: float, lon1: float, lat2: float, lon2: float) -> float:
    lat1, lon1 = check(lat1, lon1)
    lat2, lon2 = check(lat2, lon2)
    p1, p2 = math.radians(lat1), math.radians(lat2)
    dp = p2 - p1
    dl = math.radians(normalize_lon(lon2 - lon1))
    h = math.sin(dp / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(dl / 2) ** 2
    return 2 * MEAN_RADIUS_M * math.asin(min(1.0, math.sqrt(h)))


def distance_m(lat1: float, lon1: float, lat2: float, lon2: float) -> float:
    """Geodesic distance on WGS-84 (Vincenty inverse; haversine fallback near antipodes)."""
    lat1, lon1 = check(lat1, lon1)
    lat2, lon2 = check(lat2, lon2)
    if lat1 == lat2 and normalize_lon(lon1 - lon2) == 0.0:
        return 0.0
    a, b, f = WGS84_A, WGS84_B, WGS84_F
    L = math.radians(normalize_lon(lon2 - lon1))
    U1 = math.atan((1 - f) * math.tan(math.radians(lat1)))
    U2 = math.atan((1 - f) * math.tan(math.radians(lat2)))
    sinU1, cosU1 = math.sin(U1), math.cos(U1)
    sinU2, cosU2 = math.sin(U2), math.cos(U2)
    lam = L
    for _ in range(200):
        sin_lam, cos_lam = math.sin(lam), math.cos(lam)
        sin_sigma = math.hypot(cosU2 * sin_lam, cosU1 * sinU2 - sinU1 * cosU2 * cos_lam)
        if sin_sigma == 0:
            return 0.0
        cos_sigma = sinU1 * sinU2 + cosU1 * cosU2 * cos_lam
        sigma = math.atan2(sin_sigma, cos_sigma)
        sin_alpha = cosU1 * cosU2 * sin_lam / sin_sigma
        cos2_alpha = 1 - sin_alpha ** 2
        cos2_sm = cos_sigma - 2 * sinU1 * sinU2 / cos2_alpha if cos2_alpha != 0 else 0.0
        C = f / 16 * cos2_alpha * (4 + f * (4 - 3 * cos2_alpha))
        lam_prev = lam
        lam = L + (1 - C) * f * sin_alpha * (sigma + C * sin_sigma * (cos2_sm + C * cos_sigma *
                                                                      (-1 + 2 * cos2_sm ** 2)))
        if abs(lam - lam_prev) < 1e-12:
            break
    else:
        return haversine_m(lat1, lon1, lat2, lon2)
    u2 = cos2_alpha * (a * a - b * b) / (b * b)
    A = 1 + u2 / 16384 * (4096 + u2 * (-768 + u2 * (320 - 175 * u2)))
    B = u2 / 1024 * (256 + u2 * (-128 + u2 * (74 - 47 * u2)))
    d_sigma = B * sin_sigma * (cos2_sm + B / 4 * (cos_sigma * (-1 + 2 * cos2_sm ** 2) - B / 6 * cos2_sm *
                                                  (-3 + 4 * sin_sigma ** 2) * (-3 + 4 * cos2_sm ** 2)))
    return b * A * (sigma - d_sigma)


def bearing_deg(lat1: float, lon1: float, lat2: float, lon2: float) -> float | None:
    """Initial great-circle bearing from point 1 to point 2, degrees true, 0..360. None where undefined."""
    lat1, lon1 = check(lat1, lon1)
    lat2, lon2 = check(lat2, lon2)
    if abs(lat1) >= 90.0 - 1e-9 or abs(lat2) >= 90.0 - 1e-9:
        return None  # at a pole every direction is south (or north): not a meaningful bearing
    if lat1 == lat2 and normalize_lon(lon2 - lon1) == 0.0:
        return None
    p1, p2 = math.radians(lat1), math.radians(lat2)
    dl = math.radians(normalize_lon(lon2 - lon1))
    y = math.sin(dl) * math.cos(p2)
    x = math.cos(p1) * math.sin(p2) - math.sin(p1) * math.cos(p2) * math.cos(dl)
    return (math.degrees(math.atan2(y, x)) + 360.0) % 360.0


def format_dd(lat: float, lon: float, digits: int = 5) -> str:
    lat, lon = check(lat, lon)
    return f"{lat:.{digits}f}, {lon:.{digits}f}"


def to_dms(value: float, is_lat: bool) -> str:
    if not isinstance(value, (int, float)) or not math.isfinite(value):
        raise GeoError("value must be a finite number")
    limit = 90.0 if is_lat else 180.0
    if abs(value) > limit:
        raise GeoError("value out of range")
    hemi = ("N" if value >= 0 else "S") if is_lat else ("E" if value >= 0 else "W")
    total = round(abs(value) * 3600.0, 1)  # tenths of an arc second
    deg = int(total // 3600)
    minutes = int((total - deg * 3600) // 60)
    sec = total - deg * 3600 - minutes * 60
    return f"{deg}°{minutes:02d}'{sec:04.1f}\"{hemi}"


def format_dms(lat: float, lon: float) -> str:
    lat, lon = check(lat, lon)
    return f"{to_dms(lat, True)} {to_dms(lon, False)}"


def unwrap_lons(lons: list[float]) -> list[float]:
    """Make a longitude sequence continuous across the antimeridian (values may leave [-180, 180))."""
    if not lons:
        return []
    out = [lons[0]]
    for lon in lons[1:]:
        prev = out[-1]
        out.append(prev + normalize_lon(lon - prev))
    return out


def simplify_track(points: list[tuple[float, float]], tolerance_m: float) -> list[int]:
    """Douglas-Peucker on a local equirectangular projection. Returns the indices of the points kept.

    Works across the antimeridian (longitudes are unwrapped first). The first and last points are always kept.
    """
    n = len(points)
    if n <= 2 or tolerance_m <= 0:
        return list(range(n))
    lats = [p[0] for p in points]
    lons = unwrap_lons([p[1] for p in points])
    lat0 = math.radians(sum(lats) / n)
    k = math.pi / 180.0 * MEAN_RADIUS_M
    kx = k * max(math.cos(lat0), 1e-6)
    xy = [(lo * kx, la * k) for la, lo in zip(lats, lons)]
    keep = [False] * n
    keep[0] = keep[-1] = True
    stack = [(0, n - 1)]
    tol2 = tolerance_m * tolerance_m
    while stack:
        i, j = stack.pop()
        if j <= i + 1:
            continue
        (x1, y1), (x2, y2) = xy[i], xy[j]
        dx, dy = x2 - x1, y2 - y1
        seg2 = dx * dx + dy * dy
        best, best_d = -1, -1.0
        for m in range(i + 1, j):
            px, py = xy[m]
            if seg2 == 0:
                d2 = (px - x1) ** 2 + (py - y1) ** 2
            else:
                t = max(0.0, min(1.0, ((px - x1) * dx + (py - y1) * dy) / seg2))
                d2 = (px - x1 - t * dx) ** 2 + (py - y1 - t * dy) ** 2
            if d2 > best_d:
                best, best_d = m, d2
        if best_d > tol2:
            keep[best] = True
            stack.append((i, best))
            stack.append((best, j))
    return [i for i, k_ in enumerate(keep) if k_]


def destination(lat: float, lon: float, bearing: float, dist_m: float) -> tuple[float, float]:
    """Point reached from (lat, lon) along a great circle; used by the simulator (sphere)."""
    lat, lon = check(lat, lon)
    d = dist_m / MEAN_RADIUS_M
    th = math.radians(bearing)
    p1, l1 = math.radians(lat), math.radians(lon)
    p2 = math.asin(max(-1.0, min(1.0, math.sin(p1) * math.cos(d) + math.cos(p1) * math.sin(d) * math.cos(th))))
    l2 = l1 + math.atan2(math.sin(th) * math.sin(d) * math.cos(p1), math.cos(d) - math.sin(p1) * math.sin(p2))
    return math.degrees(p2), normalize_lon(math.degrees(l2))


def maidenhead(lat: float, lon: float, precision: int = 3) -> str:
    """Maidenhead locator (2, 4 or 6 characters for precision 1..3)."""
    lat, lon = check(lat, lon)
    lon_ = min(lon + 180.0, 359.999999)
    lat_ = min(lat + 90.0, 179.999999)
    s = chr(ord("A") + int(lon_ // 20)) + chr(ord("A") + int(lat_ // 10))
    if precision >= 2:
        s += str(int((lon_ % 20) // 2)) + str(int(lat_ % 10))
    if precision >= 3:
        s += chr(ord("a") + int((lon_ % 2) * 12)) + chr(ord("a") + int((lat_ % 1) * 24))
    return s
