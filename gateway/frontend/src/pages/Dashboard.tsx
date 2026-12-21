// SPDX-License-Identifier: MIT
import { Link, useNavigate } from 'react-router-dom';
import { useLive, useResource, useTick } from '../api/live';
import type { Dashboard as D, MetricRow, Network as N } from '../api/types';
import { usePrefs } from '../lib/prefs';
import { Card, Chip, Dot, Empty, ErrorNote, Ltr, PageHeader, SimBadge, Stat, type Tone } from '../components/ui';
import { MapView } from '../components/MapView';
import { StateChip, OriginBadge } from '../components/StateChip';
import { PosChip, Battery, Signal } from '../components/station';
import { radioTone, svcTone, svcLabel, txView, levelLabel } from '../components/StatusBar';
import { Sparkline } from '../components/charts';
import { FieldOverview } from '../components/Telemetry';
import { Icon, type IconName } from '../components/Icon';
import { cls, fmtAgo, fmtDur, fmtMB, fmtNum, fmtPct, fmtTime, fmtDist, fmtBearing } from '../lib/format';
import type { Key } from '../i18n/en';

function Tile({ icon, label, value, sub, tone, testid, to }: { icon: IconName; label: string; value: React.ReactNode;
  sub?: React.ReactNode; tone: Tone; testid?: string; to?: string }) {
  const body = (
    <div className="card flex h-full items-start gap-2.5 p-2.5 hover:border-accent/40" data-testid={testid}>
      <div className="mt-0.5 rounded-md bg-raised p-1.5 text-muted"><Icon name={icon} size={16} /></div>
      <div className="min-w-0 flex-1">
        <div className="truncate text-[11px] text-muted">{label}</div>
        <div className="flex items-center gap-1.5 text-[14px] font-semibold"><Dot tone={tone} /><span className="truncate">{value}</span></div>
        {sub && <div className="truncate text-[11px] text-faint">{sub}</div>}
      </div>
    </div>
  );
  return to ? <Link to={to} className="block min-w-0">{body}</Link> : body;
}

export function Dashboard() {
  const { t, locale } = usePrefs();
  const lv = useLive();
  const nav = useNavigate();
  useTick(5000);
  const d = useResource<D>('/dashboard', { events: ['message.', 'voice.', 'station.update', 'status', 'radio.tx', 'system.metrics', 'log', 'alert', 'position.new'], debounce: 1200 });
  const net = useResource<N>('/network', { events: ['network.state'], interval: 30000 });
  const sys = useResource<{ history: MetricRow[] }>('/system', { events: ['system.metrics'], debounce: 2000 });
  const s = lv.status ?? d.data?.status ?? null;
  const m = d.data?.metrics;
  const tx = txView(s, lv.statusAt);
  const act = lv.activityAt && Date.now() - lv.activityAt < 3000 ? lv.activity : 'idle';
  const actKey = (act === 'tx' ? 'act.tx' : act === 'rx' ? 'act.rx' : 'act.idle') as Key;
  const cell = net.data?.cellular ?? [];
  const hist = sys.data?.history ?? [];
  const sim = !!s?.radio.simulated;
  const radioKey = `rstate.${s?.radio.state}` as Key;

  return (
    <div className="space-y-3">
      <PageHeader title={t('nav.dashboard')} sub={s ? <><Ltr>{s.gateway.callsign}</Ltr> · <bdi>{s.gateway.name}</bdi></> : undefined}
        actions={sim ? <SimBadge /> : undefined} />
      <ErrorNote error={d.error} />

      <div className="grid grid-cols-2 gap-2 sm:grid-cols-3 xl:grid-cols-6" data-testid="health-tiles">
        <Tile icon="radio" label={t('dash.radio')} tone={radioTone(s?.radio.state)} to="/radio" testid="tile-radio"
          value={t(radioKey) === radioKey ? s?.radio.state ?? '—' : t(radioKey)}
          sub={<><bdi dir="ltr">{s?.radio.backend ?? '—'}</bdi>{s && !s.radio.physical ? ` · ${t('dash.notPhysical')}` : ''}</>} />
        <Tile icon="signal" label={t('dash.activity')} tone={act === 'tx' ? 'bad' : act === 'rx' ? 'ok' : 'idle'} value={t(actKey)}
          sub={`${t('dash.queue')}: ${s ? s.queue.radio : '—'}`} />
        <Tile icon="power" label={t('dash.txGate')} tone={tx.tone} value={t(tx.key)} to="/radio"
          sub={s ? (s.radio.tx_check.allowed ? t('tx.allowed') : `${t('tx.blocked')}: ${s.radio.tx_check.reason}`) : undefined} />
        <Tile icon="telegram" label={t('dash.telegram')} tone={svcTone(s?.telegram)} value={svcLabel(t, s?.telegram)} to="/telegram"
          sub={s?.telegram_simulated ? t('tg.mockLong') : undefined} />
        <Tile icon="globe" label={t('dash.internet')} tone={svcTone(s?.internet)} value={svcLabel(t, s?.internet)} to="/network"
          sub={d.data?.network.latency_ms != null ? <Ltr>{`${fmtNum(d.data.network.latency_ms)} ms`}</Ltr> : d.data?.network.simulated ? t('c.simulated') : undefined} />
        <Tile icon="network" label={t('dash.cellular')} to="/network"
          tone={cell.length ? svcTone(String((cell[0] as { state?: string }).state ?? 'unknown') === 'connected' ? 'online' : 'unknown') : 'idle'}
          value={cell.length ? String((cell[0] as { state?: string }).state ?? t('c.unknown')) : t('dash.noModem')}
          sub={cell.length ? String((cell[0] as { operator?: string }).operator ?? '') : undefined} />
      </div>

      <div className="grid gap-3 lg:grid-cols-3">
        <Card title={<>{t('dash.telemetry')} <span className="ms-1 normal-case tracking-normal text-faint" data-testid="host-label">· {t('dash.host')}: <bdi dir="ltr">{m?.host ?? '—'}</bdi>{m && !m.is_raspberry_pi ? ` (${t('dash.notPi')})` : ''}</span></>}
          className="lg:col-span-2">
          <div className="grid grid-cols-3 gap-3 sm:grid-cols-6">
            <Stat label={t('sys.cpu')} value={fmtPct(m?.cpu_pct)} sub={<span className="text-accent"><Sparkline values={hist.map((h) => h.cpu_pct)} width={70} height={16} min={0} max={100} label={t('sys.cpu')} /></span>} />
            <Stat label={t('sys.ram')} value={fmtPct(m?.mem_used_pct)} sub={<span dir="ltr">{t('sys.rss')} {fmtMB(m?.rss_mb)}</span>} />
            <Stat label={t('sys.temp')} value={m?.temp_c != null ? `${m.temp_c.toFixed(1)}°C` : '—'} sub={m?.temp_c == null ? t('sys.noSensor') : undefined}
              tone={m?.temp_c != null && m.temp_c > 75 ? 'bad' : m?.temp_c != null && m.temp_c > 65 ? 'warn' : undefined} />
            <Stat label={t('sys.disk')} value={fmtPct(m?.disk?.used_pct)} sub={<span dir="ltr">{fmtMB(m?.disk?.free_mb)} {t('sys.free')}</span>}
              tone={m?.disk && m.disk.free_mb < 1000 ? 'warn' : undefined} />
            <Stat label={t('sys.uptime')} value={fmtDur(m?.uptime_s, t)} sub={`${t('sys.service')} ${fmtDur(m?.service_uptime_s, t)}`} />
            <Stat label={t('sys.db')} value={fmtMB(m?.db_mb)} sub={m?.load ? <span dir="ltr">load {m.load.map((x) => x.toFixed(2)).join(' ')}</span> : undefined} />
          </div>
        </Card>
        <Card title={t('dash.queueTitle')} actions={<Link to="/radio" className="text-[11px] text-accent">{t('c.details')}</Link>}>
          <div className="grid grid-cols-4 gap-2">
            <Stat label={t('q.messages')} value={s?.queue.messages ?? '—'} />
            <Stat label={t('q.voice')} value={s?.queue.voice ?? '—'} />
            <Stat label={t('q.radio')} value={s?.queue.radio ?? '—'} />
            <Stat label={t('q.held')} value={s?.queue.held ?? '—'} tone={s?.queue.held ? 'warn' : undefined} />
          </div>
          {d.data?.scheduler.on_air && <p className="mt-2 text-xs text-bad blink">{t('tx.onAir')}: <Ltr>{d.data.scheduler.on_air.kind} → {d.data.scheduler.on_air.dst}</Ltr></p>}
          {d.data?.scheduler.last_result && (
            <p className="mt-2 truncate text-[11px] text-faint">{t('radio.lastTx')}: {fmtTime(d.data.scheduler.last_result.at, locale)} · {d.data.scheduler.last_result.ok ? t('c.ok') : t('c.failed')} · <bdi>{d.data.scheduler.last_result.detail}</bdi></p>
          )}
        </Card>
      </div>

      <div className="grid gap-3 lg:grid-cols-3">
        <Card title={t('dash.stations')} className="lg:col-span-2" actions={<Link to="/stations" className="text-[11px] text-accent">{t('c.all')}</Link>} bodyClass="px-0 pb-1">
          {!d.data ? null : d.data.positions.length === 0 ? <Empty>{t('st.none')}</Empty> : (
            <div className="overflow-x-auto">
              <table className="tbl" data-testid="dash-stations">
                <thead><tr><th>{t('st.callsign')}</th><th>{t('st.position')}</th><th className="hidden sm:table-cell">{t('st.distance')}</th><th>{t('st.battery')}</th><th className="hidden sm:table-cell">{t('st.signal')}</th><th>{t('st.lastSeen')}</th></tr></thead>
                <tbody>
                  {d.data.positions.map((p) => (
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
          )}
        </Card>
        <Card title={t('nav.map')} actions={<Link to="/map" className="text-[11px] text-accent">{t('c.open')}</Link>} bodyClass="p-0">
          {d.data && <MapView compact stations={d.data.positions} gateway={null} className="relative h-56 overflow-hidden rounded-b-lg lg:h-full lg:min-h-[14rem]"
            onSelect={(id) => nav(`/map?station=${encodeURIComponent(id)}`)} />}
        </Card>
      </div>

      <div className="grid gap-3 lg:grid-cols-3">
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
        <FieldOverview />
        <Card title={t('dash.lastPosition')}>
          {d.data?.last_position?.position ? (() => {
            const lp = d.data.last_position;
            const p = lp.position!;
            return (
              <dl className="kv">
                <dt>{t('st.callsign')}</dt><dd><Ltr className="font-mono font-semibold">{lp.callsign}</Ltr></dd>
                <dt>{t('st.position')}</dt><dd><PosChip status={lp.status} pos={p} /></dd>
                <dt>{t('map.coords')}</dt><dd><Ltr>{p.lat.toFixed(5)}, {p.lon.toFixed(5)}</Ltr></dd>
                <dt>{t('map.fromGw')}</dt><dd><Ltr>{fmtDist(p.distance_m)} · {fmtBearing(p.bearing_deg)}</Ltr></dd>
                <dt>{p.fix_known ? t('map.fixTime') : t('map.rxTime')}</dt><dd>{fmtTime(p.time, locale)} <span className="text-faint">({fmtAgo(p.time, t)})</span></dd>
              </dl>
            );
          })() : <Empty>{t('map.noPositions')}</Empty>}
        </Card>
        <Card title={t('alerts.title')}>
          {(s?.alerts.length ?? 0) === 0 ? <Empty>{t('alerts.none')}</Empty> : (
            <ul className="space-y-1.5" data-testid="dash-alerts">
              {s!.alerts.map((a, i) => (
                <li key={i} className="flex items-start gap-2 text-[13px]">
                  <Chip tone={a.level === 'error' || a.level === 'critical' ? 'bad' : a.level === 'warning' ? 'warn' : 'info'}>{levelLabel(t, a.level)}</Chip>
                  <span className="bidi min-w-0" dir="auto">{a.text}</span>
                </li>
              ))}
            </ul>
          )}
          {d.data && (d.data.recovery.messages.delivery_unknown > 0 || d.data.recovery.voice.delivery_unknown > 0) && (
            <p className="mt-2 rounded border border-warn/40 bg-warn/10 px-2 py-1 text-xs text-warn">
              {t('dash.recoveryUnknown', { n: d.data.recovery.messages.delivery_unknown + d.data.recovery.voice.delivery_unknown })}
            </p>
          )}
        </Card>
      </div>

      <Card title={t('dash.recent')} actions={<Link to="/diagnostics" className="text-[11px] text-accent">{t('nav.diagnostics')}</Link>} bodyClass="px-0 pb-1">
        {d.data && d.data.recent.length === 0 ? <Empty>{t('diag.noEvents')}</Empty> : (
          <ul className="divide-y divide-line/60 text-[13px]" data-testid="recent">
            {(d.data?.recent ?? []).slice(0, 10).map((e, i) => (
              <li key={i} className="flex items-baseline gap-2 px-3 py-1">
                <span className="num w-16 shrink-0 text-faint">{fmtTime(e.at, locale)}</span>
                <span className={cls('w-16 shrink-0 text-[11px] font-medium', e.level === 'error' ? 'text-bad' : e.level === 'warning' ? 'text-warn' : 'text-muted')}>{e.kind}</span>
                <span className="bidi min-w-0 flex-1 truncate" dir="auto">{e.message}</span>
              </li>
            ))}
          </ul>
        )}
      </Card>
    </div>
  );
}
