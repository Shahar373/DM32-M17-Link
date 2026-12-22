// SPDX-License-Identifier: MIT
// RC2.2 telemetry card (experimental). A value the station did not send, or that cannot be computed, is shown as
// "unavailable" with its reason: never a zero, a default or a value taken from another field. The GPS fix time and
// the gateway's reception time are separate rows, and the fix age comes only from the fix time.
import { Link } from 'react-router-dom';
import { API } from '../api/client';
import { useResource } from '../api/live';
import type { TelemetryCard, TmValue } from '../api/types';
import type { Key } from '../i18n/en';
import { usePrefs } from '../lib/prefs';
import { fmtBearing, fmtDateTime, fmtDist, fmtDur, fmtNum, fmtSpeed } from '../lib/format';
import { Card, Chip, ErrorNote, Ltr } from './ui';
import { label } from '../lib/labels';
import type { Rc23Reports } from '../api/types';
import { Icon } from './Icon';

export const TM_EVENTS = ['position.new', 'station.update', 'telemetry.rc23'];

export function useTelemetry(id: string | null) {
  return useResource<TelemetryCard>(id ? `/stations/${encodeURIComponent(id)}/telemetry` : null,
    { events: TM_EVENTS, debounce: 1500, interval: 15000 });
}

function Unavailable({ reason }: { reason?: string }) {
  const { t } = usePrefs();
  const k = `tm.r.${reason ?? 'no_data'}` as Key;
  return <span className="text-faint" data-unavailable={reason ?? 'no_data'}>{t('tm.unavailable')} <span className="text-[11px]">({t(k)})</span></span>;
}

function Row({ k, v, fmt, testid, text }: { k: Key; v: TmValue<number | string>; fmt: (x: never) => string; testid: string; text?: boolean }) {
  const { t } = usePrefs();
  return (<>
    <dt>{t(k)}</dt>
    <dd data-testid={`tm-${testid}`} data-available={v.available ? '1' : '0'} style={v.available ? undefined : { whiteSpace: 'normal' }}>
      {v.available && v.value != null ? (<>
        {text ? <bdi>{fmt(v.value as never)}</bdi> : <Ltr>{fmt(v.value as never)}</Ltr>}
        {v.provenance && <span className="ms-1.5 text-[10px] text-faint">{t(`tm.p.${v.provenance}` as Key)}</span>}
      </>) : <Unavailable reason={v.reason} />}
    </dd>
  </>);
}

function Group({ k, children }: { k: Key; children: React.ReactNode }) {
  const { t } = usePrefs();
  return (<div className="min-w-0"><h3 className="mb-1 border-b border-line pb-0.5 text-xs font-semibold text-muted">{t(k)}</h3><dl className="kv">{children}</dl></div>);
}

/** Device telemetry (DT1) is counted apart from position reports: a station can report its battery without a fix. */
function ReportCounts({ id, positions }: { id: string; positions: number }) {
  const { t } = usePrefs();
  const r = useResource<Rc23Reports>(`/stations/${encodeURIComponent(id)}/telemetry/reports?kind=dt1&limit=5000`,
    { events: TM_EVENTS, debounce: 2000 });
  return (
    <p className="mb-2 flex flex-wrap gap-x-3 text-xs text-muted">
      <span data-testid="tm-pos-count" data-count={positions}>{t('cc.posReports', { n: positions })}</span>
      {r.data && <span data-testid="tm-dt1-count" data-count={r.data.reports.length}>{t('cc.devReports', { n: r.data.reports.length })}</span>}
    </p>
  );
}

export function TelemetryCardView({ id, compact, title, bare }: { id: string; compact?: boolean; title?: string; bare?: boolean }) {
  const { t, locale } = usePrefs();
  const r = useTelemetry(id);
  const c = r.data;
  const exp = (f: string) => `${API}/stations/${encodeURIComponent(id)}/telemetry/export?fmt=${f}`;
  const dur = (s: number) => fmtDur(s, t);
  const ub = c?.fix_time_kind === 'd1_upper_bound';
  const inner = (<>
      <ErrorNote error={r.error} />
      {c && (
        <div data-testid="telemetry-card">
          <ReportCounts id={id} positions={c.reports} />
          {c.protocol && <p className="mb-2 text-[11px] text-faint">{label(t, 'proto', c.protocol)}</p>}
          <div className={compact || bare ? 'space-y-3' : 'grid items-start gap-x-6 gap-y-3 sm:grid-cols-2'}>
            <Group k="grp.device">
              <Row k="tm.battery" v={c.battery_pct} fmt={(x: number) => `${fmtNum(x)}%`} testid="battery" />
              {c.battery_mv && <Row k="tm.batteryV" v={c.battery_mv} fmt={(x: number) => `${fmtNum(x / 1000, 2)} V`} testid="batteryv" />}
              {c.gps_state && <Row k="tm.gps" v={c.gps_state} fmt={(x: string) => t(`tm.gps.${x}` as Key)} testid="gps" text />}
              <Row k="tm.satellites" v={c.satellites} fmt={(x: number) => fmtNum(x)} testid="satellites" />
              {c.tx_power && <Row k="tm.txPower" v={c.tx_power} fmt={(x: string) => t(`tm.pw.${x}` as Key)} testid="txpower" text />}
              {c.uptime_s && <Row k="tm.uptime" v={c.uptime_s} fmt={(x: number) => `${c.uptime_s?.longer ? '> ' : ''}${dur(x)}`} testid="uptime" />}
              {c.station_name?.available && <Row k="tm.name" v={c.station_name} fmt={(x: string) => x} testid="name" text />}
            </Group>
            <Group k="grp.link">
              <Row k="tm.rssi" v={c.rssi_dbm} fmt={(x: number) => `${fmtNum(x)} dBm`} testid="rssi" />
              <Row k="tm.snr" v={c.snr_db} fmt={(x: number) => `${fmtNum(x, 1)} dB`} testid="snr" />
              {c.remote_rssi_dbm && <Row k="tm.remoteRssi" v={c.remote_rssi_dbm} fmt={(x: number) => `${fmtNum(x)} dBm`} testid="remoterssi" />}
              {c.remote_rssi_dbm && <dd className="col-span-2 text-[11px] text-faint" style={{ whiteSpace: 'normal' }} data-testid="tm-rssi-note">{t('tm.rssiNote')}</dd>}
            </Group>
            <Group k="grp.position">
              <Row k="tm.distance" v={c.distance_m} fmt={(x: number) => fmtDist(x)} testid="distance" />
              <Row k="tm.bearing" v={c.bearing_deg} fmt={(x: number) => `${fmtBearing(x)}${c.bearing_deg.cardinal ? ` ${c.bearing_deg.cardinal}` : ''}`} testid="bearing" />
              <Row k="tm.movement" v={c.movement} fmt={(x: string) => t(`tm.m.${x}` as Key)} testid="movement" text />
              <Row k="tm.speed" v={c.speed_mps} fmt={(x: number) => fmtSpeed(x)} testid="speed" />
              <Row k="tm.altitude" v={c.altitude_m} fmt={(x: number) => `${fmtNum(x)} m`} testid="altitude" />
              <Row k="tm.altDiff" v={c.altitude_diff_m} fmt={(x: number) => `${x > 0 ? '+' : ''}${fmtNum(x)} m`} testid="altdiff" />
              <Row k="tm.cumulative" v={c.cumulative_distance_m} fmt={(x: number) => fmtDist(x)} testid="cumulative" />
              <Row k="tm.accuracy" v={c.accuracy_m} fmt={(x: number) => `±${fmtNum(x)} m`} testid="accuracy" />
              {c.fix_type && <Row k="tm.fixType" v={c.fix_type} fmt={(x: string) => t(`tm.fix.${x}` as Key)} testid="fixtype" text />}
              <Row k="tm.status" v={c.position_status} fmt={(x: string) => `${t(`pos.${x}` as Key)} · ${t(`tm.basis.${c.position_status.basis ?? 'fix_time'}` as Key)}`} testid="status" text />
              {c.no_fix_since.available && <Row k="tm.noFixSince" v={c.no_fix_since} fmt={(x: number) => fmtDateTime(x, locale)} testid="nofix" />}
            </Group>
            <Group k="grp.time">
              <Row k="tm.lastRx" v={c.last_rx_time} fmt={(x: number) => fmtDateTime(x, locale)} testid="lastrx" />
              {c.last_comm_time && <Row k="tm.lastComm" v={c.last_comm_time} fmt={(x: number) => fmtDateTime(x, locale)} testid="lastcomm" />}
              <Row k="tm.fixTime" v={c.fix_time} fmt={(x: number) => `${ub ? '≤ ' : ''}${fmtDateTime(x, locale)}`} testid="fixtime" />
              <Row k="tm.fixAge" v={c.fix_age_s} fmt={(x: number) => `${ub ? '≥ ' : ''}${dur(x)}`} testid="fixage" />
              <Row k="tm.reportAge" v={c.report_age_s} fmt={dur} testid="reportage" />
              {c.telemetry_age_s && <Row k="tm.telAge" v={c.telemetry_age_s} fmt={dur} testid="telage" />}
              {ub && <dd className="col-span-2 whitespace-normal break-words text-[11px] text-faint" data-testid="tm-fix-bound" style={{ whiteSpace: "normal" }}>{t('tm.d1Bound')}</dd>}
            </Group>
          </div>
          {!compact && (
            <div className="mt-2 flex flex-wrap items-center gap-1.5 border-t border-line pt-2">
              <span className="text-xs text-muted">{t('tm.export')}:</span>
              {['csv', 'geojson', 'gpx'].map((f) => (
                <a key={f} className="btn btn-sm" href={exp(f)} download data-testid={`tm-export-${f}`}><Icon name="download" size={13} />{f.toUpperCase()}</a>
              ))}
            </div>
          )}
        </div>
      )}
  </>);
  if (bare) return inner;
  return (
    <Card title={<span className="inline-flex items-center gap-2">{title ?? t('tm.title')}{c?.simulated && <Chip tone="sim">{t('c.simulated')}</Chip>}</span>}
      actions={!compact && <Link className="btn btn-sm" to={`/stations/${encodeURIComponent(id)}/telemetry`} data-testid="tm-open-history"><Icon name="map" size={13} />{t('tm.openHistory')}</Link>}
      className={compact ? '' : 'lg:col-span-2'}>
      {inner}
    </Card>
  );
}
