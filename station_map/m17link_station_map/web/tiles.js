// SPDX-License-Identifier: MIT
// Framework-free Leaflet tile handling, shared by any page that shows these maps (this page; usable from the
// Gateway's React MapView). No DOM ids, no strings, no globals besides what is passed in.
//
// `offline` is a source as returned by /api/v1/maps (Station Map and Gateway use the same MBTiles registry);
// `online` is { url, maxzoom, attribution, kind }. Only tile addresses (z/x/y) ever go to an online provider.

const TRANSPARENT = "data:image/gif;base64,R0lGODlhAQABAIAAAAAAAP///yH5BAEAAAAALAAAAAABAAEAAAIBRAA7";
const RETRY_MS = 30000;

/** Highest zoom with real detail at the map centre, or null without an offline source. */
export function nativeZoom(map, offline) {
  if (!offline || !map._loaded) return null; // no centre before the first setView
  const c = map.getCenter(), b = offline.bounds;
  const inside = !b || (c.lng >= b[0] && c.lat >= b[1] && c.lng <= b[2] && c.lat <= b[3]);
  return offline.full_zoom != null && !inside ? offline.full_zoom : offline.maxzoom;
}

/**
 * Adds the layers to `map`. With an online source, the offline one stays underneath as the fallback.
 * `onState` gets "offline" | "loading" | "ok" | "partial" | "failed" | "none".
 */
export function createTileStack(L, map, { offline = null, online = null, offlineAttribution = "", onlineAttribution = "",
  missingTile = null, previous = null, onState = () => {} } = {}) {
  const layers = [];
  let onlineLayer = null, good = 0, bad = 0;
  let state = online ? (previous === "failed" ? "failed" : "loading") : offline ? "offline" : "none";
  const add = (layer) => { layer.addTo(map); layers.push(layer); return layer; };
  const set = (next) => { if (next !== state) { state = next; onState(state); } };
  const judge = () => set(bad === 0 ? "ok" : good === 0 ? "failed" : "partial");

  if (offline) {
    const url = `/tiles/${offline.id}/{z}/{x}/{y}.${offline.format}`;
    const partial = offline.full_zoom != null && offline.full_zoom < offline.maxzoom;
    const hole = missingTile || TRANSPARENT;
    // whole-world zooms of the same file under the detailed area: outside its coverage the map stays readable
    if (partial) add(L.tileLayer(url, { maxZoom: 18, maxNativeZoom: offline.full_zoom, minNativeZoom: offline.minzoom, errorTileUrl: hole, zIndex: 1 }));
    add(L.tileLayer(url, { minZoom: 0, maxZoom: 18, maxNativeZoom: offline.maxzoom, minNativeZoom: offline.minzoom,
      attribution: online ? "" : offlineAttribution, zIndex: 2,
      errorTileUrl: partial || online ? TRANSPARENT : hole, keepBuffer: 2, updateWhenIdle: false }));
  }
  if (online) {
    onlineLayer = L.tileLayer(online.url, {
      maxZoom: 18, maxNativeZoom: online.maxzoom || 19, attribution: onlineAttribution,
      errorTileUrl: TRANSPARENT, zIndex: 3, updateWhenIdle: true, keepBuffer: 1,
      // The page itself sends no referrer. Providers (OSM requires it) get the origin only, never a path or query.
      referrerPolicy: "origin",
    });
    onlineLayer.on("loading", () => { good = 0; bad = 0; });
    onlineLayer.on("tileload", (e) => { if (!e.tile.src.startsWith("data:")) { good++; judge(); } });
    onlineLayer.on("tileerror", () => { bad++; judge(); });
    add(onlineLayer);
  }
  // the dark theme inverts street maps; photographs must keep their colours
  map.getContainer().classList.toggle("raw-tiles", online?.kind === "satellite");

  const retry = () => { if (onlineLayer && state !== "ok") onlineLayer.redraw(); };
  const lost = () => { if (online) set("failed"); };
  window.addEventListener("online", retry);
  window.addEventListener("offline", lost);
  const timer = setInterval(retry, RETRY_MS);
  return {
    state: () => state,
    /** true when what is on screen is offline tiles enlarged beyond their detail */
    enlarged: () => { const n = nativeZoom(map, offline); return n != null && map.getZoom() > n + 0.5 && (state === "offline" || state === "failed"); },
    nativeZoom: () => nativeZoom(map, offline),
    remove() {
      clearInterval(timer);
      window.removeEventListener("online", retry);
      window.removeEventListener("offline", lost);
      layers.forEach((l) => map.removeLayer(l));
    },
  };
}
