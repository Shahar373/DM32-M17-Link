// SPDX-License-Identifier: MIT
// Geographic helpers, the same formulas as m17link_station_map/geo.py (tested against the same vectors).
// Distances: WGS-84 geodesic (Vincenty inverse), haversine fallback near antipodes. Bearings: initial great
// circle, degrees true. Invalid input returns null; a bearing at a pole or between identical points is null.

const A = 6378137.0, F = 1 / 298.257223563, B = A * (1 - F), R = 6371008.8;
const rad = (d) => (d * Math.PI) / 180, deg = (r) => (r * 180) / Math.PI;

export function valid(lat, lon) {
  return typeof lat === "number" && typeof lon === "number" && isFinite(lat) && isFinite(lon) &&
    lat >= -90 && lat <= 90 && lon >= -180 && lon <= 180;
}

export function normLon(lon) {
  let x = (lon + 180) % 360;
  if (x < 0) x += 360;
  return x - 180;
}

export function haversine(lat1, lon1, lat2, lon2) {
  if (!valid(lat1, lon1) || !valid(lat2, lon2)) return null;
  const p1 = rad(lat1), p2 = rad(lat2), dp = p2 - p1, dl = rad(normLon(lon2 - lon1));
  const h = Math.sin(dp / 2) ** 2 + Math.cos(p1) * Math.cos(p2) * Math.sin(dl / 2) ** 2;
  return 2 * R * Math.asin(Math.min(1, Math.sqrt(h)));
}

export function distance(lat1, lon1, lat2, lon2) {
  if (!valid(lat1, lon1) || !valid(lat2, lon2)) return null;
  if (lat1 === lat2 && normLon(lon1 - lon2) === 0) return 0;
  const L = rad(normLon(lon2 - lon1));
  const U1 = Math.atan((1 - F) * Math.tan(rad(lat1))), U2 = Math.atan((1 - F) * Math.tan(rad(lat2)));
  const sU1 = Math.sin(U1), cU1 = Math.cos(U1), sU2 = Math.sin(U2), cU2 = Math.cos(U2);
  let lam = L, sinS, cosS, sig, cos2a, cos2sm, it = 0;
  for (; it < 200; it++) {
    const sl = Math.sin(lam), cl = Math.cos(lam);
    sinS = Math.hypot(cU2 * sl, cU1 * sU2 - sU1 * cU2 * cl);
    if (sinS === 0) return 0;
    cosS = sU1 * sU2 + cU1 * cU2 * cl;
    sig = Math.atan2(sinS, cosS);
    const sa = (cU1 * cU2 * sl) / sinS;
    cos2a = 1 - sa * sa;
    cos2sm = cos2a !== 0 ? cosS - (2 * sU1 * sU2) / cos2a : 0;
    const C = (F / 16) * cos2a * (4 + F * (4 - 3 * cos2a));
    const prev = lam;
    lam = L + (1 - C) * F * sa * (sig + C * sinS * (cos2sm + C * cosS * (-1 + 2 * cos2sm * cos2sm)));
    if (Math.abs(lam - prev) < 1e-12) break;
  }
  if (it >= 200) return haversine(lat1, lon1, lat2, lon2);
  const u2 = (cos2a * (A * A - B * B)) / (B * B);
  const AA = 1 + (u2 / 16384) * (4096 + u2 * (-768 + u2 * (320 - 175 * u2)));
  const BB = (u2 / 1024) * (256 + u2 * (-128 + u2 * (74 - 47 * u2)));
  const ds = BB * sinS * (cos2sm + (BB / 4) * (cosS * (-1 + 2 * cos2sm ** 2) - (BB / 6) * cos2sm * (-3 + 4 * sinS ** 2) * (-3 + 4 * cos2sm ** 2)));
  return B * AA * (sig - ds);
}

export function bearing(lat1, lon1, lat2, lon2) {
  if (!valid(lat1, lon1) || !valid(lat2, lon2)) return null;
  if (Math.abs(lat1) >= 90 - 1e-9 || Math.abs(lat2) >= 90 - 1e-9) return null;
  if (lat1 === lat2 && normLon(lon2 - lon1) === 0) return null;
  const p1 = rad(lat1), p2 = rad(lat2), dl = rad(normLon(lon2 - lon1));
  const y = Math.sin(dl) * Math.cos(p2);
  const x = Math.cos(p1) * Math.sin(p2) - Math.sin(p1) * Math.cos(p2) * Math.cos(dl);
  return (deg(Math.atan2(y, x)) + 360) % 360;
}

export function toDMS(v, isLat) {
  if (typeof v !== "number" || !isFinite(v) || Math.abs(v) > (isLat ? 90 : 180)) return null;
  const hemi = isLat ? (v >= 0 ? "N" : "S") : (v >= 0 ? "E" : "W");
  const total = Math.round(Math.abs(v) * 36000) / 10;
  const d = Math.floor(total / 3600), m = Math.floor((total - d * 3600) / 60), s = total - d * 3600 - m * 60;
  return `${d}°${String(m).padStart(2, "0")}'${s.toFixed(1).padStart(4, "0")}"${hemi}`;
}

export function fmtCoord(lat, lon, mode = "dd", digits = 5) {
  if (!valid(lat, lon)) return "—";
  if (mode === "dms") return `${toDMS(lat, true)} ${toDMS(lon, false)}`;
  return `${lat.toFixed(digits)}, ${lon.toFixed(digits)}`;
}

export function maidenhead(lat, lon) {
  if (!valid(lat, lon)) return "";
  const x = Math.min(lon + 180, 359.999999), y = Math.min(lat + 90, 179.999999);
  return String.fromCharCode(65 + Math.floor(x / 20), 65 + Math.floor(y / 10)) +
    Math.floor((x % 20) / 2) + Math.floor(y % 10) +
    String.fromCharCode(97 + Math.floor((x % 2) * 12), 97 + Math.floor((y % 1) * 24));
}

export function fmtDistance(m, units = { km: "km", m: "m" }) {
  if (m == null) return "—";
  if (m < 1000) return `${m.toFixed(m < 10 ? 1 : 0)} ${units.m}`;
  return `${(m / 1000).toFixed(m < 100000 ? 3 : 1)} ${units.km}`;
}

// Unwrap a sequence of longitudes so a track crossing the antimeridian draws the short way.
export function unwrap(latlngs) {
  const out = [];
  for (const [la, lo] of latlngs) {
    if (!out.length) { out.push([la, lo]); continue; }
    const prev = out[out.length - 1][1];
    out.push([la, prev + normLon(lo - prev)]);
  }
  return out;
}
