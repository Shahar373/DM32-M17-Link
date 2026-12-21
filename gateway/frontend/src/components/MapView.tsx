// SPDX-License-Identifier: MIT
// Leaflet map on the gateway's offline MBTiles (/tiles/...). Stations without a position (status "missing") get
// NO marker: there is no coordinate to show and none is invented. Stale and lost fixes are drawn in amber / red with
// their age. Tracks are one polyline per station id.
import { useEffect, useMemo, useRef } from 'react';
import L from 'leaflet';
import type { MapSource, StationPos } from '../api/types';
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
}

export function MapView({ stations, gateway, selected, onSelect, tracks = [], replay, autoCenter, className, compact, overlays }: Props) {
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
  const maps = useResource<{ sources: MapSource[]; default: string | null }>('/maps');
  const src = useMemo(() => maps.data?.sources.find((s) => s.id === maps.data?.default && s.available) ?? null, [maps.data]);

  useEffect(() => {
    if (!el.current || map.current) return;
    const m = L.map(el.current, { zoomControl: !compact, attributionControl: true, worldCopyJump: true, minZoom: 2, maxZoom: 18,
      zoomSnap: 0.5 }).setView([20, 0], 2);
    m.attributionControl.setPrefix(false);
    markers.current = L.layerGroup().addTo(m);
    lines.current = L.layerGroup().addTo(m);
    extra.current = L.layerGroup().addTo(m);
    map.current = m;
    const ro = new ResizeObserver(() => m.invalidateSize());
    ro.observe(el.current);
    return () => { ro.disconnect(); m.remove(); map.current = null; };
  }, [compact]);

  useEffect(() => {
    const m = map.current;
    if (!m || !src) return;
    const layer = L.tileLayer(`/tiles/${encodeURIComponent(src.id)}/{z}/{x}/{y}.png`, {
      minZoom: 0, maxZoom: 18, maxNativeZoom: src.maxzoom, minNativeZoom: src.minzoom, className: 'm17-tiles',
      attribution: esc(src.attribution || src.name), noWrap: false,
    }).addTo(m);
    return () => { layer.remove(); };
  }, [src]);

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
    if (gateway) {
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
    if (replay) {
      replayLayer.current = L.circleMarker([replay.lat, replay.lon], { radius: 8, color: '#fff', weight: 2, fillColor: replay.color, fillOpacity: 1 }).addTo(m);
    }
  }, [replay]);

  // initial fit, and auto-centre
  const located = stations.filter((s) => s.position && s.status !== 'missing');
  const sig = located.map((s) => `${s.station_id}:${s.position!.lat.toFixed(4)},${s.position!.lon.toFixed(4)}`).join('|');
  useEffect(() => {
    const m = map.current;
    if (!m) return;
    const pts: [number, number][] = located.map((s) => [s.position!.lat, s.position!.lon]);
    if (gateway) pts.push([gateway.lat, gateway.lon]);
    if (autoCenter && selected) {
      const s = located.find((x) => x.station_id === selected);
      if (s) { m.panTo([s.position!.lat, s.position!.lon], { animate: true }); return; }
    }
    if ((!fitted.current || autoCenter) && pts.length) {
      if (pts.length === 1) m.setView(pts[0], 14);
      else m.fitBounds(L.latLngBounds(pts), { padding: [40, 40], maxZoom: 15 });
      fitted.current = true;
    } else if (!fitted.current && src?.center) {
      m.setView([src.center[1], src.center[0]], src.center[2] ?? 6);
    }
  }, [sig, autoCenter, selected, gateway, src]); // eslint-disable-line react-hooks/exhaustive-deps

  return (
    <div className={className ?? 'relative'}>
      <div ref={el} dir="ltr" className="absolute inset-0" data-testid="map" role="application" aria-label={t('nav.map')} />
      {maps.data && !src && (
        <div className="pointer-events-none absolute inset-x-0 top-2 z-[500] mx-auto w-fit rounded border border-warn/50 bg-panel/90 px-2 py-1 text-xs text-warn">
          {t('map.noTiles')}
        </div>
      )}
      {src && !compact && (
        <div className="pointer-events-none absolute bottom-6 left-2 z-[500] hidden max-w-[60%] truncate sm:block rounded bg-panel/80 px-1.5 py-0.5 text-[10px] text-muted" title={src.description}>
          {t('map.offline')}: {src.name}
        </div>
      )}
    </div>
  );
}
