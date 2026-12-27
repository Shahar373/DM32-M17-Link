// SPDX-License-Identifier: MIT
// The control center's main card: one station, with last heard, position, device GPS and telemetry freshness kept as
// four separate facts. A value that was not received or measured says so; nothing is filled in.
import { useState, type ReactNode } from 'react';
import { Link } from 'react-router-dom';
import { useResource, useTick } from '../api/live';
import type { Rc23Reports, Station, TmValue } from '../api/types';
import { usePrefs } from '../lib/prefs';
import { fmtAgo, fmtBearing, fmtDist, fmtDur, fmtNum, cls, ageOf } from '../lib/format';
import { deviceGps, freshness, heardState, positionState, FRESH_TONE, GPS_TONE, HEARD_TONE, POSITION_TONE } from '../lib/station';
import { useThresholds } from '../lib/useThresholds';
import { Chip, Dot, ErrorNote, Ltr, TEXT, type Tone } from './ui';
import { Battery } from './station';
import { Icon } from './Icon';
import { TelemetryCardView, useTelemetry, TM_EVENTS } from './Telemetry';
import type { Key } from '../i18n/en';

const val = <T,>(v: TmValue<T> | undefined): T | null => (v?.available ? v.value : null);

function State({ title, tone, value, sub, testid, state }: { title: string; tone: Tone; value: ReactNode; sub?: ReactNode;
  testid: string; state: string }) {
  return (
    <div className="min-w-0 rounded-md border border-line bg-panel2 px-2.5 py-2" data-testid={testid} data-state={state}>
      <div className="text-[11px] text-muted">{title}</div>
      <div className={cls('flex items-center gap-1.5 text-sm font-semibold leading-5', tone === 'idle' ? 'text-muted' : TEXT[tone])}>
        <Dot tone={tone} /><span className="min-w-0">{value}</span>
      </div>
      {sub && <div className="mt-0.5 text-[11px] leading-4 text-faint">{sub}</div>}
    </div>
  );
}

function Measure({ k, value, note, testid }: { k: string; value: ReactNode; note?: ReactNode; testid: string }) {
  return (
    <div className="flex flex-wrap items-baseline justify-between gap-x-3 py-1" data-testid={testid}>
      <span className="text-[13px] text-muted">{k}</span>
      <span className="text-end text-[13px]">{value}{note && <span className="ms-1.5 text-[11px] text-faint">{note}</span>}</span>
    </div>
  );
}

export function FieldStation({ id, isField }: { id: string; isField: boolean }) {
  const { t } = usePrefs();
  useTick(5000);
  const th = useThresholds();
  const [all, setAll] = useState(false);
  const r = useTelemetry(id);
  const st = useResource<Station>(`/stations/${encodeURIComponent(id)}`, { events: ['station.update', ...TM_EVENTS], debounce: 1500, interval: 30000 });
  const dt = useResource<Rc23Reports>(`/stations/${encodeURIComponent(id)}/telemetry/reports?kind=dt1&limit=1`, { events: TM_EVENTS, debounce: 1500 });
  const any = useResource<Rc23Reports>(`/stations/${encodeURIComponent(id)}/telemetry/reports?limit=50`, { events: TM_EVENTS, debounce: 1500 });
  const c = r.data, s = st.data;
  const report = dt.data?.reports[0];
  const heardAge = ageOf(s?.last_seen ?? val(c?.last_comm_time));
  const heard = heardState(heardAge, th);
  const p = s?.position ?? null;
  const pos = positionState(s?.position_status ?? (val(c?.position_status) as never), val(c?.no_fix_since));
  const telAge = ageOf(report?.rx_time);
  const tel = freshness(telAge, th);
  const gps = deviceGps(val(c?.gps_state));
  const sats = val(c?.satellites);
  const pct = val(c?.battery_pct), mv = val(c?.battery_mv);
  const charging = report?.fields?.charging as string | null | undefined;
  const level = any.data?.reports.find((x) => x.local_level_dbfs != null);
  const remote = val(c?.remote_rssi_dbm);
  const basis = s?.rssi_basis;
  const name = s?.display_name;

  return (
    <section className="card flex min-w-0 flex-col" data-testid="field-station">
      <header className="flex flex-wrap items-center gap-x-2 gap-y-1 px-3 pt-3">
        <h2 className="text-xs font-semibold text-muted">{t(isField ? 'cc.field' : 'cc.latest')}</h2>
        {(c?.simulated || s?.simulated) && <Chip tone="sim">{t('c.simulated')}</Chip>}
        <span className="ms-auto flex gap-1.5">
          <Link className="btn btn-sm" to={`/map?station=${encodeURIComponent(id)}`}><Icon name="map" size={13} />{t('nav.map')}</Link>
          <Link className="btn btn-sm" to={`/stations/${encodeURIComponent(id)}/telemetry`} data-testid="tm-open-history">{t('tm.openHistory')}</Link>
        </span>
      </header>
      {/* a configured field station that was never heard is not an error: the card says "never" */}
      <ErrorNote error={[r.error, st.error].find((e) => e && e.status !== 404) ?? null} />
      <div className="flex flex-wrap items-end gap-x-4 gap-y-1 px-3 pb-2 pt-1">
        <div className="min-w-0">
          <Ltr className="font-mono text-2xl font-bold">{id}</Ltr>
          {name && <bdi className="ms-2 text-muted">{name}</bdi>}
        </div>
        <div className={cls('ms-auto flex items-center gap-2', heard === 'never' ? 'text-muted' : TEXT[HEARD_TONE[heard]])} data-testid="cc-heard" data-state={heard}>
          <Dot tone={HEARD_TONE[heard]} />
          <span className="text-[11px]">{t(`cc.heard.${heard}`)}</span>
          <span className="num text-lg font-semibold">{heardAge == null ? '—' : fmtAgo(s?.last_seen ?? val(c?.last_comm_time), t)}</span>
        </div>
      </div>

      <div className="grid grid-cols-2 gap-2 px-3">
        <State testid="cc-position" state={pos} title={t('cc.position')} tone={POSITION_TONE[pos]} value={t(`cc.pos.${pos}`)}
          sub={p ? t('cc.received', { d: fmtAgo(p.rx_time ?? p.time, t) }) : undefined} />
        <State testid="cc-gps" state={gps} title={t('cc.gps')} tone={tel === 'stale' && gps !== 'unreported' ? 'idle' : GPS_TONE[gps]} value={t(`cc.gps.${gps}`)}
          sub={gps === 'unreported' ? undefined : <>{t('cc.asOf', { d: fmtAgo(report?.rx_time, t) })}{sats != null && <> · {t('cc.satellites', { n: sats })}</>}</>} />
        <State testid="cc-telemetry" state={tel} title={t('cc.telemetry')} tone={FRESH_TONE[tel]} value={t(`cc.tm.${tel}`)}
          sub={report ? t('cc.received', { d: fmtAgo(report.rx_time, t) }) : undefined} />
        <State testid="cc-battery" state={pct == null && mv == null ? 'unknown' : 'known'} title={t('cc.battery')}
          tone={pct == null ? 'idle' : tel === 'stale' ? 'idle' : pct < 20 ? 'bad' : pct < 40 ? 'warn' : 'ok'}
          value={pct == null && mv == null ? t('cc.notReported') : <span className="inline-flex flex-wrap items-center gap-2">{pct != null && <Battery pct={pct} />}{mv != null && <Ltr>{fmtNum(Number(mv) / 1000, 2)} V</Ltr>}</span>}
          sub={charging === 'charging' ? t('cc.charging') : undefined} />
      </div>

      <div className="mt-2 divide-y divide-line/60 px-3">
        <Measure testid="cc-gw-signal" k={t('cc.gwHears')}
          value={s?.rssi_dbm != null || s?.snr_db != null
            ? <Ltr>{[s.rssi_dbm != null && `RSSI ${fmtNum(s.rssi_dbm)} dBm`, s.snr_db != null && `SNR ${fmtNum(s.snr_db, 1)} dB`].filter(Boolean).join(' · ')}</Ltr>
            : level ? <Ltr>{fmtNum(level.local_level_dbfs, 1)} dBFS</Ltr> : <span className="text-faint">{t('cc.notMeasured')}</span>}
          note={s?.rssi_dbm != null || s?.snr_db != null
            ? <>{basis === 'estimated' ? `${t('cc.estimated')} · ` : basis === 'calibrated' ? `${t('cc.calibrated')} · ` : ''}{t('cc.measured', { d: fmtAgo(s.link_at, t) })}</>
            : level ? <>{t('cc.level')} · {t('cc.measured', { d: fmtAgo(level.rx_time, t) })}</> : undefined} />
        <Measure testid="cc-remote-signal" k={t('cc.stationHears')}
          value={remote != null ? <Ltr>RSSI {fmtNum(remote)} dBm</Ltr> : <span className="text-faint">{t('cc.notReported')}</span>}
          note={remote != null ? t('cc.asOf', { d: fmtAgo(Number(c?.remote_rssi_dbm?.measured_at_rx), t) }) : undefined} />
        <Measure testid="cc-last-position" k={t('cc.lastPosition')}
          value={p ? (p.lat == null ? <span className="text-faint">{t('loc.hidden')}</span> : <Ltr>{p.lat.toFixed(5)}, {p.lon.toFixed(5)}</Ltr>) : <span className="text-faint">{t('cc.pos.missing')}</span>}
          note={p ? (p.distance_m != null ? <Ltr>{fmtDist(p.distance_m)} · {fmtBearing(p.bearing_deg)}</Ltr> : undefined) : t('cc.noPosition')} />
        {val(c?.uptime_s) != null && <Measure testid="cc-uptime" k={t('tm.uptime')} value={<Ltr>{fmtDur(Number(val(c?.uptime_s)), t)}</Ltr>} />}
      </div>

      <details className="mt-1 border-t border-line" open={all} onToggle={(e) => setAll(e.currentTarget.open)}>
        <summary className="cursor-pointer px-3 py-2 text-[13px] text-accent" data-testid="cc-all-fields">{t('cc.allFields' as Key)}</summary>
        {all && <div className="px-3 pb-3"><TelemetryCardView id={id} bare stationAllows={st.data?.allow_location} /></div>}
      </details>
    </section>
  );
}
