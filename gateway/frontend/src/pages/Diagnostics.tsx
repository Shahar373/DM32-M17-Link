// SPDX-License-Identifier: MIT
import type { LocationState } from '../api/types';
import { Fragment, useState } from 'react';
import { API } from '../api/client';
import { useResource } from '../api/live';
import type { Diagnostics as D, MetricRow, Metrics } from '../api/types';
import { usePrefs } from '../lib/prefs';
import { Card, Chip, Empty, ErrorNote, Ltr, PageHeader } from '../components/ui';
import { TimeChart } from '../components/charts';
import { Icon } from '../components/Icon';
import { cls, fmtDateTime, fmtTime } from '../lib/format';
import { label } from '../lib/labels';
import { Link } from 'react-router-dom';

const LEVELS = ['', 'debug', 'info', 'warning', 'error', 'critical'];

function Flat({ obj }: { obj: Record<string, unknown> | null | undefined }) {
  const { t } = usePrefs();
  const e = Object.entries(obj ?? {}).filter(([, v]) => typeof v !== 'object' || v === null);
  if (!e.length) return <Empty>—</Empty>;
  return <dl className="kv">{e.map(([k, v]) => <Fragment key={k}><dt title={k}>{label(t, 'ct', k)}</dt><dd><Ltr>{v === null ? '—' : String(v)}</Ltr></dd></Fragment>)}</dl>;
}

export default function Diagnostics() {
  const { t, locale } = usePrefs();
  const [level, setLevel] = useState('');
  const [kind, setKind] = useState('');
  const [noLoc, setNoLoc] = useState(true);
  const loc = useResource<LocationState>('/settings/location');
  const qs = new URLSearchParams();
  if (level) qs.set('level', level);
  if (kind) qs.set('kind', kind);
  qs.set('limit', '300');
  const d = useResource<D>(`/diagnostics?${qs}`, { events: ['log', 'alert', 'radio.state'], debounce: 2000, interval: 30000 });
  const all = useResource<D>('/diagnostics?limit=1000', { interval: 60000 });
  const sys = useResource<{ now: Metrics; history: MetricRow[] }>('/system', { events: ['system.metrics'], debounce: 3000 });
  const kinds = Array.from(new Set((all.data?.events ?? []).map((e) => e.kind))).sort();
  const hist = sys.data?.history ?? [];
  const reconnects = (all.data?.events ?? []).filter((e) => /connect|disconnect|reconnect|offline|online/i.test(e.message)).slice(0, 30);
  const x = (r: MetricRow) => r.at;
  const tf = (v: number) => fmtTime(v, locale, false);

  return (
    <div className="space-y-3">
      <PageHeader title={t('nav.diagnostics')} sub={t('diag.sub')}
        actions={<><Link className="btn btn-sm" to="/telemetry">{t('td.title')}</Link><label className="flex items-center gap-1.5 text-xs text-muted"><input type="checkbox" checked={noLoc || !loc.data?.export_coordinates} disabled={!loc.data?.export_coordinates} onChange={(e) => setNoLoc(e.target.checked)} data-testid="diag-noloc" />{t('diag.noLocation')}</label>
          <a className="btn btn-sm" href={`${API}/diagnostics/export?location=${noLoc || !loc.data?.export_coordinates ? 'remove' : 'keep'}`} download data-testid="diag-export"><Icon name="download" size={14} />{t('diag.export')}</a></>} />
      <ErrorNote error={d.error} />

      <div className="grid gap-3 lg:grid-cols-2">
        <Card title={<>{t('diag.resources')} <span className="normal-case tracking-normal text-faint">· <bdi dir="ltr">{sys.data?.now.host}</bdi>{sys.data && !sys.data.now.is_raspberry_pi ? ` (${t('dash.notPi')})` : ''}</span></>}>
          <TimeChart empty={t('diag.noHistory')} fmtX={tf} fmtY={(v) => `${v.toFixed(0)}%`} yMin={0} yMax={100}
            series={[{ name: t('sys.cpu'), color: 'rgb(var(--accent))', points: hist.map((r) => ({ x: x(r), y: r.cpu_pct })) },
              { name: t('sys.ram'), color: 'rgb(var(--sim))', points: hist.map((r) => ({ x: x(r), y: r.mem_pct })) }]} />
        </Card>
        <Card title={t('diag.memory')}>
          <TimeChart empty={t('diag.noHistory')} fmtX={tf} fmtY={(v) => `${v.toFixed(v < 10 ? 1 : 0)} MB`} yMin={0}
            series={[{ name: t('sys.rss'), color: 'rgb(var(--teal))', points: hist.map((r) => ({ x: x(r), y: r.rss_mb })) },
              { name: t('sys.db'), color: 'rgb(var(--warn))', points: hist.map((r) => ({ x: x(r), y: r.db_mb })) }]} />
        </Card>
        <Card title={t('sys.temp')}>
          <TimeChart empty={t('sys.noSensor')} fmtX={tf} fmtY={(v) => `${v.toFixed(0)}°C`}
            series={[{ name: t('sys.temp'), color: 'rgb(var(--bad))', points: hist.map((r) => ({ x: x(r), y: r.temp_c })) }]} />
        </Card>
        <Card title={t('diag.diskQueue')}>
          <TimeChart empty={t('diag.noHistory')} fmtX={tf} fmtY={(v) => `${(v / 1024).toFixed(1)} GB`}
            series={[{ name: `${t('sys.disk')} ${t('sys.free')}`, color: 'rgb(var(--ok))', points: hist.map((r) => ({ x: x(r), y: r.disk_free_mb })) }]} />
        </Card>
      </div>

      {d.data && (
        <div className="grid gap-3 md:grid-cols-2 xl:grid-cols-4">
          <Card title={t('diag.radio')}><Flat obj={{ state: d.data.radio.state, ...d.data.radio.counters }} /></Card>
          <Card title={t('radio.scheduler')}><Flat obj={{ depth: d.data.scheduler.depth, ...d.data.scheduler.stats }} /></Card>
          <Card title={t('nav.messages')}><Flat obj={d.data.messages} /><div className="mt-2 border-t border-line pt-2"><Flat obj={d.data.voice} /></div></Card>
          <Card title={t('diag.system')}>
            <Flat obj={{ ...d.data.location, bus_published: d.data.bus.published, ws_subscribers: d.data.bus.subscribers,
              db_schema: d.data.database.schema, db_mb: d.data.database.size_mb, db_recovered_from: d.data.database.recovered_from,
              clean_stop: d.data.recovery.previous_clean_stop }} />
          </Card>
        </div>
      )}

      {d.data?.receivers && (
        <div className="grid gap-3 md:grid-cols-2 xl:grid-cols-4" data-testid="diag-links">
          <Card title={<>{t('rcv.primary')} · <Ltr>{d.data.receivers.primary.path}</Ltr></>}><Flat obj={{ state: d.data.receivers.primary.state, ...d.data.receivers.primary.counters }} /></Card>
          {d.data.receivers.monitor && <Card title={<>{t('rcv.monitor')} · <Ltr>RSP1B</Ltr></>}>
            <Flat obj={{ state: d.data.receivers.monitor.state, last_error: d.data.receivers.monitor.last_error || null, ...d.data.receivers.monitor.health?.counters }} /></Card>}
          <Card title={t('nav.hddata')}><Flat obj={d.data.hddata} />{!!d.data.hddata?.transfers && <div className="mt-2 border-t border-line pt-2"><Flat obj={d.data.hddata.transfers as Record<string, unknown>} /></div>}</Card>
          <Card title={t('la.title')}><Flat obj={{ listeners: d.data.audio.live.listeners, ...d.data.audio.live.stats }} /><div className="mt-2 border-t border-line pt-2"><Flat obj={d.data.audio.ptt.stats} /></div></Card>
        </div>
      )}

      <div className="grid gap-3 lg:grid-cols-3">
        <Card title={t('diag.events')} className="lg:col-span-2" bodyClass="px-0 pb-1"
          actions={<>
            <select className="input w-auto py-0.5 text-xs" value={level} onChange={(e) => setLevel(e.target.value)} aria-label={t('diag.level')} data-testid="diag-level">
              {LEVELS.map((l) => <option key={l} value={l}>{l ? t(`level.${l}` as never) : t('diag.allLevels')}</option>)}</select>
            <select className="input w-auto py-0.5 text-xs" value={kind} onChange={(e) => setKind(e.target.value)} aria-label={t('diag.kind')} data-testid="diag-kind">
              <option value="">{t('diag.allKinds')}</option>{kinds.map((k) => <option key={k} value={k}>{label(t, 'kind', k)}</option>)}</select>
          </>}>
          {d.data && d.data.events.length === 0 ? <Empty>{t('diag.noEvents')}</Empty> : (
            <div className="max-h-[32rem] overflow-y-auto">
              <table className="tbl" data-testid="diag-events">
                <thead className="sticky top-0 bg-panel"><tr><th>{t('diag.time')}</th><th>{t('diag.level')}</th><th>{t('diag.kind')}</th><th>{t('diag.message')}</th></tr></thead>
                <tbody>{(d.data?.events ?? []).map((e, i) => (
                  <tr key={e.id ?? i} data-level={e.level}>
                    <td className="num whitespace-nowrap text-faint">{fmtDateTime(e.at, locale)}</td>
                    <td><Chip tone={e.level === 'error' || e.level === 'critical' ? 'bad' : e.level === 'warning' ? 'warn' : e.level === 'debug' ? 'muted' : 'info'}>{t(`level.${e.level}` as never)}</Chip></td>
                    <td className="text-muted" title={e.kind}>{label(t, 'kind', e.kind)}</td>
                    <td className={cls('bidi', e.level === 'error' && 'text-bad')} dir="auto">{e.message}</td>
                  </tr>
                ))}</tbody>
              </table>
            </div>
          )}
        </Card>
        <Card title={t('diag.reconnects')} bodyClass="px-0 pb-1">
          {reconnects.length === 0 ? <Empty>{t('c.none')}</Empty> : (
            <ul className="max-h-[32rem] divide-y divide-line/60 overflow-y-auto text-[12px]">
              {reconnects.map((e, i) => <li key={i} className="px-3 py-1"><span className="num text-faint">{fmtDateTime(e.at, locale)}</span> <span className="text-muted">{label(t, 'kind', e.kind)}</span><p className="bidi" dir="auto">{e.message}</p></li>)}
            </ul>
          )}
        </Card>
      </div>
    </div>
  );
}
