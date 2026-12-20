// SPDX-License-Identifier: MIT
// Formatting helpers. Nothing here invents a value: null/undefined become an em dash.
import type { TFn } from './prefs';

export const DASH = '—';
const isNum = (v: unknown): v is number => typeof v === 'number' && Number.isFinite(v);

export function fmtNum(v: number | null | undefined, digits = 0): string {
  return isNum(v) ? v.toFixed(digits) : DASH;
}

export function fmtTime(ts: number | null | undefined, locale = 'en-GB', withSeconds = true): string {
  if (!isNum(ts)) return DASH;
  return new Date(ts * 1000).toLocaleTimeString(locale, { hour: '2-digit', minute: '2-digit',
    second: withSeconds ? '2-digit' : undefined, hour12: false });
}

export function fmtDateTime(ts: number | null | undefined, locale = 'en-GB'): string {
  if (!isNum(ts)) return DASH;
  const d = new Date(ts * 1000);
  const today = new Date();
  const sameDay = d.toDateString() === today.toDateString();
  const time = d.toLocaleTimeString(locale, { hour: '2-digit', minute: '2-digit', second: '2-digit', hour12: false });
  if (sameDay) return time;
  return `${d.toLocaleDateString(locale, { day: '2-digit', month: '2-digit', year: d.getFullYear() === today.getFullYear() ? undefined : '2-digit' })} ${time}`;
}

/** Compact duration such as "12 s", "5 min", "2 h 10 min", "3 d". */
export function fmtDur(s: number | null | undefined, t: TFn): string {
  if (!isNum(s)) return DASH;
  s = Math.max(0, s);
  if (s < 60) return t('u.s', { n: Math.floor(s) });
  if (s < 3600) return t('u.min', { n: Math.floor(s / 60) });
  if (s < 86400) {
    const h = Math.floor(s / 3600), m = Math.floor((s % 3600) / 60);
    return m ? `${t('u.h', { n: h })} ${t('u.min', { n: m })}` : t('u.h', { n: h });
  }
  const d = Math.floor(s / 86400), h = Math.floor((s % 86400) / 3600);
  return h ? `${t('u.d', { n: d })} ${t('u.h', { n: h })}` : t('u.d', { n: d });
}

export function ageOf(ts: number | null | undefined): number | null {
  return isNum(ts) ? Math.max(0, Date.now() / 1000 - ts) : null;
}

export function fmtAgo(ts: number | null | undefined, t: TFn): string {
  const a = ageOf(ts);
  if (a === null) return DASH;
  if (a < 5) return t('u.now');
  return t('u.ago', { d: fmtDur(a, t) });
}

export function fmtClock(s: number | null | undefined): string {
  if (!isNum(s)) return DASH;
  s = Math.max(0, Math.round(s));
  const m = Math.floor(s / 60), r = s % 60;
  return `${m}:${String(r).padStart(2, '0')}`;
}

export function fmtBytes(b: number | null | undefined): string {
  if (!isNum(b)) return DASH;
  const u = ['B', 'KB', 'MB', 'GB', 'TB'];
  let i = 0;
  while (b >= 1024 && i < u.length - 1) { b /= 1024; i++; }
  return `${b.toFixed(b < 10 && i ? 1 : 0)} ${u[i]}`;
}

export function fmtMB(mb: number | null | undefined): string {
  return isNum(mb) ? fmtBytes(mb * 1024 * 1024) : DASH;
}

export function fmtFreq(hz: number | null | undefined): string {
  if (!isNum(hz)) return DASH;
  return `${(hz / 1e6).toFixed(hz % 1000 === 0 ? 3 : 6)} MHz`;
}

export function fmtDist(m: number | null | undefined): string {
  if (!isNum(m)) return DASH;
  return m < 1000 ? `${Math.round(m)} m` : `${(m / 1000).toFixed(m < 10000 ? 2 : 1)} km`;
}

const CARD = ['N', 'NE', 'E', 'SE', 'S', 'SW', 'W', 'NW'];
export function fmtBearing(deg: number | null | undefined): string {
  if (!isNum(deg)) return DASH;
  return `${Math.round(deg)}° ${CARD[Math.round(((deg % 360) + 360) % 360 / 45) % 8]}`;
}

export function fmtSpeed(mps: number | null | undefined): string {
  return isNum(mps) ? `${(mps * 3.6).toFixed(mps * 3.6 < 10 ? 1 : 0)} km/h` : DASH;
}

export function fmtDbm(v: number | null | undefined): string { return isNum(v) ? `${v.toFixed(0)} dBm` : DASH; }
export function fmtDb(v: number | null | undefined): string { return isNum(v) ? `${v.toFixed(1)} dB` : DASH; }
export function fmtPct(v: number | null | undefined, d = 0): string { return isNum(v) ? `${v.toFixed(d)}%` : DASH; }
export function fmtCoord(lat: number, lon: number): string { return `${lat.toFixed(5)}, ${lon.toFixed(5)}`; }

export function utf8Bytes(s: string): number { return new TextEncoder().encode(s).length; }

/** Short station label: display name when set, else callsign. */
export function stationName(s: { display_name?: string | null; callsign?: string; id?: string; station_id?: string }): string {
  return s.display_name || s.callsign || s.id || s.station_id || '?';
}

export function cls(...a: (string | false | null | undefined)[]): string { return a.filter(Boolean).join(' '); }
