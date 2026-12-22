// SPDX-License-Identifier: MIT
// Base map layers: offline MBTiles (served by this application) and opt-in online tiles with an offline fallback
// underneath. Only tile addresses (z/x/y) ever go to a provider; no station data is part of a request.
import { t } from "./i18n.js";
import { createTileStack } from "./tiles.js";

const OSM_CREDIT = '© <a href="https://www.openstreetmap.org/copyright" target="_blank" rel="noopener noreferrer">OpenStreetMap</a> contributors';
const esc = (s) => String(s ?? "").replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" })[c]);

export function createLayers(map, getInfo) {
  const select = document.getElementById("map-source");
  const pill = document.getElementById("offline-pill");
  const warn = document.getElementById("zoom-warn");
  let stack = null, offline = null, online = null;
  const state = () => stack?.state() ?? "none";

  function render() {
    const state = stack?.state() ?? "none";
    const [cls, key] = {
      offline: ["ok", "offline_ok"], loading: ["warn", "online_loading"], ok: ["ok", "online_ok"],
      partial: ["warn", "online_partial"], failed: ["bad", offline ? "online_failed" : "online_failed_nofallback"],
      none: ["bad", "no_map"],
    }[state];
    pill.className = `pill ${cls}`;
    pill.textContent = online && (state === "ok" || state === "loading") ? `${t(key)} · ${online.name || online.id}` : t(key);
    pill.title = offline && !online ? `${offline.name} · z${offline.minzoom}-${offline.maxzoom} · ${offline.tile_count} tiles` : online?.name || "";
    const n = stack?.nativeZoom();
    const enlarged = !!stack?.enlarged();
    warn.hidden = !enlarged;
    if (enlarged) warn.textContent = t("overzoom", { n });
    document.getElementById("layer-note").textContent = online ? t("online_note") : offline ? t("offline_note", { n: offline.maxzoom }) : "";
    const tg = document.getElementById("online-toggle");
    tg.textContent = t(getInfo().online_maps ? "online_disable" : "online_enable");
  }

  function set(id) {
    const info = getInfo();
    const previous = stack?.state();
    stack?.remove();
    offline = info.maps.find((m) => m.id === id && m.available) || null;
    online = info.online_sources.find((m) => m.id === id) || null;
    if (online) offline = info.maps.find((m) => m.id === info.default_map && m.available) || info.maps.find((m) => m.available) || null;
    stack = createTileStack(L, map, {
      offline, online, previous, missingTile: "/static/missing-tile.svg", onState: render,
      offlineAttribution: esc(offline?.attribution), onlineAttribution: online?.builtin ? OSM_CREDIT : esc(online?.attribution),
    });
    render();
  }

  function fill(wanted) {
    const info = getInfo();
    const items = info.maps.filter((m) => m.available).map((m) => [m.id, `${m.name || m.id} (${t("offline")})`])
      .concat(info.online_sources.map((m) => [m.id, `${m.name || m.id} (${t("online")})`]));
    select.innerHTML = items.map(([id, n]) => `<option value="${esc(id)}">${esc(n)}</option>`).join("");
    // the stored choice first: a browser may restore the old <select> value across a reload
    const want = wanted || localStorage.getItem("m17map.source") || select.value;
    const pick = items.find(([id]) => id === want)?.[0] ?? info.default_map ?? items[0]?.[0];
    if (pick) select.value = pick;
    set(pick);
    if (pick) localStorage.setItem("m17map.source", pick);
  }

  select.addEventListener("change", () => { localStorage.setItem("m17map.source", select.value); set(select.value); });
  map.on("zoomend moveend", render);
  return { fill, set, render, state };
}
