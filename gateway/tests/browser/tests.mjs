// SPDX-License-Identifier: MIT
// Browser tests for the gateway web application (SIMULATION only: the simulated radio, mock Telegram).
// Run through ./run.sh, which builds the app if needed and starts the backend. BASE = the open (no auth) backend.
import fs from 'node:fs';
import os from 'node:os';
import path from 'node:path';
import { spawn } from 'node:child_process';
import { require, startBackend, apiCall, sleep, freePort, HERE, GATEWAY, REPO, DIST } from './lib.mjs';

const { chromium, devices } = require('playwright');
const BASE = process.env.BASE;
if (!BASE) { console.error('BASE is not set (use run.sh)'); process.exit(2); }

const tests = [];
const test = (name, fn) => tests.push({ name, fn });
function assert(c, msg) { if (!c) throw new Error(msg); }
async function until(fn, msg, timeout = 10000, every = 200) {
  const end = Date.now() + timeout;
  let last;
  for (;;) {
    try { last = await fn(); if (last) return last; } catch (e) { last = e; }
    if (Date.now() > end) throw new Error(`timeout: ${msg} (last: ${last instanceof Error ? last.message : JSON.stringify(last)})`);
    await sleep(every);
  }
}

let browser;
const openPages = new Set();
const OUT = path.join(HERE, 'out');
async function page(opts = {}) {
  const ctx = await browser.newContext({ viewport: { width: 1280, height: 860 }, ...opts.ctx });
  await ctx.addInitScript(() => { if (!localStorage.getItem('m17gw.level')) localStorage.setItem('m17gw.level', 'advanced'); });
  if (opts.lang) await ctx.addInitScript((l) => localStorage.setItem('m17gw.lang', l), opts.lang);
  else await ctx.addInitScript(() => { if (!localStorage.getItem('m17gw.lang')) localStorage.setItem('m17gw.lang', 'en'); });
  const p = await ctx.newPage();
  openPages.add(p);
  ctx.on('close', () => openPages.delete(p));
  p.errors = [];
  p.on('pageerror', (e) => p.errors.push(e.message));
  return p;
}
const close = (p) => p.context().close();

// ---- the location switches (contract C13, docs/fp31/LOCATION_POLICY.md) ----
const setLocation = (base, name, value) => apiCall(base, 'POST', '/settings/location', { switch: name, value, confirm: value });

/** Nothing was switched on: no link to a coordinate file, the page says why, and the server refuses it as well. */
async function exportsClosed(p, id, url) {
  await p.getByTestId(`${id}-off`).waitFor();
  for (const f of ['gpx', 'geojson']) {
    assert(await p.getByTestId(`${id}-${f}`).isDisabled(), `${f} is closed by default`);
    const r = await p.request.get(`${url}fmt=${f}`);
    assert(r.status() === 409 && (await r.text()).includes('location_export_off'), `${f}: ${r.status()} from the server`);
  }
  const r = await p.request.get(`${url}fmt=csv&include_positions=true`);
  assert(r.ok() && Number(r.headers()['x-location-withheld']) > 0, 'the table comes, and says how many positions it lacks');
  assert(!/\d\d\.\d{4}/.test(await r.text()), 'no coordinate in the table');
}

/** As a person does it: Settings, the switch, the confirmation. */
async function allowExport(p, base) {
  await p.goto(base + '/settings');
  await p.locator('#loc-export').click();
  await p.getByTestId('confirm-ok').click();
  await until(async () => (await apiCall(base, 'GET', '/settings/location')).export_coordinates === true, 'export switched on');
}

// ---------------------------------------------------------------------------------------------------------------
test('app loads with the SIMULATION badge and a live WebSocket', async () => {
  const p = await page();
  await p.goto(BASE + '/');
  await p.getByTestId('sim-badge').first().waitFor();
  const txt = await p.getByTestId('sim-badge').innerText();
  assert(/simulation/i.test(txt), `badge text: ${txt}`);
  await until(async () => (await p.getByTestId('ws-state').locator('[data-conn]').getAttribute('data-conn')) === 'open', 'ws open');
  assert(await p.getByTestId('health-tiles').isVisible(), 'health tiles');
  assert(/not a Raspberry Pi|vm|\w/.test(await p.getByTestId('host-label').innerText()), 'host label');
  // a simulated backend never shows "TX armed": the TX badge reads "TX simulated" (on air: "Simulated TX")
  const txBadge = await until(async () => { const v = await p.getByTestId('tx-state').innerText(); return /simulated/i.test(v) && v; }, 'TX simulated badge');
  assert(!/armed/i.test(txBadge), `tx badge: ${txBadge}`);
  assert(p.errors.length === 0, `page errors: ${p.errors.join('; ')}`);
  await close(p);
});

test('status bar updates from the WebSocket; Simulator panel: Internet down -> status bar shows offline', async () => {
  const p = await page();
  let frames = 0;
  p.on('websocket', (ws) => { if (ws.url().includes('/api/v1/ws')) ws.on('framereceived', () => { frames++; }); });
  await p.goto(BASE + '/simulator');
  await until(async () => (await p.getByTestId('ws-state').locator('[data-conn]').getAttribute('data-conn')) === 'open', 'ws open');
  await until(async () => (await p.getByTestId('internet-state').locator('[data-value]').getAttribute('data-value')) === 'online', 'internet online first');
  // RX activity appears in the status bar from radio.rx events (simulated traffic)
  await apiCall(BASE, 'POST', '/sim', { action: 'position', station: '4X1ABC' });
  await until(async () => (await p.getByTestId('activity').innerText()).trim() === 'RX', 'RX activity indicator', 6000, 100);
  const sw = p.locator('#sim-internet');
  await sw.click();
  const t0 = Date.now();
  await until(async () => (await p.getByTestId('internet-state').locator('[data-value]').getAttribute('data-value')) === 'offline', 'internet offline in status bar', 8000, 100);
  const dt = Date.now() - t0;
  assert(frames > 1, `WebSocket frames received: ${frames}`);
  assert((await p.getByTestId('internet-state').innerText()).includes('Offline'), 'Offline label');
  await sw.click(); // restore
  await until(async () => (await p.getByTestId('internet-state').locator('[data-value]').getAttribute('data-value')) === 'online', 'internet back online', 8000);
  console.log(`    (status bar changed ${dt} ms after the click; ${frames} WebSocket frames)`);
  await close(p);
});

test('send a Hebrew message: it reaches TRANSMITTED, shown as "no receipt", never "Delivered"', async () => {
  const p = await page();
  await p.goto(BASE + '/messages/4X1ABC');
  const text = `שלום יוסי, בדיקה ${Date.now() % 100000}`;
  await p.getByTestId('composer-input').fill(text);
  assert((await p.getByTestId('byte-counter').innerText()).startsWith(String(Buffer.byteLength(text, 'utf8'))), 'byte counter counts UTF-8 bytes');
  const resp = p.waitForResponse((r) => r.url().endsWith('/api/v1/messages') && r.request().method() === 'POST');
  resp.catch(() => {}); // handled where awaited; keeps a failed step from crashing the runner
  await p.getByTestId('composer-send').click();
  assert((await resp).status() === 201, 'POST /messages 201');
  const bubble = p.getByTestId('bubble').filter({ hasText: text });
  // the simulated station may acknowledge (ACKNOWLEDGED); TRANSMITTED must have been reached either way
  const st = await until(async () => { const s = await bubble.getAttribute('data-state'); return ['TRANSMITTED', 'ACKNOWLEDGED'].includes(s) && s; }, 'bubble TRANSMITTED/ACKNOWLEDGED', 15000);
  const chip = await bubble.innerText();
  assert(chip.includes(st === 'TRANSMITTED' ? 'Transmitted (no receipt)' : 'Acknowledged'), `chip for ${st}: ${chip}`);
  assert(!/deliver/i.test(chip), 'must not say delivered');
  // the state history lists TRANSMITTED with the "no receipt" label
  await bubble.locator('button.num').click();
  const dlg = p.getByRole('dialog');
  await until(async () => (await dlg.innerText()).includes('Transmitted (no receipt)'), 'history shows Transmitted (no receipt)');
  assert(!/deliver/i.test(await dlg.innerText()), 'dialog must not say delivered');
  await p.keyboard.press('Escape');
  assert((await bubble.getAttribute('data-direction')) === 'out', 'outgoing');
  await close(p);
});

test('urgent toggle sends priority "urgent"; the next message is normal again', async () => {
  const p = await page();
  await p.goto(BASE + '/messages/4X1ABC');
  const bodies = [];
  p.on('request', (r) => { if (r.url().endsWith('/api/v1/messages') && r.method() === 'POST') bodies.push(r.postDataJSON()); });
  await p.getByTestId('composer-urgent').check();
  await p.getByTestId('composer-input').fill(`urgent ${Date.now() % 100000}`);
  await p.getByTestId('composer-send').click();
  await until(() => bodies.length === 1, 'first POST');
  assert(bodies[0].priority === 'urgent', `first POST priority: ${JSON.stringify(bodies[0])}`);
  // the toggle resets after each send, so an urgent message is never sent by accident afterwards
  await until(async () => !(await p.getByTestId('composer-urgent').isChecked()), 'urgent toggle reset after send');
  await p.getByTestId('composer-input').fill(`normal ${Date.now() % 100000}`);
  await p.getByTestId('composer-send').click();
  await until(() => bodies.length === 2, 'second POST');
  assert(bodies[1].priority === 'normal', `second POST priority: ${JSON.stringify(bodies[1])}`);
  await close(p);
});

test('mixed Hebrew/English text renders with dir="auto" and unicode-bidi: plaintext', async () => {
  const he = 'שלום Yossi 433.475 MHz';
  const en = 'Hello יוסי, 3 km';
  await apiCall(BASE, 'POST', '/messages', { station: '4X5DEF', text: he });
  await apiCall(BASE, 'POST', '/messages', { station: '4X5DEF', text: en });
  const p = await page();
  await p.goto(BASE + '/messages/4X5DEF');
  for (const [txt, want] of [[he, 'rtl'], [en, 'ltr']]) {
    const el = p.getByTestId('msg-text').filter({ hasText: txt }).first();
    await el.waitFor();
    const r = await el.evaluate((e) => ({ dir: e.getAttribute('dir'), bidi: getComputedStyle(e).unicodeBidi, d: getComputedStyle(e).direction, m: e.matches(':dir(rtl)') }));
    assert(r.dir === 'auto', `dir attr ${r.dir}`);
    assert(r.bidi === 'plaintext', `unicode-bidi ${r.bidi}`);
    assert((r.m ? 'rtl' : 'ltr') === want, `resolved direction of "${txt}": ${r.m ? 'rtl' : 'ltr'}, want ${want}`);
  }
  await close(p);
});

test('language switch to Hebrew sets <html dir=rtl lang=he> and mirrors the navigation', async () => {
  const p = await page();
  await p.goto(BASE + '/settings');
  await p.getByRole('radio', { name: 'עברית' }).click();
  await until(async () => (await p.evaluate(() => document.documentElement.dir)) === 'rtl', 'dir=rtl');
  assert((await p.evaluate(() => document.documentElement.lang)) === 'he', 'lang=he');
  const nav = await p.getByTestId('sidebar').boundingBox();
  const main = await p.locator('#main').boundingBox();
  assert(nav.x > main.x, `sidebar must be on the right in RTL (nav.x=${nav.x}, main.x=${main.x})`);
  assert((await p.getByTestId('nav-messages').innerText()).includes('הודעות'), 'Hebrew nav label');
  await p.reload();
  assert((await p.evaluate(() => document.documentElement.dir)) === 'rtl', 'language persisted');
  await p.getByRole('radio', { name: 'English' }).click();
  await until(async () => (await p.evaluate(() => document.documentElement.dir)) === 'ltr', 'back to ltr');
  await close(p);
});

test('normal view: Hebrew and RTL by default, the four daily entries, no language switch, refusals explained in Hebrew', async () => {
  const ctx = await browser.newContext({ viewport: { width: 390, height: 800 } });      // nothing stored: a first visit
  const p = await ctx.newPage();
  openPages.add(p);
  ctx.on('close', () => openPages.delete(p));
  p.errors = [];
  p.on('pageerror', (e) => p.errors.push(e.message));
  await p.goto(BASE + '/');
  await p.getByTestId('operations').waitFor();
  assert(await p.evaluate(() => document.documentElement.dir === 'rtl' && document.documentElement.lang === 'he'), 'Hebrew, right to left');
  const nav = (await p.getByTestId('bottom-nav').locator('li').allInnerTexts()).map((x) => x.trim());
  assert(JSON.stringify(nav) === JSON.stringify(['קשר', 'מיקום', 'הודעות', 'הגדרות']), `daily menu: ${nav}`);
  assert(!(await p.getByTestId('health-tiles').count()), 'no engineering tiles');
  assert(await p.evaluate(() => document.documentElement.scrollWidth <= window.innerWidth), 'no horizontal overflow');
  const inhibit = (on) => p.evaluate(async (v) => {
    const me = await (await fetch('/api/v1/auth/me')).json();
    await fetch(`/api/v1/radio/inhibit?on=${v}`, { method: 'POST', headers: { 'X-CSRF-Token': me.csrf ?? '' } });
  }, on);
  await inhibit(true);
  try {
    await until(async () => /אי אפשר לשדר/.test(await p.getByTestId('ops-tx').innerText()), 'the refusal');
    const why = await p.getByTestId('ops-tx').innerText();
    assert(!/[A-Za-z]{4,}/.test(why), `an English refusal: ${why}`);
  } finally { await inhibit(false); }
  await p.goto(BASE + '/settings');
  await p.getByTestId('view-level').waitFor();
  assert(!(await p.getByText('English', { exact: true }).count()), 'no language switch in the normal view');
  assert(p.errors.length === 0, `page errors: ${p.errors.join('; ')}`);
  await ctx.close();
});

test('map: a marker per located station, none for a station whose position is missing', async () => {
  // a station that has never sent a position: created by addressing a message to it
  await apiCall(BASE, 'POST', '/messages', { station: '4X9NOFX', text: 'test' });
  const pos = await apiCall(BASE, 'GET', '/positions');
  const missing = pos.stations.filter((s) => s.status === 'missing').map((s) => s.station_id);
  const located = pos.stations.filter((s) => s.status !== 'missing' && s.position).map((s) => s.station_id);
  assert(missing.includes('4X9NOFX'), 'API reports 4X9NOFX missing');
  assert(located.length >= 3, `located stations: ${located}`);
  const p = await page();
  await p.goto(BASE + '/map');
  await until(async () => (await p.locator('.m17-pin').count()) >= located.length, 'markers drawn');
  for (const id of located) assert(await p.locator(`.m17-pin[data-station="${id}"]`).count() === 1, `marker for ${id}`);
  for (const id of missing) assert(await p.locator(`.m17-pin[data-station="${id}"]`).count() === 0, `no marker for ${id}`);
  const row = p.locator(`[data-testid="map-stations"] li[data-station="4X9NOFX"]`);
  assert((await row.innerText()).includes('No fix'), 'list row says No fix');
  assert(await p.locator('[data-gateway]').count() === (pos.gateway ? 1 : 0), 'gateway marker iff the gateway position is known');
  // tiles come from the offline source, never from the Internet
  await until(() => p.evaluate(() => performance.getEntriesByType('resource').some((e) => e.name.includes('/tiles/'))), 'tiles requested');
  const bad = await p.evaluate(() => performance.getEntriesByType('resource').map((e) => e.name)
    .filter((n) => !n.startsWith(location.origin)));
  assert(bad.length === 0, `requests outside the gateway: ${bad.slice(0, 3)}`);
  const body = await p.content();
  assert(!/>\s*0(\.0+)?, 0(\.0+)?\s*</.test(body), 'no 0,0 coordinate shown');
  await close(p);
});

test('map: track time filter requests the selected window', async () => {
  const p = await page();
  await p.goto(BASE + '/map');
  await p.locator('.m17-pin').first().waitFor({ state: 'attached' });
  for (const [label, secs] of [['15 min', 900], ['6 h', 21600], ['24 h', 86400]]) {
    const req = p.waitForRequest((r) => /\/api\/v1\/tracks\/[^/]+\?since=/.test(r.url()), { timeout: 8000 });
    await p.getByRole('radio', { name: label, exact: true }).click();
    const since = Number(new URL((await req).url()).searchParams.get('since'));
    const want = Date.now() / 1000 - secs;
    assert(Math.abs(since - want) < 90, `${label}: since=${since} want≈${Math.round(want)}`);
  }
  // select a station: replay controls and export links for that station
  await p.locator('[data-testid="map-stations"] li[data-station="4X1ABC"] button').click();
  await p.getByTestId('station-panel').waitFor();
  // coordinates leave in a file only after a person allowed it (contract C13): off until then, on the page and in the server
  await exportsClosed(p, 'export', BASE + '/api/v1/tracks/4X1ABC/export?');
  await allowExport(p, BASE);
  await p.goto(BASE + '/map?station=4X1ABC');
  await p.getByTestId('station-panel').waitFor();
  const href = await until(() => p.getByTestId('export-gpx').getAttribute('href'), 'GPX link after the switch was turned on');
  assert(/\/api\/v1\/tracks\/4X1ABC\/export\?fmt=gpx&since=\d+/.test(href), `export href ${href}`);
  const r = await p.request.get(BASE + href);
  assert(r.status() === 200 && (await r.text()).includes('<gpx'), 'GPX export downloads');
  await setLocation(BASE, 'export_coordinates', false);
  await close(p);
});

test('voice: list renders the waveform and plays audio (src set, 200)', async () => {
  // the simulated receiver is blanked while the gateway transmits (half duplex), and messages queued by earlier
  // scenarios may still be on air: inject again until the API shows the reception, then test the page
  const incoming = async () => (await apiCall(BASE, 'GET', '/voice')).items.filter((x) => x.direction === 'in').length;
  const before = await incoming();
  for (let i = 0; i < 5 && (await incoming()) === before; i++) {
    await apiCall(BASE, 'POST', '/sim', { action: 'voice', station: '4X1ABC', value: 2 });
    for (let k = 0; k < 20 && (await incoming()) === before; k++) await new Promise((r) => setTimeout(r, 100));
  }
  assert((await incoming()) > before, 'the simulated voice reception was not stored after 5 attempts');
  const p = await page();
  await p.goto(BASE + '/voice');
  const item = p.getByTestId('voice-item').first();
  await item.waitFor({ timeout: 10000 });
  const id = await item.getAttribute('data-id');
  const v = (await apiCall(BASE, 'GET', '/voice')).items.find((x) => x.id === id);
  const bars = await item.getByTestId('waveform').locator('rect').count();
  assert(bars === v.peaks.length && bars > 0, `waveform bars ${bars} vs peaks ${v.peaks.length}`);
  const resp = p.waitForResponse((r) => r.url().includes(`/api/v1/voice/${id}/audio`), { timeout: 10000 });
  resp.catch(() => {}); // handled where awaited; keeps a failed step from crashing the runner
  await item.getByTestId('voice-play').click();
  const r = await resp;
  assert(r.status() === 200 || r.status() === 206, `audio status ${r.status()}`);
  assert(/audio\//.test(r.headers()['content-type'] || ''), `content-type ${r.headers()['content-type']}`);
  const src = await p.getByTestId('voice-audio').evaluate((a) => a.src);
  assert(src.endsWith(`/api/v1/voice/${id}/audio`), `audio src ${src}`);
  // the browser can decode it (duration known)
  await until(() => p.getByTestId('voice-audio').evaluate((a) => a.readyState >= 1 && a.duration > 0), 'audio metadata decoded', 8000);
  await close(p);
});

test('voice: upload an audio file to a station (converted to Codec 2 and queued)', async () => {
  // 1 s of a 440 Hz tone, 8 kHz mono 16-bit WAV
  const n = 8000, buf = Buffer.alloc(44 + n * 2);
  buf.write('RIFF', 0); buf.writeUInt32LE(36 + n * 2, 4); buf.write('WAVEfmt ', 8); buf.writeUInt32LE(16, 16);
  buf.writeUInt16LE(1, 20); buf.writeUInt16LE(1, 22); buf.writeUInt32LE(8000, 24); buf.writeUInt32LE(16000, 28);
  buf.writeUInt16LE(2, 32); buf.writeUInt16LE(16, 34); buf.write('data', 36); buf.writeUInt32LE(n * 2, 40);
  for (let i = 0; i < n; i++) buf.writeInt16LE(Math.round(8000 * Math.sin(2 * Math.PI * 440 * i / 8000)), 44 + i * 2);
  const p = await page();
  await p.goto(BASE + '/voice');
  await p.getByTestId('voice-station').selectOption('4X5DEF');
  await p.getByTestId('voice-file').setInputFiles({ name: 'tone.wav', mimeType: 'audio/wav', buffer: buf });
  const resp = p.waitForResponse((r) => r.url().endsWith('/api/v1/voice') && r.request().method() === 'POST', { timeout: 20000 });
  resp.catch(() => {}); // handled where awaited; keeps a failed step from crashing the runner
  await p.getByTestId('voice-send').click();
  const r = await resp;
  assert(r.status() === 201, `POST /voice ${r.status()} ${await r.text()}`);
  const created = await r.json();
  await p.getByRole('radio', { name: /Outgoing/ }).click();
  await until(async () => (await p.locator(`[data-testid="voice-item"][data-id="${created.id}"]`).count()) === 1, 'outgoing voice listed');
  // microphone: headless Chromium on http://127.0.0.1 is a secure context, so recording is offered, not refused
  assert(await p.getByTestId('rec-start').count() === 1, 'record button present');
  await close(p);
});


test('DATA ONLY page: simulation stage banner, a simulated transfer reaches Delivered with ACK received, a failed one never does', async () => {
  const p = await page();
  await p.goto(BASE + '/data');
  await p.getByTestId('do-stage').waitFor();
  assert(/no DATA ONLY transport/i.test(await p.getByTestId('do-stage').innerText()), 'states that no transport exists');
  await p.getByTestId('do-sim').click();
  await until(async () => (await p.locator('[data-testid=do-table] tr[data-state=delivered]').count()) > 0, 'a delivered row', 15000);
  const row = p.locator('[data-testid=do-table] tr[data-state=delivered]').first();
  assert(/ACK received/i.test(await row.getByTestId('do-ack').innerText()), 'ACK received shown');
  await p.getByTestId('do-sim-fail').click();
  await until(async () => (await p.locator('[data-testid=do-table] tr[data-state=failed]').count()) > 0, 'a failed row', 15000);
  const bad = p.locator('[data-testid=do-table] tr[data-state=failed]').first();
  assert(/ACK missing/i.test(await bad.getByTestId('do-ack').innerText()), 'ACK missing shown for the failed transfer');
  assert(!/played/i.test((await p.locator('[data-testid=do-table]').innerText())), 'never "played"');
  await close(p);
});

test('radio page: channel activity, receiver and half-duplex timing cards', async () => {
  const p = await page();
  await p.goto(BASE + '/radio');
  await p.getByTestId('radio-identity').waitFor();
  await p.locator('#half-duplex-timing').waitFor();
  const body = await p.locator('body').innerText();
  assert(/Half-duplex timing/i.test(body), 'timing card; body starts: ' + body.slice(0, 200).replace(/\n/g, ' | '));
  assert(await p.locator('#channel-activity').isVisible(), 'channel activity card');
  await close(p);
});

test('voice page: engine row and the "never shown as played" note', async () => {
  const p = await page();
  await p.goto(BASE + '/voice');
  await p.getByTestId('voice-info').waitFor();
  assert(/builtin|dv/.test(await p.getByTestId('voice-engine').innerText()), 'engine shown');
  assert(/never shown as played/i.test(await p.getByTestId('voice-noplayed').innerText()), 'no-played note');
  await close(p);
});

test('Hebrew RTL: DATA ONLY and Radio pages are right-to-left, translated, with no horizontal overflow on a phone', async () => {
  const d = devices['Pixel 7'];
  const p = await page({ lang: 'he', ctx: { ...d, viewport: d.viewport } });
  for (const route of ['/data', '/radio', '/voice']) {
    await p.goto(BASE + route);
    await p.getByTestId('statusbar').waitFor();
    await p.waitForTimeout(700);
    assert((await p.evaluate(() => document.documentElement.dir)) === 'rtl', `${route}: dir=rtl`);
    const ov = await p.evaluate(() => document.documentElement.scrollWidth - window.innerWidth);
    assert(ov <= 0, `${route}: horizontal overflow ${ov}px`);
  }
  await p.goto(BASE + '/data');
  await p.getByTestId('do-stage').waitFor();
  assert(/שלב סימולציה/.test(await p.getByTestId('do-stage').innerText()), 'Hebrew banner');
  await close(p);
});

test('radio page shows only the controls whose capability is true', async () => {
  const radio = await apiCall(BASE, 'GET', '/radio');
  const caps = ['frequency_control', 'gain_control', 'tx_power_control', 'frequency_correction', 'reconnect', 'channel_occupancy'];
  const check = async (p, c) => {
    for (const k of caps) {
      const n = await p.locator(`[data-cap="${k}"]`).count();
      assert((n > 0) === (c[k] === true), `capability ${k}=${c[k]} but ${n} control(s)`);
    }
  };
  let p = await page();
  await p.goto(BASE + '/radio');
  await p.getByTestId('radio-identity').waitFor();
  await check(p, radio.capabilities);
  assert(await p.getByTestId('backend-readonly').isVisible(), 'backend shown read-only');
  assert(await p.locator('select[name="backend"], [data-testid="backend-select"]').count() === 0, 'no backend switch');
  await close(p);
  // the same page against a radio that cannot do most things (response rewritten in the browser)
  p = await page();
  const reduced = { ...radio.capabilities, frequency_control: false, gain_control: false, tx_power_control: false, frequency_correction: false, reconnect: false, channel_occupancy: false };
  await p.route('**/api/v1/radio', async (route) => {
    const r = await route.fetch();
    const j = await r.json();
    j.capabilities = reduced;
    await route.fulfill({ response: r, json: j });
  });
  await p.goto(BASE + '/radio');
  await p.getByTestId('radio-identity').waitFor();
  await check(p, reduced);
  assert((await p.locator('body').innerText()).includes('no adjustable settings'), 'no-settings note');
  // arm confirmation dialog (simulated radio: says nothing is transmitted)
  await close(p);
});

test('radio: a stop is called confirmed only when the radio confirmed it', async () => {
  const at = Date.now() / 1000;
  const base = { id: 3, kind: 'disarm', reason: 'disarmed', by: 'x', why: '', detail: '', asked_at: at, ended_at: null, after_s: null, attempts: 1, link_lost: false, packet: 'none', packet_until: null };
  const cases = [
    [{ state: 'unconfirmed', why: 'no_answer' }, 'NOT confirmed by the radio: it did not answer', 'הרדיו לא אישר: הוא לא ענה'],
    [{ state: 'not_connected', why: 'not_connected', link_lost: true }, 'there is no connection to it', 'אין חיבור אליו'],
    [{ state: 'pending', why: 'receiving' }, 'it is receiving', 'הוא באמצע קליטה'],
    [{ state: 'confirmed', ended_at: at }, 'The radio confirmed that it is disarmed.', 'הרדיו אישר שהוא לא דרוך.'],
    [{ state: 'confirmed', ended_at: at, packet: 'may_still_go', packet_until: at + 60 }, 'may still be transmitted', 'ייתכן שהיא עוד תשודר'],
  ];
  for (const [i, lang] of ['en', 'he'].entries()) {
    for (const [over, ...words] of cases) {
      const p = await page({ lang });
      const stop = { ...base, ...over };
      await p.route('**/api/v1/radio', async (route) => { const r = await route.fetch(); const j = await r.json(); await route.fulfill({ response: r, json: { ...j, stop, gate: { ...j.gate, armed: false } } }); });
      await p.route('**/api/v1/status', async (route) => { const r = await route.fetch(); const j = await r.json(); j.radio.stop = stop; j.radio.tx.armed = false; await route.fulfill({ response: r, json: j }); });
      await p.goto(BASE + '/radio');
      const box = p.getByTestId('radio-stop');
      await box.waitFor();
      const text = await box.innerText();
      assert(text.includes(words[i]), `${lang} ${over.state}: ${text}`);
      assert((over.state === 'confirmed') === !/NOT confirmed|לא אישר/.test(text), `${lang}: ${text}`);
      await close(p);
    }
  }
});

test('stations: permission toggle PATCHes and persists', async () => {
  const p = await page();
  await p.goto(BASE + '/stations');
  const row = p.locator('[data-testid="stations-table"] tr[data-station="4X5DEF"]');
  await row.waitFor();
  const sw = row.locator('label:has([data-perm="allow_telegram"]) [role="switch"]');
  const before = (await sw.getAttribute('aria-checked')) === 'true';
  const resp = p.waitForResponse((r) => r.url().endsWith('/api/v1/stations/4X5DEF') && r.request().method() === 'PATCH');
  resp.catch(() => {}); // handled where awaited; keeps a failed step from crashing the runner
  await sw.click();
  assert((await resp).status() === 200, 'PATCH 200');
  await until(async () => ((await sw.getAttribute('aria-checked')) === 'true') === !before, 'toggle flipped');
  await p.reload();
  await row.waitFor();
  assert(((await sw.getAttribute('aria-checked')) === 'true') === !before, 'persisted after reload');
  const st = await apiCall(BASE, 'GET', '/stations/4X5DEF');
  assert(st.allow_telegram === !before, 'API agrees');
  await sw.click(); // restore
  await until(async () => ((await sw.getAttribute('aria-checked')) === 'true') === before, 'restored');
  await close(p);
});

test('telegram page never shows a bot token', async () => {
  const p = await page();
  await p.goto(BASE + '/telegram');
  await p.getByTestId('tg-health').waitFor();
  const html = await p.content();
  const text = await p.locator('body').innerText();
  assert(!/\d{6,12}:[A-Za-z0-9_-]{30,}/.test(html), 'no Telegram bot token pattern in the page');
  assert(!/token_file|bot_token|"token"/i.test(html), 'no token fields');
  assert(/never shown here/.test(text), 'states that the credential is not shown');
  assert(/Mock Telegram/.test(text), 'mock badge');
  await close(p);
});

for (const dev of ['iPhone 13', 'Pixel 7']) {
  test(`mobile layout (${dev}): bottom nav, no sidebar, no horizontal overflow`, async () => {
    const d = devices[dev];
    const p = await page({ ctx: { ...d, viewport: d.viewport } });
    for (const route of ['/', '/map', '/messages', '/messages/4X1ABC', '/voice', '/data', '/radio', '/stations', '/telegram', '/network', '/diagnostics', '/settings', '/simulator']) {
      await p.goto(BASE + route);
      await p.getByTestId('statusbar').waitFor();
      await p.waitForTimeout(700);
      assert(await p.getByTestId('bottom-nav').isVisible(), `${route}: bottom nav visible`);
      assert(!(await p.getByTestId('sidebar').isVisible()), `${route}: sidebar hidden`);
      const ov = await p.evaluate(() => document.documentElement.scrollWidth - window.innerWidth);
      assert(ov <= 0, `${route}: horizontal overflow ${ov}px`);
      const sb = await p.getByTestId('alerts-button').boundingBox();
      assert(sb && sb.x + sb.width <= d.viewport.width + 1, `${route}: alerts button inside the viewport`);
    }
    await p.getByTestId('nav-more').click();
    await p.getByTestId('more-sheet').waitFor();
    assert(await p.getByTestId('more-sheet').getByText('Radio').isVisible(), 'more sheet lists Radio');
    await close(p);
  });
}

test('login flow with --auth (separate backend): token, CSRF-protected action, viewer role, logout', async () => {
  const be = await startBackend({ auth: true, viewerToken: true });
  try {
    assert(be.token, 'token printed by the backend');
    const p = await page();
    await p.goto(be.base + '/');
    await p.getByTestId('login-form').waitFor();
    await p.getByTestId('login-token').fill('wrong-token');
    await p.getByTestId('login-submit').click();
    await p.getByTestId('login-error').waitFor();
    await p.getByTestId('login-token').fill(be.token);
    await p.getByTestId('login-submit').click();
    await p.getByTestId('sim-badge').first().waitFor();
    await until(async () => (await p.getByTestId('ws-state').locator('[data-conn]').getAttribute('data-conn')) === 'open', 'ws open with cookie');
    const cookies = await p.context().cookies();
    assert(cookies.some((c) => c.httpOnly && c.name === 'm17gw_session'), 'HttpOnly session cookie');
    assert(!(await p.evaluate(() => JSON.stringify(localStorage))).includes(be.token), 'token not stored in localStorage');
    // a state-changing request carries the CSRF header and succeeds
    await p.goto(be.base + '/messages/4X1ABC');
    await p.getByTestId('composer-input').fill('auth test / בדיקה');
    const resp = p.waitForResponse((r) => r.url().endsWith('/api/v1/messages') && r.request().method() === 'POST');
    resp.catch(() => {}); // handled where awaited; keeps a failed step from crashing the runner
    await p.getByTestId('composer-send').click();
    const r = await resp;
    assert(r.status() === 201, `POST with CSRF: ${r.status()}`);
    assert(r.request().headers()['x-csrf-token'], 'X-CSRF-Token header sent');
    // logout
    await p.goto(be.base + '/settings');
    await p.getByRole('button', { name: 'Sign out' }).last().click();
    await p.getByTestId('login-form').waitFor();
    // viewer: controls disabled with a tooltip
    await p.getByTestId('login-token').fill(be.viewer);
    await p.getByTestId('login-submit').click();
    await p.getByTestId('sim-badge').first().waitFor();
    await p.goto(be.base + '/messages/4X1ABC');
    const send = p.getByTestId('composer-send');
    await send.waitFor();
    assert(await send.isDisabled(), 'viewer: send disabled');
    assert((await send.getAttribute('title')) === 'Requires the administrator role', 'viewer: tooltip');
    await p.goto(be.base + '/radio');
    await p.getByTestId('radio-identity').waitFor();
    for (const b of await p.locator('[data-cap="reconnect"], [data-testid="arm"], [data-testid="disarm"]').all()) assert(await b.isDisabled(), 'viewer: radio control disabled');
    await close(p);
  } finally {
    await be.stop();
  }
});

test('autonomous session (G16, SIMULATION, separate backend): typed callsign, banner, STOP for everyone', async () => {
  const be = await startBackend({ extra: ['--autonomy'] });
  try {
    const st = await apiCall(be.base, 'GET', '/status');
    const call = st.gateway.callsign;
    const p = await page();
    await p.goto(be.base + '/radio');
    await p.getByTestId('autonomy-card').waitFor();
    assert((await p.getByTestId('autonomy-banner').count()) === 0, 'no banner before a session');
    await p.getByTestId('autonomy-open').click();
    await p.getByTestId('autonomy-terms').waitFor();
    assert((await p.getByTestId('autonomy-terms').innerText()).includes(call), 'terms show the callsign');
    assert(await p.getByTestId('autonomy-start').isDisabled(), 'start disabled until the callsign is typed');
    await p.getByTestId('autonomy-confirm-callsign').fill('WRONG');
    assert(await p.getByTestId('autonomy-start').isDisabled(), 'wrong callsign keeps it disabled');
    await p.getByTestId('autonomy-hours').fill('1');
    await p.getByTestId('autonomy-confirm-callsign').fill(call.toLowerCase());
    await p.getByTestId('autonomy-start').click();
    await p.getByTestId('autonomy-banner').waitFor();
    const a = await apiCall(be.base, 'GET', '/autonomy');
    assert(a.active && a.simulated && a.session.hours === 1, 'session active (simulated, 1 h)');
    await p.getByTestId('autonomy-banner').getByRole('button').click();
    await until(async () => (await p.getByTestId('autonomy-banner').count()) === 0, 'banner gone after STOP');
    const b = await apiCall(be.base, 'GET', '/autonomy');
    assert(!b.active && b.last.end_reason === 'stopped', `ended: ${b.last && b.last.end_reason}`);
    await close(p);
  } finally {
    await be.stop();
  }
});

// ---------------------------------------------------------------------------------------------------------------
// Reliable messaging UI (K29): SIMULATION with messaging.reliable on (a separate backend; off by default everywhere else)
async function relSend(be, to, text) {
  const r = await apiCall(be.base, 'POST', '/messages', { station: to, text });
  return r.id || r.message?.id;
}
async function relMsg(be, id) { return apiCall(be.base, 'GET', `/messages/${id}`); }
async function openDetail(p, base, station, text) {
  await p.goto(`${base}/messages/${station}`);
  const bubble = p.getByTestId('bubble').filter({ hasText: text });
  await bubble.waitFor();
  await bubble.locator('button.num').click();
  return { bubble, dlg: p.getByRole('dialog') };
}

for (const v of [
  { name: 'desktop English', lang: 'en', ctx: {}, ack: /receipt received/i, wait: /waiting for a receipt|receipt received/i, unsup: /cannot carry an acknowledged exchange/i, recLabel: 'Receipt' },
  { name: 'mobile Hebrew', lang: 'he', ctx: { ...devices['Pixel 5'] }, ack: /אישור קבלה התקבל/, wait: /ממתינה לאישור קבלה|אישור קבלה התקבל/, unsup: /אינו תומך בחילופי אישור/, recLabel: 'אישור קבלה' },
]) {
  test(`reliable messaging UI (${v.name}): transmitted, receipt received, never "delivered"/"read"`, async () => {
    const be = await startBackend({ extra: ['--reliable'] });
    try {
      const rel = await apiCall(be.base, 'GET', '/reliable');
      assert(rel.enabled === true && rel.owner === 'gateway', `reliable info: ${JSON.stringify(rel)}`);
      const stations = (await apiCall(be.base, 'GET', '/sim')).stations;
      const peer = stations[0].callsign;
      await apiCall(be.base, 'POST', `/reliable/peers/${peer}`, { acks: 'yes' });
      const text = `בדיקת אישור ${Date.now() % 100000} ack`;
      const id = await relSend(be, peer, text);
      const p = await page({ lang: v.lang, ctx: v.ctx });
      const { bubble, dlg } = await openDetail(p, be.base, peer, text);
      const row = p.getByTestId('msg-receipt');
      await row.waitFor();
      await until(async () => v.ack.test(await row.innerText()), `receipt row shows receipt received (${await row.innerText()})`, 20000);
      assert(await dlg.innerText().then((t) => t.includes(v.recLabel)), 'receipt label');
      assert(!/deliver|נמסר|נקראה"?\s*$|\bread\b/i.test((await row.innerText()).replace(/לא "נקראה"|never "read"/g, '')), 'never delivered/read');
      const m = await relMsg(be, id);
      assert(m.state === 'ACKNOWLEDGED' && m.evidence.delivery === 'receipt_received', `API: ${m.state}/${m.evidence.delivery}`);
      if (v.lang === 'he') assert((await p.evaluate(() => document.documentElement.dir)) === 'rtl', 'rtl');
      const overflow = await p.evaluate(() => document.documentElement.scrollWidth - document.documentElement.clientWidth);
      assert(overflow <= 1, `horizontal overflow ${overflow}px`);
      assert(p.errors.length === 0, `page errors: ${p.errors.join('; ')}`);
      await close(p);
    } finally { await be.stop(); }
  });

  test(`reliable messaging UI (${v.name}): queued while the channel is unknown, then transmitted and receipt waiting`, async () => {
    const be = await startBackend({ extra: ['--reliable'] });
    try {
      const peer = (await apiCall(be.base, 'GET', '/sim')).stations[0].callsign;
      await apiCall(be.base, 'POST', '/sim', { action: 'channel', text: 'unknown' });
      const text = `queued ${Date.now() % 100000}`;
      const id = await relSend(be, peer, text);
      const p = await page({ lang: v.lang, ctx: v.ctx });
      await p.goto(`${be.base}/messages/${peer}`);
      const bubble = p.getByTestId('bubble').filter({ hasText: text });
      await bubble.waitFor();
      await sleep(2500);
      assert((await bubble.getAttribute('data-state')) === 'QUEUED', 'UNKNOWN channel keeps it QUEUED (G1)');
      await apiCall(be.base, 'POST', '/sim', { action: 'channel', text: '' });
      await until(async () => ['TRANSMITTED', 'ACKNOWLEDGED'].includes(await bubble.getAttribute('data-state')), 'transmitted after the channel is known again', 25000);
      await close(p);
    } finally { await be.stop(); }
  });

  test(`reliable messaging UI (${v.name}): unsupported backend falls back to plain SMS and says so`, async () => {
    const be = await startBackend({ extra: ['--reliable', 'none'] });
    try {
      const rel = await apiCall(be.base, 'GET', '/reliable');
      assert(rel.owner === 'none' && rel.owner_reason, `info: ${JSON.stringify(rel)}`);
      const peer = (await apiCall(be.base, 'GET', '/sim')).stations[0].callsign;
      const text = `unsupported ${Date.now() % 100000}`;
      const id = await relSend(be, peer, text);
      const p = await page({ lang: v.lang, ctx: v.ctx });
      const { dlg } = await openDetail(p, be.base, peer, text);
      const row = p.getByTestId('msg-receipt');
      await row.waitFor();
      assert(v.unsup.test(await row.innerText()), `unsupported wording: ${await row.innerText()}`);
      const m = await relMsg(be, id);
      assert(m.evidence.delivery === 'unsupported', `API delivery: ${m.evidence.delivery}`);
      // A plain text can still get the simulator's link-level ack 1-3 s after sending (legacy ack, evidence.ack_from only), so the
      // state is timing dependent. What must hold is that no reliable receipt is claimed.
      assert(m.evidence.delivery !== 'receipt_received' && m.evidence.ack_result == null && m.evidence.reliable == null, `no receipt claimed: ${JSON.stringify(m.evidence)}`);
      await close(p);
    } finally { await be.stop(); }
  });
}

for (const v of [{ name: 'desktop English', lang: 'en', ctx: {}, miss: /receipt missing/i }, { name: 'mobile Hebrew', lang: 'he', ctx: { ...devices['Pixel 5'] }, miss: /אין אישור קבלה/ }]) {
  test(`reliable messaging UI (${v.name}): receipt_missing after every acknowledgement is lost; never delivered, never repeated again`, async () => {
    const be = await startBackend({ extra: ['--reliable'] });
    try {
      const peer = (await apiCall(be.base, 'GET', '/sim')).stations[0].callsign;
      await apiCall(be.base, 'POST', `/reliable/peers/${peer}`, { acks: 'yes' });
      await apiCall(be.base, 'POST', '/sim', { action: 'drop_acks', value: 99 });
      const text = `lost acks ${Date.now() % 100000}`;
      const id = await relSend(be, peer, text);
      const p = await page({ lang: v.lang, ctx: v.ctx });
      const { dlg } = await openDetail(p, be.base, peer, text);
      const row = p.getByTestId('msg-receipt');
      await row.waitFor();
      await until(async () => v.miss.test(await row.innerText()), `receipt row says missing (${await row.innerText()})`, 40000);
      const m = await relMsg(be, id);
      assert(m.state === 'TRANSMITTED' && m.evidence.delivery === 'receipt_missing', `API: ${m.state}/${m.evidence.delivery}`);
      assert(m.evidence.reliable.tx === m.evidence.reliable.max, `repeated up to the limit: ${m.evidence.reliable.tx}/${m.evidence.reliable.max}`);
      assert(/not delivered|לא נמסרה/.test(await row.innerText()), 'the wording says it was NOT delivered');
      const before = m.evidence.reliable.tx;
      await sleep(3000);
      assert((await relMsg(be, id)).evidence.reliable.tx === before, 'not repeated again');
      await close(p);
    } finally { await be.stop(); }
  });
}

test('radio page: the DM32 section says "not the selected radio" on the simulator backend, never a fake online state', async () => {
  const p = await page();
  await p.goto(BASE + '/radio');
  await p.getByTestId('dm32-card').waitFor();
  assert(/not the selected radio/i.test(await p.getByTestId('dm32-selected').innerText()), 'not selected');
  assert((await p.getByTestId('dm32-conn').count()) === 0, 'no connection badge for a radio that is not selected');
  assert(await p.getByTestId('dm32-validation').isVisible(), 'configuration check shown');
  await close(p);
});

for (const v of [{ name: 'desktop English', lang: 'en', ctx: {}, sel: /selected radio/i, un: 'Not supported', ok: 'Supported' },
                 { name: 'mobile Hebrew', lang: 'he', ctx: { ...devices['Pixel 5'] }, sel: /הרדיו שנבחר/, un: 'לא נתמך', ok: 'נתמך' }]) {
  test(`DM32 management (${v.name}, SIMULATED DM32): identity, firmware, capabilities, explicit unsupported features`, async () => {
    const be = await startBackend({ extra: ['--dm32'] });
    try {
      const p = await page({ lang: v.lang, ctx: v.ctx });
      await p.goto(be.base + '/radio');
      await p.getByTestId('dm32-card').waitFor();
      await until(async () => (await p.getByTestId('dm32-conn').count()) && /connected|מחובר/i.test(await p.getByTestId('dm32-conn').innerText()), 'DM32 connected (simulated)', 25000);
      assert(await p.getByTestId('dm32-sim').isVisible(), 'the SIMULATED DM32 label is shown');
      assert(v.sel.test(await p.getByTestId('dm32-selected').innerText()), 'selected');
      assert(/115200/.test(await p.getByTestId('dm32-serial').innerText()), 'port and baud rate');
      await until(async () => !/^—$/.test((await p.getByTestId('dm32-firmware').innerText()).trim()), 'firmware version', 15000);
      assert((await p.getByTestId('dm32-caps').innerText()).includes('TX_PACKET'), 'capability list');
      await until(async () => (await p.getByTestId('dm32-feature-channel').getAttribute('data-supported')) === '1', 'channel reported (F1)', 20000);
      for (const k of ['voice', 'gps_position', 'signal_quality', 'inbound_metadata']) {
        const li = p.getByTestId(`dm32-feature-${k}`);
        assert((await li.getAttribute('data-supported')) === '0' && (await li.innerText()).includes(v.un), `${k} is explicitly unsupported`);
        assert((await li.innerText()).trim().length > v.un.length + 10, `${k} says why`);
      }
      assert((await p.getByTestId('dm32-feature-channel').innerText()).includes(v.ok), 'channel supported');
      const api = await apiCall(be.base, 'GET', '/radio/dm32');
      assert(api.simulated === true && api.serial.connected === true, 'API agrees');
      if (v.lang === 'he') assert((await p.evaluate(() => document.documentElement.dir)) === 'rtl', 'rtl');
      const overflow = await p.evaluate(() => document.documentElement.scrollWidth - document.documentElement.clientWidth);
      assert(overflow <= 1, `horizontal overflow ${overflow}px`);
      assert(p.errors.length === 0, `page errors: ${p.errors.join('; ')}`);
      await close(p);
    } finally { await be.stop(); }
  });
}

// ---- DM32 device status and roles (GET_DEVICE, SIMULATED firmware generations) ------------------------------------------------
async function dm32Page(be, v) {
  const p = await page({ lang: v.lang, ctx: v.ctx });
  await p.goto(be.base + '/radio');
  await p.getByTestId('dm32-card').waitFor();
  await until(async () => (await p.getByTestId('dm32-state').count()) > 0, 'device state shown', 25000);
  return p;
}
const linkOf = (p) => p.getByTestId('dm32-state').getAttribute('data-link');
const roleOf = (p) => p.getByTestId('dm32-state').getAttribute('data-role');

for (const v of [{ name: 'desktop English', lang: 'en', ctx: {}, healthy: /healthy/i, gw: /Gateway connected/i, hh: /Handheld connected/i, pc: /PC \/ Terminal connected/i, dis: /Disconnected/i },
                 { name: 'mobile Hebrew', lang: 'he', ctx: { ...devices['Pixel 5'] }, healthy: /תקין/, gw: /Gateway מחובר/, hh: /מכשיר ידני מחובר/, pc: /מחשב \/ מסוף מחובר/, dis: /מנותק/ }]) {
  test(`DM32 roles (${v.name}, SIMULATED): healthy Gateway, Handheld, PC / Terminal, stale-free live role changes`, async () => {
    const be = await startBackend({ extra: ['--dm32', '--dm32-fw', 'roles'] });
    try {
      const p = await dm32Page(be, v);
      await p.getByTestId('sim-fast').click();
      await until(async () => (await linkOf(p)) === 'healthy', 'healthy', 25000);
      assert(v.healthy.test(await p.getByTestId('dm32-state').innerText()), 'healthy label');
      assert(v.hh.test(await p.getByTestId('dm32-device-role').innerText()), 'Handheld connected label');
      assert(await p.getByTestId('dm32-sim').isVisible(), 'a simulated radio is never shown as a physical one');
      assert((await p.getByTestId('dm32-device').getAttribute('data-fresh')) === '1', 'fresh record');
      await p.getByTestId('sim-role-1').click();
      await until(async () => (await roleOf(p)) === 'GATEWAY', 'gateway role', 20000);
      assert(v.gw.test(await p.getByTestId('dm32-device-role').innerText()), 'Gateway connected label');
      await p.getByTestId('sim-role-2').click();
      await until(async () => (await roleOf(p)) === 'PC / TERMINAL', 'pc role', 20000);
      assert(v.pc.test(await p.getByTestId('dm32-device-role').innerText()), 'PC / Terminal connected label');
      assert((await p.getByTestId('dm32-rec-role').innerText()).includes('PC'), 'record role');
      const api = await apiCall(be.base, 'GET', '/radio/dm32');
      assert(api.simulated === true && api.state.role === 'PC / TERMINAL' && api.device.record.authorization, 'API agrees');
      if (v.lang === 'he') assert((await p.evaluate(() => document.documentElement.dir)) === 'rtl', 'rtl');
      const overflow = await p.evaluate(() => document.documentElement.scrollWidth - document.documentElement.clientWidth);
      assert(overflow <= 1, `horizontal overflow ${overflow}px`);
      assert(p.errors.length === 0, `page errors: ${p.errors.join('; ')}`);
      await close(p);
    } finally { await be.stop(); }
  });
}

test('DM32 connection states (desktop English, SIMULATED): cable disconnect, reconnect, host restart', async () => {
  const be = await startBackend({ extra: ['--dm32', '--dm32-fw', 'roles'] });
  try {
    const p = await dm32Page(be, { lang: 'en', ctx: {} });
    await p.getByTestId('sim-fast').click();
    await until(async () => (await linkOf(p)) === 'healthy', 'healthy', 25000);
    await p.getByTestId('sim-unplug').click();
    await until(async () => (await linkOf(p)) === 'disconnected', 'disconnected after the cable was pulled', 30000);
    assert(/Disconnected/.test(await p.getByTestId('dm32-conn').innerText()), 'serial badge says disconnected');
    assert((await roleOf(p)) === 'UNKNOWN', 'a disconnected radio has no known role (never the last one shown as live)');
    assert(/serial link|reconnect/i.test(await p.getByTestId('dm32-state-why').innerText()), 'says why');
    await p.getByTestId('sim-plug').click();
    await until(async () => (await linkOf(p)) === 'healthy', 'healthy again after reconnect', 40000);
    assert(/Connected/.test(await p.getByTestId('dm32-conn').innerText()), 'serial badge says connected');
    await p.getByTestId('sim-host-restart').click();
    await until(async () => (await linkOf(p)) === 'healthy' && (await p.getByTestId('dm32-device').getAttribute('data-fresh')) === '1', 'healthy after the host restart', 40000);
    assert(p.errors.length === 0, `page errors: ${p.errors.join('; ')}`);
    await close(p);
  } finally { await be.stop(); }
});

test('DM32 93-byte record (desktop English, SIMULATED): size, identity block unknown until a packet exists, never "delivered"', async () => {
  const be = await startBackend({ extra: ['--dm32', '--dm32-fw', 'roles'] });
  try {
    const p = await dm32Page(be, { lang: 'en', ctx: {} });
    await p.getByTestId('sim-fast').click();
    await until(async () => (await linkOf(p)) === 'healthy', 'healthy', 25000);
    await until(async () => (await p.getByTestId('dm32-rec-record_bytes').count()) > 0, 'record size row', 15000);
    assert((await p.getByTestId('dm32-rec-record_bytes').innerText()).includes('93'), '93-byte record');
    assert((await p.getByTestId('dm32-rec-identity_check').getAttribute('data-unknown')) === '1', 'identity cross-check unknown before any host packet');
    const api = await apiCall(be.base, 'GET', '/radio/dm32');
    assert(api.device.identity_check.agree === null && api.device.record.last_receipt.heard === false, 'API agrees: no receipt heard');
    assert(!/delivered/i.test(await p.getByTestId('dm32-device-record').innerText()) || /not delivered/i.test(await p.getByTestId('dm32-device-record').innerText()), 'never claims delivery');
    assert(p.errors.length === 0, `page errors: ${p.errors.join('; ')}`);
    await close(p);
  } finally { await be.stop(); }
});

for (const v of [{ name: 'desktop English', lang: 'en', ctx: {}, nf: /not sent by the radio/i, rx: /Received by the Gateway/i },
                 { name: 'mobile Hebrew', lang: 'he', ctx: { ...devices['Pixel 5'] }, nf: /המכשיר לא שלח/, rx: /התקבל בשער/ }]) {
  test(`DM32 GPS (${v.name}, SIMULATED): reports through the KISS adapter make one continuous station track; receive time is separate from the fix time`, async () => {
    const be = await startBackend({ extra: ['--dm32', '--dm32-fw', 'roles'] });
    try {
      await setLocation(be.base, 'store_history', true);
      const pts = ['32.0853,34.7818', '32.0861,34.7826,25', '32.0870,34.7835'];
      for (const q of pts) { await apiCall(be.base, 'POST', '/radio/dm32/sim', { action: 'location', value: q }); await sleep(1200); }
      await until(async () => { const tr = await apiCall(be.base, 'GET', '/tracks/4X1ABC'); return (tr.points ?? tr.track ?? tr ?? []).length >= 3; }, 'three reports stored as one track', 20000);
      const pos = (await apiCall(be.base, 'GET', '/positions')).stations.find((x) => x.station_id === '4X1ABC');
      assert(pos.position && pos.position.fix_known === false && pos.position.fix_time == null && pos.position.accuracy_m == null, `nothing invented: ${JSON.stringify(pos.position)}`);
      assert(pos.position.rx_time > 0 && pos.status === 'valid', 'the receive time is known and the position is current');
      assert(Math.abs(pos.position.lat - 32.0870) < 1e-4, 'the last report is the current position');
      const p = await page({ lang: v.lang, ctx: v.ctx });
      await p.goto(be.base + '/map');
      await p.locator('.m17-pin[data-station="4X1ABC"]').waitFor({ state: 'attached' });
      await p.locator('[data-testid="map-stations"] li[data-station="4X1ABC"] button').click();
      await p.getByTestId('station-panel').waitFor();
      const panel = await p.getByTestId('station-panel').innerText();
      assert(v.rx.test(panel), `receive time row: ${panel}`);
      assert(v.nf.test(await p.getByTestId('pos-fix-time').innerText()), 'the fix time says the radio sent none');
      assert((await p.getByTestId('pos-rx-time').innerText()).trim().length > 2, 'receive time shown');
      await until(async () => (await p.locator('path.leaflet-interactive[stroke-dasharray]').count()) >= 1, 'one dashed track line (placed by reception time)', 15000);
      assert(p.errors.length === 0, `page errors: ${p.errors.join('; ')}`);
      await close(p);
    } finally { await be.stop(); }
  });
}

test('DM32 incomplete answers and older firmware (desktop English, SIMULATED): unknown, never a default or a fake online state', async () => {
  const be = await startBackend({ extra: ['--dm32', '--dm32-fw', 'roles'] });
  try {
    const p = await dm32Page(be, { lang: 'en', ctx: {} });
    await p.getByTestId('sim-fast').click();
    await until(async () => (await linkOf(p)) === 'healthy', 'healthy', 25000);
    await p.getByTestId('sim-mode-incomplete').click();
    await until(async () => (await linkOf(p)) === 'unknown', 'unknown after an incomplete record', 25000);
    assert((await roleOf(p)) === 'UNKNOWN', 'role UNKNOWN, not guessed');
    assert(/incomplete record/.test(await p.getByTestId('dm32-device-error').innerText()), 'the refusal is explained');
    assert((await p.getByTestId('dm32-device-record').count()) === 0, 'no record is shown for a refused answer');
    await p.getByTestId('sim-mode-ok').click();
    await until(async () => (await linkOf(p)) === 'healthy', 'healthy after complete answers', 25000);
    await close(p);
  } finally { await be.stop(); }
  const old = await startBackend({ extra: ['--dm32', '--dm32-fw', 'reliable'] });
  try {
    const p = await dm32Page(old, { lang: 'en', ctx: {} });
    await until(async () => (await linkOf(p)) === 'limited', 'limited (older firmware)', 25000);
    assert((await roleOf(p)) === 'UNKNOWN', 'older firmware: role unknown');
    assert(await p.getByTestId('dm32-device-unsupported').isVisible(), 'says the firmware has no device status record');
    assert((await p.getByTestId('dm32-feature-device_status').getAttribute('data-supported')) === '0', 'device_status unsupported');
    assert(await p.getByTestId('dm32-sim').isVisible(), 'still labelled simulated');
    await close(p);
  } finally { await old.stop(); }
});

test('reliable messaging UI: a message that cannot be sent in time is shown as Expired, never delivered (desktop English)', async () => {
  const be = await startBackend({ extra: ['--reliable'] });
  try {
    const peer = (await apiCall(be.base, 'GET', '/sim')).stations[0].callsign;
    await apiCall(be.base, 'POST', '/sim', { action: 'channel', text: 'unknown' });
    const text = `expires ${Date.now() % 100000}`;
    const id = await relSend(be, peer, text);
    const p = await page();
    await p.goto(`${be.base}/messages/${peer}`);
    const bubble = p.getByTestId('bubble').filter({ hasText: text });
    await bubble.waitFor();
    await until(async () => (await bubble.getAttribute('data-state')) === 'EXPIRED', 'EXPIRED after messaging.ttl_s (60 s, minimum)', 110000, 1000);
    assert(/expired/i.test(await bubble.innerText()) && !/deliver/i.test(await bubble.innerText()), `chip: ${await bubble.innerText()}`);
    const m = await relMsg(be, id);
    assert(m.state === 'EXPIRED' && m.attempts === 0, `API: ${m.state}, attempts ${m.attempts} (an UNKNOWN channel never transmitted: G1)`);
    await close(p);
  } finally { await be.stop(); }
});

// RC2.2 telemetry (EXPERIMENTAL, SIMULATION, separate backend with --telemetry-demo: one gateway, one field handheld)
async function tmBackend() {
  const be = await startBackend({ extra: ['--telemetry-demo'] });
  await setLocation(be.base, 'store_history', true);          // the history these tests look at is kept only after an opt-in
  const p = await page({ lang: 'en' });
  await p.goto(be.base + '/simulator');
  await p.getByTestId('tm-demo-run').click();
  await until(async () => (await apiCall(be.base, 'GET', '/stations/N0FIELD/telemetry')).reports >= 60, 'demo route ingested');
  await close(p);
  return be;
}

test('telemetry (SIMULATION): station card shows measured/declared values, unknown fields stay unavailable, exports download', async () => {
  const be = await tmBackend();
  try {
    const st = await apiCall(be.base, 'GET', '/stations');
    assert(st.length === 1 && st[0].id === 'N0FIELD', `one field handheld only: ${st.map((x) => x.id)}`);
    const p = await page({ lang: 'en' });
    await p.goto(be.base + '/stations/N0FIELD');
    await p.getByTestId('telemetry-card').waitFor();
    for (const k of ['distance', 'bearing', 'movement', 'speed', 'altitude', 'cumulative', 'lastrx', 'fixtime', 'fixage', 'battery']) {
      assert(await p.getByTestId(`tm-${k}`).getAttribute('data-available') === '1', `${k} available`);
    }
    assert(await p.getByTestId('tm-satellites').getAttribute('data-available') === '0', 'satellites unavailable');
    assert((await p.getByTestId('tm-satellites').innerText()).includes('unavailable'), 'unavailable shown in words');
    const fix = await p.getByTestId('tm-fixtime').innerText(), rx = await p.getByTestId('tm-lastrx').innerText();
    assert(fix !== rx, `fix time and reception time are separate rows (${fix} / ${rx})`);
    await exportsClosed(p, 'tm-export', be.base + '/api/v1/stations/N0FIELD/telemetry/export?');
    await allowExport(p, be.base);
    await p.goto(be.base + '/stations/N0FIELD');
    await p.getByTestId('tm-export-include').check();         // a table holds coordinates only when asked for at this export
    assert(/include_positions=true/.test(await p.getByTestId('tm-export-csv').getAttribute('href')), 'the CSV link asks for them');
    for (const f of ['csv', 'geojson', 'gpx']) {
      const href = await p.getByTestId(`tm-export-${f}`).getAttribute('href');
      const r = await fetch(be.base + href);
      assert(r.ok && (await r.text()).length > 500, `${f} export`);
    }
    assert(p.errors.length === 0, `page errors: ${p.errors}`);
    await close(p);
  } finally { await be.stop(); }
});

test('telemetry (SIMULATION): history charts, map overlays with measured points only, Hebrew RTL and phone layout', async () => {
  const be = await tmBackend();
  try {
    const h = await apiCall(be.base, 'GET', '/stations/N0FIELD/telemetry/history');
    const withRssi = h.points.filter((x) => x.rssi_dbm != null).length;
    assert(withRssi > 0 && withRssi < h.points.length, 'some reports carry no RSSI');
    const p = await page({ lang: 'en' });
    await p.goto(be.base + '/stations/N0FIELD/telemetry');
    await p.getByTestId('telemetry-history').waitFor();
    await until(async () => Number(await p.getByTestId('tm-chart-distance_m').getAttribute('data-points')) === h.points.length, 'distance chart');
    const rs = Number(await p.getByTestId('tm-chart-rssi_dbm').getAttribute('data-points'));
    assert(rs === withRssi, `RSSI chart has the measured points only (${rs} vs ${withRssi})`);
    await p.goto(be.base + '/map?station=N0FIELD');
    await p.getByTestId('tm-layers').waitFor();
    assert(await p.locator('.m17-lq').count() === 0, 'overlays are off by default');
    await p.locator('#tm-lq').click();
    await p.locator('#tm-line').click();
    await p.locator('#tm-stale').click();
    const lq = await apiCall(be.base, 'GET', '/stations/N0FIELD/telemetry/linkq');
    assert(lq.coverage_inferred === false, 'no coverage inference');
    await until(async () => (await p.locator('.m17-lq').count()) === lq.features.length, `one marker per measured point (${lq.features.length})`);
    await p.locator('[data-gwline="1"]').waitFor({ state: 'attached' });
    assert(/km|m/.test(await p.locator('[data-gwline="1"]').innerText()), 'gateway line labelled with a distance');
    await p.getByTestId('tm-stale').waitFor();
    await close(p);
    const he = await page({ lang: 'he' });
    await he.goto(be.base + '/stations/N0FIELD');
    await he.getByTestId('telemetry-card').waitFor();
    assert(await he.evaluate(() => document.documentElement.dir) === 'rtl', 'Hebrew is RTL');
    assert((await he.getByTestId('tm-satellites').innerText()).includes('לא זמין'), 'Hebrew "unavailable"');
    await close(he);
    const m = await page({ lang: 'he', ctx: { ...devices['Pixel 7'] } });
    await m.goto(be.base + '/stations/N0FIELD/telemetry');
    await m.getByTestId('telemetry-history').waitFor();
    const over = await m.evaluate(() => document.documentElement.scrollWidth - document.documentElement.clientWidth);
    assert(over <= 1, `no horizontal overflow on a phone (${over}px)`);
    assert(m.errors.length === 0, `page errors: ${m.errors}`);
    await close(m);
  } finally { await be.stop(); }
});

test('telemetry (SIMULATION): predicted position is off by default, labelled ESTIMATED, bounded, never a track point', async () => {
  const be = await tmBackend();
  try {
    const p = await page({ lang: 'en' });
    await p.goto(be.base + '/map?station=N0FIELD&tm=1');
    await p.getByTestId('tm-layers').waitFor();
    assert(!(await p.locator('#tm-pred').isChecked()), 'prediction stays off with ?tm=1');
    assert(await p.locator('.m17-pred').count() === 0, 'no estimate drawn by default');
    const n0 = (await apiCall(be.base, 'GET', '/stations/N0FIELD/telemetry')).reports;
    await new Promise((r) => setTimeout(r, 1500));  // the route ends "now": let the clock pass its last fix
    await apiCall(be.base, 'POST', '/telemetry/demo?moving_tail=true');
    await until(async () => (await apiCall(be.base, 'GET', '/stations/N0FIELD/telemetry')).reports > n0, 'moving tail ingested');
    const n1 = (await apiCall(be.base, 'GET', '/stations/N0FIELD/telemetry/history')).points.length;
    await p.locator('#tm-pred').click();
    await p.locator('.m17-pred').waitFor({ state: 'attached' });
    await p.locator('.m17-pred-area').waitFor({ state: 'attached' });
    assert((await p.locator('.m17-pred-tip').innerText()).includes('ESTIMATED'), 'labelled ESTIMATED');
    assert(await p.getByTestId('tm-pred-note').getAttribute('data-available') === '1', 'note says available');
    const pr = await apiCall(be.base, 'GET', '/stations/N0FIELD/telemetry/predicted');
    assert(pr.estimated && pr.measurement === false && pr.dt_s <= pr.horizon_s && pr.radius_m > 0, 'bounded estimate');
    const n2 = (await apiCall(be.base, 'GET', '/stations/N0FIELD/telemetry/history')).points.length;
    assert(n1 === n2, `history unchanged by the estimate (${n1} / ${n2})`);
    assert(p.errors.length === 0, `page errors: ${p.errors}`);
    await close(p);
  } finally { await be.stop(); }
});

// ---- RC2.3 C3: firmware packets -> production receiver -> field card (SIMULATION) ------------------------------------
test('RC2.3 C3 (SIMULATION): firmware D1/DT1 fill the field card; wrong destinations never do; unknown stays unknown (EN + HE)', async () => {
  const { feed } = await import('./rc23_feed.mjs');
  const be = await startBackend({ extra: ['--rc23-demo'] });
  try {
    const ga = JSON.parse(fs.readFileSync(path.join(HERE, '..', '..', '..', 'docs', 'rc2-3', 'golden', 'c2_golden_packets.json'), 'utf8'));
    // a D1 for ANOTHER gateway and a broadcast DT1, with new ids, sent BEFORE the real traffic: both must be refused
    const bad = [{ src: '4X1XYZ', dst: '4Z5GW', hex: ga.d1[0].hex }, { src: '4X1XYZ', dst: '@ALL', hex: ga.dt1[0].hex }];
    await apiCall(be.base, 'POST', '/telemetry/rc23/inject', { frames: bad });
    const n = await feed(be.base, { minutes: 30 });
    await until(async () => ((await apiCall(be.base, 'GET', '/telemetry/rc23')).counters.frames ?? 0) >= n + 2, 'all frames received', 20000);
    const s = await apiCall(be.base, 'GET', '/telemetry/rc23');
    assert(s.rejected.other_gateway >= 1 && s.rejected.broadcast_directed === 1 && s.acks_sent === 0, JSON.stringify(s.rejected));
    for (const lang of ['en', 'he']) {
      const p = await page({ lang });
      await p.goto(be.base + '/');
      await p.getByTestId('tm-field-overview').waitFor();
      const card = p.getByTestId('tm-field-overview');
      await card.getByTestId('cc-all-fields').click();  // the full field list is collapsed by default
      for (const k of ['batteryv', 'txpower', 'uptime', 'telage', 'fixtime', 'fixage']) {
        await card.getByTestId(`tm-${k}`).waitFor();
        assert(await card.getByTestId(`tm-${k}`).getAttribute('data-available') === '1', `${lang}: ${k} available`);
      }
      assert((await card.getByTestId('tm-fixtime').innerText()).includes('≤'), `${lang}: D1 fix time shown as an upper bound`);
      assert(await card.getByTestId('tm-fix-bound').count() === 1, 'the bound is explained');
      // the DM32/SDR-less simulator measured no local RSSI for these reports: unknown, never a remote value in its place
      assert(await card.getByTestId('tm-rssi').getAttribute('data-available') === '0', `${lang}: local RSSI unknown`);
      assert(await card.getByTestId('tm-remoterssi').getAttribute('data-available') === '1', `${lang}: remote RSSI (tag matches)`);
      if (lang === 'he') assert(await p.evaluate(() => document.documentElement.dir) === 'rtl', 'RTL');
      assert(p.errors.length === 0, `page errors: ${p.errors}`);
      await close(p);
    }
  } finally { await be.stop(); }
});

// ---- control center (SIMULATION) ------------------------------------------------------------------------------------
const VIEWPORTS = [{ width: 1920, height: 1080 }, { width: 1366, height: 768 }, { width: 820, height: 1180 }, { width: 390, height: 844 }];
const CC_ROUTES = ['/', '/telemetry', '/map?station=4X1XYZ', '/messages/4X1XYZ', '/voice', '/stations/4X1XYZ/telemetry'];
const golden = () => JSON.parse(fs.readFileSync(path.join(HERE, '..', '..', '..', 'docs', 'rc2-3', 'golden', 'c2_golden_packets.json'), 'utf8'));
const inject = (be, frames) => apiCall(be.base, 'POST', '/telemetry/rc23/inject', { frames });
const rc23Frames = (be, n) => until(async () => ((await apiCall(be.base, 'GET', '/telemetry/rc23')).counters.frames ?? 0) >= n, 'frames received', 20000);
const stateOf = (p, id) => p.getByTestId(id).getAttribute('data-state');

async function assertNoOverflow(p, what) {
  const o = await p.evaluate(() => document.documentElement.scrollWidth - document.documentElement.clientWidth);
  assert(o <= 1, `${what}: the page scrolls sideways by ${o}px`);
}

// The gateway answers 429 beyond 600 requests a minute from one address, and a sweep on a fast computer asks for more: it stays below the limit,
// by its own count, and a 429 is an error of its own instead of a page that never fills.
const asked = [];
async function belowTheRateLimit() {
  const lastMinute = () => { while (asked.length && Date.now() - asked[0] > 61000) asked.shift(); return asked.length; };
  await until(async () => lastMinute() < 500, 'room below the API rate limit', 65000);
}

async function sweep(base, what) {
  for (const lang of ['he', 'en']) {
    for (const viewport of VIEWPORTS) {
      await belowTheRateLimit();
      const p = await page({ lang, ctx: { viewport } });
      const refused = [];
      p.on('request', (r) => { if (r.url().startsWith(`${base}/api/`)) asked.push(Date.now()); });
      p.on('response', (r) => { if (r.status() === 429) refused.push(r.url()); });
      // one load per width, then in-app navigation: dozens of full reloads a minute would (rightly) hit the API rate limit
      await p.goto(base + '/');
      for (const url of CC_ROUTES) {
        await p.evaluate((u) => { history.pushState(null, '', u); dispatchEvent(new PopStateEvent('popstate')); }, url);
        await p.getByTestId('statusbar').waitFor();
        if (url === '/') await p.getByTestId('field-station').waitFor();
        if (url === '/telemetry') await p.getByTestId('td-frames').waitFor();
        await sleep(350);
        await assertNoOverflow(p, `${what} ${lang} ${viewport.width} ${url}`);
      }
      assert(await p.evaluate(() => document.documentElement.dir) === (lang === 'he' ? 'rtl' : 'ltr'), `${lang}: direction`);
      assert(p.errors.length === 0, `page errors: ${p.errors}`);
      assert(refused.length === 0, `refused by the API rate limit: ${refused.slice(0, 3)}`);
      await close(p);
    }
  }
}

test('control center (SIMULATION): empty, DT1 only, populated, offline; HE/EN at four widths', async () => {
  const be = await startBackend({ extra: ['--rc23-demo'] });
  try {
    // empty: a configured field station that was never heard is not an error, and nothing is invented
    const p = await page();
    const external = [];
    p.on('request', (r) => { if (!r.url().startsWith(be.base) && /^https?:/.test(r.url())) external.push(r.url()); });
    await p.goto(be.base + '/');
    await p.getByTestId('field-station').waitFor();
    assert(await stateOf(p, 'cc-heard') === 'never', 'never heard');
    assert(await stateOf(p, 'cc-position') === 'missing', 'no position');
    assert(!/Could not load/i.test(await p.getByTestId('field-station').innerText()), 'no load error for a never-heard station');
    await sweep(be.base, 'empty');

    // DT1 only: telemetry and device GPS are known, the position is not; the two counters differ
    await inject(be, [{ src: '4X1XYZ', dst: '4X1ABC', hex: golden().dt1[0].hex }]);
    await rc23Frames(be, 1);
    await until(async () => await stateOf(p, 'cc-telemetry') === 'fresh', 'telemetry fresh');
    assert(await stateOf(p, 'cc-position') === 'missing', 'DT1 gives no position');
    assert(await stateOf(p, 'cc-heard') === 'recent', 'heard');
    assert(await p.locator('.leaflet-marker-icon', { hasText: '4X1XYZ' }).count() === 0, 'no marker without coordinates');
    await p.getByTestId('cc-all-fields').click();
    await until(async () => await p.getByTestId('tm-dt1-count').getAttribute('data-count') === '1', 'one DT1 report counted');
    assert(await p.getByTestId('tm-pos-count').getAttribute('data-count') === '0', 'no position reports');

    // populated, with refused frames: the diagnostics view names counters and reasons
    await inject(be, [{ src: '4X1XYZ', dst: '4Z5GW', hex: golden().d1[0].hex }]);
    const { feed } = await import('./rc23_feed.mjs');
    const n = await feed(be.base, { minutes: 20 });
    await rc23Frames(be, n + 2);
    await p.goto(be.base + '/telemetry');
    const num = async (id) => Number((await p.getByTestId(id).innerText()).match(/\d+\s*$/)[0]);
    const stats = (await apiCall(be.base, 'GET', '/telemetry/rc23')).counters;
    await until(async () => await num('td-d1') === stats.accepted_d1, 'D1 counter');
    assert(await num('td-dt1') === stats.accepted_dt1, 'DT1 counter');
    await p.getByTestId('td-reasons').locator('[data-reason="other_gateway"]').waitFor();
    await p.getByTestId('td-last').locator('[data-station="4X1XYZ"]').waitFor();
    await p.goto(be.base + '/stations/4X1XYZ/telemetry');
    await p.getByTestId('dev-chart-battery_v').waitFor();
    // the chart is drawn (empty) before its history has arrived
    await until(async () => Number(await p.getByTestId('dev-chart-battery_v').getAttribute('data-points')) >= 1, 'battery history');
    assert(Number(await p.getByTestId('dev-chart-gw_rssi').getAttribute('data-points')) === 0, 'no local RSSI is invented');
    await sweep(be.base, 'populated');

    // offline map only: no request leaves the gateway, and the map says why there are no online streets
    await p.goto(be.base + '/map?station=4X1XYZ');
    await p.getByTestId('online-unavailable').waitFor();
    await until(async () => await stateOf(p, 'tile-state') === 'offline', 'offline basemap');
    await p.getByTestId('map-fit').click();
    assert(external.length === 0, `external requests: ${external.slice(0, 3)}`);

    // the browser loses the gateway: what stays on screen is marked as old
    await p.goto(be.base + '/');
    await p.getByTestId('field-station').waitFor();
    await sleep(1000);
    await be.stop();
    await p.getByTestId('offline-banner').waitFor({ timeout: 20000 });
    await assertNoOverflow(p, 'offline');
    assert(p.errors.length === 0, `page errors: ${p.errors}`);
    await close(p);
  } finally { await be.stop(); }
});

test('control center (SIMULATION): two-hour-old reports read as silent, lost and stale, never as current', async () => {
  const be = await startBackend({ extra: ['--rc23-demo'] });
  try {
    const now = Date.now() / 1000;
    await inject(be, [{ src: '4X1XYZ', dst: '4X1ABC', hex: golden().d1[0].hex, rx_time: now - 7260 },
      { src: '4X1XYZ', dst: '4X1ABC', hex: golden().dt1[0].hex, rx_time: now - 7200 }]);
    await rc23Frames(be, 2);
    for (const lang of ['he', 'en']) {
      const p = await page({ lang });
      await p.goto(be.base + '/');
      await until(async () => await stateOf(p, 'cc-telemetry') === 'stale', 'telemetry stale');
      assert(await stateOf(p, 'cc-heard') === 'silent', `heard: ${await stateOf(p, 'cc-heard')}`);
      assert(['lost', 'stale'].includes(await stateOf(p, 'cc-position')), `position: ${await stateOf(p, 'cc-position')}`);
      assert(p.errors.length === 0, `page errors: ${p.errors}`);
      await close(p);
    }
  } finally { await be.stop(); }
});

test('control center: online streets are opt-in, and a failed or CSP-blocked provider is said so (provider not in the configuration)', async () => {
  const be = await startBackend({ extra: ['--rc23-demo'] });
  try {
    await inject(be, [{ src: '4X1XYZ', dst: '4X1ABC', hex: golden().d1[0].hex }]);
    await rc23Frames(be, 1);
    const PNG = Buffer.from('iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mNk+M9QDwADhgGAWjR9awAAAABJRU5ErkJggg==', 'base64');
    for (const [mode, bypassCSP, want] of [['ok', true, 'ok'], ['fail', true, 'failed'], ['ok', false, 'blocked']]) {
      // a source this gateway was not configured with, so its own policy must block it
      const p = await page({ ctx: { bypassCSP } });
      let tiles = 0;
      await p.route('**/api/v1/maps', async (route) => {
        const res = await route.fetch();
        const json = await res.json();
        json.online_sources = [{ id: 'test', name: 'Test streets', url: 'https://tiles.example.test/{z}/{x}/{y}.png', attribution: 'TEST', maxzoom: 19, kind: 'streets' }];
        await route.fulfill({ response: res, json });
      });
      await p.route('https://tiles.example.test/**', (route) => { tiles++; return mode === 'ok' ? route.fulfill({ contentType: 'image/png', body: PNG }) : route.fulfill({ status: 503, body: '' }); });
      await p.goto(be.base + '/map?station=4X1XYZ');
      await p.getByTestId('basemap-select').waitFor();
      await sleep(800);
      assert(tiles === 0, 'no online tile before the operator picks the source');
      await p.getByTestId('basemap-select').selectOption('test');
      await until(async () => await stateOf(p, 'tile-state') === want, `tile state ${want} (got ${await stateOf(p, 'tile-state')})`, 15000);
      if (mode === 'ok' && bypassCSP) assert((await p.locator('.leaflet-control-attribution').innerText()).includes('TEST'), 'attribution');
      await close(p);
    }
  } finally { await be.stop(); }
});

// The receive-only backend with its synthetic sample source: no SDR is opened, nothing can transmit.
async function startRxOnly(extraToml = '') {
  const port = await freePort();
  const dir = fs.mkdtempSync(path.join(os.tmpdir(), 'm17gw-rxonly-'));
  const cfg = path.join(dir, 'gateway.toml');
  fs.writeFileSync(cfg, `[gateway]\ncallsign = "4X1ABC"\ndata_dir = "${dir}/data"\n[server]\nhost = "127.0.0.1"\nport = ${port}\n[security]\nauth_required = false\n[field]\nstation = "4X1XYZ"\n[radio]\nbackend = "rsp1b"\ntx_enabled = false\n[radio.rsp1b]\nrx_source = "synthetic"\n${extraToml}`);
  const env = { ...process.env, PYTHONPATH: [path.join(GATEWAY, 'vgw'), path.join(REPO, 'station_map'), process.env.PYTHONPATH].filter(Boolean).join(path.delimiter) };
  const proc = spawn(process.env.PYTHON || 'python3', ['-m', 'm17link_vgw', 'run', '--config', cfg, '--static', DIST], { env, stdio: ['ignore', 'pipe', 'pipe'] });
  let out = '';
  proc.stdout.on('data', (d) => { out += d; });
  proc.stderr.on('data', (d) => { out += d; });
  const base = `http://127.0.0.1:${port}`;
  const stop = async () => {
    if (proc.exitCode === null) { proc.kill('SIGTERM'); for (let i = 0; i < 40 && proc.exitCode === null; i++) await sleep(100); if (proc.exitCode === null) proc.kill('SIGKILL'); }
    fs.rmSync(dir, { recursive: true, force: true });
  };
  try {
    await until(async () => { if (proc.exitCode !== null) throw new Error(out); return (await fetch(`${base}/api/v1/health`)).ok; }, 'rx-only backend', 30000);
  } catch (e) { await stop(); throw new Error(`${e.message}\n${out.slice(-2000)}`); }
  return { base, stop };
}

test('online maps: [maps] online = true offers OpenStreetMap and allows its host only; the provider is mocked', async () => {
  const PNG = Buffer.from('iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mNk+M9QDwADhgGAWjR9awAAAABJRU5ErkJggg==', 'base64');
  const be = await startRxOnly('[maps]\nonline = true\n');
  try {
    for (const [status, want] of [[200, 'ok'], [503, 'failed']]) {
      const p = await page();                                 // the gateway's real policy stays in force
      const seen = [];
      await p.route(/^https:\/\//, (route) => { seen.push(route.request()); return route.fulfill({ status, contentType: 'image/png', body: status === 200 ? PNG : '' }); });
      await p.goto(be.base + '/map');
      await p.getByTestId('basemap-select').waitFor();
      await sleep(500);
      assert(seen.length === 0, 'nothing leaves before the operator chooses an online map');
      await p.getByTestId('basemap-select').selectOption('osm');
      await until(async () => await stateOf(p, 'tile-state') === want, `tile state ${want}`, 15000);
      assert(seen.length > 0 && seen.every((r) => /^https:\/\/tile\.openstreetmap\.org\/\d+\/\d+\/\d+\.png$/.test(r.url())), 'only OpenStreetMap tiles');
      const ref = (await seen[0].allHeaders()).referer;
      assert(ref === be.base + '/', `the provider gets the origin as referrer, nothing more: ${ref}`);
      assert((await p.locator('.leaflet-control-attribution').innerText()).includes('OpenStreetMap'), 'attribution');
      const blocked = await p.evaluate(() => new Promise((res) => { const i = new Image(); i.onload = () => res('loaded'); i.onerror = () => res('blocked'); i.src = 'https://other.example.test/1.png'; }));
      assert(blocked === 'blocked', 'another host is refused');
      await close(p);
    }
  } finally { await be.stop(); }
});

test('readiness: gateway, link, data, station heard and transmit permission are five answers', async () => {
  const be = await startRxOnly();
  try {
    for (const lang of ['en', 'he']) {
      const p = await page({ lang });
      await p.goto(be.base + '/');
      await p.getByTestId('readiness').waitFor();
      await until(async () => await stateOf(p, 'ready-data') === 'ok', 'samples arriving', 20000);
      assert(await stateOf(p, 'ready-gateway') === 'ok' && await stateOf(p, 'ready-link') === 'ok', 'gateway and link');
      assert(await stateOf(p, 'ready-tx') === 'off', 'receive-only: no transmit permission');
      await p.screenshot({ path: path.join(process.env.SHOTS || os.tmpdir(), `m17gw-readiness-${lang}.png`), fullPage: true });
      await p.route('**/api/v1/readiness', (r) => r.abort());
      await until(async () => await stateOf(p, 'ready-gateway') === 'unreachable', 'an unreachable gateway is not shown as ready', 25000);
      assert(await p.getByTestId('ready-tx').count() === 0, 'no old answers are shown');
      await close(p);
    }
  } finally { await be.stop(); }
});

test('control center, receive-only backend (synthetic source): says RX only, offers no transmit action', async () => {
  const be = await startRxOnly();
  try {
    for (const lang of ['he', 'en']) {
      for (const viewport of [VIEWPORTS[1], VIEWPORTS[3]]) {
        const p = await page({ lang, ctx: { viewport } });
        await p.goto(be.base + '/');
        await p.getByTestId('field-station').waitFor();
        await until(async () => /Receive only|קליטה בלבד/.test(await p.getByTestId('tx-state').getAttribute('title')), 'status bar says RX only');
        assert(await p.getByTestId('dash-txqueue').count() === 0, 'no TX queue');
        await assertNoOverflow(p, `rx-only ${lang} ${viewport.width} /`);
        await p.goto(be.base + '/messages/4X1XYZ');
        await p.getByTestId('statusbar').waitFor();
        await sleep(600);
        await p.getByTestId('composer-rx-only').waitFor();
        assert(await p.getByTestId('composer-send').count() === 0, 'no sending');
        await assertNoOverflow(p, `rx-only ${lang} ${viewport.width} /messages`);
        await p.goto(be.base + '/voice');
        await p.getByTestId('voice-info').waitFor();
        assert(await p.getByTestId('recorder').count() === 0 && await p.getByTestId('voice-queue').count() === 0, 'no recorder, no outgoing queue');
        await assertNoOverflow(p, `rx-only ${lang} ${viewport.width} /voice`);
        assert(p.errors.length === 0, `page errors: ${p.errors}`);
        await close(p);
      }
    }
  } finally { await be.stop(); }
});

// ---------------------------------------------------------------------------------------------------------------
const only = process.env.ONLY ? new RegExp(process.env.ONLY, 'i') : null;
// SHARD=i/n runs one of n parts that together are the whole suite. Tests on the shared backend keep their order in part 1;
// the others start a backend of their own and are dealt out to the remaining parts
const [part, parts] = (process.env.SHARD ?? '1/1').split('/').map(Number);
let dealt = 0;
const mine = tests.filter((t) => parts === 1 || (/\bBASE\b/.test(t.fn.toString()) ? 1 : 2 + dealt++ % (parts - 1)) === part);
browser = await chromium.launch();
let pass = 0, fail = 0;
const started = Date.now();
for (const t of mine) {
  if (only && !only.test(t.name)) continue;
  const t0 = Date.now();
  try {
    await t.fn();
    pass++;
    console.log(`  PASS  ${t.name} (${Date.now() - t0} ms)`);
  } catch (e) {
    fail++;
    // failure screenshots of every page the test left open (CI uploads gateway/tests/browser/out/)
    fs.mkdirSync(OUT, { recursive: true });
    let i = 0;
    for (const pg of [...openPages]) {
      const f = path.join(OUT, `${t.name.replace(/[^a-z0-9]+/gi, '-').slice(0, 60)}-${i++}.png`);
      await pg.screenshot({ path: f, fullPage: true }).catch(() => {});
      await pg.context().close().catch(() => {});
      console.log(`        screenshot: ${path.relative(process.cwd(), f)}`);
    }
    console.log(`  FAIL  ${t.name} (${Date.now() - t0} ms)\n        ${String(e && e.stack || e).split('\n').slice(0, 3).join('\n        ')}`);
  }
}
await browser.close();
console.log(`\n${pass} passed, ${fail} failed (${((Date.now() - started) / 1000).toFixed(1)} s)`);
process.exit(fail ? 1 : 0);
