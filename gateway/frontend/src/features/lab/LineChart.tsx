// SPDX-License-Identifier: MIT
// One metric over time, one line per direction, with a crosshair tooltip. Axes stay left to right (HE-6). A bucket
// without a value is a gap in the line, never a zero and never bridged. The min–max band shows what averaging hid.
import { useEffect, useRef, useState } from 'react';
import type { SeriesPoint } from './types';
import { fmtClock, fmtVal } from './util';
import { t } from './he';

export interface Line { key: string; name: string; color: string; points: SeriesPoint[] }

export function LineChart({ lines, unit, height = 170, label }: { lines: Line[]; unit: string; height?: number; label: string }) {
  const box = useRef<HTMLDivElement>(null);
  const [W, setW] = useState(600);
  const [hover, setHover] = useState<number | null>(null);
  useEffect(() => {
    const el = box.current;
    if (!el) return;
    const ro = new ResizeObserver(() => setW(Math.max(220, el.clientWidth)));
    ro.observe(el);
    return () => ro.disconnect();
  }, []);
  const all = lines.flatMap((l) => l.points);
  const values = all.flatMap((p) => (p.mean === null ? [] : [p.min!, p.max!]));
  const H = height, L = 66, R = 10, T = 10, B = 20;
  let body = <div className="flex items-center justify-center text-sm text-faint" style={{ height: H }}>{t('noData')}</div>;
  if (values.length) {
    let lo = Math.min(...values), hi = Math.max(...values);
    if (unit === 'ratio') { lo = 0; hi = hi > 0.5 ? 1 : Math.max(hi, 0.05); }
    else if (unit !== 'dBm' && unit !== 'dB') lo = 0;
    if (hi === lo) hi = lo + 1;
    const x0 = Math.min(...all.map((p) => p.t)), x1 = Math.max(x0 + 1, ...all.map((p) => p.t));
    const sx = (x: number) => L + ((x - x0) / (x1 - x0)) * (W - L - R);
    const sy = (y: number) => T + (1 - (y - lo) / (hi - lo)) * (H - T - B);
    const path = (pts: SeriesPoint[]) => {
      let d = '', pen = false;
      for (const p of pts) {
        if (p.mean === null) { pen = false; continue; }
        d += `${pen ? 'L' : 'M'}${sx(p.t).toFixed(1)},${sy(p.mean).toFixed(1)}`;
        pen = true;
      }
      return d;
    };
    const near = hover === null ? [] : lines.map((l) => {
      const c = l.points.filter((p) => p.mean !== null);
      const p = c.reduce<SeriesPoint | null>((b, q) => (!b || Math.abs(q.t - hover) < Math.abs(b.t - hover) ? q : b), null);
      return { l, p: p && Math.abs(sx(p.t) - sx(hover)) < 24 ? p : null };
    });
    body = (
      <div className="relative" dir="ltr">
        <svg width={W} height={H} role="img" aria-label={label} direction="ltr"
          onMouseLeave={() => setHover(null)}
          onMouseMove={(e) => {
            const x = e.clientX - e.currentTarget.getBoundingClientRect().left;
            setHover(x0 + (Math.min(Math.max(x, L), W - R) - L) / (W - L - R) * (x1 - x0));
          }}>
          {[lo, (lo + hi) / 2, hi].map((v, i) => (
            <g key={i}>
              <line x1={L} x2={W - R} y1={sy(v)} y2={sy(v)} stroke="rgb(var(--line))" strokeDasharray={i ? '3 4' : ''} />
              <text x={L - 5} y={sy(v) + 3} textAnchor="end" fontSize="10" fill="rgb(var(--faint))">{fmtVal(Math.round(v * 100) / 100, unit)}</text>
            </g>
          ))}
          <text x={L} y={H - 5} fontSize="10" fill="rgb(var(--faint))">{fmtClock(x0)}</text>
          <text x={W - R} y={H - 5} fontSize="10" textAnchor="end" fill="rgb(var(--faint))">{fmtClock(x1)}</text>
          {lines.map((l) => (
            <g key={l.key}>
              {l.points.filter((p) => p.mean !== null && p.max! > p.min!).map((p) => (
                <line key={p.t} x1={sx(p.t)} x2={sx(p.t)} y1={sy(p.min!)} y2={sy(p.max!)} stroke={l.color} strokeOpacity="0.35" />
              ))}
              <path d={path(l.points)} fill="none" stroke={l.color} strokeWidth="2" strokeLinejoin="round" />
              {l.points.length <= 80 && l.points.map((p) => p.mean === null ? null
                : <circle key={p.t} cx={sx(p.t)} cy={sy(p.mean)} r="2.5" fill={l.color} />)}
            </g>
          ))}
          {hover !== null && <line x1={sx(hover)} x2={sx(hover)} y1={T} y2={H - B} stroke="rgb(var(--muted))" />}
          {near.map(({ l, p }) => p && <circle key={l.key} cx={sx(p.t)} cy={sy(p.mean!)} r="4" fill={l.color} stroke="rgb(var(--panel))" strokeWidth="2" />)}
        </svg>
        {near.some((n) => n.p) && (
          <div className="pointer-events-none absolute top-1 z-10 rounded border border-line bg-panel/95 px-2 py-1 text-xs"
            style={sx(hover!) > W / 2 ? { left: L + 4 } : { right: R + 4 }}>
            <div className="text-faint">{fmtClock(hover!)}</div>
            {near.map(({ l, p }) => p && (
              <div key={l.key} className="flex items-center gap-1.5">
                <span className="inline-block h-0.5 w-3" style={{ background: l.color }} />
                <span dir="rtl">{l.name}</span><b>{fmtVal(p.mean!, unit)}</b>
              </div>
            ))}
          </div>
        )}
      </div>
    );
  }
  return (
    <div ref={box}>
      {body}
      <div className="mt-1 flex gap-4 text-xs text-muted">
        {lines.map((l) => (
          <span key={l.key} className="inline-flex items-center gap-1.5">
            <span className="inline-block h-0.5 w-4" style={{ background: l.color }} />{l.name}
          </span>
        ))}
      </div>
    </div>
  );
}
