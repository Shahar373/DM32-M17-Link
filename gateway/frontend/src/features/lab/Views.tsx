// SPDX-License-Identifier: MIT
// Events, comparison/ranges, export dialog and the SDR tab.
import { useEffect, useRef, useState } from 'react';
import { API, api } from '../../api/client';
import type { CompareData, Ci, Events, Experiment, Preview, Providers, Ranges, Spectrum } from './types';
import { Ltr, fmtClock, fmtPct, query, useGet } from './util';
import { t } from './he';

export function CiCell({ ci }: { ci: Ci | null | undefined }) {
  if (!ci) return <span className="text-faint">{t('kind.unavailable')}</span>;
  return <span><Ltr>{fmtPct(ci.p)}</Ltr> <span className="text-xs text-faint"><Ltr>[{fmtPct(ci.lo)}–{fmtPct(ci.hi)}] n={ci.n}</Ltr>{ci.transmissions != null && <> · <Ltr>{ci.transmissions}</Ltr> {t('transmissions')}</>}</span></span>;
}

export function EventList({ exp, until, tick }: { exp: string; until: number | null; tick: number }) {
  const { data } = useGet<Events>(query(`/lab/experiments/${exp}/events`, { until, limit: 200 }), tick);
  if (!data?.events.length) return <p className="p-3 text-sm text-faint">{t('noData')}</p>;
  return (
    <ul className="divide-y divide-line text-sm" data-testid="events">
      {[...data.events].reverse().map((e, i) => (
        <li key={i} className="flex flex-wrap items-baseline gap-x-3 gap-y-0.5 px-3 py-1.5">
          <span className="text-faint"><Ltr>{fmtClock(e.utc)}</Ltr></span>
          <span className="font-semibold">{t(`ev.${e.type}`)}</span>
          {e.link !== 'unknown' && <span className="text-muted">{t(`link.${e.link}`)}</span>}
          {e.state && <span className={e.state === 'ACKNOWLEDGED' ? 'text-ok' : e.state === 'FAILED' ? 'text-bad' : 'text-warn'}>{t(`st.${e.state}`)}</span>}
          {e.latency_s != null && <span><Ltr>{e.latency_s.toFixed(1)}</Ltr> {t('seconds')}</span>}
          {e.duration_s != null && <span>{t('duration')} <Ltr>{Math.round(e.duration_s)}</Ltr> {t('seconds')}</span>}
          {e.from && <span><Ltr>{e.from} → {e.to}</Ltr></span>}
          {e.count != null && <span><Ltr>×{e.count}</Ltr></span>}
          {e.note && <span><bdi>{e.note}</bdi></span>}
        </li>
      ))}
    </ul>
  );
}

export function Compare({ experiments, exp, tick }: { experiments: Experiment[]; exp: string; tick: number }) {
  const [chosen, setChosen] = useState<string[]>(exp ? [exp] : []);
  const cmp = useGet<CompareData>(chosen.length ? `/lab/compare?${chosen.map((e) => `exp=${encodeURIComponent(e)}`).join('&')}` : null, tick).data;
  const ranges = useGet<Ranges>(exp ? `/lab/experiments/${exp}/ranges` : null, tick).data;
  const policy = (p: string) => p.startsWith('fixed:') ? <span>{t('policy.fixed')} <Ltr>{p.slice(6)}</Ltr></span> : t(`policy.${p}`);
  return (
    <div className="space-y-4" data-testid="compare">
      <section className="card p-3">
        <p className="mb-2 text-sm text-muted">{t('compareHint')}</p>
        <div className="flex flex-wrap gap-3 text-sm">
          {experiments.map((e) => (
            <label key={e.id} className="inline-flex items-center gap-1.5">
              <input type="checkbox" checked={chosen.includes(e.id)}
                onChange={(ev) => setChosen((c) => ev.target.checked ? [...c, e.id] : c.filter((x) => x !== e.id))} />
              <bdi>{e.meta.name ?? e.id}</bdi>
            </label>
          ))}
        </div>
        {cmp && (
          <div className="mt-3 overflow-x-auto">
            <table className="w-full min-w-[30rem] text-sm">
              <thead className="text-muted"><tr>
                <th className="py-1 text-start">{t('direction')}</th><th className="text-start">{t('policy')}</th>
                <th className="text-start">{t('frames')}</th><th className="text-start">{t('messages')}</th>
              </tr></thead>
              <tbody>{cmp.rows.filter((r) => r.frames || r.messages).map((r) => (
                <tr key={r.link + r.policy} className="border-t border-line">
                  <td className="py-1">{t(`link.${r.link}`)}</td><td>{policy(r.policy)}</td>
                  <td><CiCell ci={r.frames} /></td><td><CiCell ci={r.messages} /></td>
                </tr>
              ))}</tbody>
            </table>
            <ul className="mt-2 text-sm">
              {cmp.verdicts.filter((v) => v.link === 'a_to_b' || v.link === 'b_to_a').map((v) => (
                <li key={v.link + v.metric}>{t(`link.${v.link}`)} · {v.metric === 'frames' ? t('frames') : t('messages')}: <b>{t(`verdict.${v.verdict}`)}</b>{v.policy ? <> – {policy(v.policy)}</> : null}</li>
              ))}
            </ul>
          </div>
        )}
      </section>
      <section className="card p-3" data-testid="ranges">
        <h3 className="mb-1 font-semibold">{t('ranges')}</h3>
        {ranges && !ranges.field_evidence && ranges.checkpoints_km.length > 0 && <p className="mb-2 rounded border border-warn/50 bg-warn/10 px-2 py-1 text-sm text-warn">{t('notField')}</p>}
        {!ranges?.checkpoints_km.length ? <p className="text-sm text-faint">{t('noRanges')}</p> : (
          <div className="overflow-x-auto"><table className="w-full min-w-[30rem] text-sm">
            <thead className="text-muted"><tr><th className="py-1 text-start" />
              {ranges.checkpoints_km.map((km) => <th key={km} className="text-start"><Ltr>{km}</Ltr> {t('km')}</th>)}
            </tr></thead>
            <tbody>{(['voice', 'text', 'position', 'recovery'] as const).map((m) => (
              <tr key={m} className="border-t border-line">
                <th className="py-1 text-start font-semibold">{t(`range.${m}`)}</th>
                {ranges.metrics[m].points.map((p) => (
                  <td key={p.km} className={p.state === 'met' ? 'text-ok' : p.state === 'not_met' ? 'text-bad' : 'text-faint'}>
                    {p.state === 'met' ? '✓ ' : p.state === 'not_met' ? '✗ ' : '– '}{t(`state.${p.state}`)}
                  </td>
                ))}
              </tr>
            ))}</tbody>
          </table></div>
        )}
      </section>
    </div>
  );
}

export function ExportDialog({ exp, fmt, onClose }: { exp: string; fmt: 'csv' | 'gpx'; onClose: () => void }) {
  const [include, setInclude] = useState(false);
  const { data } = useGet<Preview>(`/lab/experiments/${exp}/export/preview?include_positions=${include}`);
  const off = data?.positions_allowed === false;
  const blocked = fmt === 'gpx' && (!include || off);
  return (
    <div className="fixed inset-0 z-[1200] flex items-center justify-center bg-black/60 p-4" role="dialog" aria-modal="true" data-testid="export-dialog">
      <div className="card w-full max-w-md space-y-3 p-4 text-sm">
        <h3 className="text-base font-semibold">{fmt === 'csv' ? t('exportCsv') : t('exportGpx')}</h3>
        {data && (
          <div>
            <p className="text-muted">{t('exportContains')}:</p>
            <ul className="list-inside list-disc">
              <li>{t('records')}: <Ltr>{data.records}</Ltr></li>
              <li>{t('withCoords')}: <Ltr>{data.with_coordinates}</Ltr></li>
              <li>{t('coordsWithheld')}: <Ltr>{data.coordinates_withheld}</Ltr></li>
              <li>{t('callsigns')}: <Ltr>{data.callsigns.join(', ') || '—'}</Ltr></li>
            </ul>
            {data.truncated && <p className="text-warn" role="alert">{t('exportCut')} <Ltr>{data.records} / {data.stored}</Ltr></p>}
          </div>
        )}
        <label className="flex items-center gap-2"><input type="checkbox" checked={include && !off} disabled={off} onChange={(e) => setInclude(e.target.checked)} />{t('includePositions')}</label>
        {off ? <p className="text-warn" data-testid="lab-export-off">{t('exportOff')}</p> : blocked && <p className="text-warn">{t('gpxNeedsPositions')}</p>}
        <div className="flex justify-end gap-2">
          <button className="btn" onClick={onClose}>{t('cancel')}</button>
          {blocked ? <button className="btn btn-primary" disabled>{t('download')}</button>
            : <a className="btn btn-primary" download href={`${API}/lab/experiments/${exp}/export?fmt=${fmt}&include_positions=${include && !off}`} onClick={onClose}>{t('download')}</a>}
        </div>
      </div>
    </div>
  );
}

/** dBFS rows, newest at the bottom; frequency runs left to right. One hue: brighter is stronger. */
function Waterfall({ data }: { data: Spectrum }) {
  const ref = useRef<HTMLCanvasElement>(null);
  useEffect(() => {
    const c = ref.current;
    if (!c || !data.rows.length) return;
    const w = data.rows[0].db.length, h = data.rows.length;
    c.width = w; c.height = h;
    const ctx = c.getContext('2d')!;
    const img = ctx.createImageData(w, h);
    const all = data.rows.flatMap((r) => r.db).sort((a, b) => a - b);
    const lo = all[Math.floor(all.length * 0.2)], hi = all[all.length - 1];
    data.rows.forEach((row, y) => row.db.forEach((v, x) => {
      const k = Math.min(1, Math.max(0, (v - lo) / (hi - lo || 1)));
      const i = (y * w + x) * 4;
      img.data.set([11 + k * 172, 18 + k * 193, 32 + k * 214, 255], i);
    }));
    ctx.putImageData(img, 0, 0);
  }, [data]);
  const half = (data.rate_hz ?? 0) / 2;
  return (
    <div dir="ltr">
      <canvas ref={ref} className="h-64 w-full rounded" style={{ imageRendering: 'pixelated' }} aria-label={t('waterfall')} />
      {data.centre_hz != null && <div className="flex justify-between text-xs text-faint num">
        <span>{((data.centre_hz - half) / 1e6).toFixed(3)} MHz</span><span>{(data.centre_hz / 1e6).toFixed(3)} MHz</span><span>{((data.centre_hz + half) / 1e6).toFixed(3)} MHz</span>
      </div>}
    </div>
  );
}

export function SdrTab({ tick }: { tick: number }) {
  const providers = useGet<Providers>('/lab/providers', tick).data;
  const [spec, setSpec] = useState<Spectrum | null>(null);
  useEffect(() => { api.get<Spectrum>('/lab/spectrum').then(setSpec).catch(() => setSpec(null)); }, [tick]);
  return (
    <div className="space-y-4">
      <section className="card p-3 text-sm">
        <h3 className="mb-2 font-semibold">{t('sdrProviders')}</h3>
        <p className="mb-2 text-faint" data-testid="sdr-restart-note">{t('sdrRestartNote')}</p>
        <ul>{providers?.providers.map((p) => <li key={p.id}>{t(`sdr.${p.id}`)}</li>)}</ul>
        <p className="mt-2 text-muted">{t('uncalibrated')}</p>
      </section>
      <section className="card p-3">
        <h3 className="mb-2 text-sm font-semibold">{t('waterfall')}</h3>
        {spec?.available && spec.rows.length ? <Waterfall data={spec} /> : <p className="text-sm text-faint">{t('noSdr')}</p>}
      </section>
    </div>
  );
}
