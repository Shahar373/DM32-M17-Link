// SPDX-License-Identifier: MIT
// RC2.2 telemetry history (experimental): small time charts from the existing chart component. A report without a
// value leaves a gap; nothing is interpolated. Exports come from the m17link.telemetry package.
import { Link, useParams } from 'react-router-dom';
import { useResource } from '../api/live';
import type { TelemetryHistory } from '../api/types';
import type { Key } from '../i18n/en';
import { usePrefs } from '../lib/prefs';
import { Card, ErrorNote, Ltr, PageHeader } from '../components/ui';
import { TimeChart, type Series } from '../components/charts';
import { TelemetryCardView, TM_EVENTS } from '../components/Telemetry';
import { Icon } from '../components/Icon';
import { fmtDist, fmtNum, fmtTime } from '../lib/format';

const CHARTS: { k: Key; f: 'distance_m' | 'cumulative_m' | 'rssi_dbm' | 'speed_mps' | 'altitude_m' | 'position_age_at_rx_s'; color: string; fmt: (v: number) => string }[] = [
  { k: 'tm.h.distance', f: 'distance_m', color: '#22d3ee', fmt: (v) => fmtDist(v) },
  { k: 'tm.h.cumulative', f: 'cumulative_m', color: '#a3e635', fmt: (v) => fmtDist(v) },
  { k: 'tm.h.rssi', f: 'rssi_dbm', color: '#f472b6', fmt: (v) => `${fmtNum(v)} dBm` },
  { k: 'tm.h.speed', f: 'speed_mps', color: '#fb923c', fmt: (v) => `${fmtNum(v * 3.6)} km/h` },
  { k: 'tm.h.altitude', f: 'altitude_m', color: '#c084fc', fmt: (v) => `${fmtNum(v)} m` },
  { k: 'tm.h.age', f: 'position_age_at_rx_s', color: '#facc15', fmt: (v) => `${fmtNum(v)} s` },
];

export default function TelemetryPage() {
  const { id = '' } = useParams();
  const { t, locale } = usePrefs();
  const h = useResource<TelemetryHistory>(`/stations/${encodeURIComponent(id)}/telemetry/history`, { events: TM_EVENTS, debounce: 2000 });
  const pts = h.data?.points ?? [];
  const s = h.data?.summary;
  const nBound = pts.filter((p) => p.fix_time_bound === 'upper').length;
  return (
    <div className="space-y-3">
      <PageHeader title={<span className="inline-flex items-center gap-2"><Link to={`/stations/${encodeURIComponent(id)}`} className="btn btn-ghost btn-sm" aria-label={t('c.back')}><Icon name="back" size={16} flip /></Link>{t('tm.history')}<Ltr className="font-mono">{id}</Ltr></span>}
        sub={s ? t('tm.h.summary', { n: s.points_used, o: s.out_of_order, j: s.jitter, x: s.outliers }) : undefined}
        actions={<Link className="btn btn-sm" to={`/map?station=${encodeURIComponent(id)}`}><Icon name="map" size={14} />{t('nav.map')}</Link>} />
      <ErrorNote error={h.error} />
      <div className="grid gap-3 lg:grid-cols-3">
        <div className="lg:col-span-1"><TelemetryCardView id={id} compact /></div>
        <div className="grid gap-3 sm:grid-cols-2 lg:col-span-2" data-testid="telemetry-history">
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
                  <TimeChart series={series} height={120} fmtX={(x) => fmtTime(x, locale, false)}
                    fmtY={age && nBound ? (v) => `≥ ${c.fmt(v)}` : c.fmt} empty={t('c.noData')} />
                </div>
              </Card>
            );
          })}
          {nBound > 0 && <p className="text-[11px] text-faint sm:col-span-2" data-testid="tm-h-bound-note">{t('tm.h.boundNote', { n: nBound })}</p>}
          <p className="text-[11px] text-faint sm:col-span-2">{t('tm.h.gaps')}</p>
        </div>
      </div>
    </div>
  );
}
