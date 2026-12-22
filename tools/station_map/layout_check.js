#!/usr/bin/env node
// SPDX-License-Identifier: MIT
// Browser check of the page layout, the map layers and a six-report walking track (Playwright + Chromium).
// Synthetic data only. Every request that leaves 127.0.0.1 is answered or refused by this script: no tile provider is
// ever contacted.
//
//   NODE_PATH=$(npm root -g) [PYTHON=python3] node tools/station_map/layout_check.js [--out DIR]
"use strict";
const { chromium } = require("playwright");
const { spawn } = require("child_process");
const fs = require("fs"), os = require("os"), path = require("path"), net = require("net");

const ROOT = path.resolve(__dirname, "..", "..");
const i = process.argv.indexOf("--out");
const OUT = i > 0 ? path.resolve(process.argv[i + 1]) : null;
if (OUT) fs.mkdirSync(OUT, { recursive: true });
const PY = process.env.PYTHON || (process.platform === "win32" ? "python" : "python3");
const sleep = (ms) => new Promise((r) => setTimeout(r, ms));
const PNG = Buffer.from("iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mO88/b1fwAJRAPW0Ke9yAAAAABJRU5ErkJggg==", "base64");
let failures = 0;
function check(name, ok, detail) { if (!ok) failures++; console.log(`${ok ? "PASS" : "FAIL"} ${name}${detail != null ? "  " + JSON.stringify(detail) : ""}`); }

const freePort = () => new Promise((res) => { const s = net.createServer(); s.listen(0, "127.0.0.1", () => { const p = s.address().port; s.close(() => res(p)); }); });

async function startServer(simulation) {
  const port = await freePort();
  const data = fs.mkdtempSync(path.join(os.tmpdir(), "m17map-layout-"));
  fs.writeFileSync(path.join(data, "config.json"), JSON.stringify({ history: { real_enabled: true } }));
  const p = spawn(PY, ["-m", "m17link_station_map", "serve", "--data-dir", data, "--port", String(port)], { cwd: path.join(ROOT, "station_map"), stdio: "ignore" });
  const stop = () => { p.kill(); fs.rmSync(data, { recursive: true, force: true }); };
  const base = `http://127.0.0.1:${port}/`;
  let up = false;
  for (let k = 0; k < 100 && !up; k++) { try { up = (await fetch(base + "api/v1/health")).ok; } catch { await sleep(100); } }
  if (!up) { stop(); throw new Error("the Station Map did not start (set PYTHON to an interpreter with its requirements)"); }
  const token = fs.readFileSync(path.join(data, "ingest_token"), "utf8").trim();
  const now = Date.now();
  const events = [0, 1, 2, 3, 4, 5].map((n) => {
    const at = new Date(now - (5 - n) * 20000).toISOString();
    return { schema_version: "m17link.location.v1", source: "file-replay", callsign: "SIM-WALK", latitude: 30.61 + n * 0.00045,
      longitude: 34.8 + (n % 3) * 0.00035 + n * 0.0002, fix_valid: true, fix_time_utc: at, received_time_utc: at, consent_state: "shared", simulation };
  });
  await fetch(base + "api/v1/events", { method: "POST", headers: { Authorization: "Bearer " + token }, body: JSON.stringify(events) });
  return { base, stop };
}

async function open(browser, base, { size, lang = "en", theme = "dark", tiles = null }) {
  const ctx = await browser.newContext({ viewport: { width: size[0], height: size[1] } });
  const external = [];
  await ctx.route((u) => u.hostname !== "127.0.0.1", async (route) => {
    const req = route.request();
    external.push({ url: req.url(), referer: (await req.allHeaders()).referer || null });
    if (tiles && tiles.ok) await route.fulfill({ status: 200, contentType: "image/png", body: PNG });
    else await route.abort();
  });
  const page = await ctx.newPage();
  const errors = [];
  page.on("pageerror", (e) => errors.push(String(e)));
  page.on("dialog", (d) => d.accept());
  await page.goto(`${base}?lang=${lang}&theme=${theme}`);
  await page.waitForFunction(() => window.__m17map?.S.views.size > 0, null, { timeout: 30000 });
  await page.waitForTimeout(500);
  return { ctx, page, errors, external };
}

const measure = (page) => page.evaluate(() => {
  const h = (s) => { const e = document.querySelector(s); return e && getComputedStyle(e).display !== "none" ? e.getBoundingClientRect().height : 0; };
  const map = document.querySelector("#map").getBoundingClientRect();
  return { width: Math.round(map.width), height: Math.round(map.height), expected: Math.round(innerHeight - h(".topbar") - h("#sim-banner") - h(".bottombar")),
    overflow: document.documentElement.scrollWidth - innerWidth, dir: document.documentElement.dir, banner: h("#sim-banner") > 0 };
});

(async () => {
  const browser = await chromium.launch();
  const SIZES = { "1920x1080": [1920, 1080], "1366x768": [1366, 768], tablet: [820, 1180], mobile: [390, 844] };
  const servers = [];
  try {
    for (const sim of [false, true]) {
      const s = await startServer(sim); servers.push(s);
      for (const [name, size] of Object.entries(SIZES)) for (const lang of ["en", "he"]) {
        const label = `${name} ${lang} ${sim ? "banner" : "no banner"}`;
        const { ctx, page, errors, external } = await open(browser, s.base, { size, lang, theme: lang === "he" ? "light" : "dark" });
        const bare = await measure(page);
        check(`${label}: map fills the viewport`, Math.abs(bare.height - bare.expected) <= 1 && bare.banner === sim && bare.overflow <= 0 && bare.width >= size[0] * 0.55, bare);
        check(`${label}: direction`, bare.dir === (lang === "he" ? "rtl" : "ltr"), bare.dir);
        await page.evaluate(() => window.__m17map.select([...window.__m17map.S.views.keys()][0], true));
        await page.waitForFunction(() => document.querySelectorAll(".crumb-row").length === 6, null, { timeout: 5000 }).catch(() => {});
        await page.click("#d-track");
        await page.waitForTimeout(900);
        const track = await page.evaluate(() => {
          const line = document.querySelector("path.crumb-line")?.getBoundingClientRect();
          return { rows: document.querySelectorAll(".crumb-row").length, crumbs: document.querySelectorAll("path.crumb").length, line: line ? [Math.round(line.width), Math.round(line.height)] : null,
            kind: document.querySelector(".det-badges .kind")?.className };
        });
        check(`${label}: six-report track`, track.rows === 6 && track.crumbs === 5 && track.line && Math.max(...track.line) > 60 && track.kind === `kind ${sim ? "sim" : "recorded"}`, track);
        check(`${label}: no external request, no page error`, external.length === 0 && errors.length === 0, { external: external.length, errors });
        if (OUT) await page.screenshot({ path: path.join(OUT, `${name}-${lang}${sim ? "-sim" : ""}.png`) });
        await ctx.close();
      }
    }
    // ---- online tiles: opt-in, referrer, failure with offline fallback, recovery
    const s = await startServer(false); servers.push(s);
    const tiles = { ok: true };
    const { ctx, page, errors, external } = await open(browser, s.base, { size: [1366, 768], tiles });
    await page.click("#t-layers");
    check("before the opt-in: no online source, no external request", external.length === 0 && (await page.locator("#map-source option[value=osm-streets]").count()) === 0);
    await Promise.all([page.waitForNavigation(), page.click("#online-toggle")]);
    await page.waitForFunction(() => window.__m17map?.layers.state() === "ok", null, { timeout: 15000 }).catch(() => {});
    const origin = s.base;
    check("after the opt-in: OSM tiles, referrer is the origin only", external.length > 0 && external.every((r) => /^https:\/\/tile\.openstreetmap\.org\/\d+\/\d+\/\d+\.png$/.test(r.url) && r.referer === origin), external.slice(0, 2));
    check("attribution links OpenStreetMap", (await page.locator(".leaflet-control-attribution a[href*='openstreetmap.org/copyright']").count()) === 1);
    tiles.ok = false;
    await page.evaluate(() => window.__m17map.map.setView([31.5, 35], 14));
    await page.waitForFunction(() => window.__m17map.layers.state() === "failed", null, { timeout: 15000 }).catch(() => {});
    const failed = await page.evaluate(() => ({ state: window.__m17map.layers.state(), pill: document.querySelector("#offline-pill").textContent,
      offline: [...document.querySelectorAll(".leaflet-tile-loaded")].filter((t) => t.src.includes("/tiles/")).length, warn: !document.querySelector("#zoom-warn").hidden }));
    check("tile failure: offline map underneath, warning shown", failed.state === "failed" && /offline/i.test(failed.pill) && failed.offline > 0 && failed.warn, failed);
    if (OUT) await page.screenshot({ path: path.join(OUT, "online-failed-fallback.png") });
    tiles.ok = true;
    await page.evaluate(() => window.dispatchEvent(new Event("online")));
    await page.waitForFunction(() => window.__m17map.layers.state() === "ok", null, { timeout: 15000 }).catch(() => {});
    check("recovery when the connection returns", (await page.evaluate(() => window.__m17map.layers.state())) === "ok");
    check("online session: no page error", errors.length === 0, errors);
    await ctx.close();
  } finally {
    servers.forEach((x) => x.stop());
    await browser.close();
  }
  console.log(failures ? `${failures} check(s) failed` : "all checks passed");
  process.exitCode = failures ? 1 : 0;
})().catch((e) => { console.error(e); process.exitCode = 1; });
