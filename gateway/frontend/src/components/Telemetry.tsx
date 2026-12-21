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
import { Icon } from './Icon';

export const TM_EVENTS = ['position.new', 'station.update'];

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
    <dd data-testid={`tm-${testid}`} data-available={v.available ? '1' : '0'}>
      {v.available && v.value != null ? (<>
        {text ? <bdi>{fmt(v.value as never)}</bdi> : <Ltr>{fmt(v.value as never)}</Ltr>}
        {v.provenance && <span className="ms-1.5 text-[10px] text-faint">{t(`tm.p.${v.provenance}` as Key)}</span>}
      </>) : <Unavailable reason={v.reason} />}
    </dd>
  </>);
}

export function TelemetryCardView({ id, compact }: { id: string; compact?: boolean }) {
  const { t, locale } = usePrefs();
  const r = useTelemetry(id);
  const c = r.data;
  const exp = (f: string) => `${API}/stations/${encodeURIComponent(id)}/telemetry/export?fmt=${f}`;
  const dur = (s: number) => fmtDur(s, t);
  return (
    <Card title={<span className="inline-flex items-center gap-2">{t('tm.title')}{c?.simulated && <Chip tone="sim">{t('c.simulated')}</Chip>}</span>}
      actions={!compact && <Link className="btn btn-sm" to={`/stations/${encodeURIComponent(id)}/telemetry`} data-testid="tm-open-history"><Icon name="map" size={13} />{t('tm.openHistory')}</Link>}
      className={compact ? '' : 'lg:col-span-2'}>
      <ErrorNote error={r.error} />
      {c && (
        <div data-testid="telemetry-card">
          <p className="mb-1 text-[11px] text-faint">{t('tm.reports', { n: c.reports })}{c.protocol ? <> · <Ltr>{c.protocol}</Ltr></> : null}</p>
          <dl className={compact ? 'kv' : 'kv sm:grid-cols-[auto_1fr_auto_1fr]'}>
            <Row k="tm.distance" v={c.distance_m} fmt={(x: number) => fmtDist(x)} testid="distance" />
            <Row k="tm.bearing" v={c.bearing_deg} fmt={(x: number) => `${fmtBearing(x)}${c.bearing_deg.cardinal ? ` ${c.bearing_deg.cardinal}` : ''}`} testid="bearing" />
            <Row k="tm.movement" v={c.movement} fmt={(x: string) => t(`tm.m.${x}` as Key)} testid="movement" text />
            <Row k="tm.speed" v={c.speed_mps} fmt={(x: number) => fmtSpeed(x)} testid="speed" />
            <Row k="tm.altitude" v={c.altitude_m} fmt={(x: number) => `${fmtNum(x)} m`} testid="altitude" />
            <Row k="tm.altDiff" v={c.altitude_diff_m} fmt={(x: number) => `${x > 0 ? '+' : ''}${fmtNum(x)} m`} testid="altdiff" />
            <Row k="tm.cumulative" v={c.cumulative_distance_m} fmt={(x: number) => fmtDist(x)} testid="cumulative" />
            <Row k="tm.lastRx" v={c.last_rx_time} fmt={(x: number) => fmtDateTime(x, locale)} testid="lastrx" />
            <Row k="tm.reportAge" v={c.report_age_s} fmt={dur} testid="reportage" />
            <Row k="tm.fixTime" v={c.fix_time} fmt={(x: number) => fmtDateTime(x, locale)} testid="fixtime" />
            <Row k="tm.fixAge" v={c.fix_age_s} fmt={dur} testid="fixage" />
            <Row k="tm.status" v={c.position_status} fmt={(x: string) => `${t(`pos.${x}` as Key)} · ${t(`tm.basis.${c.position_status.basis ?? 'fix_time'}` as Key)}`} testid="status" text />
            {c.no_fix_since.available && <Row k="tm.noFixSince" v={c.no_fix_since} fmt={(x: number) => fmtDateTime(x, locale)} testid="nofix" />}
            <Row k="tm.rssi" v={c.rssi_dbm} fmt={(x: number) => `${fmtNum(x)} dBm`} testid="rssi" />
            <Row k="tm.snr" v={c.snr_db} fmt={(x: number) => `${fmtNum(x, 1)} dB`} testid="snr" />
            <Row k="tm.accuracy" v={c.accuracy_m} fmt={(x: number) => `±${fmtNum(x)} m`} testid="accuracy" />
            <Row k="tm.satellites" v={c.satellites} fmt={(x: number) => fmtNum(x)} testid="satellites" />
            <Row k="tm.battery" v={c.battery_pct} fmt={(x: number) => `${fmtNum(x)}%`} testid="battery" />
          </dl>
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
    </Card>
  );
}
