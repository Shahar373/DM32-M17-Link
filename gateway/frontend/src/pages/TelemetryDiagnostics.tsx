// SPDX-License-Identifier: MIT
// What the gateway did with the location (v1, D1) and device (DT1) reports: accepted, refused and why, and when the
// last one of each kind arrived. Read only; the counters are the gateway's own, since it started.
import { useResource, useTick } from '../api/live';
import type { Rc23Report, Rc23Reports, Rc23Stats, Station } from '../api/types';
import { usePrefs } from '../lib/prefs';
import { Card, Empty, ErrorNote, Ltr, PageHeader, Stat } from '../components/ui';
import { TM_EVENTS } from '../components/Telemetry';
import { fmtAgo, fmtDateTime } from '../lib/format';
import { label } from '../lib/labels';

const EVENTS = ['telemetry.rc23', ...TM_EVENTS];

function StationRow({ id, field }: { id: string; field: boolean }) {
  const { t } = usePrefs();
  const r = useResource<Rc23Reports>(`/stations/${encodeURIComponent(id)}/telemetry/reports?limit=500`, { events: EVENTS, debounce: 2000 });
  const reports = r.data?.reports ?? [];
  if (!reports.length) return null;
  const last = (k: Rc23Report['kind']) => reports.find((x) => x.kind === k);
  return (
    <tr data-station={id}>
      <td><Ltr className="font-mono font-semibold">{id}</Ltr>{field && <span className="ms-1.5 text-[11px] text-muted">{t('cc.field')}</span>}</td>
      {(['d1', 'dt1', 'v1'] as const).map((k) => <td key={k} data-kind={k} className="whitespace-nowrap">{last(k) ? <>{fmtAgo(last(k)!.rx_time, t)} <span className="text-[11px] text-faint">· {label(t, 'path', last(k)!.path)}</span></> : <span className="text-faint">—</span>}</td>)}
    </tr>
  );
}

export default function TelemetryDiagnostics() {
  const { t, locale } = usePrefs();
  useTick(5000);
  const s = useResource<Rc23Stats>('/telemetry/rc23', { events: EVENTS, debounce: 1500, interval: 15000 });
  const st = useResource<Station[]>('/stations', { events: ['station.update'], debounce: 1500 });
  const c = s.data?.counters ?? {};
  const rejected = Object.entries(s.data?.rejected ?? {}).sort((a, b) => b[1] - a[1]);
  const total = rejected.reduce((a, [, n]) => a + n, 0);
  const recent = [...(s.data?.recent_rejects ?? [])].reverse();
  const kind = (k: string | null) => (k ? k.toUpperCase() : '—');
  return (
    <div className="space-y-3">
      <PageHeader title={t('td.title')} sub={t('td.sub')} />
      <ErrorNote error={s.error} />
      {s.data && (<>
        <Card>
          <div className="grid grid-cols-2 gap-3 pt-3 sm:grid-cols-5">
            <div data-testid="td-frames"><Stat label={t('td.frames')} value={c.frames ?? 0} /></div>
            <div data-testid="td-d1"><Stat label={t('td.d1')} value={c.accepted_d1 ?? 0} /></div>
            <div data-testid="td-dt1"><Stat label={t('td.dt1')} value={c.accepted_dt1 ?? 0} /></div>
            <div data-testid="td-v1"><Stat label={t('td.v1')} value={c.accepted_v1 ?? 0} /></div>
            <div data-testid="td-rejected"><Stat label={t('td.rejectedTotal')} value={total} tone={total ? 'warn' : undefined} /></div>
          </div>
          <p className="mt-2 text-[11px] text-faint">{t('td.since')}</p>
        </Card>

        <Card title={t('td.last')} bodyClass="px-0 pb-1">
          <div className="overflow-x-auto">
            <table className="tbl" data-testid="td-last">
              <thead><tr><th>{t('st.callsign')}</th><th>D1</th><th>DT1</th><th>v1</th></tr></thead>
              <tbody>{(st.data ?? []).slice(0, 12).map((x) => <StationRow key={x.id} id={x.id} field={x.id === s.data!.field_station} />)}</tbody>
            </table>
          </div>
          {st.data && st.data.length === 0 && <Empty>{t('td.noReports')}</Empty>}
        </Card>

        <div className="grid items-start gap-3 lg:grid-cols-3">
          <Card title={t('td.reasons')}>
            {rejected.length === 0 ? <Empty>{t('td.noRejects')}</Empty> : (
              <dl className="space-y-1 text-[13px]" data-testid="td-reasons">
                {rejected.map(([k, n]) => (
                  <div key={k} className="flex items-baseline justify-between gap-3" data-reason={k}>
                    <dt title={k}>{label(t, 'rej', k)}</dt><dd className="num font-semibold">{n}</dd>
                  </div>
                ))}
              </dl>
            )}
          </Card>
          <Card title={t('td.recent')} className="lg:col-span-2" bodyClass="px-0 pb-1">
            {recent.length === 0 ? <Empty>{t('td.noRejects')}</Empty> : (
              <div className="max-h-[28rem] overflow-auto">
                <table className="tbl" data-testid="td-recent">
                  <thead><tr><th>{t('td.time')}</th><th>{t('td.from')}</th><th>{t('td.to')}</th><th>{t('td.kind')}</th><th>{t('td.reason')}</th><th>{t('td.path')}</th></tr></thead>
                  <tbody>{recent.map((x, i) => (
                    <tr key={i}>
                      <td className="num whitespace-nowrap text-faint">{fmtDateTime(x.at, locale)}</td>
                      <td><Ltr className="font-mono">{x.src || '—'}</Ltr></td>
                      <td><Ltr className="font-mono">{x.dst || '—'}</Ltr></td>
                      <td><Ltr>{kind(x.kind)}</Ltr></td>
                      <td title={x.detail}>{label(t, 'rej', x.reason)}</td>
                      <td>{label(t, 'path', x.path)}</td>
                    </tr>
                  ))}</tbody>
                </table>
              </div>
            )}
          </Card>
        </div>
      </>)}
    </div>
  );
}
