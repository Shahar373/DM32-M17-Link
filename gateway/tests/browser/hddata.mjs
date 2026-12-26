// SPDX-License-Identifier: MIT
// The HD DATA page in a real browser, against the SIMULATED gateway: every kind, the four ways a transfer ends, resume, playback, receive only.
//   PYTHON=... node gateway/tests/browser/hddata.mjs [directory for screenshots]
import assert from 'node:assert/strict';
import fs from 'node:fs';
import path from 'node:path';
import { DIST, apiCall, require, sleep, startBackend } from './lib.mjs';

assert(fs.existsSync(path.join(DIST, 'index.html')), 'build the web application first');
const { chromium } = require('playwright');
const shots = process.argv[2];
const browser = await chromium.launch();
const problems = [];

async function open(b, { lang = 'en', width = 1280, height = 900 } = {}) {
  const ctx = await browser.newContext({ viewport: { width, height }, deviceScaleFactor: 2, serviceWorkers: 'block' });
  await ctx.addInitScript(() => { if (!localStorage.getItem('m17gw.level')) localStorage.setItem('m17gw.level', 'advanced'); });
  await ctx.addInitScript((l) => localStorage.setItem('m17gw.lang', l), lang);
  const p = await ctx.newPage();
  p.on('pageerror', (e) => problems.push(String(e)));
  p.on('console', (m) => { if (m.type() === 'error') problems.push(m.text()); });
  await p.goto(`${b.base}/hddata`);
  await p.getByTestId('hd-stage').waitFor();
  assert.equal(await p.evaluate(() => document.documentElement.dir), lang === 'he' ? 'rtl' : 'ltr');
  assert(await p.evaluate(() => document.documentElement.scrollWidth <= window.innerWidth + 1), `sideways scrolling, ${lang} ${width}`);
  return p;
}
const shot = async (p, name, opt = {}) => { if (shots) { fs.mkdirSync(shots, { recursive: true }); await p.screenshot({ path: path.join(shots, name), type: 'jpeg', quality: opt.fullPage ? 22 : 45, ...opt }); } };
const row = (p, state) => p.locator(`[data-testid="hd-transfer"]:has([data-state="${state}"])`).first();

function wav(seconds) {                                             // 44.1 kHz stereo: the page has to convert it
  const n = 44100 * seconds, b = Buffer.alloc(44 + 4 * n);
  b.write('RIFF', 0); b.writeUInt32LE(36 + 4 * n, 4); b.write('WAVEfmt ', 8); b.writeUInt32LE(16, 16); b.writeUInt16LE(1, 20); b.writeUInt16LE(2, 22);
  b.writeUInt32LE(44100, 24); b.writeUInt32LE(176400, 28); b.writeUInt16LE(4, 32); b.writeUInt16LE(16, 34); b.write('data', 36); b.writeUInt32LE(4 * n, 40);
  for (let i = 0; i < n; i++) { const x = Math.round(8000 * Math.sin(2 * Math.PI * 220 * i / 44100) * Math.sin(2 * Math.PI * 2 * i / 44100)); b.writeInt16LE(x, 44 + 4 * i); b.writeInt16LE(x, 46 + 4 * i); }
  return b;
}

// ---- off ----
let b = await startBackend({});
try {
  const p = await (await browser.newContext()).newPage();
  await p.goto(`${b.base}/hddata`);
  await p.getByTestId('hd-off').waitFor();
  assert.equal(await p.getByTestId('nav-hddata').count(), 0);
} finally { await Promise.all(browser.contexts().map((c) => c.close())); await b.stop(); }

// ---- both directions with the simulated partner ----
b = await startBackend({ extra: ['--hddata', '8'] });
try {
  const p = await open(b);
  await p.getByTestId('nav-hddata').waitFor();
  await p.getByTestId('hd-text').fill('שלום, נפגשים ב-14:30 ליד השער. See you at the gate.');
  await p.getByTestId('hd-send-text').click();
  await row(p, 'DELIVERED').waitFor();
  await p.getByTestId('hd-object').first().getByText('שלום').waitFor();                          // the partner's reply
  const codecs = (await apiCall(b.base, 'GET', '/hddata')).info.voice_codecs;
  let delivered = 1;
  for (const c of ['imbe_4400', 'opus_8000']) {
    if (!codecs[c]) { console.log(`skipped: ${c} is not installed`); continue; }
    await p.getByRole('radio', { name: 'Voice' }).click();
    await p.getByTestId('hd-codec').selectOption(c);
    await p.getByTestId('hd-voice-file').setInputFiles({ name: 'a.wav', mimeType: 'audio/wav', buffer: wav(2) });
    await p.getByTestId('hd-send-voice').click();
    await p.waitForFunction((n) => document.querySelectorAll('[data-testid="hd-transfer"] [data-state="DELIVERED"]').length === n, ++delivered, { timeout: 30000 }).catch((e) => { throw new Error(`${c}: ${e.message}`); });
  }
  for (const k of ['position', 'telemetry', 'file', ...(codecs.imbe_4400 ? ['voice_imbe'] : []), ...(codecs.opus_8000 ? ['voice_opus'] : [])]) {
    const n = await p.getByTestId('hd-object').count();
    await p.getByTestId(`hd-sim-${k}`).click();
    await p.waitForFunction((x) => document.querySelectorAll('[data-testid="hd-object"]').length > x, n, { timeout: 30000 });
  }
  const a = p.getByTestId('hd-play').first();
  if (await a.count()) {
    await a.evaluate((e) => { e.muted = true; return e.play(); });
    await p.waitForFunction(() => { const e = document.querySelector('[data-testid="hd-play"]'); return e.currentTime > .3 && e.duration > 2; });
  }
  const dl = p.waitForEvent('download');
  await p.getByTestId('hd-download').click();
  assert.equal((await dl).suggestedFilename(), 'example-simulation.txt');
  if (shots) await sleep(4000);                                     // the toasts leave
  await shot(p, 'hddata-received-en.jpg');
  await p.getByTestId('hd-map').first().click();
  await p.waitForURL(/\/map\?station=/);
  await p.getByText('N0CALL-2').first().waitFor();

  // the four ways a transfer ends
  const big = { name: 'צילום-שטח.bin', mimeType: 'application/octet-stream', buffer: Buffer.alloc(12000, 7) };
  await p.goto(`${b.base}/hddata`);
  await p.getByTestId('hd-link-refusing').click();
  await p.getByTestId('hd-text').fill('Refused by the partner');
  await p.getByTestId('hd-send-text').click();
  await row(p, 'REJECTED').waitFor();
  await p.getByTestId('hd-link-strong').click();
  await p.getByRole('radio', { name: 'File' }).click();
  await p.getByTestId('hd-file').setInputFiles(big);
  await p.getByTestId('hd-send-file').click();
  await p.waitForFunction(() => { const e = document.querySelector('[data-testid="hd-transfer"] [role="progressbar"]'); return e && +e.ariaValueNow >= 20 && +e.ariaValueNow < 90; }, null, { timeout: 30000, polling: 50 });
  await p.getByTestId('hd-link-off').click();
  await row(p, 'INTERRUPTED').waitFor({ timeout: 40000 });
  await p.getByRole('radio', { name: 'Text' }).click();
  await p.getByTestId('hd-text').fill('Is anybody there?');
  await p.getByTestId('hd-send-text').click();
  await row(p, 'UNKNOWN').waitFor({ timeout: 40000 });
  const words = {};
  for (const s of ['DELIVERED', 'INTERRUPTED', 'REJECTED', 'UNKNOWN']) {
    const r = row(p, s);
    words[s] = [await r.locator('[data-state]').innerText(), await r.getByTestId('hd-meaning').innerText()];
  }
  assert.equal(new Set(Object.values(words).map((x) => x[0])).size, 4);
  console.log(words);
  await p.evaluate(() => window.scrollTo(0, 0));
  await shot(p, 'hddata-states-en.jpg', { fullPage: true });
  const he = await open(b, { lang: 'he' });
  await row(he, 'INTERRUPTED').waitFor();
  await shot(he, 'hddata-states-he.jpg', { fullPage: true });
  const ph = await open(b, { lang: 'he', width: 390, height: 844 });
  await shot(ph, 'hddata-phone-he.jpg');
  await open(b, { width: 390, height: 844 });
  await p.getByTestId('hd-link-strong').click();
  await row(p, 'INTERRUPTED').getByTestId('hd-resume').click();
  await p.locator('[data-testid="hd-transfer"]:has([data-state="DELIVERED"])').filter({ hasText: 'File' }).waitFor({ timeout: 40000 });
  assert.equal(await row(p, 'INTERRUPTED').count(), 0);
} finally { await Promise.all(browser.contexts().map((c) => c.close())); await b.stop(); }

// ---- receive only over the simulated DM32 ----
b = await startBackend({ extra: ['--dm32', '--hddata'] });
try {
  const p = await open(b);
  await p.getByTestId('hd-radio').getByText('Listening').waitFor({ timeout: 20000 });
  assert.equal(await p.getByTestId('hd-compose').count(), 0);
  for (const k of ['text', 'position']) {
    const n = await p.getByTestId('hd-object').count();
    await p.getByTestId(`hd-sim-${k}`).click();
    await p.waitForFunction((x) => document.querySelectorAll('[data-testid="hd-object"]').length > x, n, { timeout: 30000 });
  }
  assert.equal(await p.getByTestId('hd-noreceipt').count(), 2);
  await sleep(4000);                                                // the toasts leave
  await shot(p, 'hddata-receive-only-en.jpg');
  await open(b, { lang: 'he', width: 390, height: 844 });
} finally { await Promise.all(browser.contexts().map((c) => c.close())); await b.stop(); }

await browser.close();
assert.deepEqual(problems, []);
console.log('HD DATA page: ok (SIMULATION)');
