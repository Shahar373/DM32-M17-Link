// SPDX-License-Identifier: MIT
// The control center: the field station first, the map beside it, the gateway's own state in one strip, and the
// computer's figures last. Gateway connectivity, radio state and the station's telemetry are never combined.
import LocationNotice from '../components/LocationNotice';
import { type ReactNode } from 'react';
import { Link, useNavigate } from 'react-router-dom';
import { useLive, useResource, useTick } from '../api/live';
import type { Dashboard as D, MetricRow, Network as N, SettingsResp } from '../api/types';
import { usePrefs } from '../lib/prefs';
import { Card, Dot, Empty, ErrorNote, Ltr, PageHeader, SimBadge, Chip, type Tone } from '../components/ui';
import { MapView } from '../components/MapView';
import { StateChip, OriginBadge } from '../components/StateChip';
import { PosChip, Battery, Signal } from '../components/station';
import { radioTone, svcTone, svcLabel, txView, levelLabel, AlertText } from '../components/StatusBar';
import { FieldStation } from '../components/FieldStation';
import { ReadinessCard } from '../components/ReadinessCard';
import { Icon, type IconName } from '../components/Icon';
import { cls, fmtAgo, fmtDur, fmtMB, fmtNum, fmtPct, fmtTime, fmtDist, fmtBearing } from '../lib/format';
import { label } from '../lib/labels';
import { codeText } from '../lib/errors';
import { OperationsCard } from '../components/OperationsCard';
import type { Key } from '../i18n/en';

function Tile({ icon, label: name, value, sub, tone, testid, to }: { icon: IconName; label: string; value: ReactNode;
  sub?: ReactNode; tone: Tone; testid?: string; to?: string }) {
  const body = (
    <div className="card flex h-full items-center gap-2 px-2.5 py-1.5 hover:border-accent/40" data-testid={testid}>
      <Icon name={icon} size={16} className="shrink-0 text-muted" />
      <div className="min-w-0 flex-1">
        <div className="flex items-center gap-1.5 text-[13px] font-semibold"><Dot tone={tone} /><span className="truncate">{value}</span></div>
        <div className="truncate text-[11px] text-faint">{name}{sub ? <> · {sub}</> : null}</div>
      </div>
    </div>
  );
  return to ? <Link to={to} className="block min-w-0">{body}</Link> : body;
}

const Figure = ({ k, v, tone }: { k: string; v: ReactNode; tone?: Tone }) => (
  <span className="whitespace-nowrap"><span className="text-faint">{k} </span><bdi className={cls('num font-semibold', tone === 'bad' ? 'text-bad' : tone === 'warn' ? 'text-warn' : 'text-fg')}>{v}</bdi></span>
);

export function Dashboard() {
  const { t, level, locale } = usePrefs();
  const lv = useLive();
  const nav = useNavigate();
  useTick(5000);
  const d = useResource<D>('/dashboard', { events: ['message.', 'voice.', 'station.update', 'status', 'radio.tx', 'system.metrics', 'log', 'alert', 'position.new'], debounce: 1200 });
  const net = useResource<N>('/network', { events: ['network.state'], interval: 30000 });
  const sys = useResource<{ history: MetricRow[] }>('/system', { events: ['system.metrics'], debounce: 2000 });
  const settings = useResource<SettingsResp>('/settings');
  const s = lv.status ?? d.data?.status ?? null;
  const m = d.data?.metrics;
  const tx = txView(s, lv.statusAt);
  const act = lv.activityAt && Date.now() - lv.activityAt < 3000 ? lv.activity : 'idle';
  const actKey = (act === 'tx' ? 'act.tx' : act === 'rx' ? 'act.rx' : 'act.idle') as Key;
  const cell = (net.data?.cellular ?? [])[0] as { state?: string; operator?: string } | undefined;
  const hist = sys.data?.history ?? [];
  const rxOnly = !!s?.radio.rx_only;
  const sim = !!s?.radio.simulated;
  const radioKey = `rstate.${s?.radio.state}` as Key;
  const positions = d.data?.positions ?? [];
  // the configured field station, otherwise whoever was heard last
  const field: string = (settings.data?.config?.field?.station ?? '').toUpperCase();
  const featured = field || [...positions].sort((a, b) => (b.last_seen ?? 0) - (a.last_seen ?? 0))[0]?.station_id;
  const unknown = d.data?.unknown ? d.data.unknown.messages + d.data.unknown.voice
    : d.data ? d.data.recovery.messages.delivery_unknown + d.data.recovery.voice.delivery_unknown : 0;
  const lastCpu = m?.cpu_pct ?? hist[hist.length - 1]?.cpu_pct;

  return (
    <div className="space-y-3">
      <PageHeader title={t(level === 'normal' ? 'nav.link' : 'cc.title')} sub={s ? <><Ltr>{s.gateway.callsign}</Ltr> · <bdi>{s.gateway.name}</bdi></> : undefined}
        actions={<>{rxOnly && <Chip tone="warn">{t('tx.rxOnly')}</Chip>}{sim && <SimBadge />}</>} />
      <ErrorNote error={d.error} />
      <LocationNotice />

      <OperationsCard />

      <div className="grid gap-3 lg:grid-cols-12">
        <div className="min-w-0 lg:col-span-5 2xl:col-span-4">
          {featured && settings.data ? (
            <div data-testid={field ? 'tm-field-overview' : 'cc-latest'}><FieldStation key={featured} id={featured} isField={!!field} /></div>
          ) : (
            <Card title={t('cc.field')}><Empty>{t('cc.noStation')}</Empty></Card>
          )}
          {settings.data && !field && <p className="mt-1 text-xs text-muted" data-testid="tm-field-none">{t('tm.fieldNone')}</p>}
        </div>
        <Card title={t('nav.map')} actions={<Link to="/map" className="text-[11px] text-accent">{t('c.open')}</Link>} bodyClass="p-0" className="lg:col-span-7 2xl:col-span-8">
          {d.data && <MapView compact stations={positions.filter((x) => x.position?.lat !== null)} gateway={null} selected={featured ?? null} className="relative h-64 overflow-hidden rounded-b-lg lg:h-full lg:min-h-[26rem]"
            onSelect={(id) => nav(`/map?station=${encodeURIComponent(id)}`)} />}
        </Card>
      </div>

      {level === 'advanced' && (<>
      <ReadinessCard />

      <section aria-label={t('cc.health')}>
        <h2 className="mb-1 text-xs font-semibold text-muted">{t('cc.health')}</h2>
        <div className="grid grid-cols-2 gap-2 sm:grid-cols-3 xl:grid-cols-6" data-testid="health-tiles">
          <Tile icon="radio" label={t('dash.radio')} tone={radioTone(s?.radio.state)} to="/radio" testid="tile-radio"
            value={t(radioKey) === radioKey ? s?.radio.state ?? '—' : t(radioKey)}
            sub={<><bdi dir="ltr">{s?.radio.backend ?? '—'}</bdi>{s && !s.radio.physical ? ` · ${t('dash.notPhysical')}` : ''}</>} />
          <Tile icon="signal" label={t('dash.activity')} tone={act === 'tx' ? 'bad' : act === 'rx' ? 'ok' : 'idle'} value={t(actKey)} />
          <Tile icon="power" label={t('dash.txGate')} tone={tx.tone} value={t(tx.key)} to="/radio" testid="tile-tx"
            sub={s && !rxOnly ? (s.radio.tx_check.allowed ? t('tx.allowed') : <>{t('tx.blocked')}: {codeText(t, s.radio.tx_check.reason)}</>) : undefined} />
          <Tile icon="telegram" label={t('dash.telegram')} tone={svcTone(s?.telegram)} value={svcLabel(t, s?.telegram)} to="/telegram"
            sub={s?.telegram_simulated ? t('tg.mock') : undefined} />
          <Tile icon="globe" label={t('dash.internet')} tone={svcTone(s?.internet)} value={svcLabel(t, s?.internet)} to="/network"
            sub={d.data?.network.latency_ms != null ? <Ltr>{`${fmtNum(d.data.network.latency_ms)} ms`}</Ltr> : d.data?.network.simulated ? t('c.simulated') : undefined} />
          <Tile icon="network" label={t('dash.cellular')} to="/network"
            tone={cell ? svcTone(cell.state === 'connected' ? 'online' : 'unknown') : 'idle'}
            value={cell ? label(t, 'svc', cell.state ?? 'unknown') : t('dash.noModem')}
            sub={cell?.operator ? <bdi>{cell.operator}</bdi> : undefined} />
        </div>
      </section>

      <div className="grid gap-3 md:grid-cols-2 xl:grid-cols-3">
        <Card title={t('dash.lastMessage')} actions={<Link to="/messages" className="text-[11px] text-accent">{t('nav.messages')}</Link>}>
          {d.data?.last_message ? (
            <Link to={`/messages/${encodeURIComponent(d.data.last_message.station_id)}`} className="block space-y-1.5">
              <div className="flex flex-wrap items-center gap-1.5 text-xs">
                <Ltr className="font-mono font-semibold">{d.data.last_message.station_id}</Ltr>
                <OriginBadge origin={d.data.last_message.origin} />
                <StateChip state={d.data.last_message.state} />
                <span className="ms-auto text-faint">{fmtAgo(d.data.last_message.created_at, t)}</span>
              </div>
              <p className="bidi text-[14px]" dir="auto">{d.data.last_message.text}</p>
            </Link>
          ) : <Empty>{t('msg.none')}</Empty>}
        </Card>
        <Card title={t('alerts.title')}>
          {(s?.alerts.length ?? 0) === 0 ? <Empty>{t('alerts.none')}</Empty> : (
            <ul className="space-y-1.5" data-testid="dash-alerts">
              {s!.alerts.map((a, i) => (
                <li key={i} className="flex items-start gap-2 text-[13px]">
                  <Chip tone={a.level === 'error' || a.level === 'critical' ? 'bad' : a.level === 'warning' ? 'warn' : 'info'}>{levelLabel(t, a.level)}</Chip>
                  <AlertText code={a.code} text={a.text} />
                </li>
              ))}
            </ul>
          )}
          {unknown > 0 && <p data-testid="dash-unknown" className="mt-2 rounded border border-warn/40 bg-warn/10 px-2 py-1 text-xs text-warn">{t('dash.recoveryUnknown', { n: unknown })}</p>}
        </Card>
        {!rxOnly && (
          <div data-testid="dash-txqueue">
          <Card title={t('dash.queueTitle')} actions={<Link to="/radio" className="text-[11px] text-accent">{t('c.details')}</Link>}>
            <p className="flex flex-wrap gap-x-4 gap-y-1 text-[13px]">
              <Figure k={t('q.messages')} v={s?.queue.messages ?? '—'} />
              <Figure k={t('q.voice')} v={s?.queue.voice ?? '—'} />
              <Figure k={t('q.radio')} v={s?.queue.radio ?? '—'} />
              <Figure k={t('q.held')} v={s?.queue.held ?? '—'} tone={s?.queue.held ? 'warn' : undefined} />
            </p>
            {d.data?.scheduler.on_air && <p className="mt-2 text-xs text-bad blink">{t('tx.onAir')}: <Ltr>{d.data.scheduler.on_air.kind} → {d.data.scheduler.on_air.dst}</Ltr></p>}
            {d.data?.scheduler.last_result && (
              <p className="mt-2 text-[11px] text-faint">{t('radio.lastTx')}: {fmtTime(d.data.scheduler.last_result.at, locale)} · {d.data.scheduler.last_result.ok ? t('c.ok') : t('c.failed')} · <bdi>{d.data.scheduler.last_result.detail}</bdi></p>
            )}
          </Card>
          </div>
        )}
      </div>

      {positions.length > 0 && (
        <Card title={t('dash.stations')} actions={<Link to="/stations" className="text-[11px] text-accent">{t('c.all')}</Link>} bodyClass="px-0 pb-1">
          <div className="overflow-x-auto">
            <table className="tbl" data-testid="dash-stations">
              <thead><tr><th>{t('st.callsign')}</th><th>{t('st.position')}</th><th className="hidden sm:table-cell">{t('st.distance')}</th><th>{t('st.battery')}</th><th className="hidden sm:table-cell">{t('st.signal')}</th><th>{t('st.lastSeen')}</th></tr></thead>
              <tbody>
                {positions.map((p) => (
                  <tr key={p.station_id} className="cursor-pointer hover:bg-raised/50" onClick={() => nav(`/stations/${encodeURIComponent(p.station_id)}`)}>
                    <td className="whitespace-nowrap"><Ltr className="font-mono font-semibold">{p.callsign}</Ltr>{p.display_name && <span className="ms-1.5 text-muted"><bdi>{p.display_name}</bdi></span>}</td>
                    <td><PosChip status={p.status} pos={p.position} /></td>
                    <td className="hidden whitespace-nowrap sm:table-cell"><Ltr>{p.position ? `${fmtDist(p.position.distance_m)} ${fmtBearing(p.position.bearing_deg)}` : '—'}</Ltr></td>
                    <td><Battery pct={p.battery_pct} /></td>
                    <td className="hidden sm:table-cell"><Signal rssi={p.rssi_dbm} snr={p.snr_db} /></td>
                    <td className="whitespace-nowrap text-muted">{fmtAgo(p.last_seen, t)}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </Card>
      )}

      <Card title={<span data-testid="host-label">{t('cc.host')}: <bdi dir="ltr">{m?.host ?? '—'}</bdi>{m && !m.is_raspberry_pi ? ` (${t('dash.notPi')})` : ''}</span>}>
        <p className="flex flex-wrap gap-x-5 gap-y-1 text-[13px]">
          <Figure k={t('sys.cpu')} v={fmtPct(lastCpu)} />
          <Figure k={t('sys.ram')} v={fmtPct(m?.mem_used_pct)} />
          <Figure k={t('sys.temp')} v={m?.temp_c != null ? `${m.temp_c.toFixed(1)}°C` : t('sys.noSensor')}
            tone={m?.temp_c != null && m.temp_c > 75 ? 'bad' : m?.temp_c != null && m.temp_c > 65 ? 'warn' : undefined} />
          <Figure k={t('sys.disk')} v={<>{fmtPct(m?.disk?.used_pct)} <span className="font-normal text-faint">({fmtMB(m?.disk?.free_mb)} {t('sys.free')})</span></>}
            tone={m?.disk && m.disk.free_mb < 1000 ? 'warn' : undefined} />
          <Figure k={t('sys.uptime')} v={fmtDur(m?.uptime_s, t)} />
          <Figure k={t('sys.service')} v={fmtDur(m?.service_uptime_s, t)} />
          <Figure k={t('sys.db')} v={fmtMB(m?.db_mb)} />
        </p>
      </Card>

      <Card title={t('dash.recent')} actions={<Link to="/diagnostics" className="text-[11px] text-accent">{t('nav.diagnostics')}</Link>} bodyClass="px-0 pb-1">
        {d.data && d.data.recent.length === 0 ? <Empty>{t('diag.noEvents')}</Empty> : (
          <ul className="divide-y divide-line/60 text-[13px]" data-testid="recent">
            {(d.data?.recent ?? []).slice(0, 8).map((e, i) => (
              <li key={i} className="flex items-baseline gap-2 px-3 py-1">
                <span className="num w-16 shrink-0 text-faint">{fmtTime(e.at, locale)}</span>
                <span className={cls('w-24 shrink-0 truncate text-[11px] font-medium', e.level === 'error' ? 'text-bad' : e.level === 'warning' ? 'text-warn' : 'text-muted')} title={e.kind}>{label(t, 'kind', e.kind)}</span>
                <span className="bidi min-w-0 flex-1 truncate" dir="auto">{e.message}</span>
              </li>
            ))}
          </ul>
        )}
      </Card>
      </>)}
    </div>
  );
}
