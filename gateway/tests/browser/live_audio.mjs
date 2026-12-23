// SPDX-License-Identifier: MIT
// Live listening, push-to-talk (Chromium's fake microphone), the protocol table, exports, the DM32 + RSP1B card. SIMULATION only.
//   PYTHON=... node gateway/tests/browser/live_audio.mjs
import assert from 'node:assert/strict';
import fs from 'node:fs';
import { apiCall, require, startBackend } from './lib.mjs';

const { chromium } = require('playwright');
const browser = await chromium.launch({ args: ['--use-fake-ui-for-media-stream', '--use-fake-device-for-media-stream', '--autoplay-policy=no-user-gesture-required'] });
const problems = [];
const open = async (b, url, lang = 'en', opt = {}) => {
  const ctx = await browser.newContext({ viewport: { width: 1280, height: 900 }, serviceWorkers: 'block', permissions: ['microphone'], ...opt });
  await ctx.addInitScript((l) => localStorage.setItem('m17gw.lang', l), lang);
  const p = await ctx.newPage();
  p.on('pageerror', (e) => problems.push(String(e)));
  await p.goto(b.base + url);
  return p;
};
const until = (p, id, attr, want) => p.waitForFunction(([i, a, w]) => document.querySelector(`[data-testid="${i}"]`)?.getAttribute(a) === w, [id, attr, want], { timeout: 15000 })
  .catch(async (e) => { throw new Error(`${id} ${attr}=${want}: ${await p.getByTestId(id).innerText()}\n${e.message}`); });

let b = await startBackend({});
try {
  const info = await apiCall(b.base, 'GET', '/audio');
  assert.equal(info.ptt.available, true);
  await apiCall(b.base, 'POST', '/sim', { action: 'traffic', value: 0 });
  const p = await open(b, '/voice');
  await p.getByTestId('listen-toggle').click();
  await until(p, 'listen', 'data-state', 'on');
  await apiCall(b.base, 'POST', '/sim', { action: 'voice', station: '4X1ABC', value: 2 });
  await p.waitForFunction(() => +document.querySelector('[data-testid="listen"]').dataset.units >= 45, null, { timeout: 15000 });
  console.log('ok  a call is heard while it is received');

  await p.getByTestId('ptt-dst').selectOption('4X1ABC');
  await p.getByTestId('ptt-mic').click();
  await until(p, 'ptt', 'data-phase', 'ready');
  const key = p.getByTestId('ptt-key');
  await key.scrollIntoViewIfNeeded();
  await key.hover();
  await p.mouse.down();
  await until(p, 'ptt', 'data-phase', 'air');
  await p.waitForTimeout(1500);
  await p.mouse.up();
  await until(p, 'ptt', 'data-phase', 'ready');
  const sent = (await apiCall(b.base, 'GET', '/voice?direction=out')).items.filter((v) => v.station_id === '4X1ABC');
  assert.equal(sent.length, 1);
  assert(sent[0].duration_s >= 1 && sent[0].duration_s < 4, `${sent[0].duration_s} s`);
  console.log(`ok  push-to-talk: ${sent[0].duration_s} s spoken and sent (simulated)`);
  // the window loses the focus while the key is held: the transmission ends by itself
  await p.waitForTimeout(3500);
  await p.mouse.down();
  await until(p, 'ptt', 'data-phase', 'air');
  await p.evaluate(() => window.dispatchEvent(new Event('blur')));
  await until(p, 'ptt', 'data-phase', 'ready');
  await p.mouse.up();
  await apiCall(b.base, 'POST', '/radio/inhibit?on=true');
  await p.mouse.down();
  await p.getByTestId('ptt-note').getByText('blocked').waitFor();
  await p.mouse.up();
  await apiCall(b.base, 'POST', '/radio/inhibit?on=false');
  console.log('ok  the key lets go by itself, and a refusal is explained');

  await p.goto(`${b.base}/messages`);
  await apiCall(b.base, 'POST', '/sim', { action: 'text', station: '4X1ABC', text: 'ייצוא' });
  const dl = p.waitForEvent('download');
  await p.getByTestId('msg-export-csv').click();
  assert(fs.readFileSync(await (await dl).path(), 'utf8').includes('time_utc'));
  await p.goto(`${b.base}/radio`);
  await p.locator('[data-protocol="hd_live"] [data-dir="tx"][data-state="no"]').waitFor();
  await p.locator('[data-protocol="m17_voice"] [data-dir="tx"][data-state="simulated"]').waitFor();
  await p.goto(`${b.base}/diagnostics`);
  await p.getByTestId('diag-links').waitFor();
  assert((await p.getByTestId('diag-export').getAttribute('href')).endsWith('location=remove'));
  console.log('ok  export, protocol table, diagnostics');
} finally { await Promise.all(browser.contexts().map((c) => c.close())); await b.stop(); }

// a DM32 (simulated): live talking is not offered, and the page says why
b = await startBackend({ extra: ['--dm32', '--hddata', '0'] });
try {
  for (const [lang, opt] of [['en', {}], ['he', { viewport: { width: 390, height: 800 } }]]) {
    const p = await open(b, '/voice', lang, opt);
    await p.getByTestId('ptt-unavailable').waitFor();
    assert.equal(await p.getByTestId('ptt-key').count(), 0);
    for (const u of ['/voice', '/hddata', '/radio', '/messages', '/diagnostics', '/telegram']) {
      await p.goto(b.base + u);
      await p.waitForTimeout(700);
      assert(await p.evaluate(() => document.documentElement.scrollWidth <= window.innerWidth + 1), `sideways scrolling: ${u} ${lang}`);
    }
  }
  console.log('ok  a DM32: no live key, with the reason; no sideways scrolling');
} finally { await browser.close(); await b.stop(); }
assert.deepEqual(problems, []);
