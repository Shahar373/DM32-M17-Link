// SPDX-License-Identifier: MIT
// Offline MBTiles plus optional online tiles, with the offline map as the fallback. Ported from
// station_map/m17link_station_map/web/tiles.js (branch feature/fp2-station-map-redesign). Only tile addresses (z/x/y)
// ever go to an online provider. Difference here: the offline map is not enlarged without limit. Beyond
// ENLARGE_ZOOMS past its detail the offline tiles are hidden, so a coarse map never turns into a blur.
import L from 'leaflet';
import type { MapSource, OnlineSource } from '../api/types';

const TRANSPARENT = 'data:image/gif;base64,R0lGODlhAQABAIAAAAAAAP///yH5BAEAAAAALAAAAAABAAEAAAIBRAA7';
const RETRY_MS = 30000;
export const ENLARGE_ZOOMS = 2;

export type TileState = 'offline' | 'loading' | 'ok' | 'partial' | 'failed' | 'blocked' | 'none';

/** Highest zoom with real offline detail at the map centre, or null without an offline source. */
export function nativeZoom(map: L.Map, offline: MapSource | null): number | null {
  if (!offline) return null;
  const c = map.getCenter(), b = offline.bounds;
  const inside = !b || (c.lng >= b[0] && c.lat >= b[1] && c.lng <= b[2] && c.lat <= b[3]);
  return offline.full_zoom != null && !inside ? offline.full_zoom : offline.maxzoom;
}

const esc = (s: string) => s.replace(/[&<>"']/g, (c) => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c]!));

export function createTileStack(map: L.Map, { offline, online, onState, onMissing }: { offline: MapSource | null;
  online: OnlineSource | null; onState: (s: TileState) => void;
  /** offline tiles the package does not hold, in the view being drawn */
  onMissing?: (n: number) => void }) {
  const layers: L.TileLayer[] = [];
  let onlineLayer: L.TileLayer | null = null, good = 0, bad = 0;
  let state: TileState = online ? 'loading' : offline ? 'offline' : 'none';
  const set = (next: TileState) => { if (next !== state && state !== 'blocked') { state = next; onState(state); } };
  const judge = () => set(bad === 0 ? 'ok' : good === 0 ? 'failed' : 'partial');

  if (offline) {
    const url = `/tiles/${encodeURIComponent(offline.id)}/{z}/{x}/{y}.png`;
    const partial = offline.full_zoom != null && offline.full_zoom < offline.maxzoom;
    const common = { minZoom: 0, minNativeZoom: offline.minzoom, className: 'm17-tiles', errorTileUrl: TRANSPARENT };
    // whole-world zooms of the same file under the detailed area: outside its coverage the map stays readable
    if (partial) layers.push(L.tileLayer(url, { ...common, maxZoom: offline.full_zoom! + ENLARGE_ZOOMS + 1, maxNativeZoom: offline.full_zoom!, zIndex: 1 }));
    layers.push(L.tileLayer(url, { ...common, maxZoom: offline.maxzoom + ENLARGE_ZOOMS, maxNativeZoom: offline.maxzoom, zIndex: 2,
      attribution: online ? '' : esc(offline.attribution || offline.name) }));
  }
  if (onMissing) {
    let missing = 0;
    layers.forEach((l) => {
      l.on('loading', () => { missing = 0; onMissing(0); });
      l.on('tileerror', () => onMissing(++missing));
    });
  }
  if (online) {
    onlineLayer = L.tileLayer(online.url, {
      maxZoom: 19, maxNativeZoom: online.maxzoom || 19, zIndex: 3, errorTileUrl: TRANSPARENT, updateWhenIdle: true,
      keepBuffer: 1, className: online.kind === 'satellite' ? '' : 'm17-tiles',
      attribution: online.builtin || /openstreetmap/i.test(online.url)
        ? '© <a href="https://www.openstreetmap.org/copyright" target="_blank" rel="noopener noreferrer">OpenStreetMap</a> contributors'
        : esc(online.attribution),
      // The page sends no referrer. Providers (OSM requires one) get the origin only, never a path or query.
      referrerPolicy: 'origin',
    });
    onlineLayer.on('loading', () => { good = 0; bad = 0; });
    onlineLayer.on('tileload', (e) => { if (!(e as L.TileEvent).tile.getAttribute('src')!.startsWith('data:')) { good++; judge(); } });
    onlineLayer.on('tileerror', () => { bad++; judge(); });
    layers.push(onlineLayer);
  }
  layers.forEach((l) => l.addTo(map));
  onState(state);

  // the gateway's Content-Security-Policy refuses hosts it was not configured with: say so, do not retry
  const origin = online ? online.url.split('/').slice(0, 3).join('/').replace('{s}.', '') : '';
  const csp = (e: SecurityPolicyViolationEvent) => {
    if (online && e.blockedURI.startsWith('https://') && e.blockedURI.endsWith(origin.slice(8))) set('blocked');
    else if (online && e.blockedURI.startsWith(origin)) set('blocked');
  };
  const retry = () => { if (onlineLayer && state !== 'ok' && state !== 'blocked') onlineLayer.redraw(); };
  const lost = () => { if (online) set('failed'); };
  document.addEventListener('securitypolicyviolation', csp);
  window.addEventListener('online', retry);
  window.addEventListener('offline', lost);
  const timer = window.setInterval(retry, RETRY_MS);
  return {
    remove() {
      window.clearInterval(timer);
      document.removeEventListener('securitypolicyviolation', csp);
      window.removeEventListener('online', retry);
      window.removeEventListener('offline', lost);
      layers.forEach((l) => map.removeLayer(l));
    },
  };
}
