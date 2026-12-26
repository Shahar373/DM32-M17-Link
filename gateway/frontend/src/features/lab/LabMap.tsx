// SPDX-License-Identifier: MIT
// Radio A and B on the offline map: routes, latest known positions with their age, measured points coloured by one
// metric of one direction, experiment markers. Offline tiles only; nothing is fetched from a public tile server.
// A station without a position gets no marker: no coordinate is ever invented.
import { useEffect, useMemo, useRef, useState } from 'react';
import L from 'leaflet';
import 'leaflet/dist/leaflet.css';
import type { Maps } from '../../api/types';
import { createTileStack, type TileState } from '../../components/tileStack';
import type { MapData, Station } from './types';
import { RAMP, STATION_COLOR, fmtAge, fmtClock, fmtVal, useGet } from './util';
import { t } from './he';

const esc = (s: string) => s.replace(/[&<>"']/g, (c) => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c]!));

export function scaleOf(data: MapData | null): [number, number] | null {
  const v = (data?.points ?? []).flatMap((p) => (p.value === null ? [] : [p.value]));
  if (!v.length) return null;
  if (data!.unit === 'ratio') return [0, 1];
  const lo = Math.min(...v), hi = Math.max(...v);
  return [lo, hi === lo ? lo + 1 : hi];
}

export function LabMap({ data, onMissing }: { data: MapData | null; onMissing?: (n: number) => void }) {
  const el = useRef<HTMLDivElement>(null);
  const map = useRef<L.Map | null>(null);
  const layer = useRef<L.LayerGroup | null>(null);
  const fitted = useRef('');
  const [, setTiles] = useState<TileState>('offline');
  const maps = useGet<Maps>('/maps').data;
  const offline = useMemo(() => maps?.sources.find((s) => s.id === maps.default && s.available)
    ?? maps?.sources.find((s) => s.available) ?? null, [maps]);

  useEffect(() => {
    if (!el.current) return;
    const m = L.map(el.current, { minZoom: 2, maxZoom: 17, zoomSnap: 0.5 }).setView([31.9, 35.0], 8);
    m.attributionControl.setPrefix(false);
    L.control.scale({ imperial: false, position: 'bottomright' }).addTo(m);
    layer.current = L.layerGroup().addTo(m);
    map.current = m;
    const ro = new ResizeObserver(() => m.invalidateSize());
    ro.observe(el.current);
    return () => {
      ro.disconnect();
      (m as unknown as { _animatingZoom: boolean })._animatingZoom = false;
      m.remove();
      map.current = null;
    };
  }, []);

  useEffect(() => {
    if (!map.current || !offline) return;
    const stack = createTileStack(map.current, { offline, online: null, onState: setTiles, onMissing });
    return () => stack.remove();
  }, [offline, onMissing]);

  useEffect(() => {
    const g = layer.current, m = map.current;
    if (!g || !m) return;
    g.clearLayers();
    if (!data) return;
    const scale = scaleOf(data);
    const all: [number, number][] = [];
    for (const who of ['A', 'B'] as const) {
      const pts = data.routes[who].map((p): [number, number] => [p[1], p[2]]);
      all.push(...pts);
      if (pts.length > 1) L.polyline(pts, { color: STATION_COLOR[who], weight: 2, opacity: 0.8, dashArray: who === 'B' ? '6 5' : undefined }).addTo(g);
    }
    for (const p of data.points) {
      const missing = p.value === null;
      const step = missing || !scale ? 0 : Math.min(RAMP.length - 1, Math.floor(((p.value! - scale[0]) / (scale[1] - scale[0])) * RAMP.length));
      L.circleMarker([p.lat, p.lon], { radius: 6, weight: missing ? 2 : 1, color: missing ? '#94a3b8' : '#0b1220',
        dashArray: p.class === 'estimated' ? '2 3' : undefined,
        fillColor: RAMP[step], fillOpacity: missing ? 0 : 0.95 })
        .bindTooltip(`<span dir="ltr">${esc(fmtClock(p.utc))} · ${missing ? esc(t('notMeasured')) : esc(fmtVal(p.value!, data.unit))}</span><br>${esc(t(`loc.${p.class}`))} · <span dir="ltr">±${Math.round(p.uncertainty_m)} m</span>`)
        .addTo(g);
    }
    for (const mk of data.markers) {
      L.marker([mk.lat, mk.lon], { icon: L.divIcon({ className: 'm17-marker', iconSize: [0, 0], html: '<div style="width:10px;height:10px;transform:translate(-5px,-5px) rotate(45deg);background:#e2e8f0;border:2px solid #0b1220"></div>' }) })
        .bindTooltip(esc(mk.note)).addTo(g);
    }
    for (const who of ['A', 'B'] as const) {
      const s: Station | undefined = data.stations[who];
      if (!s || s.lat === undefined || s.lon === undefined) continue;
      all.push([s.lat, s.lon]);
      const age = s.stale ? ` · ${t('stale')} <span dir="ltr">${fmtAge(s.age_s ?? s.age_from_report_s ?? 0)}</span>` : '';
      L.marker([s.lat, s.lon], { zIndexOffset: 1000, icon: L.divIcon({ className: 'm17-marker', iconSize: [0, 0],
        html: `<div class="m17-pin" data-station="${who}" data-stale="${!!s.stale}"><span class="m17-dot" style="background:${s.stale ? 'transparent' : STATION_COLOR[who]};border:2px ${s.stale ? 'dashed' : 'solid'} ${STATION_COLOR[who]}"></span><span class="m17-lbl" dir="rtl"><b dir="ltr">${who}</b>${age}</span></div>` }) }).addTo(g);
    }
    const key = `${data.routes.A.length > 0}${data.routes.B.length > 0}`;
    if (all.length && fitted.current !== key) {
      m.fitBounds(L.latLngBounds(all), { padding: [30, 30], maxZoom: offline ? offline.maxzoom + 2 : 13 });
      fitted.current = key;
    }
  }, [data, offline]);

  return <div ref={el} dir="ltr" className="h-[26rem] w-full rounded-md" data-testid="lab-map" role="application" aria-label={t('tab.map')} />;
}
