// SPDX-License-Identifier: MIT
import { useEffect, useState } from 'react';
import { Link, useParams } from 'react-router-dom';
import { api } from '../api/client';
import { useResource, useTick } from '../api/live';
import type { Station } from '../api/types';
import { usePrefs } from '../lib/prefs';
import { useAuth } from '../lib/auth';
import { ActionButton, Card, Chip, Empty, ErrorNote, Ltr, PageHeader, useAction } from '../components/ui';
import { PosChip, Battery, Signal } from '../components/station';
import { StateChip, OriginBadge } from '../components/StateChip';
import { PermToggles } from './Stations';
import { Icon } from '../components/Icon';
import { TelemetryCardView } from '../components/Telemetry';
import { fmtAgo, fmtBearing, fmtClock, fmtDateTime, fmtDist, fmtSpeed, fmtTime } from '../lib/format';

export default function StationDetail() {
  const { id = '' } = useParams();
  const { t, locale } = usePrefs();
  const { isAdmin } = useAuth();
  useTick(10000);
  const st = useResource<Station>(`/stations/${encodeURIComponent(id)}`, { events: ['station.update', 'message.', 'voice.', 'position.new'], debounce: 1500 });
  const s = st.data;
  const run = useAction();
  const [name, setName] = useState('');
  const [notes, setNotes] = useState('');
  useEffect(() => { if (s) { setName(s.display_name); setNotes(s.notes); } }, [s?.id, s?.display_name, s?.notes]); // eslint-disable-line react-hooks/exhaustive-deps

  return (
    <div className="space-y-3">
      <PageHeader title={<span className="inline-flex items-center gap-2"><Link to="/stations" className="btn btn-ghost btn-sm" aria-label={t('c.back')}><Icon name="back" size={16} flip /></Link><Ltr className="font-mono">{id}</Ltr>{s?.display_name && <bdi className="text-muted">{s.display_name}</bdi>}</span>}
        actions={<><Link className="btn btn-sm" to={`/messages/${encodeURIComponent(id)}`}><Icon name="messages" size={14} />{t('nav.messages')}</Link>
          <Link className="btn btn-sm" to={`/map?station=${encodeURIComponent(id)}`}><Icon name="map" size={14} />{t('nav.map')}</Link></>} />
      <ErrorNote error={st.error} />
      {s && (
        <div className="grid gap-3 lg:grid-cols-3">
          <Card title={t('st.identity')}>
            <dl className="kv">
              <dt>{t('st.callsign')}</dt><dd><Ltr className="font-mono">{s.callsign}</Ltr></dd>
              <dt>{t('st.id')}</dt><dd><Ltr className="font-mono">{s.id}</Ltr></dd>
              <dt>{t('st.firstSeen')}</dt><dd>{fmtDateTime(s.first_seen, locale)}</dd>
              <dt>{t('st.lastSeen')}</dt><dd>{fmtAgo(s.last_seen, t)}</dd>
              <dt>{t('st.lastKind')}</dt><dd>{s.last_rx_kind ?? '—'}</dd>
              <dt>{t('st.battery')}</dt><dd><Battery pct={s.battery_pct} /></dd>
              <dt>{t('st.signal')}</dt><dd><Signal rssi={s.rssi_dbm} snr={s.snr_db} /></dd>
              <dt>{t('c.source')}</dt><dd>{s.simulated ? <Chip tone="sim">{t('c.simulated')}</Chip> : t('origin.radio')}</dd>
            </dl>
          </Card>
          <Card title={t('st.position')}>
            {s.position ? (
              <dl className="kv">
                <dt>{t('st.position')}</dt><dd><PosChip status={s.position.status ?? 'valid'} pos={s.position} /></dd>
                <dt>{t('map.coords')}</dt><dd>{s.position.lat == null ? t('loc.hidden') : <Ltr>{s.position.lat.toFixed(5)}, {s.position.lon.toFixed(5)}</Ltr>}</dd>
                <dt>{t('map.lastUpdate')}</dt><dd>{fmtTime(s.position.time, locale)} ({fmtAgo(s.position.time, t)})</dd>
                <dt>{t('map.fromGw')}</dt><dd><Ltr>{fmtDist(s.position.distance_m)} · {fmtBearing(s.position.bearing_deg)}</Ltr></dd>
                <dt>{t('map.speed')}</dt><dd><Ltr>{fmtSpeed(s.position.speed_mps)}</Ltr></dd>
              </dl>
            ) : <p className="text-[13px] text-warn" data-testid="no-fix">{t(s.allow_location ? 'map.noFix' : 'loc.stationOff')}</p>}
          </Card>
          <TelemetryCardView id={id} stationAllows={s.allow_location} />
          <Card title={t('st.settings')}>
            <form className="space-y-2" onSubmit={(e) => { e.preventDefault(); run(() => api.patch<Station>(`/stations/${encodeURIComponent(id)}`, { display_name: name, notes }).then(() => st.reload()), 'st.saved'); }}>
              <label className="block space-y-0.5"><span className="label">{t('st.name')}</span>
                <input className="input" value={name} maxLength={60} dir="auto" onChange={(e) => setName(e.target.value)} disabled={!isAdmin} /></label>
              <label className="block space-y-0.5"><span className="label">{t('st.notes')}</span>
                <textarea className="input bidi" rows={2} value={notes} maxLength={200} dir="auto" onChange={(e) => setNotes(e.target.value)} disabled={!isAdmin} /></label>
              <ActionButton type="submit" className="btn-sm btn-primary" disabled={name === s.display_name && notes === s.notes}>{t('c.save')}</ActionButton>
            </form>
            <div className="mt-3 border-t border-line pt-3"><PermToggles s={s} onChange={() => st.reload()} /></div>
          </Card>
          <Card title={t('st.recentMessages')} className="lg:col-span-2" bodyClass="px-0 pb-1">
            {(s.messages ?? []).length === 0 ? <Empty>{t('msg.none')}</Empty> : (
              <ul className="divide-y divide-line/60">
                {s.messages!.map((m) => (
                  <li key={m.id} className="flex flex-wrap items-center gap-2 px-3 py-1.5 text-[13px]">
                    <span className="num w-16 shrink-0 text-faint">{fmtTime(m.created_at, locale)}</span>
                    <Icon name={m.direction === 'in' ? 'back' : 'next'} size={12} flip className={m.direction === 'in' ? 'text-ok' : 'text-accent'} />
                    <span className="bidi min-w-0 flex-1" dir="auto">{m.text}</span>
                    <OriginBadge origin={m.origin} /><StateChip state={m.state} />
                  </li>
                ))}
              </ul>
            )}
            {(s.voice ?? []).length > 0 && (
              <ul className="border-t border-line px-3 pt-2 text-[13px]">
                {s.voice!.map((v) => <li key={v.id} className="flex items-center gap-2 py-0.5"><Icon name="voice" size={13} className="text-muted" /><span className="num text-faint">{fmtTime(v.created_at, locale)}</span><span className="num">{fmtClock(v.duration_s)}</span><StateChip state={v.state} /></li>)}
              </ul>
            )}
          </Card>
          <Card title={t('st.activity')} bodyClass="px-0 pb-1">
            {(s.activity ?? []).length === 0 ? <Empty>{t('c.none')}</Empty> : (
              <ul className="max-h-80 divide-y divide-line/60 overflow-y-auto text-[12px]" data-testid="activity">
                {s.activity!.map((a, i) => (
                  <li key={i} className="flex items-center gap-2 px-3 py-1">
                    <span className="num w-24 shrink-0 text-faint">{fmtDateTime(a.at, locale)}</span>
                    <Icon name={a.kind === 'voice' ? 'voice' : 'messages'} size={12} className="text-muted" />
                    <span className="text-muted">{a.direction === 'in' ? t('msg.in') : t('msg.out')}</span>
                    <span className="ms-auto"><StateChip state={a.state} /></span>
                  </li>
                ))}
              </ul>
            )}
          </Card>
        </div>
      )}
    </div>
  );
}
