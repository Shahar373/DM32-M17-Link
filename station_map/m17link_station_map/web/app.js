// SPDX-License-Identifier: MIT
// M17Link Station Map: the page. Plain ES modules, Leaflet 1.9 and Leaflet.markercluster, all served locally.
import { t, setLang, getLang, fmtAgo, fmtDuration } from "./i18n.js";
import * as G from "./geo.js";
import { classify, onMap, ORDER } from "./status.js";

const UI_TOKEN = document.querySelector('meta[name="m17map-ui"]').content;
const $ = (s) => document.querySelector(s);
const esc = (s) => String(s ?? "").replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" })[c]);
// Callsigns, coordinates and numbers keep left-to-right order inside Hebrew text. A value that contains Hebrew (a
// duration "2 שנ׳", a unit "5 מ׳") is isolated with automatic direction instead, so it is not read backwards.
const ltr = (s) => (/[\u0590-\u05FF]/.test(String(s)) ? `<bdi>${esc(s)}</bdi>` : `<bdi dir="ltr">${esc(s)}</bdi>`);
const iso = (s) => `\u2066${s}\u2069`; // left-to-right isolate for plain-text (textContent) numbers with units
const params = new URLSearchParams(location.search);

const S = {
  stations: new Map(), views: new Map(), info: null, thr: { current_s: 30, recent_s: 120, stale_s: 600 },
  sel: null, follow: false, filter: "all", sort: "status", q: "", labels: true, trails: true, cluster: true, grid: false,
  coord: "dd", ref: null, mode: "live", simState: "stopped", timeOffset: 0, connected: false,
  lastAccepted: null, lastAcceptedAt: 0, evRate: 0, latency: { last: null, max: 0, samples: [] }, renderMs: 0,
  measure: null, refPick: false, trailPts: new Map(), selTrail: null, replay: null, settings: {},
};
const metrics = { firstRenderMs: null, renders: 0, markerUpdates: 0, latencies: [], deltaMsMax: 0, deltaMsSum: 0 };
window.__m17map = { S, metrics };
const nowS = () => Date.now() / 1000 + S.timeOffset;

// ---- api ---------------------------------------------------------------------------------------------------
async function api(path, opts = {}) {
  const headers = { ...(opts.headers || {}) };
  if (opts.method && opts.method !== "GET") headers["X-M17Map-UI"] = UI_TOKEN;
  if (opts.json !== undefined) { headers["Content-Type"] = "application/json"; opts.body = JSON.stringify(opts.json); }
  const r = await fetch(path, { ...opts, headers });
  if (!r.ok) {
    let msg = r.statusText;
    try { msg = (await r.json()).detail || msg; } catch { /* not JSON */ }
    throw new Error(`${r.status}: ${msg}`);
  }
  return r.headers.get("content-type")?.includes("json") ? r.json() : r.text();
}

function toast(msg, ms = 2200) {
  const el = $("#toast");
  el.textContent = msg; el.hidden = false;
  clearTimeout(toast._t); toast._t = setTimeout(() => (el.hidden = true), ms);
}

// ---- map ---------------------------------------------------------------------------------------------------
const map = L.map("map", { zoomControl: true, preferCanvas: false, worldCopyJump: true, minZoom: 2, maxZoom: 18,
  zoomSnap: 0.5, attributionControl: true, doubleClickZoom: true });
window.__m17map.map = map;
L.control.scale({ metric: true, imperial: false, position: "bottomleft" }).addTo(map);
map.attributionControl.setPrefix(false);
const canvas = L.canvas({ padding: 0.3 });
const trailLayer = L.layerGroup().addTo(map);
const selTrailLayer = L.layerGroup().addTo(map);
const gridLayer = L.layerGroup();
const measureLayer = L.layerGroup().addTo(map);
const refLayer = L.layerGroup().addTo(map);
let tileLayer = null, baseLayer = null;
const TRANSPARENT = "data:image/gif;base64,R0lGODlhAQABAIAAAAAAAP///yH5BAEAAAAALAAAAAABAAEAAAIBRAA7";
new ResizeObserver(() => map.invalidateSize({ pan: false })).observe(document.getElementById("map"));
const markers = new Map(); // id -> { m, key, status, latlng }

function makeCluster() {
  return L.markerClusterGroup({
    chunkedLoading: true, maxClusterRadius: 36, disableClusteringAtZoom: 12, spiderfyOnMaxZoom: true,
    showCoverageOnHover: false, animate: false,
    iconCreateFunction(c) {
      const kids = c.getAllChildMarkers();
      let best = 99;
      for (const k of kids) best = Math.min(best, ORDER.indexOf(k.options.status));
      const st = ORDER[best] || "old";
      const n = c.getChildCount(), size = n < 10 ? 30 : n < 100 ? 36 : 44;
      return L.divIcon({ className: "", iconSize: [size, size],
        html: `<div class="cl" style="width:${size}px;height:${size}px;--cc:var(--c-${st})">${n}</div>` });
    },
  });
}
let markerLayer = makeCluster().addTo(map);

function labelAge(status, age) {
  if (status === "current" || status === "recent" || age == null) return "";
  return `<span class="age">${esc(fmtDuration(age).replace(/ \d+(s|שנ׳)$/, ""))}</span>`;
}

function iconFor(v, status, age, sel) {
  const p = v.position;
  const head = p && p.heading != null && (p.speed ?? 0) > 1 ? `<div class="mk-head" style="transform:rotate(${Math.round(p.heading)}deg)"></div>` : "";
  const key = `${status}|${head ? Math.round(p.heading / 5) : "-"}|${sel ? 1 : 0}|${v.callsign}|${labelAge(status, age)}|${v.simulation}`;
  const html = `<div class="mk ${status}${sel ? " sel" : ""}">${status === "current" ? '<div class="mk-pulse"></div>' : ""}${head}<div class="mk-dot"></div>` +
    `${v.simulation ? '<div class="mk-sim">S</div>' : ""}<div class="mk-label">${esc(v.callsign || v.station_id)}${labelAge(status, age)}</div></div>`;
  return { key, icon: L.divIcon({ className: "", html, iconSize: [0, 0] }) };
}

// The view used for drawing: live state, or the replayed state at the replay cursor.
function drawView(id) {
  if (S.mode === "replay" && S.replay) return S.replay.views.get(id) || null;
  return S.views.get(id) || null;
}
function drawNow() { return S.mode === "replay" && S.replay ? S.replay.cur : nowS(); }

let pendingAdd = [], pendingRemove = [];
function updateMarker(id) {
  const v = drawView(id);
  const rec = markers.get(id);
  const [status, age] = v ? classify(v, drawNow(), S.thr) : [null, null];
  if (!v || !v.position || !onMap(status)) {
    if (rec) { pendingRemove.push(rec.m); markers.delete(id); }
    return;
  }
  const ll = [v.position.lat, v.position.lon];
  const { key, icon } = iconFor(v, status, age, S.sel === id);
  if (!rec) {
    const m = L.marker(ll, { icon, status, keyboard: false, riseOnHover: true, title: v.callsign || id });
    m.on("click", () => onMarkerClick(id));
    markers.set(id, { m, key, status, ll });
    pendingAdd.push(m);
    metrics.markerUpdates++;
    return;
  }
  const moved = rec.ll[0] !== ll[0] || rec.ll[1] !== ll[1];
  if (key !== rec.key) { rec.m.setIcon(icon); rec.key = key; rec.m.options.status = status; metrics.markerUpdates++; }
  if (moved) {
    rec.ll = ll;
    if (S.cluster) { pendingRemove.push(rec.m); rec.m.setLatLng(ll); pendingAdd.push(rec.m); } else rec.m.setLatLng(ll);
    metrics.markerUpdates++;
  }
}
// Many stations at a regional zoom: labels would overlap into an unreadable band, so they are hidden until the
// operator zooms in (the callsign stays in the marker's tooltip, the list and the details panel).
const DENSE_MARKERS = 150, DENSE_ZOOM = 12;
function updateDensity() { $("#map").classList.toggle("dense", markers.size > DENSE_MARKERS && map.getZoom() < DENSE_ZOOM); }
map.on("zoomend", updateDensity);
function flushMarkers() {
  updateDensity();
  if (pendingRemove.length) { markerLayer.removeLayers ? markerLayer.removeLayers(pendingRemove) : pendingRemove.forEach((m) => markerLayer.removeLayer(m)); }
  if (pendingAdd.length) { markerLayer.addLayers ? markerLayer.addLayers(pendingAdd) : pendingAdd.forEach((m) => markerLayer.addLayer(m)); }
  pendingAdd = []; pendingRemove = [];
}
function rebuildMarkerLayer() {
  map.removeLayer(markerLayer);
  markerLayer = S.cluster ? makeCluster() : L.layerGroup();
  markers.clear();
  markerLayer.addTo(map);
  for (const id of allIds()) updateMarker(id);
  flushMarkers();
}
function allIds() { return S.mode === "replay" && S.replay ? [...new Set([...S.replay.views.keys()])] : [...S.views.keys()]; }

function onMarkerClick(id) {
  if (S.measure) { const v = drawView(id); if (v?.position) addMeasurePoint(L.latLng(v.position.lat, v.position.lon), v.callsign); return; }
  select(id, false);
}

// ---- tiles -------------------------------------------------------------------------------------------------
function setMapSource(id) {
  const info = S.info;
  if (tileLayer) map.removeLayer(tileLayer);
  if (baseLayer) map.removeLayer(baseLayer);
  tileLayer = baseLayer = null;
  const src = info.maps.find((m) => m.id === id && m.available);
  const online = info.online_sources.find((m) => m.id === id);
  const pill = $("#offline-pill");
  if (src) {
    const url = `/tiles/${src.id}/{z}/{x}/{y}.${src.format}`;
    const partial = src.full_zoom != null && src.full_zoom < src.maxzoom;
    if (partial) {
      // whole-world zooms of the same file under the detailed area: outside the detailed coverage the map stays
      // readable (coarser) instead of blank
      baseLayer = L.tileLayer(url, { maxZoom: 18, maxNativeZoom: src.full_zoom, minNativeZoom: src.minzoom,
        errorTileUrl: "/static/missing-tile.svg" }).addTo(map);
    }
    tileLayer = L.tileLayer(url, {
      minZoom: 0, maxZoom: 18, maxNativeZoom: src.maxzoom, minNativeZoom: src.minzoom, attribution: esc(src.attribution),
      errorTileUrl: partial ? TRANSPARENT : "/static/missing-tile.svg", keepBuffer: 2, updateWhenIdle: false,
    }).addTo(map);
    pill.className = "pill ok"; pill.textContent = t("offline_ok"); pill.title = `${src.name} · z${src.minzoom}-${src.maxzoom} · ${src.tile_count} tiles`;
  } else if (online) {
    tileLayer = L.tileLayer(online.url, { maxZoom: online.maxzoom || 19, attribution: esc(online.attribution) }).addTo(map);
    pill.className = "pill warn"; pill.textContent = "ONLINE"; pill.title = online.url;
  } else {
    pill.className = "pill bad"; pill.textContent = t("no_map");
  }
  tileLayer?.bringToBack(); baseLayer?.bringToBack();
  localStorage.setItem("m17map.source", id || "");
}
function fillSources() {
  const sel = $("#map-source");
  const items = S.info.maps.filter((m) => m.available).map((m) => [m.id, m.name || m.id])
    .concat(S.info.online_sources.map((m) => [m.id, `${m.name || m.id} (online)`]));
  sel.innerHTML = items.map(([id, n]) => `<option value="${esc(id)}">${esc(n)}</option>`).join("");
  const want = params.get("map") || localStorage.getItem("m17map.source") || S.info.default_map;
  const pick = items.find(([id]) => id === want)?.[0] ?? S.info.default_map ?? items[0]?.[0];
  if (pick) sel.value = pick;
  setMapSource(pick);
}
$("#map-source").addEventListener("change", (e) => setMapSource(e.target.value));

// ---- live connection ---------------------------------------------------------------------------------------
let ws = null, wsRetry = 0;
function connect() {
  const proto = location.protocol === "https:" ? "wss" : "ws";
  ws = new WebSocket(`${proto}://${location.host}/api/v1/live`);
  setConn("connecting");
  ws.onopen = () => { wsRetry = 0; setConn("ok"); ping(); };
  ws.onclose = () => { setConn("bad"); setTimeout(connect, Math.min(10000, 500 * 2 ** wsRetry++)); };
  ws.onmessage = (e) => {
    const m = JSON.parse(e.data);
    if (m.type === "snapshot") onSnapshot(m);
    else if (m.type === "delta") onDelta(m);
    else if (m.type === "pong") {
      const rtt = Date.now() - m.t;
      S.timeOffset = m.server_t + rtt / 2000 - Date.now() / 1000;
      S.rtt = rtt;
    }
  };
}
function ping() { if (ws?.readyState === 1) ws.send(JSON.stringify({ type: "ping", t: Date.now() })); }
setInterval(ping, 10000);
function setConn(s) {
  S.connected = s === "ok";
  const el = $("#conn");
  el.className = `conn ${s === "ok" ? "ok" : s === "bad" ? "bad" : ""}`;
  $("#conn-text").textContent = t(s === "ok" ? "connected" : s === "bad" ? "disconnected" : "connecting");
}

function storeView(v) { S.views.set(v.station_id, v); }
function onSnapshot(m) {
  const t0 = performance.now();
  S.timeOffset = m.time_t - Date.now() / 1000;
  S.views.clear();
  for (const v of m.stations) storeView(v);
  S.summary = m.summary;
  setSim(m.simulation?.state, m.simulation?.params?.scenario);
  if (S.mode === "live") { rebuildMarkerLayer(); }
  for (const v of m.stations) pushTrail(v);
  renderAll();
  if (!S.fitted && S.views.size) { fitAll(); S.fitted = true; }
  if (metrics.firstRenderMs == null) {
    metrics.firstRenderMs = performance.now() - t0;
    // navigation start -> first snapshot drawn (markers added); the next frame is the first paint with stations
    requestAnimationFrame(() => { metrics.navToStationsMs = performance.now(); });
  }
}
function onDelta(m) {
  const t0 = performance.now();
  const now = m.time_t;
  for (const v of m.stations) {
    storeView(v);
    pushTrail(v);
    if (S.mode === "live") updateMarker(v.station_id);
    if (v.last_heard_t) {
      const lat = Math.max(0, (Date.now() / 1000 + S.timeOffset) - v.last_heard_t) * 1000;
      if (lat < 60000) { S.latency.last = lat; S.latency.samples.push(lat); }
    }
  }
  for (const id of m.removed || []) {
    S.views.delete(id); S.trailPts.delete(id);
    if (S.mode === "live") updateMarker(id);
    if (S.sel === id) closeDetails();
  }
  if (S.mode === "live") flushMarkers();
  S.summary = m.summary;
  const acc = m.summary?.counters?.accepted ?? 0;
  if (S.lastAccepted != null && now > S.lastAcceptedAt) S.evRate = 0.7 * S.evRate + 0.3 * ((acc - S.lastAccepted) / (now - S.lastAcceptedAt));
  S.lastAccepted = acc; S.lastAcceptedAt = now;
  if (m.stations.length) S.lastDelta = now;
  setSim(m.simulation?.state, m.simulation?.scenario);
  if (S.follow && S.sel && S.mode === "live") followSel();
  S.renderMs = performance.now() - t0;
  metrics.renders++;
  metrics.deltaMsSum += S.renderMs;
  if (S.renderMs > metrics.deltaMsMax) metrics.deltaMsMax = S.renderMs;
  if (S.latency.samples.length > 200) S.latency.samples.splice(0, 100);
  metrics.latencies = S.latency.samples;
}

// ---- trails (live, in memory) -------------------------------------------------------------------------------
const TRAIL_MAX = 120, TRAIL_AGE = 1200;
function pushTrail(v) {
  if (!v.position) return;
  let a = S.trailPts.get(v.station_id);
  if (!a) S.trailPts.set(v.station_id, (a = []));
  const p = v.position, last = a[a.length - 1];
  if (!last || last[2] !== p.time_t) {
    if (last && p.time_t < last[2]) return; // late report: not added to the live line
    a.push([p.lat, p.lon, p.time_t]);
    if (a.length > TRAIL_MAX) a.splice(0, a.length - TRAIL_MAX);
  }
}
function drawTrails() {
  trailLayer.clearLayers();
  if (!S.trails) return;
  const now = drawNow();
  const src = S.mode === "replay" && S.replay ? S.replay.trails : S.trailPts;
  for (const [id, pts] of src) {
    const v = drawView(id);
    if (!v || !v.position) continue;
    const [st] = classify(v, now, S.thr);
    if (!onMap(st)) continue;
    const recent = pts.filter((p) => now - p[2] < TRAIL_AGE && p[2] <= now + 1);
    if (recent.length < 2) continue;
    const color = getComputedStyle(document.body).getPropertyValue(`--c-${st}`).trim() || "#3fb6ff";
    L.polyline(G.unwrap(recent.map((p) => [p[0], p[1]])), { renderer: canvas, color, weight: id === S.sel ? 3 : 2,
      opacity: st === "current" || st === "recent" ? 0.75 : 0.35, dashArray: st === "stale" || st === "old" ? "4 6" : null,
      interactive: false }).addTo(trailLayer);
  }
}

async function loadSelTrail(id) {
  selTrailLayer.clearLayers();
  S.selTrail = null;
  if (!id || S.mode !== "live") return;
  try {
    const r = await api(`/api/v1/history?station_id=${encodeURIComponent(id)}&simplify_m=2`);
    if (S.sel !== id) return;
    S.selTrail = r.points;
    if (r.points.length >= 2) {
      L.polyline(G.unwrap(r.points.map((p) => [p[2], p[3]])), { renderer: canvas, color: "#3fb6ff", weight: 4, opacity: 0.45,
        interactive: false }).addTo(selTrailLayer);
    }
    renderDetails();
  } catch { /* history unavailable */ }
}

// ---- list --------------------------------------------------------------------------------------------------
const rows = new Map();
let lastOrder = "";
function filtered(now) {
  const q = S.q.trim().toLowerCase();
  const out = [];
  for (const v of S.views.values()) {
    const [st, age] = classify(v, now, S.thr);
    if (q && !(`${v.callsign || ""} ${v.display_name || ""} ${v.station_id}`.toLowerCase().includes(q))) continue;
    const f = S.filter;
    if (f === "active" && !(st === "current" || st === "recent")) continue;
    if (f === "gps" && !(v.position && onMap(st))) continue;
    if (f === "stale" && !(st === "stale" || st === "old")) continue;
    if (f === "nofix" && st !== "no_fix") continue;
    if (f === "fav" && !v.favorite) continue;
    out.push({ v, st, age, dist: S.ref && v.position ? G.distance(S.ref.lat, S.ref.lon, v.position.lat, v.position.lon) : null });
  }
  const by = {
    callsign: (a, b) => (a.v.callsign || a.v.station_id).localeCompare(b.v.callsign || b.v.station_id),
    heard: (a, b) => (b.v.last_heard_t || 0) - (a.v.last_heard_t || 0),
    status: (a, b) => ORDER.indexOf(a.st) - ORDER.indexOf(b.st) || (b.v.favorite - a.v.favorite) || by.callsign(a, b),
    distance: (a, b) => (a.dist ?? 1e12) - (b.dist ?? 1e12),
  };
  out.sort(by[S.sort] || by.status);
  return out;
}
function rowHtml(e, now) {
  const v = e.v, lq = v.link_quality;
  const heard = v.last_heard_t ? fmtAgo(now - v.last_heard_t) : t("unavailable");
  const gps = v.position ? `<svg><use href="#i-${e.st === "no_fix" ? "nogps" : "gps"}"/></svg>` : `<svg style="opacity:.35"><use href="#i-nogps"/></svg>`;
  const batt = v.battery_percent != null ? `<span title="${esc(t("battery"))}"><svg><use href="#i-batt"/></svg>${ltr(Math.round(v.battery_percent) + "%")}</span>` : "";
  const sig = lq?.rssi_dbm != null ? `<span title="RSSI"><svg><use href="#i-signal"/></svg>${ltr(Math.round(lq.rssi_dbm) + " dBm")}</span>` : "";
  const dist = e.dist != null ? `<span title="${esc(t("distance_ref"))}">${ltr(G.fmtDistance(e.dist, { km: t("km"), m: t("m") }))}</span>` : "";
  return `<span class="sdot ${e.st}" title="${esc(t(e.st))}"></span>` +
    `<span class="call">${ltr(v.callsign || v.station_id)}${v.favorite ? '<svg class="fav"><use href="#i-star"/></svg>' : ""}${v.simulation ? `<span class="tag">${esc(t("sim_tag"))}</span>` : ""}</span>` +
    `<span class="meta">${esc(heard)}</span>` +
    `<span class="name">${esc(v.display_name || t(e.st))}</span>` +
    `<span class="meta2">${dist}${sig}${batt}${gps}</span>`;
}
function renderList() {
  const now = nowS();
  const list = $("#list");
  const items = filtered(now);
  $("#count").textContent = t("stations_n", { n: items.length });
  const keep = new Set();
  for (const e of items) {
    const id = e.v.station_id;
    keep.add(id);
    let r = rows.get(id);
    if (!r) {
      const el = document.createElement("div");
      el.className = "row"; el.setAttribute("role", "option"); el.dataset.id = id;
      el.addEventListener("click", () => select(id, true));
      r = { el, html: "" }; rows.set(id, r);
    }
    const h = rowHtml(e, now);
    if (h !== r.html) { r.el.innerHTML = h; r.html = h; }
    const sel = S.sel === id;
    r.el.classList.toggle("sel", sel); r.el.setAttribute("aria-selected", sel);
  }
  for (const [id, r] of rows) if (!keep.has(id)) { r.el.remove(); rows.delete(id); }
  const order = items.map((e) => e.v.station_id).join("|");
  if (order !== lastOrder) {
    const frag = document.createDocumentFragment();
    for (const e of items) frag.appendChild(rows.get(e.v.station_id).el);
    list.appendChild(frag);
    lastOrder = order;
  }
  let empty = list.querySelector(".empty");
  if (!items.length && !empty) { empty = document.createElement("div"); empty.className = "empty"; list.appendChild(empty); }
  if (empty) { if (items.length) empty.remove(); else empty.textContent = t("no_stations"); }
  S.listItems = items;
}

// ---- details ----------------------------------------------------------------------------------------------
function kv(k, v, cls = "") { return `<span class="k">${esc(t(k))}</span><span class="v ${cls}">${v}</span>`; }
function renderDetails() {
  const el = $("#details");
  const id = S.sel;
  const v = id && (S.mode === "replay" ? drawView(id) || S.views.get(id) : S.views.get(id));
  if (!v) { el.hidden = true; return; }
  el.hidden = false;
  const now = drawNow();
  const [st, age] = classify(v, now, S.thr);
  const p = v.position, lq = v.link_quality || {};
  const NA = `<span style="opacity:.5">${t("unavailable")}</span>`;
  const n = (x, d = 0, u = "") => (x == null ? NA : ltr(`${Number(x).toFixed(d)}${u ? " " + u : ""}`));
  const time = (tt) => (tt == null ? NA : `${ltr(new Date(tt * 1000).toISOString().replace("T", " ").slice(0, 19) + "Z")}<br><small>${esc(fmtAgo(now - tt))}</small>`);
  let warn = "";
  if (st === "stale" || st === "old") warn = `<div class="big-warn stale">${esc(t(st))}: ${esc(t("fix_age"))} ${ltr(fmtDuration(age))}</div>`;
  if (st === "no_fix") warn = `<div class="big-warn no_fix">${esc(t("no_fix_d"))}</div>`;
  if (v.simulation) warn += `<div class="big-warn sim">${esc(t("sim_banner"))}</div>`;
  const refInfo = S.ref && p ? (() => {
    const d = G.distance(S.ref.lat, S.ref.lon, p.lat, p.lon), b = G.bearing(S.ref.lat, S.ref.lon, p.lat, p.lon);
    return kv("distance_ref", ltr(`${G.fmtDistance(d, { km: t("km"), m: t("m") })} · ${b == null ? "—" : b.toFixed(1) + "°"}`));
  })() : "";
  const rx = Object.entries(v.receivers || {}).sort((a, b) => b[1] - a[1]).map(([r, tt]) => `${ltr(r)} <small>${esc(fmtAgo(now - tt))}</small>`).join("<br>") || NA;
  const ch = Object.entries(v.channels || {}).sort((a, b) => b[1] - a[1]).map(([c, tt]) => `${ltr(c)} <small>${esc(fmtAgo(now - tt))}</small>`).join("<br>") || NA;
  const msgs = (v.messages || []).slice().reverse().map((m) => `<div class="msg"><div class="when">${ltr(new Date(m.t * 1000).toISOString().slice(11, 19) + "Z")} · ${ltr(m.receiver_id || "")}</div><div dir="auto">${esc(m.text)}</div></div>`).join("") || `<div class="empty" style="padding:4px">${NA}</div>`;
  const hist = S.selTrail && S.sel === id ? (() => {
    const pts = S.selTrail;
    if (!pts.length) return `<div class="note">${esc(v.simulation ? t("history_points", { n: 0 }) : t("history_off"))}</div>`;
    let d = 0;
    for (let i = 1; i < pts.length; i++) d += G.distance(pts[i - 1][2], pts[i - 1][3], pts[i][2], pts[i][3]) || 0;
    return `<div class="kv">${kv("history", ltr(t("history_points", { n: pts.length })))}${kv("sort_heard", ltr(new Date(pts[0][1] * 1000).toISOString().slice(11, 19) + "–" + new Date(pts[pts.length - 1][1] * 1000).toISOString().slice(11, 19) + "Z"))}${kv("measure_total", ltr(G.fmtDistance(d, { km: t("km"), m: t("m") })))}</div>`;
  })() : `<div class="note">${esc(v.simulation || S.info?.history?.real_enabled ? "…" : t("history_off"))}</div>`;
  el.innerHTML = `
    <div class="det-head"><span class="sdot ${st}" style="width:14px;height:14px;border-radius:50%;display:inline-block"></span>
      <div class="grow"><div class="call">${ltr(v.callsign || v.station_id)}</div><div class="disp">${esc(v.display_name || "")}</div></div>
      <button class="icon-btn ${v.favorite ? "on" : ""}" id="d-fav" title="${esc(t("favorite"))}" aria-pressed="${v.favorite}"><svg><use href="#i-star"/></svg></button>
      <button class="icon-btn" id="d-close" title="${esc(t("close"))}"><svg><use href="#i-close"/></svg></button></div>
    <div style="padding:8px 12px 0"><span class="status-chip"><span class="sdot ${st}" style="width:10px;height:10px;border-radius:50%;display:inline-block"></span>${esc(t(st))}${age != null ? " · " + ltr(fmtDuration(age)) : ""}</span></div>
    ${warn}
    <div class="det-actions">
      <button class="text-btn" id="d-center"><svg><use href="#i-fit"/></svg>${esc(t("center"))}</button>
      <button class="text-btn ${S.follow ? "primary" : ""}" id="d-follow"><svg><use href="#i-follow"/></svg>${esc(t("follow"))}</button>
      <button class="text-btn" id="d-copy" ${p ? "" : "disabled"}><svg><use href="#i-copy"/></svg>${esc(t("copy"))}</button>
      <button class="text-btn" id="d-ref" ${p ? "" : "disabled"}><svg><use href="#i-ref"/></svg>${esc(t("set_ref"))}</button>
      <button class="text-btn" id="d-measure" ${p ? "" : "disabled"}><svg><use href="#i-ruler"/></svg>${esc(t("measure_from"))}</button>
      <button class="text-btn" id="d-merge"><svg><use href="#i-merge"/></svg>${esc(t("merge"))}</button>
      <button class="text-btn danger" id="d-delhist"><svg><use href="#i-trash"/></svg>${esc(t("delete_history"))}</button>
    </div>
    <div class="sect"><h3>${esc(t("position"))}</h3><div class="kv">
      ${kv("position", p ? ltr(G.fmtCoord(p.lat, p.lon, S.coord, 6)) + `<br><small>${ltr(G.maidenhead(p.lat, p.lon))}</small>` : NA)}
      ${kv("fix_time", p ? (p.fix_time_t != null ? time(p.fix_time_t) : `<span class="warn">${esc(t("fix_unknown"))}</span>`) : NA, p && p.fix_time_t == null ? "warn" : "")}
      ${kv("fix_age", age == null ? NA : ltr(fmtDuration(age)), st === "stale" || st === "old" ? "warn" : "")}
      ${kv("pos_received", p ? time(p.received_time_t) : NA)}
      ${kv("last_heard", time(v.last_heard_t))}
      ${kv("speed", n(p?.speed, 1, t("kmh")))}${kv("altitude", n(p?.alt, 0, t("m")))}
      ${kv("heading", p?.heading != null ? ltr(p.heading.toFixed(0) + "°") : NA)}${kv("accuracy", n(p?.accuracy, 0, t("m")))}
      ${refInfo}</div></div>
    <div class="sect"><h3>${esc(t("lq"))}</h3><div class="kv">
      ${kv("battery", n(v.battery_percent, 0, "%"))}${kv("rssi", n(lq.rssi_dbm, 1, "dBm"))}${kv("snr", n(lq.snr_db, 1, "dB"))}
      ${lq.ber != null ? kv("ber", n(lq.ber, 4)) : ""}${lq.quality_percent != null ? kv("lq", n(lq.quality_percent, 0, "%")) : ""}
      ${kv("receiver", v.last_receiver ? ltr(v.last_receiver) : NA)}${kv("receivers", rx)}
      ${kv("channel", v.last_channel ? ltr(v.last_channel) : NA)}${kv("frequency", v.last_frequency_hz ? ltr((v.last_frequency_hz / 1e6).toFixed(4) + " MHz") : NA)}
      ${kv("channels", ch)}${kv("protocol", v.last_protocol ? ltr(v.last_protocol) : NA)}${kv("source", v.last_source ? ltr(v.last_source) : NA)}
      ${kv("consent", esc(v.consent_state))}</div></div>
    <div class="sect"><h3>${esc(t("messages"))}</h3>${msgs}</div>
    <div class="sect"><h3>${esc(t("history"))}</h3>${hist}<div class="kv" style="margin-top:6px">
      ${kv("reports", ltr(v.counters?.reports ?? 0))}${kv("duplicates", ltr(v.counters?.duplicates ?? 0))}${kv("late", ltr(v.counters?.late ?? 0))}${kv("restarts", ltr(v.counters?.restarts ?? 0))}
      ${kv("station_id", ltr(v.station_id))}${v.callsign_history?.length ? kv("callsign_history", ltr(v.callsign_history.join(", "))) : ""}</div></div>`;
  $("#d-close").onclick = closeDetails;
  $("#d-center").onclick = () => p && map.setView([p.lat, p.lon], Math.max(map.getZoom(), 13));
  $("#d-follow").onclick = () => { S.follow = !S.follow; $("#t-follow").classList.toggle("on", S.follow); followSel(); renderDetails(); };
  $("#d-copy").onclick = () => p && copy(G.fmtCoord(p.lat, p.lon, S.coord, 6));
  $("#d-ref").onclick = () => p && setRef({ lat: p.lat, lon: p.lon });
  $("#d-measure").onclick = () => { if (p) { startMeasure(); addMeasurePoint(L.latLng(p.lat, p.lon), v.callsign); } };
  $("#d-fav").onclick = () => api(`/api/v1/stations/${encodeURIComponent(id)}/favorite`, { method: "POST", json: { favorite: !v.favorite } }).catch((e) => toast(e.message));
  $("#d-merge").onclick = async () => {
    const name = v.callsign || id;
    const q = (prompt(t("merge_prompt", { s: name })) || "").trim().toUpperCase();
    if (!q) return;
    const target = [...S.views.values()].find((x) => x.station_id !== id && (x.station_id === q || x.station_id === "M17:" + q || (x.callsign || "") === q));
    if (!target) { toast(t("merge_none", { s: q })); return; }
    if (!confirm(t("merge_confirm", { a: name, b: target.callsign || target.station_id }))) return;
    try {
      await api("/api/v1/stations/merge", { method: "POST", json: { old: id, new: target.station_id } });
      select(target.station_id, true);
    } catch (e) { toast(e.message); }
  };
  $("#d-delhist").onclick = async () => {
    if (!confirm(t("s_delete_one", { s: v.callsign || id }))) return;
    await api(`/api/v1/history?station_id=${encodeURIComponent(id)}&confirm=true`, { method: "DELETE" });
    S.trailPts.delete(id); loadSelTrail(id); drawTrails();
  };
}
function closeDetails() { S.sel = null; S.follow = false; $("#t-follow").classList.remove("on"); selTrailLayer.clearLayers(); renderDetails(); refreshMarkers(); renderList(); }

function select(id, center) {
  const prev = S.sel;
  S.sel = id;
  if (prev) updateMarker(prev);
  updateMarker(id); flushMarkers();
  renderDetails(); renderList();
  const v = drawView(id);
  if (center && v?.position) {
    const ll = [v.position.lat, v.position.lon];
    if (S.cluster && markers.get(id) && markerLayer.zoomToShowLayer) markerLayer.zoomToShowLayer(markers.get(id).m, () => {});
    else map.panTo(ll);
  }
  loadSelTrail(id);
  rows.get(id)?.el.scrollIntoView({ block: "nearest" });
  if (window.innerWidth < 760) $("#side").classList.remove("open");
}
function followSel() {
  const v = drawView(S.sel);
  if (S.follow && v?.position) map.panTo([v.position.lat, v.position.lon], { animate: true, duration: 0.4 });
}
function fitAll() {
  const pts = [];
  for (const id of allIds()) {
    const v = drawView(id);
    if (v?.position && onMap(classify(v, drawNow(), S.thr)[0])) pts.push([v.position.lat, v.position.lon]);
  }
  if (pts.length === 1) map.setView(pts[0], 13);
  else if (pts.length) map.fitBounds(pts, { padding: [50, 50], maxZoom: 15 });
  else if (S.info?.maps?.length) {
    const m = S.info.maps.find((x) => x.id === $("#map-source").value);
    if (m?.center) map.setView([m.center[1], m.center[0]], m.center[2] || 7);
  }
}

// ---- top bar / bottom bar ---------------------------------------------------------------------------------
function renderBars() {
  const now = nowS();
  let active = 0, gps = 0;
  for (const v of S.views.values()) {
    const [st] = classify(v, now, S.thr);
    if (st === "current" || st === "recent") active++;
    if (v.position && onMap(st)) gps++;
  }
  $("#st-active").textContent = active;
  $("#st-gps").textContent = gps;
  const srcs = S.sourcesCount ?? 0;
  $("#st-sources").textContent = srcs;
  $("#st-last").textContent = S.lastDelta ? fmtAgo(now - S.lastDelta) : t("unavailable");
  const anySim = [...S.views.values()].some((v) => v.simulation) || S.simState === "running" || S.simState === "paused";
  const badge = $("#mode-badge");
  badge.className = `mode-badge ${S.mode === "replay" ? "replay" : "live"}`;
  badge.textContent = t(S.mode === "replay" ? "mode_replay" : "mode_live");
  $("#sim-badge").hidden = !anySim; $("#sim-badge").textContent = t("mode_sim");
  $("#sim-banner").hidden = !anySim;
  if (S.summary) {
    const last = S.summary.last_event_t;
    $("#bb-last").textContent = last ? new Date(last * 1000).toISOString().slice(11, 19) + "Z" : "—";
  }
  const lat = S.latency.samples.length ? S.latency.samples.slice(-50).sort((a, b) => a - b) : [];
  const p50 = lat.length ? lat[Math.floor(lat.length / 2)] : null;
  $("#bb-diag").textContent = `${iso(S.evRate.toFixed(1))} ${t("events_s")} · ${t("latency")} ${p50 == null ? "—" : iso(Math.round(p50) + " ms")} · ${t("render")} ${iso(S.renderMs.toFixed(1) + " ms")}` +
    (S.summary?.counters?.rejected ? ` · rejected ${S.summary.counters.rejected}` : "");
}
async function pollSlow() {
  try {
    const [src, d] = await Promise.all([api("/api/v1/sources"), api("/api/v1/diagnostics")]);
    S.sourcesCount = Object.values(src).filter((s) => s.connected && s.allowed).length;
    $("#st-sources").title = Object.entries(src).map(([k, v]) => `${k}: ${v.connected ? "●" : "○"} ${v.events}`).join("\n");
    const db = d.database;
    $("#bb-db").textContent = `${db.journal_mode.toUpperCase()} · ${(db.size_bytes / 1048576).toFixed(1)} MB · ${db.positions} pts${db.recovered ? " · RECOVERED" : ""}`;
    $("#bb-db").style.color = db.recovered ? "var(--c-stale)" : "";
  } catch { /* offline */ }
}

// ---- periodic repaint (ages change even without events) -----------------------------------------------------
function refreshMarkers() { for (const id of allIds()) updateMarker(id); flushMarkers(); }
function renderAll() { renderList(); renderBars(); renderDetails(); drawTrails(); }
setInterval(() => {
  const t0 = performance.now();
  if (S.mode === "live") refreshMarkers();
  renderList(); renderBars();
  if (S.sel) renderDetails();
  drawTrails();
  S.tickMs = performance.now() - t0;
}, 1000);
setInterval(pollSlow, 5000);

// ---- toolbar ----------------------------------------------------------------------------------------------
function toggleTool(id, key, fn) {
  $(id).addEventListener("click", () => { S[key] = !S[key]; $(id).classList.toggle("on", S[key]); fn?.(); savePrefs(); });
}
toggleTool("#t-labels", "labels", () => $("#map").classList.toggle("labels-off", !S.labels));
toggleTool("#t-trails", "trails", drawTrails);
toggleTool("#t-cluster", "cluster", rebuildMarkerLayer);
toggleTool("#t-grid", "grid", () => { if (S.grid) { gridLayer.addTo(map); drawGrid(); } else map.removeLayer(gridLayer); });
$("#t-fit").addEventListener("click", fitAll);
$("#t-follow").addEventListener("click", () => { S.follow = !S.follow && !!S.sel; $("#t-follow").classList.toggle("on", S.follow); followSel(); });
$("#t-full").addEventListener("click", () => (document.fullscreenElement ? document.exitFullscreen() : $("#app").requestFullscreen?.()));
$("#t-ruler").addEventListener("click", () => (S.measure ? stopMeasure() : startMeasure()));
$("#t-ref").addEventListener("click", () => {
  if (S.ref) { setRef(null); return; }
  S.refPick = true; $("#t-ref").classList.add("active"); showHint(t("ref_hint"));
});
$("#t-bookmarks").addEventListener("click", (e) => togglePop("#pop-bookmarks", e.currentTarget, renderBookmarks));

function savePrefs() {
  localStorage.setItem("m17map.prefs", JSON.stringify({ labels: S.labels, trails: S.trails, cluster: S.cluster, grid: S.grid, sort: S.sort, filter: S.filter }));
}
function loadPrefs() {
  try {
    const p = JSON.parse(localStorage.getItem("m17map.prefs") || "{}");
    for (const k of ["labels", "trails", "cluster", "grid"]) if (typeof p[k] === "boolean") S[k] = p[k];
    if (p.sort) S.sort = p.sort;
    if (p.filter) S.filter = p.filter;
  } catch { /* ignore */ }
  for (const [k, id] of [["labels", "#t-labels"], ["trails", "#t-trails"], ["cluster", "#t-cluster"], ["grid", "#t-grid"]]) $(id).classList.toggle("on", S[k]);
  $("#map").classList.toggle("labels-off", !S.labels);
  if (S.grid) gridLayer.addTo(map);
  $("#sort").value = S.sort;
  document.querySelectorAll("#filters .chip").forEach((c) => c.classList.toggle("on", c.dataset.f === S.filter));
}

function showHint(msg) { const h = $("#hint"); h.textContent = msg; h.hidden = !msg; }

// ---- reference point ---------------------------------------------------------------------------------------
function setRef(r, save = true) {
  S.ref = r; refLayer.clearLayers();
  $("#t-ref").classList.toggle("on", !!r);
  if (r) L.marker([r.lat, r.lon], { icon: L.divIcon({ className: "", html: '<div class="ref-mk"><svg><use href="#i-ref"/></svg></div>', iconSize: [0, 0] }), interactive: false }).addTo(refLayer);
  if (save) saveSettings({ reference: r });
  renderList(); renderDetails();
}

// ---- measurement -------------------------------------------------------------------------------------------
function startMeasure() {
  stopMeasure();
  S.measure = { pts: [], names: [] };
  $("#t-ruler").classList.add("active");
  showHint(t("measure_hint"));
  map.doubleClickZoom.disable();
  renderMeasure();
}
function stopMeasure() {
  S.measure = null; measureLayer.clearLayers();
  $("#t-ruler").classList.remove("active"); $("#measure-box").hidden = true; showHint("");
  map.doubleClickZoom.enable();
}
function gcPoints(a, b, n = 32) {
  // points along the great circle, so a long measured line is drawn where the distance is measured
  const d = G.haversine(a.lat, a.lng, b.lat, b.lng);
  if (d == null || d < 50000) return [[a.lat, a.lng], [b.lat, b.lng]];
  const r = Math.PI / 180, out = [];
  const [p1, l1, p2, l2] = [a.lat * r, a.lng * r, b.lat * r, b.lng * r];
  const dd = d / 6371008.8;
  for (let i = 0; i <= n; i++) {
    const f = i / n, A = Math.sin((1 - f) * dd) / Math.sin(dd), B = Math.sin(f * dd) / Math.sin(dd);
    const x = A * Math.cos(p1) * Math.cos(l1) + B * Math.cos(p2) * Math.cos(l2);
    const y = A * Math.cos(p1) * Math.sin(l1) + B * Math.cos(p2) * Math.sin(l2);
    const z = A * Math.sin(p1) + B * Math.sin(p2);
    out.push([Math.atan2(z, Math.hypot(x, y)) / r, Math.atan2(y, x) / r]);
  }
  return G.unwrap(out);
}
function addMeasurePoint(ll, name) {
  if (!S.measure) return;
  S.measure.pts.push(L.latLng(ll.lat, G.normLon(ll.lng)));
  S.measure.names.push(name || null);
  renderMeasure();
}
function renderMeasure() {
  measureLayer.clearLayers();
  const m = S.measure; if (!m) return;
  const box = $("#measure-box");
  let total = 0, segs = "";
  m.pts.forEach((p, i) => {
    L.circleMarker(p, { radius: 5, color: "#fbbf24", fillColor: "#fbbf24", fillOpacity: 1, weight: 2 }).addTo(measureLayer);
    if (i === 0) return;
    const a = m.pts[i - 1];
    const d = G.distance(a.lat, a.lng, p.lat, p.lng) ?? 0, b = G.bearing(a.lat, a.lng, p.lat, p.lng), rb = G.bearing(p.lat, p.lng, a.lat, a.lng);
    total += d;
    L.polyline(gcPoints(a, p), { color: "#fbbf24", weight: 3, dashArray: "6 6" }).addTo(measureLayer);
    const mid = gcPoints(a, p, 2)[1];
    L.marker(mid, { interactive: false, icon: L.divIcon({ className: "", iconSize: [0, 0], html: `<span class="m-label">${esc(G.fmtDistance(d, { km: t("km"), m: t("m") }))}</span>` }) }).addTo(measureLayer);
    const nm = (k) => (m.names[k] ? ltr(m.names[k]) : `#${k + 1}`);
    segs += `<div>${nm(i - 1)} → ${nm(i)}: ${ltr(G.fmtDistance(d, { km: t("km"), m: t("m") }))} · ${esc(t("bearing"))} ${ltr(b == null ? "—" : b.toFixed(1) + "°")} · ${esc(t("reverse"))} ${ltr(rb == null ? "—" : rb.toFixed(1) + "°")}</div>`;
  });
  box.hidden = false;
  box.innerHTML = `<div class="big">${ltr(m.pts.length > 1 ? G.fmtDistance(total, { km: t("km"), m: t("m") }) : "—")}</div>${segs}<div class="note">${esc(t("measure_note"))}</div>`;
}

// ---- grid overlay ------------------------------------------------------------------------------------------
function drawGrid() {
  gridLayer.clearLayers();
  if (!S.grid) return;
  const b = map.getBounds(), span = Math.max(b.getEast() - b.getWest(), b.getNorth() - b.getSouth());
  const steps = [30, 10, 5, 2, 1, 0.5, 0.25, 0.1, 0.05, 0.02, 0.01, 0.005, 0.002, 0.001];
  const step = steps.find((s) => span / s >= 4) || 0.001;
  const s = Math.max(-85, Math.floor(b.getSouth() / step) * step), n = Math.min(85, Math.ceil(b.getNorth() / step) * step);
  const w = Math.floor(b.getWest() / step) * step, e = Math.ceil(b.getEast() / step) * step;
  const dec = step >= 1 ? 0 : Math.min(3, Math.ceil(-Math.log10(step)));
  const style = { renderer: canvas, color: "#8fa1b5", weight: 1, opacity: 0.45, interactive: false };
  for (let x = w; x <= e + 1e-9; x += step) {
    L.polyline([[s, x], [n, x]], style).addTo(gridLayer);
    L.marker([b.getNorth(), x], { interactive: false, icon: L.divIcon({ className: "", iconSize: [0, 0], html: `<span class="grid-label" style="position:absolute;top:2px;left:2px">${G.normLon(x).toFixed(dec)}°</span>` }) }).addTo(gridLayer);
  }
  for (let y = s; y <= n + 1e-9; y += step) {
    L.polyline([[y, w], [y, e]], style).addTo(gridLayer);
    L.marker([y, b.getWest()], { interactive: false, icon: L.divIcon({ className: "", iconSize: [0, 0], html: `<span class="grid-label" style="position:absolute;top:-16px;left:4px">${y.toFixed(dec)}°</span>` }) }).addTo(gridLayer);
  }
}
map.on("moveend zoomend", () => S.grid && drawGrid());

// ---- map events --------------------------------------------------------------------------------------------
map.on("mousemove", (e) => {
  const lat = e.latlng.lat, lon = G.normLon(e.latlng.lng);
  $("#bb-cursor").textContent = `${G.fmtCoord(lat, lon, S.coord, 5)} · ${G.maidenhead(lat, lon)}`;
});
map.on("click", (e) => {
  hideCtx();
  if (S.refPick) { S.refPick = false; $("#t-ref").classList.remove("active"); showHint(""); setRef({ lat: e.latlng.lat, lon: G.normLon(e.latlng.lng) }); return; }
  if (S.measure) addMeasurePoint(e.latlng);
});
map.on("dblclick", () => { if (S.measure) showHint(""); });
map.on("dragstart", () => { if (S.follow) { S.follow = false; $("#t-follow").classList.remove("on"); } });
map.on("contextmenu", (e) => {
  const lat = e.latlng.lat, lon = G.normLon(e.latlng.lng);
  const c = $("#ctx");
  c.innerHTML = `<div class="hdr">${esc(G.fmtCoord(lat, lon, S.coord, 6))}</div>
    <button data-a="copy"><svg><use href="#i-copy"/></svg>${esc(t("copy"))}</button>
    <button data-a="ref"><svg><use href="#i-ref"/></svg>${esc(t("set_ref"))}</button>
    <button data-a="measure"><svg><use href="#i-ruler"/></svg>${esc(t("measure_from"))}</button>
    <button data-a="bm"><svg><use href="#i-bookmark"/></svg>${esc(t("bm_add"))}</button>`;
  c.style.left = `${Math.min(e.originalEvent.clientX, innerWidth - 220)}px`; c.style.top = `${Math.min(e.originalEvent.clientY, innerHeight - 160)}px`;
  c.hidden = false;
  c.onclick = (ev) => {
    const a = ev.target.closest("button")?.dataset.a;
    if (a === "copy") copy(G.fmtCoord(lat, lon, S.coord, 6));
    if (a === "ref") setRef({ lat, lon });
    if (a === "measure") { startMeasure(); addMeasurePoint(L.latLng(lat, lon)); }
    if (a === "bm") addBookmark(lat, lon);
    hideCtx();
  };
});
function hideCtx() { $("#ctx").hidden = true; }
async function copy(text) {
  try { await navigator.clipboard.writeText(text); } catch {
    const ta = document.createElement("textarea"); ta.value = text; document.body.appendChild(ta); ta.select(); document.execCommand("copy"); ta.remove();
  }
  toast(`${t("copied")}: ${text}`);
}

// ---- side panel controls ------------------------------------------------------------------------------------
$("#search").addEventListener("input", (e) => { S.q = e.target.value; renderList(); });
$("#sort").addEventListener("change", (e) => { S.sort = e.target.value; savePrefs(); renderList(); });
$("#filters").addEventListener("click", (e) => {
  const c = e.target.closest(".chip"); if (!c) return;
  S.filter = c.dataset.f; savePrefs();
  document.querySelectorAll("#filters .chip").forEach((x) => x.classList.toggle("on", x === c));
  renderList();
});
$("#btn-panel").addEventListener("click", () => $("#side").classList.toggle("open"));

// ---- popovers ---------------------------------------------------------------------------------------------
function togglePop(id, anchor, render) {
  const p = $(id);
  const wasOpen = !p.hidden;
  document.querySelectorAll(".popover").forEach((x) => (x.hidden = true));
  if (wasOpen) return;
  render?.();
  p.hidden = false;
  const r = anchor.getBoundingClientRect();
  const w = p.offsetWidth;
  const rtl = document.documentElement.dir === "rtl";
  let left = rtl ? r.left : r.right - w;
  if (anchor.closest(".toolbar")) left = rtl ? r.right + 8 : r.left - w - 8;
  p.style.left = `${Math.max(8, Math.min(left, innerWidth - w - 8))}px`;
  p.style.top = `${anchor.closest(".toolbar") ? r.top : r.bottom + 6}px`;
}
document.addEventListener("click", (e) => {
  if (!e.target.closest(".popover") && !e.target.closest(".icon-btn,.tool,.text-btn")) document.querySelectorAll(".popover").forEach((x) => (x.hidden = true));
  if (!e.target.closest(".ctx")) hideCtx();
});

function renderLegend() {
  const th = S.thr, d = (s) => fmtDuration(s);
  const rows = [
    ["current", t("current_d", { a: d(th.current_s) })], ["recent", t("recent_d", { a: d(th.current_s), b: d(th.recent_s) })],
    ["stale", t("stale_d", { a: d(th.recent_s), b: d(th.stale_s) })], ["old", t("old_d", { a: d(th.stale_s) })],
    ["no_fix", t("no_fix_d")], ["never", t("never_d")], ["sharing_disabled", t("sharing_disabled_d")],
  ];
  $("#pop-legend").innerHTML = `<h2>${esc(t("legend"))}</h2>` + rows.map(([s, desc]) =>
    `<div class="legend-row"><span class="mk ${s}">${s === "never" || s === "sharing_disabled" ? `<span class="sdot ${s}" style="display:inline-block;width:14px;height:14px;border-radius:50%;margin:4px"></span>` : '<div class="mk-dot"></div>'}</span><span class="txt"><b>${esc(t(s))}</b><small>${esc(desc)}</small></span></div>`).join("") +
    `<div class="legend-row"><span class="mk current"><div class="mk-head" style="left:-4px;top:-4px"></div><div class="mk-dot"></div></span><span class="txt">${esc(t("heading_ind"))}</span></div>
     <div class="legend-row"><span class="cl" style="width:24px;height:24px;font-size:10px;--cc:var(--c-current)">12</span><span class="txt">${esc(t("cluster_ind"))}</span></div>
     <div class="legend-row"><span class="mk current"><div class="mk-dot"></div><div class="mk-sim" style="left:14px;top:-2px">S</div></span><span class="txt">${esc(t("sim_ind"))}</span></div>
     <div class="legend-row"><span class="ref-mk" style="margin:0"><svg><use href="#i-ref"/></svg></span><span class="txt">${esc(t("ref_ind"))}</span></div>`;
}
$("#btn-legend").addEventListener("click", (e) => togglePop("#pop-legend", e.currentTarget, renderLegend));

// bookmarks
async function renderBookmarks() {
  const p = $("#pop-bookmarks");
  let list = [];
  try { list = await api("/api/v1/bookmarks"); } catch { /* ignore */ }
  p.innerHTML = `<h2>${esc(t("bookmarks"))}</h2>` + (list.length ? list.map((b) =>
    `<div class="bm"><button class="go" data-id="${b.id}">${esc(b.name)}<br><small>${ltr(G.fmtCoord(b.lat, b.lon, S.coord, 4))} · z${b.zoom}</small></button><button class="icon-btn" data-del="${b.id}"><svg><use href="#i-trash"/></svg></button></div>`).join("") : `<div class="note">${esc(t("bm_empty"))}</div>`) +
    `<div class="btn-row"><button class="text-btn primary" id="bm-add">${esc(t("bm_add"))}</button></div>`;
  p.querySelectorAll("button.go").forEach((b) => (b.onclick = () => { const x = list.find((y) => y.id == b.dataset.id); map.setView([x.lat, x.lon], x.zoom); }));
  p.querySelectorAll("button[data-del]").forEach((b) => (b.onclick = async () => { await api(`/api/v1/bookmarks/${b.dataset.del}`, { method: "DELETE" }); renderBookmarks(); }));
  $("#bm-add").onclick = () => { const c = map.getCenter(); addBookmark(c.lat, G.normLon(c.lng)); };
}
async function addBookmark(lat, lon) {
  const name = prompt(t("bm_name"), G.fmtCoord(lat, lon, "dd", 4));
  if (name === null) return;
  await api("/api/v1/bookmarks", { method: "POST", json: { name, lat, lon, zoom: Math.round(map.getZoom()) } });
  if (!$("#pop-bookmarks").hidden) renderBookmarks();
  toast(t("s_saved"));
}

// ---- simulation panel --------------------------------------------------------------------------------------
function setSim(state, scenario) {
  if (state) S.simState = state;
  if (scenario) S.simScenario = scenario;
  $("#btn-sim").classList.toggle("on", S.simState === "running");
}
async function renderSim() {
  const p = $("#pop-sim");
  const st = await api("/api/v1/sim");
  setSim(st.state, st.params.scenario);
  const lang = getLang();
  const sc = st.scenarios.map((s) => `<option value="${s.id}" ${s.id === st.params.scenario ? "selected" : ""}>${esc(lang === "he" ? s.name_he : s.name_en)}</option>`).join("");
  const cur = st.simulation || st.scenarios.find((s) => s.id === st.params.scenario);
  p.innerHTML = `<h2>${esc(t("sim_title"))}</h2>
    <div class="form-row"><span>${esc(t("scenario"))}</span><select id="sim-sc">${sc}</select></div>
    <div class="form-row"><span>${esc(t("sim_stations"))}</span><input type="number" id="sim-n" min="1" max="5000" value="${cur?.stations ?? 6}"></div>
    <div class="form-row"><span>${esc(t("interval"))}</span><input type="number" id="sim-int" min="0.2" max="600" step="0.1" value="${cur?.interval_s ?? 2}"></div>
    <div class="form-row"><span>${esc(t("sim_speed"))} <b id="sim-spv">${st.params.speed}×</b></span><input type="range" id="sim-sp" min="0" max="6" step="1" value="${[1, 2, 5, 10, 20, 50, 100].indexOf(Number(st.params.speed))}"></div>
    <div class="form-row"><span>${esc(t("sim_state"))}</span><b>${esc(t("sim_" + st.state))}${st.simulation ? ` · ${ltr(Math.round(st.simulation.sim_time_s) + " s")}` : ""}</b></div>
    <div class="note" style="font-size:11.5px;color:var(--muted)">${esc(cur?.description || "")}</div>
    <div class="btn-row">
      <button class="text-btn primary" data-a="start"><svg><use href="#i-play"/></svg> ${esc(t("start"))}</button>
      ${st.state === "running" ? `<button class="text-btn" data-a="pause"><svg><use href="#i-pause"/></svg> ${esc(t("pause"))}</button>` : `<button class="text-btn" data-a="resume">${esc(t("resume"))}</button>`}
      <button class="text-btn" data-a="reset">${esc(t("reset"))}</button>
      <button class="text-btn danger" data-a="stop">${esc(t("stop"))}</button></div>`;
  const speeds = [1, 2, 5, 10, 20, 50, 100];
  $("#sim-sp").oninput = (e) => ($("#sim-spv").textContent = speeds[e.target.value] + "×");
  $("#sim-sp").onchange = (e) => simAction("speed", { speed: speeds[e.target.value] });
  $("#sim-sc").onchange = () => {
    const s = st.scenarios.find((x) => x.id === $("#sim-sc").value);
    $("#sim-n").value = s.stations; $("#sim-int").value = s.interval_s;
  };
  p.querySelectorAll("button[data-a]").forEach((b) => (b.onclick = () => {
    const a = b.dataset.a;
    const body = a === "start" || a === "reset" ? { scenario: $("#sim-sc").value, stations: Number($("#sim-n").value), interval_s: Number($("#sim-int").value), speed: speeds[$("#sim-sp").value] } : {};
    simAction(a, body);
  }));
}
async function simAction(action, body = {}) {
  try {
    const st = await api("/api/v1/sim", { method: "POST", json: { action, ...body } });
    setSim(st.state, st.params.scenario);
    if (action === "start" || action === "reset") { S.fitted = false; S.trailPts.clear(); setTimeout(() => { fitAll(); S.fitted = true; }, 3500); }
    if (!$("#pop-sim").hidden) renderSim();
  } catch (e) { toast(e.message); }
}
$("#btn-sim").addEventListener("click", (e) => togglePop("#pop-sim", e.currentTarget, renderSim));

// ---- replay -------------------------------------------------------------------------------------------------
async function enterReplay() {
  const b = await api("/api/v1/history/bounds");
  if (!b.points) { toast(t("replay_empty"), 3500); return; }
  const r = await api(`/api/v1/history?start=${b.start_t}&end=${b.end_t}`);
  const data = new Map();
  const times = [];
  for (const p of r.points) {
    let d = data.get(p[0]);
    if (!d) data.set(p[0], (d = []));
    d.push(p); times.push(p[1]);
  }
  times.sort((a, c) => a - c);
  S.replay = { start: b.start_t, end: b.end_t, cur: b.start_t, playing: false, speed: Number($("#rp-speed").value), data, times, views: new Map(), trails: new Map() };
  S.mode = "replay";
  $("#replay").hidden = false; $("#btn-replay").classList.add("on");
  $("#rp-start").textContent = new Date(b.start_t * 1000).toISOString().slice(0, 19).replace("T", " ");
  $("#rp-end").textContent = new Date(b.end_t * 1000).toISOString().slice(0, 19).replace("T", " ");
  drawDensity();
  trailLayer.clearLayers(); selTrailLayer.clearLayers();
  rebuildMarkerLayer();
  replaySeek(b.start_t);
  fitAll();
}
function exitReplay() {
  if (!S.replay) return;
  S.replay.playing = false; S.replay = null; S.mode = "live";
  $("#replay").hidden = true; $("#btn-replay").classList.remove("on");
  rebuildMarkerLayer(); renderAll(); loadSelTrail(S.sel);
}
function bsearch(arr, t) { // last index with arr[i][1] <= t
  let lo = 0, hi = arr.length - 1, ans = -1;
  while (lo <= hi) { const mid = (lo + hi) >> 1; if (arr[mid][1] <= t) { ans = mid; lo = mid + 1; } else hi = mid - 1; }
  return ans;
}
function replaySeek(tcur) {
  const R = S.replay; if (!R) return;
  R.cur = Math.max(R.start, Math.min(R.end, tcur));
  R.views.clear(); R.trails.clear();
  for (const [id, pts] of R.data) {
    const i = bsearch(pts, R.cur);
    if (i < 0) continue;
    const p = pts[i], live = S.views.get(id) || {};
    R.views.set(id, { ...live, station_id: id, callsign: live.callsign || id.replace(/^M17:/, ""), consent_state: "shared",
      gps_valid_now: true, gps_state_time_t: p[1],
      position: { lat: p[2], lon: p[3], speed: p[4], heading: p[5], alt: p[9], time_t: p[1], received_time_t: p[1], fix_time_t: p[1], channel: p[7], receiver_id: p[8] },
      last_heard_t: p[1], last_channel: p[7], last_receiver: p[8] });
    const tr = [];
    for (let k = i; k >= 0 && R.cur - pts[k][1] < TRAIL_AGE && tr.length < TRAIL_MAX; k--) tr.unshift([pts[k][2], pts[k][3], pts[k][1]]);
    R.trails.set(id, tr);
  }
  refreshMarkers(); drawTrails(); if (S.sel) renderDetails();
  $("#rp-time").textContent = new Date(R.cur * 1000).toISOString().replace("T", " ").slice(0, 19) + " UTC";
  $("#rp-slider").value = Math.round(((R.cur - R.start) / Math.max(1, R.end - R.start)) * 1000);
  if (S.follow) followSel();
}
function drawDensity() {
  const c = $("#rp-density"), R = S.replay;
  c.width = c.clientWidth || 600;
  const ctx = c.getContext("2d"), n = c.width, bins = new Array(n).fill(0);
  for (const tt of R.times) bins[Math.min(n - 1, Math.floor(((tt - R.start) / Math.max(1, R.end - R.start)) * n))]++;
  const mx = Math.max(1, ...bins);
  ctx.clearRect(0, 0, n, c.height);
  ctx.fillStyle = "rgba(251,191,36,.55)";
  bins.forEach((v, i) => { const h = Math.max(v ? 1 : 0, (v / mx) * c.height); ctx.fillRect(i, c.height - h, 1, h); });
}
let rpLast = 0;
function replayLoop(ts) {
  const R = S.replay;
  if (!R || !R.playing) return;
  const dt = rpLast ? (ts - rpLast) / 1000 : 0;
  rpLast = ts;
  if (dt > 0) {
    replaySeek(R.cur + dt * R.speed);
    if (R.cur >= R.end) { R.playing = false; setPlayIcon(); return; }
  }
  requestAnimationFrame(replayLoop);
}
function setPlayIcon() { $("#rp-play").innerHTML = `<svg><use href="#i-${S.replay?.playing ? "pause" : "play"}"/></svg>`; }
$("#btn-replay").addEventListener("click", () => (S.mode === "replay" ? exitReplay() : enterReplay().catch((e) => toast(e.message))));
$("#rp-live").addEventListener("click", exitReplay);
$("#rp-play").addEventListener("click", () => {
  const R = S.replay; if (!R) return;
  if (R.cur >= R.end) R.cur = R.start;
  R.playing = !R.playing; rpLast = 0; setPlayIcon();
  if (R.playing) requestAnimationFrame(replayLoop);
});
$("#rp-speed").addEventListener("change", (e) => S.replay && (S.replay.speed = Number(e.target.value)));
$("#rp-slider").addEventListener("input", (e) => { const R = S.replay; if (R) replaySeek(R.start + (e.target.value / 1000) * (R.end - R.start)); });
$("#rp-jump").addEventListener("change", (e) => { const R = S.replay; const v = e.target.value; if (R && v) replaySeek(Date.parse(v + "Z") / 1000); });
function stepEvent(dir) {
  const R = S.replay; if (!R) return;
  const ts = R.times;
  if (dir > 0) { const n = ts.find((x) => x > R.cur + 1e-6); if (n != null) replaySeek(n); }
  else { let p = null; for (const x of ts) { if (x < R.cur - 1e-6) p = x; else break; } if (p != null) replaySeek(p); }
}
$("#rp-next").addEventListener("click", () => stepEvent(1));
$("#rp-prev").addEventListener("click", () => stepEvent(-1));

// ---- archived stations (Phase 16.2 K18): listed, restorable, never shown as markers ------------------------------
async function loadArchive() {
  const box = $("#s-archive");
  if (!box) return;
  try {
    const r = await api("/api/v1/stations-archive?limit=50");
    const rows = r.stations.map((v) => `<div class="form-row"><span>${ltr(v.callsign || v.station_id)}${v.simulation ? ` <span class="tag">${esc(t("sim_tag"))}</span>` : ""}<br><small class="note">${esc(t("last_heard"))}: ${v.last_heard_t ? esc(fmtAgo(Date.now() / 1000 - v.last_heard_t)) : esc(t("unavailable"))}</small></span><button class="text-btn" data-restore="${esc(v.station_id)}">${esc(t("s_restore"))}</button></div>`).join("");
    box.innerHTML = `<div>${esc(t("s_archive_note", { d: r.policy.archive_inactive_days }))}</div>` +
      (rows || `<div>${esc(t("s_archive_none"))}</div>`) + (r.total > r.stations.length ? `<div>${esc(t("s_archive_more", { n: r.total - r.stations.length }))}</div>` : "");
    for (const b of box.querySelectorAll("[data-restore]")) {
      b.onclick = async () => {
        try { await api(`/api/v1/stations/${encodeURIComponent(b.dataset.restore)}/restore`, { method: "POST" }); toast(t("s_restored")); loadArchive(); }
        catch (e) { toast(e.message); }
      };
    }
  } catch (e) { box.textContent = e.message; }
}

// ---- settings modal ----------------------------------------------------------------------------------------
async function saveSettings(obj) {
  try { const info = await api("/api/v1/settings", { method: "POST", json: obj }); applyInfo(info); } catch (e) { toast(e.message); }
}
function openModal(html) { $("#modal").innerHTML = html; $("#modal-back").hidden = false; $("#modal").querySelector("input,button,select")?.focus(); }
function closeModal() { $("#modal-back").hidden = true; }
$("#modal-back").addEventListener("click", (e) => { if (e.target.id === "modal-back") closeModal(); });

async function openSettings() {
  const info = await api("/api/v1/info");
  applyInfo(info);
  const th = info.thresholds, h = info.history, sh = info.sharing;
  const maps = info.maps.map((m, i) => `<div class="form-row"><span>${m.available ? "✓" : "✗"} ${esc(m.name || m.id)}<br><small class="note">${ltr(m.file)} · z${m.minzoom}-${m.maxzoom}${m.full_zoom != null ? ` (${esc(t("s_full_cov"))} ≤ z${m.full_zoom})` : ""} · ${m.tile_count} · ${esc(m.attribution || "")}${m.available ? "" : " · " + esc(m.reason)}</small></span>${m.available && m.bounds ? `<button class="text-btn" data-cov="${i}">${esc(t("s_coverage"))}</button>` : ""}</div>`).join("");
  openModal(`<h2>${esc(t("settings"))}</h2>
    <fieldset><legend>${esc(t("s_thresholds"))}</legend>
      <div class="form-row"><label for="th-c">${esc(t("s_current"))}</label><input type="number" id="th-c" min="1" value="${th.current_s}"></div>
      <div class="form-row"><label for="th-r">${esc(t("s_recent"))}</label><input type="number" id="th-r" min="2" value="${th.recent_s}"></div>
      <div class="form-row"><label for="th-s">${esc(t("s_stale"))}</label><input type="number" id="th-s" min="3" value="${th.stale_s}"></div></fieldset>
    <fieldset><legend>${esc(t("s_display"))}</legend>
      <div class="form-row"><span>${esc(t("s_coord"))}</span><select id="s-coord"><option value="dd">${esc(t("s_dd"))}</option><option value="dms" ${S.coord === "dms" ? "selected" : ""}>${esc(t("s_dms"))}</option></select></div></fieldset>
    <fieldset><legend>${esc(t("s_history"))}</legend>
      <div class="form-row"><label class="switch"><input type="checkbox" id="h-real" ${h.real_enabled ? "checked" : ""}>${esc(t("s_hist_real"))}</label></div>
      <div class="form-row"><label class="switch"><input type="checkbox" id="h-sim" ${h.simulation_enabled ? "checked" : ""}>${esc(t("s_hist_sim"))}</label></div>
      <div class="form-row"><label for="h-ret">${esc(t("s_retention"))}</label><input type="number" id="h-ret" min="0.01" step="0.5" value="${h.retention_hours}"></div>
      <div class="btn-row"><button class="text-btn danger" id="s-delall">${esc(t("s_delete_all"))}</button></div></fieldset>
    <fieldset><legend>${esc(t("s_privacy"))}</legend>
      <div class="form-row"><label class="switch"><input type="checkbox" id="s-share" ${sh.enabled ? "checked" : ""}>${esc(t("s_sharing"))}</label></div>
      <div class="note">${esc(t("s_sharing_note"))}</div>
      <div class="form-row"><span>${esc(t("s_sources"))}</span><span>${ltr(info.allowed_sources.join(", ") || "—")}${info.simulation_allowed ? ", simulator" : ""}</span></div></fieldset>
    <fieldset><legend>${esc(t("s_maps"))}</legend>${maps}
      <div class="btn-row"><button class="text-btn" id="s-rescan">${esc(t("s_rescan"))}</button>
      <label class="text-btn" style="display:inline-flex;align-items:center">${esc(t("s_import_map"))}<input type="file" id="s-mapfile" accept=".mbtiles" hidden></label></div></fieldset>
    <fieldset><legend>${esc(t("s_data"))}</legend>
      <div class="btn-row"><label class="text-btn" style="display:inline-flex;align-items:center">${esc(t("s_import"))}<input type="file" id="s-datafile" accept=".jsonl,.json,.csv" hidden></label></div>
      <div class="btn-row"><select id="s-fmt"><option>geojson</option><option>gpx</option><option>kml</option><option>csv</option><option>json</option></select>
      <button class="text-btn" id="s-export">${esc(t("s_export"))}</button></div></fieldset>
    <fieldset><legend>${esc(t("s_archive"))}</legend><div id="s-archive" class="note">…</div></fieldset>
    <fieldset><legend>${esc(t("s_diag"))}</legend><button class="text-btn" id="s-diag">${esc(t("s_diag"))}</button><pre id="s-diagout" hidden></pre></fieldset>
    <div class="btn-row" style="justify-content:flex-end"><button class="text-btn" id="s-cancel">${esc(t("s_cancel"))}</button><button class="text-btn primary" id="s-save">${esc(t("s_save"))}</button></div>`);
  $("#s-cancel").onclick = closeModal;
  loadArchive();
  $("#s-save").onclick = async () => {
    S.coord = $("#s-coord").value; localStorage.setItem("m17map.coord", S.coord);
    await saveSettings({ thresholds: { current_s: Number($("#th-c").value), recent_s: Number($("#th-r").value), stale_s: Number($("#th-s").value) },
      history: { real_enabled: $("#h-real").checked, simulation_enabled: $("#h-sim").checked, retention_hours: Number($("#h-ret").value) }, coord_format: S.coord });
    closeModal(); renderAll(); toast(t("s_saved"));
  };
  $("#s-share").onchange = async (e) => {
    if (e.target.checked) {
      const phrase = prompt(`${t("s_sharing_note")}\n\n${t("s_sharing_confirm")}`);
      try { await api("/api/v1/sharing", { method: "POST", json: { enabled: true, confirm: phrase } }); } catch (err) { e.target.checked = false; toast(err.message); }
    } else await api("/api/v1/sharing", { method: "POST", json: { enabled: false } });
  };
  $("#s-delall").onclick = async () => { if (confirm(t("s_delete_confirm"))) { const r = await api("/api/v1/history?confirm=true", { method: "DELETE" }); toast(`${r.deleted}`); S.trailPts.clear(); drawTrails(); } };
  for (const b of document.querySelectorAll("[data-cov]")) {
    b.onclick = () => {
      const m = info.maps[+b.dataset.cov];
      if ($("#map-source").value !== m.id) { $("#map-source").value = m.id; setMapSource(m.id); }
      const [w, so, e, n] = m.bounds;
      closeModal();
      map.fitBounds([[so, w], [n, e]]);
    };
  }
  $("#s-rescan").onclick = async () => { await api("/api/v1/maps/rescan", { method: "POST" }); const i = await api("/api/v1/info"); applyInfo(i); fillSources(); openSettings(); };
  $("#s-mapfile").onchange = async (e) => {
    const f = e.target.files[0]; if (!f) return;
    try { await api(`/api/v1/maps/import?filename=${encodeURIComponent(f.name)}`, { method: "POST", body: f, headers: { "Content-Type": "application/octet-stream" } }); const i = await api("/api/v1/info"); applyInfo(i); fillSources(); openSettings(); }
    catch (err) { toast(err.message, 5000); }
  };
  $("#s-datafile").onchange = async (e) => {
    const f = e.target.files[0]; if (!f) return;
    try { const r = await api(`/api/v1/import?filename=${encodeURIComponent(f.name)}`, { method: "POST", body: f, headers: { "Content-Type": "application/octet-stream" } }); toast(JSON.stringify(r.outcomes), 5000); }
    catch (err) { toast(err.message, 5000); }
  };
  $("#s-export").onclick = () => {
    if (!confirm(t("s_export_confirm"))) return;
    const a = document.createElement("a");
    a.href = `/api/v1/export?format=${$("#s-fmt").value}&confirm=true&ui=${encodeURIComponent(UI_TOKEN)}`;
    a.click();
  };
  $("#s-diag").onclick = async () => { const d = await api("/api/v1/diagnostics"); const o = $("#s-diagout"); o.hidden = false; o.textContent = JSON.stringify(d, null, 1); };
}
$("#btn-settings").addEventListener("click", () => openSettings().catch((e) => toast(e.message)));

function openHelp() {
  const k = [["/", "k_search"], ["F", "k_fit"], ["L", "k_labels"], ["T", "k_trails"], ["M", "k_measure"], ["R", "k_replay"], ["↑ ↓", "k_nav"], ["Enter", "k_enter"], ["Esc", "k_esc"], ["U", "k_fs"], ["?", "k_help"]];
  openModal(`<h2>${esc(t("keys_title"))}</h2><div class="keys">${k.map(([a, b]) => `<kbd>${a}</kbd><span>${esc(t(b))}</span>`).join("")}</div><div class="btn-row" style="justify-content:flex-end"><button class="text-btn" id="h-close">${esc(t("close"))}</button></div>`);
  $("#h-close").onclick = closeModal;
}
$("#btn-help").addEventListener("click", openHelp);

// ---- language, theme ---------------------------------------------------------------------------------------
function applyLang(l) {
  setLang(l);
  localStorage.setItem("m17map.lang", l);
  // Leaflet controls follow the reading direction
  rows.forEach((r) => (r.html = ""));
  renderAll();
  if (!$("#pop-legend").hidden) renderLegend();
}
$("#btn-lang").addEventListener("click", () => applyLang(getLang() === "he" ? "en" : "he"));
function applyTheme(th) {
  document.body.className = `theme-${th}`;
  localStorage.setItem("m17map.theme", th);
  drawTrails();
}
$("#btn-theme").addEventListener("click", () => applyTheme(document.body.classList.contains("theme-dark") ? "light" : "dark"));

// ---- keyboard ---------------------------------------------------------------------------------------------
document.addEventListener("keydown", (e) => {
  const typing = e.target.matches("input,select,textarea");
  if (e.key === "Escape") {
    if (!$("#modal-back").hidden) return closeModal();
    if (S.measure) return stopMeasure();
    if (S.refPick) { S.refPick = false; $("#t-ref").classList.remove("active"); return showHint(""); }
    document.querySelectorAll(".popover").forEach((x) => (x.hidden = true)); hideCtx();
    if (typing) e.target.blur(); else if (S.sel) closeDetails();
    return;
  }
  if (typing || e.ctrlKey || e.metaKey || e.altKey) return;
  const k = e.key.toLowerCase();
  if (e.key === "/") { e.preventDefault(); $("#search").focus(); }
  else if (k === "f") fitAll();
  else if (k === "l") $("#t-labels").click();
  else if (k === "t") $("#t-trails").click();
  else if (k === "m") $("#t-ruler").click();
  else if (k === "g") $("#t-grid").click();
  else if (k === "r") $("#btn-replay").click();
  else if (k === "u") $("#t-full").click();
  else if (e.key === "?") openHelp();
  else if (e.key === "ArrowDown" || e.key === "ArrowUp") {
    e.preventDefault();
    const items = S.listItems || []; if (!items.length) return;
    const i = items.findIndex((x) => x.v.station_id === S.sel);
    const n = e.key === "ArrowDown" ? Math.min(items.length - 1, i + 1) : Math.max(0, i - 1);
    select(items[n].v.station_id, false);
  } else if (e.key === "Enter" && S.sel) { const v = drawView(S.sel); if (v?.position) map.setView([v.position.lat, v.position.lon], Math.max(13, map.getZoom())); }
  else if (e.key === " " && S.mode === "replay") { e.preventDefault(); $("#rp-play").click(); }
  else if (S.mode === "replay" && e.key === "ArrowRight") stepEvent(document.documentElement.dir === "rtl" ? -1 : 1);
  else if (S.mode === "replay" && e.key === "ArrowLeft") stepEvent(document.documentElement.dir === "rtl" ? 1 : -1);
});

// ---- start ------------------------------------------------------------------------------------------------
function applyInfo(info) {
  S.info = info;
  S.thr = info.thresholds;
  S.settings = info.settings || {};
}
// Phase 16: a link back to the Home Station dashboard that opened the map. Only an http(s) URL on this map's own host
// or on loopback is accepted, so a crafted link cannot turn the map into a jump to another site.
function safeHome(raw, here = location) {
  if (!raw) return null;
  let u;
  try { u = new URL(raw, here.href); } catch { return null; }
  if (u.protocol !== "http:" && u.protocol !== "https:") return null;
  if (u.username || u.password) return null;
  const loop = ["localhost", "127.0.0.1", "[::1]"];
  if (u.hostname !== here.hostname && !loop.includes(u.hostname)) return null;
  return u.href;
}
function homeLink(raw) {
  const href = safeHome(raw);
  const a = document.getElementById("home-link");
  if (!a || !href) return;
  a.href = href;
  a.hidden = false;
}
async function start() {
  const info = await api("/api/v1/info");
  applyInfo(info);
  const lang = params.get("lang") || localStorage.getItem("m17map.lang") || info.settings.language ||
    ((navigator.language || "en").startsWith("he") ? "he" : "en");
  setLang(lang);
  applyTheme(params.get("theme") || localStorage.getItem("m17map.theme") || "dark");
  S.coord = localStorage.getItem("m17map.coord") || info.settings.coord_format || "dd";
  if (params.get("embed")) document.querySelector(".brand-name").hidden = true;
  homeLink(params.get("home"));
  loadPrefs();
  fillSources();
  const m = info.maps.find((x) => x.id === $("#map-source").value);
  if (m?.center) map.setView([m.center[1], m.center[0]], m.center[2] || 7); else map.setView([30.62, 34.8], 9);
  if (info.settings.reference) setRef(info.settings.reference, false);
  setSim(info.simulation.state, info.simulation.params.scenario);
  connect();
  pollSlow();
  renderAll();
}
start().catch((e) => { document.body.insertAdjacentHTML("beforeend", `<div class="toast">${esc(t("err"))}: ${esc(e.message)}</div>`); });
// Hooks for the automated browser check (tools/station_map/ui_check.js); they change nothing by themselves.
Object.assign(window.__m17map, { markers, select, startMeasure, addMeasurePoint, enterReplay, replaySeek, openSettings,
  fitAll, classify, onMap, layerCount: () => markerLayer.getLayers().length });
