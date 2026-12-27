// SPDX-License-Identifier: MIT
// Leaflet map on the gateway's offline MBTiles (/tiles/...), with online streets only when the gateway offers them and
// the operator chooses them on this browser. Stations without a position (status "missing") get
// NO marker: there is no coordinate to show and none is invented. Stale and lost fixes are drawn in amber / red with
// their age. Tracks are one polyline per station id.
import { useEffect, useMemo, useRef, useState } from 'react';
import L from 'leaflet';
import type { Maps, StationPos } from '../api/types';
import { createTileStack, nativeZoom, ENLARGE_ZOOMS, type TileState } from './tileStack';
import { useResource } from '../api/live';
import { useT } from '../lib/prefs';
import { fmtDur } from '../lib/format';

export const STATUS_COLOR: Record<string, string> = {
  valid: 'rgb(var(--ok))', stale: 'rgb(var(--warn))', lost: 'rgb(var(--bad))', missing: 'rgb(var(--idle))',
};
const TRACK_COLORS = ['#22d3ee', '#f472b6', '#a3e635', '#fb923c', '#c084fc', '#facc15', '#2dd4bf', '#f87171'];
/** Colour from the station id, so a station keeps its colour whatever the list order. */
export function trackColor(id: string) {
  let h = 0;
  for (let i = 0; i < id.length; i++) h = (h * 31 + id.charCodeAt(i)) >>> 0;
  return TRACK_COLORS[h % TRACK_COLORS.length];
}

function esc(s: string): string {
  return s.replace(/[&<>"']/g, (c) => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c]!));
}

/** RC2.2 optional overlays: measured points only (never interpolated) and one labelled line. */
export interface MapOverlays {
  points?: { lat: number; lon: number; color: string; title: string }[];
  line?: { from: [number, number]; to: [number, number]; label: string } | null;
  /** simulation-only ESTIMATE: drawn hollow and dashed, apart from measured positions; never a track point */
  predicted?: { from: [number, number]; at: [number, number]; radius_m: number; label: string } | null;
}

export interface TrackLine { id: string; color: string; points: [number, number][]; byReception?: boolean }

interface Props {
  stations: StationPos[];
  gateway: { lat: number; lon: number } | null;
  selected?: string | null;
  onSelect?: (id: string) => void;
  tracks?: TrackLine[];
  replay?: { lat: number; lon: number; color: string } | null;
  autoCenter?: boolean;
  className?: string;
  compact?: boolean;
  overlays?: MapOverlays;
  /** increase to zoom to the tracks and stations again */
  fitRequest?: number;
}

const BASEMAP_KEY = 'm17gw.basemap';

export function MapView({ stations, gateway, selected, onSelect, tracks = [], replay, autoCenter, className, compact, overlays, fitRequest = 0 }: Props) {
  const t = useT();
  const el = useRef<HTMLDivElement>(null);
  const map = useRef<L.Map | null>(null);
  const markers = useRef<L.LayerGroup | null>(null);
  const lines = useRef<L.LayerGroup | null>(null);
  const replayLayer = useRef<L.CircleMarker | null>(null);
  const extra = useRef<L.LayerGroup | null>(null);
  const overlayFit = useRef('');
  const fitted = useRef(false);
  const onSel = useRef(onSelect);
  onSel.current = onSelect;
  const maps = useResource<Maps>('/maps');
  const offline = useMemo(() => maps.data?.sources.find((s) => s.id === maps.data?.default && s.available)
    ?? maps.data?.sources.find((s) => s.available) ?? null, [maps.data]);
  // online tiles are opt-in per browser and only what the gateway offers; offline is the default
  const [choice, setChoice] = useState(() => { try { return localStorage.getItem(BASEMAP_KEY) ?? ''; } catch { return ''; } });
  const online = useMemo(() => maps.data?.online_sources?.find((s) => s.id === choice && s.url.startsWith('https://')) ?? null, [maps.data, choice]);
  const [tiles, setTiles] = useState<TileState>('offline');
  const [beyond, setBeyond] = useState<'' | 'enlarged' | 'hidden'>('');
  const pickBase = (v: string) => { setChoice(v); try { localStorage.setItem(BASEMAP_KEY, v); } catch { /* private window */ } };

  useEffect(() => {
    if (!el.current || map.current) return;
    const m = L.map(el.current, { zoomControl: !compact, attributionControl: true, worldCopyJump: true, minZoom: 2, maxZoom: 18,
      zoomSnap: 0.5 }).setView([20, 0], 2);
    m.attributionControl.setPrefix(false);
    if (!compact) L.control.scale({ imperial: false, position: 'bottomright' }).addTo(m);
    markers.current = L.layerGroup().addTo(m);
    lines.current = L.layerGroup().addTo(m);
    extra.current = L.layerGroup().addTo(m);
    map.current = m;
    const ro = new ResizeObserver(() => m.invalidateSize());
    ro.observe(el.current);
    return () => {
      ro.disconnect();
      // Leaflet ends a zoom animation from a 250 ms timer that remove() leaves running; it then reads the removed panes
      (m as unknown as { _animatingZoom: boolean })._animatingZoom = false;
      m.remove();
      map.current = null;
    };
  }, [compact]);

  useEffect(() => {
    const m = map.current;
    if (!m || !maps.data) return;
    const stack = createTileStack(m, { offline, online, onState: setTiles });
    return () => stack.remove();
  }, [maps.data, offline, online]);

  // say when the offline map has no detail at this zoom
  useEffect(() => {
    const m = map.current;
    if (!m) return;
    const check = () => {
      const n = nativeZoom(m, offline);
      setBeyond(n == null || m.getZoom() <= n + 0.5 ? '' : m.getZoom() > n + ENLARGE_ZOOMS ? 'hidden' : 'enlarged');
    };
    m.on('zoomend moveend', check);
    check();
    return () => { m.off('zoomend moveend', check); };
  }, [offline]);

  // markers
  useEffect(() => {
    const g = markers.current;
    if (!g) return;
    g.clearLayers();
    for (const s of stations) {
      const p = s.position;
      if (!p || s.status === 'missing' || !Number.isFinite(p.lat) || !Number.isFinite(p.lon)) continue;
      const color = STATUS_COLOR[s.status] ?? STATUS_COLOR.missing;
      const age = s.status !== 'valid' && p.age_s != null ? `<small><bdi>${esc(fmtDur(p.age_s, t))}</bdi></small>` : '';
      const label = compact ? esc(s.callsign) : `${esc(s.callsign)}${age}`;
      const icon = L.divIcon({ className: `m17-marker${selected === s.station_id ? ' m17-sel' : ''}`, iconSize: [0, 0],
        html: `<div class="m17-pin" data-station="${esc(s.station_id)}" data-status="${esc(s.status)}"><span class="m17-dot" style="background:${color}"></span><span class="m17-lbl">${label}</span></div>` });
      const mk = L.marker([p.lat, p.lon], { icon, title: s.callsign, keyboard: true, zIndexOffset: selected === s.station_id ? 1000 : 0 });
      mk.on('click', () => onSel.current?.(s.station_id));
      g.addLayer(mk);
    }
    if (gateway && Number.isFinite(gateway.lat)) {
      g.addLayer(L.marker([gateway.lat, gateway.lon], { title: t('map.gateway'), interactive: false,
        icon: L.divIcon({ className: 'm17-marker', iconSize: [0, 0], html: '<div class="m17-gw" data-gateway="1"></div>' }) }));
    }
  }, [stations, gateway, selected, compact, t]);

  // tracks
  useEffect(() => {
    const g = lines.current;
    if (!g) return;
    g.clearLayers();
    for (const tr of tracks) {
      if (tr.points.length < 2) continue;
      g.addLayer(L.polyline(tr.points, { color: tr.color, weight: tr.id === selected ? 3.5 : 2, opacity: tr.id === selected || !selected ? 0.9 : 0.45, dashArray: tr.byReception ? '6 6' : undefined }));
    }
  }, [tracks, selected]);

  // RC2.2 overlays
  useEffect(() => {
    const g = extra.current;
    if (!g) return;
    g.clearLayers();
    for (const p of overlays?.points ?? []) {
      g.addLayer(L.circleMarker([p.lat, p.lon], { radius: 5, color: '#0b0f14', weight: 1, fillColor: p.color, fillOpacity: 0.95,
        className: 'm17-lq' }).bindTooltip(esc(p.title), { direction: 'top' }));
    }
    const ln = overlays?.line;
    if (ln) {
      g.addLayer(L.polyline([ln.from, ln.to], { color: '#e2e8f0', weight: 2, dashArray: '2 6', className: 'm17-gwline' }));
      const mid: [number, number] = [(ln.from[0] + ln.to[0]) / 2, (ln.from[1] + ln.to[1]) / 2];
      g.addLayer(L.marker(mid, { interactive: false, icon: L.divIcon({ className: 'm17-marker', iconSize: [0, 0],
        html: `<div class="m17-pin" data-gwline="1"><span class="m17-lbl">${esc(ln.label)}</span></div>` }) }));
    }
    const pr = overlays?.predicted;
    if (pr) {
      g.addLayer(L.circle(pr.at, { radius: pr.radius_m, color: '#a78bfa', weight: 1, dashArray: '4 4', fillOpacity: 0.06,
        className: 'm17-pred-area', interactive: false }));
      g.addLayer(L.polyline([pr.from, pr.at], { color: '#a78bfa', weight: 2, dashArray: '1 5', className: 'm17-pred-line',
        interactive: false }));
      g.addLayer(L.circleMarker(pr.at, { radius: 6, color: '#a78bfa', weight: 2, fill: false, className: 'm17-pred' })
        .bindTooltip(esc(pr.label), { direction: 'top', permanent: true, className: 'm17-pred-tip' }));
    }
    // fit once to the overlays when they are switched on (not on every update)
    const pts: [number, number][] = (overlays?.points ?? []).map((p) => [p.lat, p.lon]);
    if (ln) pts.push(ln.from, ln.to);
    const key = `${(overlays?.points ?? []).length > 0}:${!!ln}`;
    if (pts.length > 1 && key !== overlayFit.current && map.current) {
      map.current.fitBounds(L.latLngBounds(pts), { padding: [40, 40], maxZoom: 15 });
    }
    overlayFit.current = key;
  }, [overlays]);

  // replay marker
  useEffect(() => {
    const m = map.current;
    if (!m) return;
    replayLayer.current?.remove();
    replayLayer.current = null;
    if (replay && Number.isFinite(replay.lat)) {
      replayLayer.current = L.circleMarker([replay.lat, replay.lon], { radius: 8, color: '#fff', weight: 2, fillColor: replay.color, fillOpacity: 1 }).addTo(m);
    }
  }, [replay]);

  // initial fit, and auto-centre. A single point on the offline map is not zoomed past the map's own detail.
  const located = stations.filter((s) => s.position && s.status !== 'missing' && Number.isFinite(s.position.lat) && Number.isFinite(s.position.lon));
  const sig = located.map((s) => `${s.station_id}:${s.position!.lat.toFixed(4)},${s.position!.lon.toFixed(4)}`).join('|');
  const oneZoom = () => (online || !offline ? 14 : Math.min(14, offline.maxzoom + 1));
  // the automatic fit of several points stays where the offline map still shows something
  const fitZoom = () => (online || !offline ? 15 : Math.min(15, offline.maxzoom + ENLARGE_ZOOMS));
  useEffect(() => {
    const m = map.current;
    if (!m || !maps.data) return;
    const pts: [number, number][] = located.map((s) => [s.position!.lat, s.position!.lon]);
    if (gateway && Number.isFinite(gateway.lat)) pts.push([gateway.lat, gateway.lon]);
    if (autoCenter && selected) {
      const s = located.find((x) => x.station_id === selected);
      if (s) { m.panTo([s.position!.lat, s.position!.lon], { animate: true }); return; }
    }
    if ((!fitted.current || autoCenter) && pts.length) {
      if (pts.length === 1) m.setView(pts[0], oneZoom());
      else m.fitBounds(L.latLngBounds(pts), { padding: [40, 40], maxZoom: fitZoom() });
      fitted.current = true;
    } else if (!fitted.current && offline?.center) {
      m.setView([offline.center[1], offline.center[0]], offline.center[2] ?? 6);
    }
  }, [sig, autoCenter, selected, gateway, maps.data]); // eslint-disable-line react-hooks/exhaustive-deps

  useEffect(() => {
    const m = map.current;
    if (!m || !fitRequest) return;
    const pts: [number, number][] = [...located.map((s): [number, number] => [s.position!.lat, s.position!.lon]),
      ...tracks.filter((tr) => !selected || tr.id === selected).flatMap((tr) => tr.points)];
    if (pts.length === 1) m.setView(pts[0], oneZoom());
    else if (pts.length) m.fitBounds(L.latLngBounds(pts), { padding: [40, 40], maxZoom: 16 });
  }, [fitRequest]); // eslint-disable-line react-hooks/exhaustive-deps

  const zoomNote = beyond && (!online || tiles === 'failed' || tiles === 'blocked')
    ? t(beyond === 'hidden' ? 'map.noDetail' : 'map.enlarged', { n: offline?.maxzoom ?? 0 }) : null;

  return (
    <div className={className ?? 'relative'}>
      <div ref={el} dir="ltr" className="absolute inset-0" data-testid="map" role="application" aria-label={t('nav.map')} />
      {maps.data && !offline && !online && (
        <div className="pointer-events-none absolute inset-x-0 top-2 z-[500] mx-auto w-fit rounded border border-warn/50 bg-panel/90 px-2 py-1 text-xs text-warn">
          {t('map.noTiles')}
        </div>
      )}
      {maps.data && compact && zoomNote && (
        <div className="pointer-events-none absolute inset-x-0 bottom-7 z-[500] mx-auto w-fit max-w-[80%] rounded border border-warn/50 bg-panel/90 px-2 py-0.5 text-center text-[11px] text-warn" data-testid="map-zoom-warning" data-beyond={beyond}>
          {zoomNote}
        </div>
      )}
      {compact && (tiles === 'failed' || tiles === 'blocked') && !zoomNote && (
        <div className="pointer-events-none absolute inset-x-0 bottom-7 z-[500] mx-auto w-fit max-w-[80%] rounded border border-warn/50 bg-panel/90 px-2 py-0.5 text-center text-[11px] text-warn" data-testid="map-online-warning">
          {t(`map.tiles.${tiles}`)}
        </div>
      )}
      {maps.data && !compact && (
        <div className="absolute bottom-2 left-2 z-[600] w-60 max-w-[70%] space-y-1 rounded-md border border-line bg-panel/95 p-2 text-[11px] shadow" data-testid="basemap-control">
          <label className="flex items-center gap-1.5">
            <span className="shrink-0 text-muted">{t('map.base')}</span>
            <select className="input min-w-0 py-0.5 text-[11px]" value={online ? online.id : ''} onChange={(e) => pickBase(e.target.value)} data-testid="basemap-select">
              <option value="">{t('map.offline')}{offline ? ` · ${offline.name}` : ''}</option>
              {(maps.data.online_sources ?? []).map((s) => <option key={s.id} value={s.id}>{t('map.online')} · {s.name}</option>)}
            </select>
          </label>
          {zoomNote && <p className="text-warn" data-testid="map-zoom-warning" data-beyond={beyond}>{zoomNote}</p>}
          <p className={tiles === 'failed' || tiles === 'blocked' ? 'text-bad' : tiles === 'partial' ? 'text-warn' : 'text-faint'} data-testid="tile-state" data-state={tiles}>{t(`map.tiles.${tiles}`)}</p>
          {online ? <p className="text-faint">{t('map.privacy')}</p>
            : !maps.data.online_sources?.length && <p className="hidden text-faint sm:block" data-testid="online-unavailable">{t('map.onlineUnavailable')}</p>}
        </div>
      )}
    </div>
  );
}
