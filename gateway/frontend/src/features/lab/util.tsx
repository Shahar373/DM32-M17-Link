// SPDX-License-Identifier: MIT
import { useEffect, useRef, useState, type ReactNode } from 'react';
import { api } from '../../api/client';
import { t } from './he';

/** Direction colours, validated for the dark panel (#111827); identity is also in the legend text. */
export const LINK_COLOR = { a_to_b: '#338ced', b_to_a: '#e76624' } as const;
export const STATION_COLOR = { A: '#338ced', B: '#e76624' } as const;
/** Sequential blue, low value (dark) to high value (light). */
export const RAMP = ['#184f95', '#256abf', '#3987e5', '#6da7ec', '#b7d3f6'];

/** Numbers, units, callsigns: an isolated left-to-right run inside Hebrew text (HEBREW_UX rule 3). */
export const Ltr = ({ children }: { children: ReactNode }) => <bdi dir="ltr" className="num">{children}</bdi>;

export const fmtClock = (u: number) => new Date(u * 1000).toLocaleTimeString('he-IL', { hour12: false });
export const fmtPct = (p: number) => `${(p * 100).toFixed(0)}%`;
export const fmtVal = (v: number, unit: string) => (unit === 'ratio' ? fmtPct(v) : `${Number.isInteger(v) ? v : v.toFixed(1)} ${unit}`);
export const Dist = ({ m }: { m: number }) => <span><Ltr>{m < 1000 ? Math.round(m) : (m / 1000).toFixed(2)}</Ltr> {t(m < 1000 ? 'm' : 'km')}</span>;
export const fmtAge = (s: number) => (s < 90 ? `${Math.round(s)}s` : s < 5400 ? `${Math.round(s / 60)}m` : `${Math.round(s / 3600)}h`);

export function useGet<T>(path: string | null, tick = 0): { data: T | null; error: string } {
  const [data, setData] = useState<T | null>(null);
  const [error, setError] = useState('');
  // one request at a time: a tick that arrives while one is running asks for one more after it, never beside it
  const state = useRef<{ path: string | null; busy: string | null; again: boolean }>({ path: null, busy: null, again: false });
  useEffect(() => {
    const s = state.current;
    s.path = path;
    if (!path) { setData(null); return; }
    if (s.busy === path) { s.again = true; return; }
    const run = () => {
      s.busy = path;
      s.again = false;
      api.get<T>(path).then((d) => { if (s.path === path) { setData(d); setError(''); } })
        .catch((e: Error) => { if (s.path === path) { setData(null); setError(e.message); } })
        .finally(() => {
          if (s.busy !== path) return;
          if (s.again && s.path === path) run(); else s.busy = null;
        });
    };
    run();
  }, [path, tick]);
  return { data, error };
}

export function query(base: string, params: Record<string, string | number | boolean | null | undefined>) {
  const q = Object.entries(params).filter(([, v]) => v !== null && v !== undefined && v !== '')
    .map(([k, v]) => `${k}=${encodeURIComponent(String(v))}`).join('&');
  return q ? `${base}?${q}` : base;
}
