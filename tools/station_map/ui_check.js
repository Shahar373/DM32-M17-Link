#!/usr/bin/env node
// SPDX-License-Identifier: MIT
// Browser check and screenshots of the Station Map (Playwright + Chromium, headless).
//
// For each scenario it starts `python -m m17link_station_map serve --demo --scenario <s>` in a fresh temporary
// data folder on a free port, opens the page, and:
//   * checks one marker per station (marker map keyed by station id == stations that should be on the map, and the
//     Leaflet layer holds exactly that many markers), Hebrew RTL, English LTR, no page errors;
//   * measures first render, delta handling time, JS heap and frame rate;
//   * writes the screenshots listed in docs/development/ui-previews/station-map/README.md.
//
//   NODE_PATH=$(npm root -g) node tools/station_map/ui_check.js [--out DIR] [--metrics FILE] [--quick]
//
// All stations are synthetic (SIM-…) around a synthetic desert point. Nothing leaves the machine.
"use strict";
const { chromium, devices } = require("playwright");
const { spawn } = require("child_process");
const fs = require("fs");
const os = require("os");
const path = require("path");
const net = require("net");
const http = require("http");

const ROOT = path.resolve(__dirname, "..", "..");
const args = process.argv.slice(2);
const opt = (k, d) => { const i = args.indexOf(k); return i >= 0 ? args[i + 1] : d; };
const OUT = path.resolve(opt("--out", path.join(ROOT, "docs/development/ui-previews/station-map")));
const METRICS = opt("--metrics", null);
const QUICK = args.includes("--quick");
const PY = process.env.PYTHON || (process.platform === "win32" ? "python" : "python3");
const sleep = (ms) => new Promise((r) => setTimeout(r, ms));
fs.mkdirSync(OUT, { recursive: true });

function freePort() {
  return new Promise((res) => { const s = net.createServer(); s.listen(0, "127.0.0.1", () => { const p = s.address().port; s.close(() => res(p)); }); });
}
function get(url) {
  return new Promise((res, rej) => http.get(url, (r) => { let b = ""; r.on("data", (c) => (b += c)); r.on("end", () => res(b)); }).on("error", rej));
}
async function startServer(scenario, config = null) {
  const port = await freePort();
  const data = fs.mkdtempSync(path.join(os.tmpdir(), "m17map-ui-"));
  if (config) fs.writeFileSync(path.join(data, "config.json"), JSON.stringify(config));
  const p = spawn(PY, ["-m", "m17link_station_map", "serve", "--demo", "--scenario", scenario, "--data-dir", data, "--port", String(port)],
    { cwd: path.join(ROOT, "station_map"), stdio: ["ignore", "ignore", "pipe"] });
  let err = ""; p.stderr.on("data", (c) => (err += c));
  for (let i = 0; i < 100; i++) {
    try { await get(`http://127.0.0.1:${port}/api/v1/health`); return { p, port, data, base: `http://127.0.0.1:${port}/` }; } catch { await sleep(100); }
  }
  p.kill(); throw new Error(`server for ${scenario} did not start: ${err}`);
}
function stopServer(s) { s.p.kill(); try { fs.rmSync(s.data, { recursive: true, force: true }); } catch { /* ignore */ } }

const results = { started_utc: new Date().toISOString(), environment: { platform: `${os.type()} ${os.release()} ${os.arch()}`, cpus: os.cpus().length, cpu: os.cpus()[0]?.model, ram_gb: Math.round(os.totalmem() / 2 ** 30), node: process.version }, checks: [], scenarios: {}, screenshots: [] };
function check(name, ok, detail) { results.checks.push({ name, ok: !!ok, detail }); console.log(`${ok ? "PASS" : "FAIL"} ${name}${detail != null ? "  " + JSON.stringify(detail) : ""}`); }

async function openPage(browser, base, { lang = "en", theme = "dark", viewport = { width: 1600, height: 900 }, device = null, scale = 2 } = {}) {
  const ctx = await browser.newContext(device ? { ...devices[device] } : { viewport, deviceScaleFactor: scale });
  const page = await ctx.newPage();
  const errors = [];
  page.on("pageerror", (e) => errors.push(String(e)));
  page.on("console", (m) => { if (m.type() === "error" && !/404|Failed to load resource/.test(m.text())) errors.push(m.text()); });
  await page.goto(`${base}?lang=${lang}&theme=${theme}`);
  await page.waitForFunction(() => window.__m17map && window.__m17map.S.views.size > 0, null, { timeout: 30000 });
  await page.waitForTimeout(1500);
  return { ctx, page, errors };
}
async function shot(page, name, what) {
  await page.waitForTimeout(400);
  const file = path.join(OUT, name);
  await page.screenshot({ path: file });
  results.screenshots.push({ file: path.relative(ROOT, file), what });
  console.log(`shot ${name}`);
}
// one marker per station that should be on the map; no duplicates; the Leaflet layer agrees
async function markerCheck(page, label) {
  const r = await page.evaluate(() => {
    const M = window.__m17map, S = M.S, now = Date.now() / 1000 + S.timeOffset;
    let expected = 0;
    for (const v of S.views.values()) { const [st] = M.classify(v, now, S.thr); if (v.position && M.onMap(st)) expected++; }
    const ids = [...M.markers.keys()];
    return { stations: S.views.size, expected, markers: M.markers.size, unique: new Set(ids).size, layer: M.layerCount() };
  });
  // a station can change state between the two counts; allow a difference of one per 100 stations
  const slack = Math.ceil(r.stations / 100);
  check(`${label}: one marker per station`, r.unique === r.markers && r.layer === r.markers && Math.abs(r.expected - r.markers) <= slack, r);
  return r;
}
async function uiMetrics(page) {
  return page.evaluate(async () => {
    const M = window.__m17map.metrics;
    const frames = await new Promise((res) => { let n = 0; const t0 = performance.now(); const f = () => { n++; if (performance.now() - t0 < 5000) requestAnimationFrame(f); else res(n / ((performance.now() - t0) / 1000)); }; requestAnimationFrame(f); });
    const lat = [...(M.latencies || [])].sort((a, b) => a - b);
    return {
      first_render_ms: M.firstRenderMs != null ? +M.firstRenderMs.toFixed(1) : null,
      navigation_to_stations_painted_ms: M.navToStationsMs != null ? Math.round(M.navToStationsMs) : null,
      deltas: M.renders, delta_ms_mean: M.renders ? +(M.deltaMsSum / M.renders).toFixed(2) : null, delta_ms_max: +M.deltaMsMax.toFixed(1),
      marker_updates: M.markerUpdates, fps_5s: +frames.toFixed(1),
      js_heap_mb: performance.memory ? +(performance.memory.usedJSHeapSize / 2 ** 20).toFixed(1) : null,
      receive_to_display_ms_p50: lat.length ? Math.round(lat[Math.floor(lat.length / 2)]) : null,
      dom_nodes: document.getElementsByTagName("*").length,
    };
  });
}
async function simControl(page, body) {
  return page.evaluate(async (b) => {
    const tok = document.querySelector('meta[name="m17map-ui"]').content;
    const r = await fetch("/api/v1/sim", { method: "POST", headers: { "Content-Type": "application/json", "X-M17Map-UI": tok }, body: JSON.stringify(b) });
    return r.json();
  }, body);
}
async function pickStations(page) {
  return page.evaluate(() => {
    const vs = [...window.__m17map.S.views.values()].filter((v) => v.position).sort((a, b) => (a.callsign || "").localeCompare(b.callsign || ""));
    const moving = vs.filter((v) => (v.position.speed || 0) > 1);
    return { all: vs.map((v) => v.station_id), moving: moving.map((v) => v.station_id), still: vs.filter((v) => !((v.position.speed || 0) > 1)).map((v) => v.station_id) };
  });
}

(async () => {
  const browser = await chromium.launch();
  try {
    // ---------------- demo: 1 stationary + 5 moving ----------------
    const demo = await startServer("demo");
    {
      const { page, errors, ctx } = await openPage(browser, demo.base);
      await simControl(page, { action: "speed", speed: 6 });        // build up trails and history quickly
      await page.waitForTimeout(QUICK ? 8000 : 25000);
      await simControl(page, { action: "speed", speed: 1 });
      await page.evaluate(() => window.__m17map.fitAll());
      await page.waitForTimeout(1500);
      await markerCheck(page, "demo");
      const dir = await page.evaluate(() => document.documentElement.dir || "ltr");
      check("English is left-to-right", dir === "ltr", dir);
      await shot(page, "01-main-map.png", "Main map, dark theme, English: 1 stationary and 5 moving simulated stations with trails");
      const st = await pickStations(page);
      // "moving" = more than one distinct position in the stored history of the run (the demo has scripted stops,
      // GPS loss and delays, so at a given moment a moving station can be standing still)
      const moved = await page.evaluate(async () => {
        const h = await (await fetch("/api/v1/history")).json();
        const seen = new Map();
        for (const [id, , lat, lon] of h.points) { if (!seen.has(id)) seen.set(id, new Set()); seen.get(id).add(`${lat},${lon}`); }
        return [...seen].filter(([, s]) => s.size > 1).map(([id]) => id);
      });
      check("demo has 1 stationary and 5 moving stations", st.all.length === 6 && moved.length === 5, { moved: moved.length, total: st.all.length });
      st.moving = moved; st.still = st.all.filter((id) => !moved.includes(id));
      // five moving: zoom to the moving ones
      await page.evaluate((ids) => {
        const M = window.__m17map; const pts = ids.map((id) => M.S.views.get(id).position).map((p) => [p.lat, p.lon]);
        M.map.fitBounds(pts, { padding: [80, 80] });
      }, st.moving);
      await page.waitForTimeout(1200);
      await shot(page, "02-five-moving-stations.png", "The five moving stations with heading arrows, labels and trails");
      // selected station
      await page.evaluate((id) => window.__m17map.select(id, true), st.still[0] || st.all[0]);
      await page.waitForTimeout(1500);
      await shot(page, "06-selected-station.png", "Selected station: details panel with last heard, position received, fix time, receivers, link quality");
      // history of a moving station
      await page.evaluate((id) => { window.__m17map.select(id, false); }, st.moving[0]);
      await page.waitForTimeout(1500);
      await page.evaluate((id) => { const p = window.__m17map.S.views.get(id).position; window.__m17map.map.setView([p.lat, p.lon], 12); }, st.moving[0]);
      await page.waitForTimeout(1500);
      await shot(page, "07-station-history.png", "Moving station selected: its stored history track (simulated data)");
      // distance measurement between two stations
      await page.evaluate((ids) => {
        const M = window.__m17map; const a = M.S.views.get(ids[0]), b = M.S.views.get(ids[1]);
        M.startMeasure(); M.addMeasurePoint(L.latLng(a.position.lat, a.position.lon), a.callsign); M.addMeasurePoint(L.latLng(b.position.lat, b.position.lon), b.callsign);
        M.map.fitBounds([[a.position.lat, a.position.lon], [b.position.lat, b.position.lon]], { padding: [140, 140] });
      }, [st.still[0], st.moving[2]]);
      await page.waitForTimeout(1500);
      await shot(page, "10-distance-measurement.png", "Ruler between two stations: geodesic distance (WGS-84) and initial bearing, great-circle line");
      await page.keyboard.press("Escape");
      // replay
      await page.evaluate(async () => { const M = window.__m17map; await M.enterReplay(); const R = M.S.replay; if (R) M.replaySeek(R.start + (R.end - R.start) * 0.6); });
      await page.waitForTimeout(1500);
      const inReplay = await page.evaluate(() => window.__m17map.S.mode);
      check("replay mode opens on stored history", inReplay === "replay", inReplay);
      await page.evaluate(() => window.__m17map.fitAll());
      await page.waitForTimeout(1200);
      await shot(page, "09-replay-timeline.png", "Replay: timeline with event density, play/pause, speed, jump; the map shows the stations at the cursor time");
      await page.click("#rp-live").catch(() => {});
      // offline maps (settings)
      await page.evaluate(() => window.__m17map.openSettings());
      await page.waitForTimeout(800);
      await page.evaluate(() => { const f = [...document.querySelectorAll("#modal fieldset")].find((x) => /map/i.test(x.querySelector("legend")?.textContent || "")); f?.scrollIntoView({ block: "center" }); });
      await shot(page, "08-offline-maps-settings.png", "Settings: offline MBTiles maps with coverage, zoom range, tile count and attribution; import and rescan");
      await page.keyboard.press("Escape");
      results.scenarios.demo = { ...(await uiMetrics(page)), stations: st.all.length };
      check("demo: no page errors", errors.length === 0, errors.slice(0, 3));
      await ctx.close();

      // offline map detail: the demo map's detailed region at high zoom
      const o = await openPage(browser, demo.base, { theme: "light" });
      await o.page.evaluate(() => window.__m17map.map.setView([31.25, 34.79], 10));
      await o.page.waitForTimeout(2500);
      await shot(o.page, "08b-offline-map-detail.png", "Bundled offline demo map (Natural Earth, public domain) at zoom 10, light theme, no internet");
      await o.ctx.close();

      // Hebrew RTL
      const he = await openPage(browser, demo.base, { lang: "he" });
      await he.page.evaluate(() => window.__m17map.fitAll());
      const id = (await pickStations(he.page)).moving[1];
      await he.page.evaluate((i) => window.__m17map.select(i, false), id);
      await he.page.waitForTimeout(1500);
      const hdir = await he.page.evaluate(() => [document.documentElement.dir, document.documentElement.lang]);
      check("Hebrew is right-to-left", hdir[0] === "rtl" && hdir[1] === "he", hdir);
      await shot(he.page, "03-hebrew-rtl.png", "Hebrew, right-to-left layout: list on the right, details on the left; callsigns and coordinates stay left-to-right");
      check("Hebrew: no page errors", he.errors.length === 0, he.errors.slice(0, 3));
      await he.ctx.close();

      // English light
      const en = await openPage(browser, demo.base, { lang: "en", theme: "light" });
      await en.page.evaluate(() => window.__m17map.fitAll());
      await en.page.click("#btn-legend").catch(() => {});
      await en.page.waitForTimeout(1200);
      await shot(en.page, "04-english-light-legend.png", "English, light theme, with the legend of position states (thresholds as configured)");
      await en.ctx.close();

      // mobile
      const mo = await openPage(browser, demo.base, { device: "Pixel 7" });
      await mo.page.evaluate(() => window.__m17map.fitAll());
      await mo.page.waitForTimeout(1500);
      await shot(mo.page, "05-mobile.png", "Mobile (Pixel 7 emulation): map first, station list behind the menu button");
      const ov = await mo.page.evaluate(() => document.documentElement.scrollWidth <= window.innerWidth + 1);
      check("mobile: no horizontal overflow", ov, null);
      await mo.ctx.close();
    }
    stopServer(demo);

    // ---------------- edge cases ----------------
    // Ages are wall-clock time, so with the default thresholds (30 s / 2 min / 10 min) stale and old states take
    // minutes to appear. For this screenshot the thresholds are shortened in the configuration (a normal setting).
    const EDGE_THR = { current_s: 5, recent_s: 12, stale_s: 22 };
    const edge = await startServer("edge-cases", { thresholds: EDGE_THR });
    {
      const { page, ctx, errors } = await openPage(browser, edge.base);
      await simControl(page, { action: "speed", speed: 3 });
      await page.waitForTimeout(44000);
      await page.evaluate(() => window.__m17map.fitAll());
      await page.waitForTimeout(1500);
      await markerCheck(page, "edge-cases");
      const states = await page.evaluate(() => { const M = window.__m17map, S = M.S, now = Date.now() / 1000 + S.timeOffset; const c = {}; for (const v of S.views.values()) { const [s] = M.classify(v, now, S.thr); c[s] = (c[s] || 0) + 1; } return c; });
      check("edge cases show several position states", Object.keys(states).length >= 4, states);
      await page.click("#btn-legend").catch(() => {});
      await shot(page, "13-edge-cases.png", "Edge-case scenario (thresholds shortened to 5 s / 12 s / 22 s for the picture): current, stale, old, no-fix and sharing-disabled stations, each drawn differently");
      results.scenarios["edge-cases"] = { ...(await uiMetrics(page)), states };
      check("edge cases: no page errors", errors.length === 0, errors.slice(0, 3));
      await ctx.close();
    }
    stopServer(edge);

    // ---------------- mass scenarios ----------------
    for (const [sc, file, n] of [["hundred", "11-100-stations.png", 100], ["five-hundred", "12-500-stations.png", 500], ["thousand", null, 1000]]) {
      if (QUICK && sc === "thousand") continue;
      const s = await startServer(sc);
      const { page, ctx, errors } = await openPage(browser, s.base);
      await page.waitForTimeout(QUICK ? 6000 : 20000);
      await page.evaluate(() => window.__m17map.fitAll());
      await page.waitForTimeout(2000);
      const mk = await markerCheck(page, `${n} stations`);
      check(`${n} stations all loaded`, mk.stations === n, mk.stations);
      if (file) await shot(page, file, `${n} simulated stations, clustered by area (clusters coloured by their freshest member)`);
      results.scenarios[sc] = { ...(await uiMetrics(page)), stations: mk.stations };
      check(`${n} stations: no page errors`, errors.length === 0, errors.slice(0, 3));
      await ctx.close();
      stopServer(s);
    }
  } finally {
    await browser.close();
  }
  results.passed = results.checks.every((c) => c.ok);
  if (METRICS) fs.writeFileSync(METRICS, JSON.stringify(results, null, 1));
  console.log(JSON.stringify(results.scenarios, null, 1));
  console.log(results.passed ? "ALL UI CHECKS PASSED" : "SOME UI CHECKS FAILED");
  process.exit(results.passed ? 0 : 1);
})().catch((e) => { console.error(e); process.exit(2); });
