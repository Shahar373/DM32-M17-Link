// SPDX-License-Identifier: MIT
// Telemetry history (experimental): what the reports carried over time. A report without a value leaves a gap and so
// does a long silence; nothing is interpolated. Device figures come from the accepted reports, the track figures from
// the stored positions. Exports come from the m17link.telemetry package.
import { useState } from 'react';
import { Link, useParams } from 'react-router-dom';
import { useResource, useTick } from '../api/live';
import type { Rc23Report, Rc23Reports, TelemetryHistory } from '../api/types';
import type { Key } from '../i18n/en';
import { usePrefs } from '../lib/prefs';
import { Card, ErrorNote, Ltr, PageHeader, Segmented } from '../components/ui';
import { TimeChart, type Series } from '../components/charts';
import { TelemetryCardView, TM_EVENTS } from '../components/Telemetry';
import { Icon } from '../components/Icon';
import { HistoryOff } from '../components/LocationExport';
import { useThresholds } from '../lib/useThresholds';
import { fmtDist, fmtDur, fmtNum, fmtTime } from '../lib/format';

const CHARTS: { k: Key; f: 'distance_m' | 'cumulative_m' | 'rssi_dbm' | 'speed_mps' | 'altitude_m' | 'position_age_at_rx_s'; color: string; fmt: (v: number) => string }[] = [
  { k: 'tm.h.distance', f: 'distance_m', color: '#22d3ee', fmt: (v) => fmtDist(v) },
  { k: 'tm.h.cumulative', f: 'cumulative_m', color: '#a3e635', fmt: (v) => fmtDist(v) },
  { k: 'tm.h.rssi', f: 'rssi_dbm', color: '#f472b6', fmt: (v) => `${fmtNum(v)} dBm` },
  { k: 'tm.h.speed', f: 'speed_mps', color: '#fb923c', fmt: (v) => `${fmtNum(v * 3.6)} km/h` },
  { k: 'tm.h.altitude', f: 'altitude_m', color: '#c084fc', fmt: (v) => `${fmtNum(v)} m` },
  { k: 'tm.h.age', f: 'position_age_at_rx_s', color: '#facc15', fmt: (v) => `${fmtNum(v)} s` },
];

type Range = '1h' | '6h' | '24h' | 'all';
const RANGE_S: Record<Range, number> = { '1h': 3600, '6h': 21600, '24h': 86400, all: Infinity };
const LIMIT = 5000;

const num = (v: unknown): number | null => (typeof v === 'number' && Number.isFinite(v) ? v : null);
interface Dev { k: Key; id: string; color: string; fmt: (v: number) => string; get: (r: Rc23Report, prev: Rc23Report | undefined) => number | null;
  /** which reports are samples of this figure (others are not gaps in it) */ of: (r: Rc23Report) => boolean; yMin?: number; yMax?: number }
const dt1 = (r: Rc23Report) => r.kind === 'dt1';
const every = () => true;

export default function TelemetryPage() {
  const { id = '' } = useParams();
  const { t, locale } = usePrefs();
  useTick(15000);
  const th = useThresholds();
  const [range, setRange] = useState<Range>('24h');
  const h = useResource<TelemetryHistory>(`/stations/${encodeURIComponent(id)}/telemetry/history`, { events: TM_EVENTS, debounce: 2000 });
  const rr = useResource<Rc23Reports>(`/stations/${encodeURIComponent(id)}/telemetry/reports?limit=${LIMIT}`, { events: TM_EVENTS, debounce: 2000 });
  const since = Date.now() / 1000 - RANGE_S[range];
  const pts = (h.data?.points ?? []).filter((p) => p.t >= since);
  const reports = [...(rr.data?.reports ?? [])].reverse().filter((r) => r.rx_time >= since); // oldest first
  const s = h.data?.summary;
  const nBound = pts.filter((p) => p.fix_time_bound === 'upper').length;
  const time = (x: number) => fmtTime(x, locale, false);
  const gap = th.telemetryStaleS * 1.5;

  const DEV: Dev[] = [
    { k: 'th.batteryV', id: 'battery_v', color: '#34d399', of: dt1, get: (r) => { const v = num(r.fields.battery_mv); return v == null ? null : v / 1000; }, fmt: (v) => `${fmtNum(v, 2)} V` },
    { k: 'th.batteryPct', id: 'battery_pct', color: '#a3e635', of: dt1, get: (r) => num(r.fields.battery_pct), fmt: (v) => `${fmtNum(v)}%`, yMin: 0, yMax: 100 },
    { k: 'th.gwRssi', id: 'gw_rssi', color: '#f472b6', of: every, get: (r) => r.local_rssi_dbm, fmt: (v) => `${fmtNum(v)} dBm` },
    { k: 'th.gwSnr', id: 'gw_snr', color: '#38bdf8', of: every, get: (r) => r.local_snr_db, fmt: (v) => `${fmtNum(v, 1)} dB` },
    { k: 'th.gwLevel', id: 'gw_level', color: '#2dd4bf', of: every, get: (r) => r.local_level_dbfs, fmt: (v) => `${fmtNum(v, 1)} dBFS` },
    { k: 'th.remoteRssi', id: 'remote_rssi', color: '#c084fc', of: dt1, get: (r) => (r.remote_rssi_scope === 'this_gateway' ? r.remote_rssi_dbm : null), fmt: (v) => `${fmtNum(v)} dBm` },
    { k: 'th.gap', id: 'report_gap', color: '#facc15', of: every, get: (r, prev) => (prev ? r.rx_time - prev.rx_time : null), fmt: (v) => fmtDur(v, t), yMin: 0 },
    { k: 'th.fixAge', id: 'fix_age', color: '#fb923c', of: (r) => r.kind === 'd1', get: (r) => r.fix_age_s, fmt: (v) => `${fmtNum(v)} s`, yMin: 0 },
  ];
  // a level at this gateway is in dBm or in dBFS depending on the receiver: hide the one this station never has
  const dev = DEV.filter((d) => d.id !== 'gw_level' || reports.some((r) => r.local_level_dbfs != null));

  return (
    <div className="space-y-3">
      <PageHeader title={<span className="inline-flex items-center gap-2"><Link to={`/stations/${encodeURIComponent(id)}`} className="btn btn-ghost btn-sm" aria-label={t('c.back')}><Icon name="back" size={16} flip /></Link>{t('tm.history')}<Ltr className="font-mono">{id}</Ltr></span>}
        sub={s ? t('tm.h.summary', { n: s.points_used, o: s.out_of_order, j: s.jitter, x: s.outliers }) : undefined}
        actions={<><Segmented<Range> value={range} onChange={setRange} label={t('th.range')}
          options={[{ value: '1h', label: t('th.r1h') }, { value: '6h', label: t('th.r6h') }, { value: '24h', label: t('th.r24h') }, { value: 'all', label: t('th.all') }]} />
          <Link className="btn btn-sm" to={`/map?station=${encodeURIComponent(id)}`}><Icon name="map" size={14} />{t('nav.map')}</Link></>} />
      <ErrorNote error={h.error ?? rr.error} />
      <div className="grid items-start gap-3 lg:grid-cols-3">
        <div className="lg:col-span-1"><TelemetryCardView id={id} compact /></div>
        <div className="space-y-3 lg:col-span-2" data-testid="telemetry-history">
          <h2 className="text-sm font-semibold">{t('th.device')}</h2>
          <div className="grid gap-3 sm:grid-cols-2" data-testid="device-history">
            {dev.map((d) => {
              let prev: Rc23Report | undefined;
              const points = reports.filter(d.of).map((r) => { const y = d.get(r, prev); prev = r; return { x: r.rx_time, y }; });
              const n = points.filter((p) => p.y != null).length;
              return (
                <Card key={d.id} title={t(d.k)} bodyClass="px-2 pb-2">
                  <div data-testid={`dev-chart-${d.id}`} data-points={n}>
                    <TimeChart series={[{ name: t(d.k), color: d.color, points }]} height={120} fmtX={time} fmtY={d.fmt} yMin={d.yMin} yMax={d.yMax}
                      maxGap={d.id === 'report_gap' ? undefined : gap} dots empty={t('th.none')} />
                  </div>
                </Card>
              );
            })}
          </div>
          <p className="text-[11px] text-faint">{t('th.lines')}{(rr.data?.reports.length ?? 0) >= LIMIT && <> {t('th.capped', { n: LIMIT })}</>}</p>
          <h2 className="text-sm font-semibold">{t('th.movement')}</h2>
          <HistoryOff stationAllows={h.data?.allow_location !== false} />
          <div className="grid gap-3 sm:grid-cols-2">
            {CHARTS.map((c) => {
              // RC2.3 C4: a D1 point's fix time is an upper bound and its age a LOWER bound: drawn as its own series
              const age = c.f === 'position_age_at_rx_s';
              const exact = age ? pts.filter((p) => p.position_age_bound !== 'lower') : pts;
              const series: Series[] = [{ name: t(c.k), color: c.color, points: exact.map((p) => ({ x: p.t, y: p[c.f] })) }];
              if (age && nBound) series.push({ name: t('tm.h.ageLower'), color: '#94a3b8',
                points: pts.filter((p) => p.position_age_bound === 'lower').map((p) => ({ x: p.t, y: p[c.f] })) });
              return (
                <Card key={c.f} title={age && nBound ? `${t(c.k)} (${t('tm.h.ageLowerShort')})` : t(c.k)} bodyClass="px-2 pb-2">
                  <div data-testid={`tm-chart-${c.f}`} data-points={pts.filter((p) => p[c.f] != null).length}
                    data-lower-bound-points={age ? nBound : undefined}>
                    <TimeChart series={series} height={120} fmtX={time}
                      fmtY={age && nBound ? (v) => `≥ ${c.fmt(v)}` : c.fmt} empty={t('c.noData')} />
                  </div>
                </Card>
              );
            })}
          </div>
          {nBound > 0 && <p className="text-[11px] text-faint" data-testid="tm-h-bound-note">{t('tm.h.boundNote', { n: nBound })}</p>}
          <p className="text-[11px] text-faint">{t('tm.h.gaps')}</p>
        </div>
      </div>
    </div>
  );
}
