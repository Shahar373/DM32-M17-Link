// SPDX-License-Identifier: MIT
// Small hand-drawn SVG charts: a sparkline, a time-series line chart with a y-axis, an availability strip and the
// voice waveform. No chart library; gaps (null) are drawn as gaps, never interpolated.
import { useEffect, useMemo, useRef, useState, type ReactNode } from 'react';

function useWidth<T extends HTMLElement>(fallback = 600) {
  const ref = useRef<T>(null);
  const [w, setW] = useState(fallback);
  useEffect(() => {
    const el = ref.current;
    if (!el) return;
    const ro = new ResizeObserver(() => setW(Math.max(120, Math.round(el.clientWidth))));
    ro.observe(el);
    return () => ro.disconnect();
  }, []);
  return [ref, w] as const;
}
import { cls } from '../lib/format';

type Pt = { x: number; y: number | null };

function segments(pts: Pt[], sx: (x: number) => number, sy: (y: number) => number, maxGap?: number): string {
  let d = '', pen = false, last = 0;
  for (const p of pts) {
    if (p.y === null || !Number.isFinite(p.y)) { pen = false; continue; }
    if (maxGap != null && pen && p.x - last > maxGap) pen = false; // a long silence is a gap, not a slope
    last = p.x;
    d += `${pen ? 'L' : 'M'}${sx(p.x).toFixed(1)},${sy(p.y).toFixed(1)}`;
    pen = true;
  }
  return d;
}

export function Sparkline({ values, width = 120, height = 28, className, min, max, label }: { values: (number | null)[];
  width?: number; height?: number; className?: string; min?: number; max?: number; label?: string }) {
  const nums = values.filter((v): v is number => v !== null && Number.isFinite(v));
  if (nums.length < 2) return <svg width={width} height={height} className={className} role="img" aria-label={label} />;
  const lo = min ?? Math.min(...nums), hi = max ?? Math.max(...nums);
  const span = hi - lo || 1;
  const pts = values.map((y, i) => ({ x: i, y }));
  const d = segments(pts, (x) => (x / (values.length - 1)) * (width - 2) + 1, (y) => height - 2 - ((y - lo) / span) * (height - 4));
  return (
    <svg width={width} height={height} viewBox={`0 0 ${width} ${height}`} className={cls('overflow-visible', className)} role="img" aria-label={label}>
      <path d={d} fill="none" stroke="currentColor" strokeWidth="1.5" strokeLinejoin="round" />
    </svg>
  );
}

export interface Series { name: string; color: string; points: Pt[]; unit?: string }

/** Time-series chart; x is a unix time. Shows the latest value of each series in the legend. */
export function TimeChart({ series, height = 140, yMin, yMax, fmtX, fmtY, empty, maxGap, dots }: { series: Series[]; height?: number;
  yMin?: number; yMax?: number; fmtX: (t: number) => string; fmtY: (v: number) => string; empty: ReactNode;
  /** break the line when two samples are further apart than this (seconds) */
  maxGap?: number; /** mark every sample, so a lone value is visible */ dots?: boolean }) {
  const [box, W] = useWidth<HTMLDivElement>();
  const H = height, L = 52, R = 8, T = 8, B = 18;
  const all = series.flatMap((s) => s.points);
  const ys = all.map((p) => p.y).filter((v): v is number => v !== null && Number.isFinite(v));
  const xs = all.map((p) => p.x);
  const geo = useMemo(() => {
    if (ys.length < (dots ? 1 : 2)) return null;
    let lo = yMin ?? Math.min(...ys), hi = yMax ?? Math.max(...ys);
    if (hi === lo) { hi += 1; lo = Math.max(0, lo - 1); }
    const x0 = Math.min(...xs), x1 = Math.max(...xs);
    return { lo, hi, x0, x1: x1 === x0 ? x0 + 1 : x1 };
  }, [ys.join(','), yMin, yMax, xs.join(','), dots]); // eslint-disable-line react-hooks/exhaustive-deps
  if (!geo) return <div ref={box} className="flex items-center justify-center text-[13px] text-faint" style={{ height }}>{empty}</div>;
  const sx = (x: number) => L + ((x - geo.x0) / (geo.x1 - geo.x0)) * (W - L - R);
  const sy = (y: number) => T + (1 - (y - geo.lo) / (geo.hi - geo.lo)) * (H - T - B);
  const ticks = [geo.lo, (geo.lo + geo.hi) / 2, geo.hi];
  return (
    <div ref={box}>
      <svg viewBox={`0 0 ${W} ${H}`} className="w-full" style={{ height }} role="img"
        aria-label={series.map((s) => s.name).join(', ')} direction="ltr">
        {ticks.map((v, i) => (
          <g key={i}>
            <line x1={L} x2={W - R} y1={sy(v)} y2={sy(v)} stroke="rgb(var(--line))" strokeDasharray={i === 0 ? '' : '3 4'} vectorEffect="non-scaling-stroke" />
            <text x={L - 4} y={sy(v) + 3} textAnchor="end" fontSize="10" fill="rgb(var(--faint))">{fmtY(v)}</text>
          </g>
        ))}
        <text x={L} y={H - 4} fontSize="10" fill="rgb(var(--faint))">{fmtX(geo.x0)}</text>
        <text x={W - R} y={H - 4} fontSize="10" textAnchor="end" fill="rgb(var(--faint))">{fmtX(geo.x1)}</text>
        {series.map((s) => (
          <path key={s.name} d={segments(s.points, sx, sy, maxGap)} fill="none" stroke={s.color} strokeWidth="1.6" vectorEffect="non-scaling-stroke" strokeLinejoin="round" />
        ))}
        {dots && series.map((s) => s.points.length <= 400 && s.points.map((p, i) => p.y === null ? null
          : <circle key={`${s.name}${i}`} cx={sx(p.x)} cy={sy(p.y)} r="2" fill={s.color} />))}
      </svg>
      <div className="mt-1 flex flex-wrap gap-x-4 gap-y-1 text-[11px] text-muted">
        {series.map((s) => {
          const last = [...s.points].reverse().find((p) => p.y !== null);
          return (
            <span key={s.name} className="inline-flex items-center gap-1.5">
              <span className="inline-block h-0.5 w-3" style={{ background: s.color }} />{s.name}
              <b className="num font-semibold text-fg" dir="ltr">{last?.y != null ? fmtY(last.y) : '—'}</b>
            </span>
          );
        })}
      </div>
    </div>
  );
}

/** Up/down strip (e.g. Internet reachability history). */
export function AvailabilityStrip({ points, height = 14, okLabel, badLabel }: { points: { at: number; ok: boolean }[];
  height?: number; okLabel: string; badLabel: string }) {
  if (points.length === 0) return null;
  const x0 = points[0].at, x1 = points[points.length - 1].at, span = x1 - x0 || 1;
  return (
    <svg viewBox={`0 0 600 ${height}`} preserveAspectRatio="none" className="w-full" style={{ height }} direction="ltr" role="img"
      aria-label={`${okLabel} / ${badLabel}`}>
      {points.map((p, i) => {
        const nx = i + 1 < points.length ? points[i + 1].at : x1 + span / Math.max(points.length, 1);
        const a = ((p.at - x0) / span) * 600, b = Math.min(600, ((nx - x0) / span) * 600);
        return <rect key={i} x={a} y={0} width={Math.max(1, b - a)} height={height}
          fill={p.ok ? 'rgb(var(--ok) / .55)' : 'rgb(var(--bad) / .8)'}><title>{p.ok ? okLabel : badLabel}</title></rect>;
      })}
    </svg>
  );
}

/** Waveform from peaks (0..1). `progress` 0..1 colours the played part. Clicking seeks. */
export function Waveform({ peaks, progress = 0, height = 32, onSeek, className, label }: { peaks: number[]; progress?: number;
  height?: number; onSeek?: (f: number) => void; className?: string; label?: string }) {
  const n = Math.max(peaks.length, 1);
  const bw = 600 / n;
  return (
    <svg viewBox={`0 0 600 ${height}`} preserveAspectRatio="none" className={cls('wave w-full', onSeek && 'cursor-pointer', className)}
      style={{ height }} direction="ltr" role="img" aria-label={label} data-testid="waveform"
      onClick={onSeek ? (e) => {
        const r = (e.currentTarget as SVGSVGElement).getBoundingClientRect();
        onSeek(Math.min(1, Math.max(0, (e.clientX - r.left) / r.width)));
      } : undefined}>
      {peaks.map((p, i) => {
        const h = Math.max(1.5, Math.min(1, p) * (height - 2));
        const played = (i + 0.5) / n <= progress;
        return <rect key={i} x={i * bw + bw * 0.15} width={bw * 0.7} y={(height - h) / 2} height={h} rx={bw * 0.2}
          fill={played ? 'rgb(var(--accent))' : 'rgb(var(--muted) / .55)'} />;
      })}
    </svg>
  );
}
