// SPDX-License-Identifier: MIT
// The RF laboratory and map page (the feature module is index.tsx).
import { useCallback, useEffect, useState } from 'react';
import { api } from '../../api/client';
import type { Experiment, ExperimentList, Link, MapData, MetricName, Offline, Series, Station, Summary } from './types';
import { LabMap, scaleOf } from './LabMap';
import { LineChart } from './LineChart';
import { CiCell, Compare, EventList, ExportDialog, SdrTab } from './Views';
import { LINK_COLOR, Ltr, RAMP, STATION_COLOR, fmtAge, fmtClock, Dist, fmtVal, query, useGet } from './util';
import { t } from './he';
import { Packages, ReportTab, ResearchTab } from './Field';

const TABS = ['map', 'graphs', 'events', 'compare', 'report', 'research', 'sdr'] as const;
const CLASSES = ['observed', 'interpolated', 'estimated'] as const;
const LIMITS = [50, 100, 250, 500, 2000];
const MAP_METRICS: MetricName[] = ['frame_loss', 'rssi', 'snr', 'max_consecutive_loss', 'crc_fail', 'sync_loss'];
const GRAPHS: MetricName[] = ['frame_loss', 'rssi', 'snr', 'max_consecutive_loss', 'crc_fail', 'sync_loss', 'ack_latency'];
const CATEGORIES_WARN = ['SYNTHETIC', 'SIMULATION', 'HOST', 'OWNER-REPORTED'];

export default function LabPage({ refreshMs = 0 }: { refreshMs?: number }) {
  const [tick, setTick] = useState(0);
  const [tab, setTab] = useState<(typeof TABS)[number]>(() => (TABS.find((x) => location.hash === `#${x}`) ?? 'map'));
  const [exp, setExp] = useState('');
  const [metric, setMetric] = useState<MetricName>('frame_loss');
  const [link, setLink] = useState<Link>('a_to_b');
  const [until, setUntil] = useState<number | null>(null);      // replay position; null: everything
  const [from, setFrom] = useState<number | null>(null);
  const [playing, setPlaying] = useState(false);
  const [exportFmt, setExportFmt] = useState<'csv' | 'gpx' | null>(null);
  const [name, setName] = useState('');
  const [note, setNote] = useState('');
  const [error, setError] = useState('');
  const [classes, setClasses] = useState<string[]>([...CLASSES]);
  const [maxU, setMaxU] = useState(250);
  const [missing, setMissing] = useState(0);
  const onMissing = useCallback((n: number) => setMissing(n), []);
  const list = useGet<ExperimentList>('/lab/experiments', tick).data;
  const current: Experiment | undefined = list?.experiments.find((e) => e.id === exp);
  useEffect(() => { if (!current && list?.experiments.length) setExp(list.experiments[0].id); }, [list, current]);
  useEffect(() => { setUntil(null); setFrom(null); setPlaying(false); }, [exp]);
  useEffect(() => {
    const every = list?.recording ? 3000 : refreshMs;
    if (!every) return;
    const i = window.setInterval(() => setTick((x) => x + 1), every);
    return () => window.clearInterval(i);
  }, [list?.recording, refreshMs]);
  // replay: move the "until" time forward over the recorded span in about a minute
  useEffect(() => {
    if (!playing || !current?.from || !current.to) return;
    const step = Math.max(1, (current.to - current.from) / 120);
    const i = window.setInterval(() => setUntil((u) => {
      const next = (u ?? current.from!) + step;
      if (next >= current.to!) { setPlaying(false); return current.to; }
      return next;
    }), 500);
    return () => window.clearInterval(i);
  }, [playing, current?.from, current?.to]);

  const base = exp ? `/lab/experiments/${exp}` : null;
  const range = { since: from, until };
  const summary = useGet<Summary>(base && query(`${base}/summary`, range), tick).data;
  const map = useGet<MapData>(base && classes.length
    ? query(`${base}/map`, { ...range, metric, link, max_uncertainty_m: maxU }) + classes.map((c) => `&confidence=${c}`).join('') : null, tick).data;
  const offline = useGet<Offline>('/maps/offline', tick).data;

  const act = (p: Promise<unknown>) => p.then(() => { setError(''); setTick((x) => x + 1); }).catch((e: Error) => setError(e.message));
  const demo = (policy: 'fixed' | 'adaptive') => act(api.post<{ id: string }>('/lab/demo', { seed: 1, policy }).then((r) => setExp(r.id)));

  return (
    <div dir="rtl" lang="he" className="mx-auto max-w-5xl space-y-3 p-3" data-testid="lab">
      <h1 className="text-lg font-semibold">{t('title')}</h1>
      {error && <p className="text-sm text-bad">{t('error')}: <bdi>{error}</bdi></p>}

      <div className="card flex flex-wrap items-end gap-2 p-3 text-sm">
        <label className="min-w-[12rem] flex-1">{t('experiment')}
          <select className="input mt-0.5" value={exp} onChange={(e) => setExp(e.target.value)} data-testid="experiment-select">
            {!list?.experiments.length && <option value="">—</option>}
            {list?.experiments.map((e) => <option key={e.id} value={e.id}>{e.meta.name ?? e.id}</option>)}
          </select>
        </label>
        <button className="btn" onClick={() => demo('fixed')}>{t('demoFixed')}</button>
        <button className="btn" onClick={() => demo('adaptive')}>{t('demoAdaptive')}</button>
        {list?.can_record && exp && (list.recording === exp
          ? <button className="btn btn-danger" onClick={() => act(api.post(`${base}/record?on=false`))}>■ {t('stopRec')} ({t('recording')})</button>
          : <button className="btn" onClick={() => act(api.post(`${base}/record?on=true`))}>● {t('startRec')}</button>)}
        <div className="flex w-full flex-wrap gap-2">
          <input className="input max-w-[14rem]" placeholder={t('experimentName')} value={name} onChange={(e) => setName(e.target.value)} />
          <button className="btn" disabled={!name.trim()} onClick={() => act(api.post<{ id: string }>('/lab/experiments', { name: name.trim() }).then((r) => { setExp(r.id); setName(''); }))}>{t('create')}</button>
          {exp && <>
            <input className="input max-w-[14rem]" placeholder={t('markerNote')} value={note} onChange={(e) => setNote(e.target.value)} />
            <button className="btn" disabled={!note.trim()} onClick={() => act(api.post(`${base}/markers`, { note: note.trim() }).then(() => setNote('')))}>{t('addMarker')}</button>
          </>}
        </div>
      </div>

      {list && !list.experiments.length && <p className="text-sm text-muted">{t('noExperiments')}</p>}
      {summary?.categories.filter((c) => CATEGORIES_WARN.includes(c)).map((c) => (
        <p key={c} className="rounded border border-warn/50 bg-warn/10 px-3 py-1.5 text-sm text-warn" data-testid="category-banner">{t(`cat.${c}`)}</p>
      ))}

      <nav className="flex gap-1 overflow-x-auto" role="tablist">
        {TABS.map((x) => <button key={x} role="tab" aria-selected={tab === x} className={`btn btn-sm shrink-0 ${tab === x ? 'btn-primary' : ''}`}
          onClick={() => { setTab(x); history.replaceState(null, '', `#${x}`); }}>{t(`tab.${x}`)}</button>)}
      </nav>

      {current?.from != null && current.to != null && current.to > current.from && tab !== 'compare' && tab !== 'sdr' && tab !== 'report' && tab !== 'research' && (
        <div className="card flex flex-wrap items-center gap-2 p-2 text-sm">
          <span>{t('replay')}</span>
          <button className="btn btn-sm" onClick={() => { if (until === null || until >= current.to!) setUntil(current.from); setPlaying(!playing); }}>{playing ? t('pause') : t('play')}</button>
          <input type="range" dir="ltr" className="min-w-[8rem] flex-1" min={current.from} max={current.to} step={1} value={until ?? current.to}
            aria-label={t('replay')} onChange={(e) => { setPlaying(false); setUntil(Number(e.target.value)); }} />
          <Ltr>{fmtClock(until ?? current.to)}</Ltr>
          {until !== null && <button className="btn btn-sm" onClick={() => { setUntil(null); setPlaying(false); }}>{t('replayOff')}</button>}
          <label className="flex items-center gap-1">{t('from')}
            <select className="input w-auto py-0.5" value={from ?? ''} onChange={(e) => setFrom(e.target.value ? Number(e.target.value) : null)}>
              <option value="">{t('allTime')}</option>
              {[0.25, 0.5, 0.75].map((f) => { const v = Math.floor(current.from! + (current.to! - current.from!) * f); return <option key={f} value={v}>{fmtClock(v)}</option>; })}
            </select>
          </label>
        </div>
      )}

      {tab === 'map' && (
        <div className="space-y-2">
          <div className="flex flex-wrap items-center gap-2 text-sm">
            <label className="flex items-center gap-1">{t('metric')}
              <select className="input w-auto py-0.5" value={metric} onChange={(e) => setMetric(e.target.value as MetricName)} data-testid="metric-select">
                {MAP_METRICS.map((m) => <option key={m} value={m}>{t(`metric.${m}`)}</option>)}
              </select>
            </label>
            {(['a_to_b', 'b_to_a'] as const).map((l) => <button key={l} className={`btn btn-sm ${link === l ? 'btn-primary' : ''}`} aria-pressed={link === l} onClick={() => setLink(l)}>{t(`link.${l}`)}</button>)}
            <span className="ms-auto text-xs text-muted">{t('offlineMap')}: {offline ? (offline.any_available ? t('offlineYes') : t('offlineNo')) : '…'}</span>
          </div>
          {offline?.packages.some((p) => p.available && !p.terms_known) && <p className="text-xs text-warn">{t('termsUnknown')}</p>}
          <div className="flex flex-wrap items-center gap-3 text-sm" data-testid="confidence">
            <span className="text-muted">{t('confidence')}:</span>
            {CLASSES.map((c) => <label key={c} className="inline-flex items-center gap-1"><input type="checkbox" checked={classes.includes(c)}
              onChange={(e) => setClasses((x) => e.target.checked ? [...x, c] : x.filter((y) => y !== c))} />{t(`loc.${c}`)} <Ltr>{map?.location[c] ?? 0}</Ltr></label>)}
            <label className="inline-flex items-center gap-1">{t('maxUncertainty')}
              <select className="input w-auto py-0.5" dir="ltr" value={maxU} onChange={(e) => setMaxU(Number(e.target.value))}>
                {LIMITS.map((v) => <option key={v} value={v}>{v} m</option>)}
              </select>
            </label>
          </div>
          {map?.position_withheld && <p className="text-sm text-warn" data-testid="lab-hidden">{t('displayOff')}</p>}
          {!!map?.not_stored && <p className="text-xs text-warn" data-testid="lab-not-stored">{t('notStored')}: <Ltr>{map.not_stored}</Ltr></p>}
          <LabMap data={map} onMissing={onMissing} />
          {missing > 0 && <p className="text-xs text-warn" data-testid="missing-tiles">{t('missingHere')}</p>}
          <Legend map={map} />
          <div className="grid gap-2 sm:grid-cols-3">
            {(['A', 'B'] as const).map((w) => <StationCard key={w} who={w} s={map?.stations[w]} />)}
            <div className="card p-2 text-sm">
              <div className="font-semibold">{t('distance')}</div>
              {map?.relative ? <>
                <div className="text-lg"><Dist m={map.relative.distance_m} /></div>
                <div>{t('bearing')}: <Ltr>{map.relative.bearing_deg ?? '—'}° {map.relative.cardinal ?? ''}</Ltr></div>
                {map.relative.stale && <div className="text-warn">{t('lastKnown')}</div>}
              </> : <div className="text-faint">{t('kind.unavailable')}</div>}
            </div>
          </div>
          <p className="text-xs text-faint">{t('placement')}{!!map?.unplaced && <> · {t('unplaced')}: <Ltr>{map.unplaced}</Ltr></>}{!!map?.filtered_out && <> · {t('filteredOut')}: <Ltr>{map.filtered_out}</Ltr></>}{map && <> · {t('speedBound')}: <Ltr>{Math.round(map.policy.speed_bound_mps * 3.6)} km/h</Ltr></>}</p>
          {offline && <Packages offline={offline} />}
          {!!map?.withheld_by_privacy && <p className="text-xs text-warn">{t('withheld')}: <Ltr>{map.withheld_by_privacy}</Ltr></p>}
          {exp && <div className="flex gap-2">
            <button className="btn btn-sm" onClick={() => setExportFmt('csv')}>{t('exportCsv')}</button>
            <button className="btn btn-sm" onClick={() => setExportFmt('gpx')}>{t('exportGpx')}</button>
          </div>}
        </div>
      )}

      {tab === 'graphs' && base && (
        <div className="space-y-3">
          {summary && (
            <div className="grid gap-2 sm:grid-cols-2" data-testid="summary">
              {(['a_to_b', 'b_to_a'] as const).map((l) => (
                <div key={l} className="card p-3 text-sm">
                  <div className="flex items-center gap-2 font-semibold"><span className="inline-block h-2 w-2 rounded-full" style={{ background: LINK_COLOR[l] }} />{t(`link.${l}`)}</div>
                  <div>{t('frames')}: <CiCell ci={summary.links[l].frames} /></div>
                  <div>{t('messages')} – {t('delivered')}: <CiCell ci={summary.links[l].messages.delivered} /></div>
                  <div>{t('unknownDelivery')}: <Ltr>{summary.links[l].messages.unknown}</Ltr></div>
                  <div>{t('latency')}: {summary.links[l].messages.ack_latency_s ? <Ltr>{summary.links[l].messages.ack_latency_s!.median.toFixed(1)}s (p95 {summary.links[l].messages.ack_latency_s!.p95.toFixed(1)}s)</Ltr> : t('kind.unavailable')}</div>
                  <div className="text-xs text-faint">{t('lastEvidence')}: {summary.links[l].last_evidence_utc ? <Ltr>{fmtClock(summary.links[l].last_evidence_utc!)}</Ltr> : t('kind.unavailable')}</div>
                </div>
              ))}
            </div>
          )}
          {GRAPHS.map((m) => <Graph key={m} base={base} metric={m} range={range} tick={tick} />)}
        </div>
      )}
      {tab === 'events' && exp && <div className="card"><EventList exp={exp} until={until} tick={tick} /></div>}
      {tab === 'compare' && list && <Compare key={exp} experiments={list.experiments} exp={exp} tick={tick} />}
      {tab === 'report' && exp && <ReportTab key={exp} exp={exp} tick={tick} onChange={() => setTick((x) => x + 1)} />}
      {tab === 'research' && <ResearchTab />}
      {tab === 'sdr' && <SdrTab tick={tick} />}
      {exportFmt && exp && <ExportDialog exp={exp} fmt={exportFmt} onClose={() => setExportFmt(null)} />}
    </div>
  );
}

function Graph({ base, metric, range, tick }: { base: string; metric: MetricName; range: { since: number | null; until: number | null }; tick: number }) {
  const ab = useGet<Series>(query(`${base}/series`, { ...range, metric, link: 'a_to_b' }), tick).data;
  const ba = useGet<Series>(query(`${base}/series`, { ...range, metric, link: 'b_to_a' }), tick).data;
  const kinds = [...new Set([...(ab?.kinds ?? []), ...(ba?.kinds ?? [])])];
  const missing = (ab?.unavailable ?? 0) + (ba?.unavailable ?? 0);
  return (
    <section className="card p-3" data-testid={`graph-${metric}`}>
      <div className="mb-1 flex flex-wrap items-baseline gap-2">
        <h3 className="text-sm font-semibold">{t(`metric.${metric}`)}</h3>
        <span className="text-xs text-faint">{kinds.map((k) => t(`kind.${k}`)).join(' · ')}</span>
        {missing > 0 && <span className="ms-auto text-xs text-faint">{t('unavailableCount')}: <Ltr>{missing}</Ltr></span>}
      </div>
      <LineChart unit={ab?.unit ?? ''} label={t(`metric.${metric}`)} lines={[
        { key: 'a_to_b', name: t('link.a_to_b'), color: LINK_COLOR.a_to_b, points: ab?.points ?? [] },
        { key: 'b_to_a', name: t('link.b_to_a'), color: LINK_COLOR.b_to_a, points: ba?.points ?? [] },
      ]} />
    </section>
  );
}

function StationCard({ who, s }: { who: 'A' | 'B'; s?: Station }) {
  return (
    <div className="card p-2 text-sm" data-testid={`station-${who}`}>
      <div className="flex items-center gap-2 font-semibold">
        <span className="inline-block h-2 w-2 rounded-full" style={{ background: STATION_COLOR[who] }} />
        {t(who === 'A' ? 'stationA' : 'stationB')}{s?.callsign && <Ltr>{s.callsign}</Ltr>}
      </div>
      {s?.lat == null ? <div className="text-faint">{t('noPosition')}</div> : <>
        <div className={s.stale ? 'text-warn' : 'text-ok'}>{s.stale ? `${t('lastKnown')} · ${t('stale')}` : t('fresh')}</div>
        <div>{s.age_s != null ? <>{t('age')}: <Ltr>{fmtAge(s.age_s)}</Ltr></> : t('ageUnknown')}</div>
        <div className="text-xs text-faint"><Ltr>{s.lat.toFixed(5)}, {s.lon!.toFixed(5)}</Ltr></div>
        {s.no_fix_since && <div className="text-warn">{t('noFix')} <Ltr>{fmtClock(s.no_fix_since)}</Ltr></div>}
      </>}
    </div>
  );
}

function Legend({ map }: { map: MapData | null }) {
  const scale = scaleOf(map);
  if (!map) return null;
  return (
    <div className="flex flex-wrap items-center gap-x-3 gap-y-1 text-xs text-muted" data-testid="legend">
      <span>{t('coverage')}</span>
      {scale && <span className="inline-flex items-center gap-1" dir="ltr">
        <span>{fmtVal(scale[0], map.unit)}</span>
        {RAMP.map((c) => <span key={c} className="inline-block h-3 w-5" style={{ background: c }} />)}
        <span>{fmtVal(scale[1], map.unit)}</span>
      </span>}
      <span className="inline-flex items-center gap-1"><span className="inline-block h-3 w-3 rounded-full border-2 border-[#94a3b8]" />{t('notMeasured')}</span>
      <span className="inline-flex items-center gap-1"><span className="inline-block h-0.5 w-5" style={{ background: STATION_COLOR.A }} /><Ltr>A</Ltr></span>
      <span className="inline-flex items-center gap-1"><span className="inline-block w-5 border-t-2 border-dashed" style={{ borderColor: STATION_COLOR.B }} /><Ltr>B</Ltr></span>
      <span>◆ {t('marker')}</span>
    </div>
  );
}
