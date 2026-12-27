// SPDX-License-Identifier: MIT
// Live map: markers, tracks with a time range, replay, station filter, auto-centre and track export.
import { useEffect, useMemo, useRef, useState } from 'react';
import { Link, useSearchParams } from 'react-router-dom';
import { useResource, useTick } from '../api/live';
import { api, API } from '../api/client';
import type { Position, Positions, StationPos } from '../api/types';
import { usePrefs } from '../lib/prefs';
import { MapView, trackColor, type MapOverlays, type TrackLine } from '../components/MapView';
import { useTelemetry } from '../components/Telemetry';
import { HistoryOff, LocationExport } from '../components/LocationExport';
import type { LinkQualityMap, PredictedPosition } from '../api/types';
import type { Key } from '../i18n/en';
import { Chip, Ltr, Segmented, Toggle, ErrorNote } from '../components/ui';
import { PosChip, Battery, Signal } from '../components/station';
import { Icon } from '../components/Icon';
import { cls, fmtAgo, fmtBearing, fmtDist, fmtDur, fmtSpeed, fmtTime, fmtDateTime, fmtNum } from '../lib/format';

type Range = '15m' | '1h' | '6h' | '24h' | 'custom';
const RANGE_S: Record<Exclude<Range, 'custom'>, number> = { '15m': 900, '1h': 3600, '6h': 21600, '24h': 86400 };

function toLocalInput(ts: number) {
  const d = new Date(ts * 1000);
  const p = (n: number) => String(n).padStart(2, '0');
  return `${d.getFullYear()}-${p(d.getMonth() + 1)}-${p(d.getDate())}T${p(d.getHours())}:${p(d.getMinutes())}`;
}

export default function MapPage() {
  const { t, locale } = usePrefs();
  const [params, setParams] = useSearchParams();
  useTick(5000);
  const pos = useResource<Positions>('/positions', { events: ['position.new', 'station.update'], debounce: 800, interval: 30000 });
  const [selected, setSelected] = useState<string | null>(params.get('station'));
  const [hidden, setHidden] = useState<Set<string>>(new Set());
  const [range, setRange] = useState<Range>('1h');
  const now = Date.now() / 1000;
  const [cFrom, setCFrom] = useState(() => toLocalInput(now - 3600));
  const [cTo, setCTo] = useState(() => toLocalInput(now));
  const [showTracks, setShowTracks] = useState(true);
  const [auto, setAuto] = useState(false);
  const [fit, setFit] = useState(0);
  const [tracks, setTracks] = useState<Record<string, Position[]>>({});
  const [replayIdx, setReplayIdx] = useState<number | null>(null);
  const [playing, setPlaying] = useState(false);
  const [trackTick, setTrackTick] = useState(0);
  // RC2.2 optional telemetry overlays for the selected station (off unless chosen; ?tm=1 turns them on)
  const tmAll = params.get('tm') === '1';
  const [tmLq, setTmLq] = useState(tmAll);
  const [tmLine, setTmLine] = useState(tmAll);
  const [tmStale, setTmStale] = useState(tmAll);
  // simulation-only estimate: off by default, NOT turned on by ?tm=1 (only by its own toggle or ?tmpred=1)
  const [tmPred, setTmPred] = useState(params.get('tmpred') === '1');
  const stations = pos.data?.stations ?? [];
  const visible = stations.filter((s) => !hidden.has(s.station_id));
  const sel = stations.find((s) => s.station_id === selected) ?? null;
  const allows = sel?.allow_location !== false;

  useEffect(() => { if (selected) setParams(tmAll ? { station: selected, tm: '1' } : { station: selected }, { replace: true }); else setParams({}, { replace: true }); }, [selected]); // eslint-disable-line react-hooks/exhaustive-deps
  const tm = useTelemetry(selected && (tmLine || tmStale) ? selected : null);
  const lq = useResource<LinkQualityMap>(selected && tmLq ? `/stations/${encodeURIComponent(selected)}/telemetry/linkq` : null,
    { events: ['position.new'], debounce: 2000 });
  const pred = useResource<PredictedPosition>(selected && tmPred ? `/stations/${encodeURIComponent(selected)}/telemetry/predicted` : null,
    { events: ['position.new'], interval: 5000 });
  const overlays: MapOverlays = useMemo(() => {
    const o: MapOverlays = {};
    if (tmLq && lq.data) {
      o.points = lq.data.features.filter((f) => f.properties.rssi_dbm != null).map((f) => {
        const r = f.properties.rssi_dbm as number;
        return { lat: f.geometry.coordinates[1], lon: f.geometry.coordinates[0],
          color: r >= -90 ? '#34d399' : r >= -105 ? '#fbbf24' : '#f87171',
          title: `${fmtNum(r)} dBm · ${f.properties.time_utc}` };
      });
    }
    const c = tm.data;
    if (tmLine && c?.gateway && Number.isFinite(c.gateway.lat) && sel?.position && Number.isFinite(sel.position.lat) && c.distance_m.available) {
      o.line = { from: [c.gateway.lat, c.gateway.lon], to: [sel.position.lat, sel.position.lon],
        label: `${fmtDist(c.distance_m.value)} · ${fmtBearing(c.bearing_deg.value)}${c.bearing_deg.cardinal ? ` ${c.bearing_deg.cardinal}` : ''}` };
    }
    const p = tmPred ? pred.data : undefined;
    if (p?.available && p.from && p.lat != null && p.lon != null && p.radius_m != null) {
      o.predicted = { from: [p.from.lat, p.from.lon], at: [p.lat, p.lon], radius_m: p.radius_m,
        label: t('tm.p.label', { s: fmtNum(p.dt_s ?? 0), r: fmtNum(Math.round(p.radius_m)) }) };
    }
    return o;
  }, [tmLq, tmLine, tmPred, pred.data, lq.data, tm.data, sel?.position?.lat, sel?.position?.lon]); // eslint-disable-line react-hooks/exhaustive-deps
  const staleInfo = tmStale && tm.data?.position_status.available ? tm.data.position_status : null;

  const window_ = useMemo((): { since: number; until?: number } => {
    if (range === 'custom') {
      const a = new Date(cFrom).getTime() / 1000, b = new Date(cTo).getTime() / 1000;
      return { since: Number.isFinite(a) ? a : now - 3600, until: Number.isFinite(b) ? b : undefined };
    }
    return { since: Math.floor(Date.now() / 1000 - RANGE_S[range]) };
  }, [range, cFrom, cTo, trackTick]); // eslint-disable-line react-hooks/exhaustive-deps

  const qs = `since=${window_.since}${window_.until ? `&until=${Math.floor(window_.until)}` : ''}`;
  const ids = visible.map((s) => s.station_id).join(',');

  // tracks: refetch when the window or the station set changes, and every 20 s for live ranges
  useEffect(() => {
    if (!showTracks || !ids) { setTracks({}); return; }
    let stop = false;
    Promise.all(ids.split(',').map((id) => api.get<Position[]>(`/tracks/${encodeURIComponent(id)}?${qs}&limit=5000`)
      .then((p) => [id, p] as const).catch(() => [id, [] as Position[]] as const)))
      .then((r) => { if (!stop) setTracks(Object.fromEntries(r)); });
    return () => { stop = true; };
  }, [qs, ids, showTracks]);
  useEffect(() => {
    if (range === 'custom') return;
    const tm = window.setInterval(() => setTrackTick((x) => x + 1), 20000);
    return () => window.clearInterval(tm);
  }, [range]);

  const colorOf = useMemo(() => {
    const m: Record<string, string> = {};
    stations.forEach((s) => { m[s.station_id] = trackColor(s.station_id); });
    return m;
  }, [stations.map((s) => s.station_id).join(',')]); // eslint-disable-line react-hooks/exhaustive-deps

  const lines: TrackLine[] = useMemo(() => Object.entries(tracks).map(([id, pts]) => ({
    id, color: colorOf[id] ?? '#22d3ee',
    // one continuous track per station; a position whose radio sent no fix time is placed by the time the Gateway received it
    // and the line is dashed so it is never read as a measured GPS time series
    points: pts.filter((p) => Number.isFinite(p.lat) && Number.isFinite(p.lon)).map((p) => [p.lat, p.lon] as [number, number]),
    byReception: pts.some((p) => p.fix_known === false),
  })), [tracks, colorOf]);

  // replay over the selected station's track
  const selTrack = useMemo(() => (selected ? (tracks[selected] ?? []) : []), [tracks, selected]);
  useEffect(() => { setReplayIdx(null); setPlaying(false); }, [selected, qs]);
  const playRef = useRef<number | undefined>(undefined);
  useEffect(() => {
    if (!playing) return;
    playRef.current = window.setInterval(() => {
      setReplayIdx((i) => {
        const n = selTrack.length;
        if (!n) return null;
        const next = (i ?? -1) + 1;
        if (next >= n) { setPlaying(false); return n - 1; }
        return next;
      });
    }, 400);
    return () => window.clearInterval(playRef.current);
  }, [playing, selTrack.length]);
  const rp = replayIdx != null ? selTrack[replayIdx] : null;

  const toggleHidden = (id: string) => setHidden((h) => { const n = new Set(h); if (n.has(id)) n.delete(id); else n.add(id); return n; });
  const exportUrl = (fmt: string) => `${API}/tracks/${encodeURIComponent(selected ?? '')}/export?fmt=${fmt}&${qs}`;

  return (
    <div className="flex min-h-0 flex-1 flex-col md:h-[calc(100dvh-2.75rem)] md:flex-row">
      <div className="relative h-[55dvh] min-h-[280px] md:h-auto md:flex-1">
        <MapView className="absolute inset-0" stations={visible} gateway={pos.data?.gateway ?? null} selected={selected}
          onSelect={setSelected} tracks={showTracks ? lines : []} autoCenter={auto} overlays={overlays} fitRequest={fit}
          replay={rp ? { lat: rp.lat, lon: rp.lon, color: colorOf[selected!] ?? '#fff' } : null} />
        {/* physical right: the Leaflet map is LTR and its zoom control sits top-left in both languages */}
        <div className="absolute right-2 top-2 z-[600] flex flex-col items-end gap-1.5">
          <div className="card flex items-center gap-2 px-2 py-1 text-xs shadow">
            <Toggle checked={auto} onChange={setAuto} label={t('map.autoCenter')} />
            <button className="btn btn-sm" onClick={() => setFit((x) => x + 1)} data-testid="map-fit">{t('map.fit')}</button>
          </div>
          {staleInfo && tm.data && (
            <div className={cls('card px-2 py-1 text-[11px] shadow', staleInfo.value === 'valid' ? 'text-ok' : staleInfo.value === 'stale' ? 'text-warn' : 'text-bad')} data-testid="tm-stale" data-status={staleInfo.value ?? ''}>
              {t('tm.staleBadge', { s: t(`pos.${staleInfo.value}` as Key), a: fmtDur((tm.data.fix_age_s.available ? tm.data.fix_age_s.value : tm.data.report_age_s.value) ?? 0, t), b: t(`tm.basis.${staleInfo.basis ?? 'fix_time'}` as Key) })}
            </div>
          )}
          {pos.data && (
            <div className="card px-2 py-1 text-[11px] text-muted shadow" data-testid="map-legend">
              {(['valid', 'stale', 'lost'] as const).map((k) => <span key={k} className="me-2 inline-flex items-center gap-1"><span className={cls('h-2 w-2 rounded-full', k === 'valid' ? 'bg-ok' : k === 'stale' ? 'bg-warn' : 'bg-bad')} />{t(`pos.${k}`)}</span>)}
              <span className="inline-flex items-center gap-1"><span className="h-2 w-2 rotate-45 bg-accent" />{t('map.gateway')}</span>
            </div>
          )}
        </div>
      </div>

      <aside className="flex min-h-0 flex-col border-line bg-panel2 pb-20 md:w-[340px] md:overflow-y-auto md:border-s md:pb-0" data-testid="map-panel">
        <ErrorNote error={pos.error} />
        <section className="space-y-2 border-b border-line p-3">
          <div className="flex items-center gap-2">
            <h2 className="flex-1 text-xs font-semibold uppercase tracking-wide text-muted">{t('map.tracks')}</h2>
            <Toggle checked={showTracks} onChange={setShowTracks} label={t('map.showTracks')} />
          </div>
          <Segmented<Range> value={range} onChange={setRange} label={t('map.range')}
            options={[{ value: '15m', label: t('map.r15m') }, { value: '1h', label: t('map.r1h') }, { value: '6h', label: t('map.r6h') }, { value: '24h', label: t('map.r24h') }, { value: 'custom', label: t('map.custom') }]} />
          {range === 'custom' && (
            <div className="grid grid-cols-2 gap-2">
              <label className="space-y-0.5"><span className="label">{t('map.from')}</span><input type="datetime-local" className="input" value={cFrom} onChange={(e) => setCFrom(e.target.value)} dir="ltr" /></label>
              <label className="space-y-0.5"><span className="label">{t('map.to')}</span><input type="datetime-local" className="input" value={cTo} onChange={(e) => setCTo(e.target.value)} dir="ltr" /></label>
            </div>
          )}
          <p className="text-[11px] text-faint" data-testid="track-window">{t('map.window')}: {fmtDateTime(window_.since, locale)} → {window_.until ? fmtDateTime(window_.until, locale) : t('map.nowLabel')}</p>
        </section>

        {sel && (
          <section className="space-y-2 border-b border-line p-3" data-testid="station-panel">
            <div className="flex items-center gap-2">
              <span className="h-3 w-3 rounded-full" style={{ background: colorOf[sel.station_id] }} />
              <Ltr className="font-mono text-[15px] font-semibold">{sel.callsign}</Ltr>
              {sel.display_name && <bdi className="truncate text-muted">{sel.display_name}</bdi>}
              {sel.simulated && <Chip tone="sim">{t('sim.short')}</Chip>}
              <button className="btn btn-ghost btn-sm ms-auto" onClick={() => setSelected(null)} aria-label={t('c.close')}><Icon name="x" size={14} /></button>
            </div>
            <StationDetails s={sel} />
            <div className="space-y-1.5 rounded-md border border-line p-2" data-testid="tm-layers">
              <div className="text-xs font-medium text-muted">{t('tm.layers')}</div>
              <Toggle checked={tmLq} onChange={setTmLq} label={t('tm.l.linkq')} id="tm-lq" />
              <Toggle checked={tmLine} onChange={setTmLine} label={t('tm.l.gwLine')} id="tm-line" />
              <Toggle checked={tmStale} onChange={setTmStale} label={t('tm.l.stale')} id="tm-stale" />
              <Toggle checked={tmPred} onChange={setTmPred} label={t('tm.l.pred')} id="tm-pred" />
              {tmPred && <p className="text-[11px] text-faint" data-testid="tm-pred-note" data-available={pred.data?.available ? '1' : '0'}>
                {pred.data?.available ? t('tm.p.note') : t('tm.p.none', { r: pred.error ? t('tm.p.simOnly') : (pred.data?.reason ?? '…') })}</p>}
              {tmLq && <p className="text-[11px] text-faint" data-testid="tm-lq-note">{t('tm.l.points', { n: overlays.points?.length ?? 0 })} · {t('tm.l.note')}</p>}
              <Link className="btn btn-sm" to={`/stations/${encodeURIComponent(sel.station_id)}/telemetry`}><Icon name="map" size={13} />{t('tm.history')}</Link>
            </div>
            <div className="space-y-1.5 rounded-md border border-line p-2">
              <div className="flex items-center gap-2 text-xs">
                <span className="font-medium text-muted">{t('map.replay')}</span>
                <span className="text-faint">{t('map.points', { n: selTrack.length })}</span>
              </div>
              <div className="flex items-center gap-2">
                <button className="btn btn-sm" disabled={selTrack.length < 2} onClick={() => { if (!playing && (replayIdx == null || replayIdx >= selTrack.length - 1)) setReplayIdx(0); setPlaying(!playing); }}
                  aria-label={playing ? t('voice.pause') : t('voice.play')} data-testid="replay-play">
                  <Icon name={playing ? 'pause' : 'play'} size={14} />
                </button>
                <input type="range" min={0} max={Math.max(0, selTrack.length - 1)} value={replayIdx ?? 0} disabled={selTrack.length < 2}
                  onChange={(e) => { setPlaying(false); setReplayIdx(Number(e.target.value)); }} className="flex-1 accent-[rgb(var(--accent))]" dir="ltr" aria-label={t('map.replay')} data-testid="replay-slider" />
              </div>
              <HistoryOff stationAllows={allows} />
              <p className="num text-[11px] text-faint">{rp ? `${fmtDateTime(rp.time, locale)} · ${fmtSpeed(rp.speed_mps)}` : t('map.replayHint')}</p>
            </div>
            <LocationExport url={exportUrl} id="export" label={t('map.export')} stationAllows={allows} />
          </section>
        )}

        <section className="p-3">
          <h2 className="mb-2 text-xs font-semibold uppercase tracking-wide text-muted">{t('map.stations')}</h2>
          <ul className="space-y-1" data-testid="map-stations">
            {stations.map((s) => (
              <li key={s.station_id} className={cls('flex items-center gap-2 rounded-md border px-2 py-1.5', s.station_id === selected ? 'border-accent/50 bg-accent/10' : 'border-transparent hover:bg-raised')}
                data-station={s.station_id} data-status={s.status}>
                <input type="checkbox" checked={!hidden.has(s.station_id)} onChange={() => toggleHidden(s.station_id)} aria-label={t('map.showStation', { c: s.callsign })} className="accent-[rgb(var(--accent))]" />
                <span className="h-2.5 w-2.5 shrink-0 rounded-full" style={{ background: colorOf[s.station_id] }} />
                <button className="min-w-0 flex-1 text-start" onClick={() => setSelected(s.station_id === selected ? null : s.station_id)} disabled={!s.position && false}>
                  <Ltr className="font-mono text-[13px] font-semibold">{s.callsign}</Ltr>
                  {s.display_name && <bdi className="ms-1.5 text-xs text-muted">{s.display_name}</bdi>}
                  <span className="block text-[11px] text-faint">{s.position ? fmtAgo(s.position.time, t) : s.position_withheld ? t('loc.stationOff') : s.no_fix_since ? t('map.noFixSince', { d: fmtAgo(s.no_fix_since, t) }) : t('map.noFix')}</span>
                  {!s.position && s.last_seen != null && <span className="block text-[11px] text-muted" data-testid="map-heard">{t('st.lastSeen')}: {fmtAgo(s.last_seen, t)}</span>}
                </button>
                <PosChip status={s.status} pos={s.position} />
              </li>
            ))}
            {pos.data && stations.length === 0 && <li className="text-[13px] text-faint">{t('st.none')}</li>}
          </ul>
        </section>
      </aside>
    </div>
  );
}

function StationDetails({ s }: { s: StationPos }) {
  const { t, locale } = usePrefs();
  const p = s.position;
  return (
    <dl className="kv">
      <dt>{t('st.position')}</dt><dd><PosChip status={s.status} pos={p} /></dd>
      {!p ? (<><dt>{t('map.fix')}</dt><dd className="text-warn" data-testid="pos-none">{t(s.position_withheld ? 'loc.stationOff' : 'map.noFix')}</dd></>) : (<>
        <dt>{t('map.lastUpdate')}</dt><dd>{fmtTime(p.time, locale)} <span className="text-faint">({fmtAgo(p.time, t)})</span></dd>
        <dt>{t('map.rxTime')}</dt><dd data-testid="pos-rx-time">{p.rx_time != null ? fmtTime(p.rx_time, locale) : '—'}</dd>
        <dt>{t('map.fixTime')}</dt><dd data-testid="pos-fix-time">{p.fix_known && p.fix_time != null ? fmtTime(p.fix_time, locale) : <span className="text-warn">{t('map.fixNotCarried')}</span>}</dd>
        <dt>{t('map.coords')}</dt><dd data-testid="pos-coords">{p.lat == null ? t('loc.hidden') : <Ltr>{p.lat.toFixed(5)}, {p.lon.toFixed(5)}</Ltr>}</dd>
        <dt>{t('map.fromGw')}</dt><dd><Ltr>{fmtDist(p.distance_m)} · {fmtBearing(p.bearing_deg)}</Ltr></dd>
        <dt>{t('map.speed')}</dt><dd><Ltr>{fmtSpeed(p.speed_mps)}{p.course_deg != null ? ` · ${fmtNum(p.course_deg)}°` : ''}</Ltr></dd>
        <dt>{t('map.altitude')}</dt><dd><Ltr>{p.alt_m != null ? `${fmtNum(p.alt_m)} m` : '—'}</Ltr></dd>
        <dt>{t('map.accuracy')}</dt><dd><Ltr>{p.accuracy_m != null ? `±${fmtNum(p.accuracy_m)} m` : '—'}</Ltr></dd>
      </>)}
      {s.no_fix_since && <><dt>{t('map.noFixFrom')}</dt><dd className="text-warn">{fmtAgo(s.no_fix_since, t)}</dd></>}
      <dt>{t('st.signal')}</dt><dd><Signal rssi={s.rssi_dbm} snr={s.snr_db} /></dd>
      <dt>{t('st.battery')}</dt><dd><Battery pct={s.battery_pct} /></dd>
      <dt>{t('st.lastSeen')}</dt><dd>{fmtAgo(s.last_seen, t)}</dd>
    </dl>
  );
}
