// SPDX-License-Identifier: MIT
// Live listening, push-to-talk (Chromium's fake microphone), the protocol table, exports, the DM32 + RSP1B card. SIMULATION only.
//   PYTHON=... node gateway/tests/browser/live_audio.mjs
import assert from 'node:assert/strict';
import { execFileSync } from 'node:child_process';
import fs from 'node:fs';
import os from 'node:os';
import path from 'node:path';
import { GATEWAY, apiCall, require, startBackend } from './lib.mjs';

const { chromium } = require('playwright');
const browser = await chromium.launch({ args: ['--use-fake-ui-for-media-stream', '--use-fake-device-for-media-stream', '--autoplay-policy=no-user-gesture-required'] });
const problems = [];
const open = async (b, url, lang = 'en', opt = {}) => {
  const ctx = await browser.newContext({ viewport: { width: 1280, height: 900 }, serviceWorkers: 'block', permissions: ['microphone'], ...opt });
  await ctx.addInitScript(() => { if (!localStorage.getItem('m17gw.level')) localStorage.setItem('m17gw.level', 'advanced'); });
  await ctx.addInitScript((l) => localStorage.setItem('m17gw.lang', l), lang);
  const p = await ctx.newPage();
  p.on('pageerror', (e) => problems.push(String(e)));
  await p.goto(b.base + url);
  return p;
};
const until = (p, id, attr, want) => p.waitForFunction(([i, a, w]) => document.querySelector(`[data-testid="${i}"]`)?.getAttribute(a) === w, [id, attr, want], { timeout: 15000 })
  .catch(async (e) => { throw new Error(`${id} ${attr}=${want}: ${await p.getByTestId(id).innerText()}\n${e.message}`); });
// a press is refused while anything is on the channel: wait for the state the radio page shows to be free
const channelFree = async (p, base) => {
  const busy = async () => (await apiCall(base, 'GET', '/radio')).health.channel_busy;
  for (let i = 0; i < 150 && await busy() !== false; i++) await p.waitForTimeout(100);
  assert.equal(await busy(), false, 'the channel is still busy');
};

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
  // S4-9: opened while the channel is busy, the radio page must show it free again by itself
  const radio = await open(b, '/radio'), chip = radio.locator('[data-cap="channel_occupancy"]');
  await chip.getByText('Busy', { exact: true }).waitFor();
  await chip.getByText('Clear', { exact: true }).waitFor();
  await radio.context().close();
  console.log('ok  the radio page follows the channel from busy to free');
  await p.getByTestId('listen').getByText('Call ended').waitFor();
  await channelFree(p, b.base);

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
  // S4-10: units the radio filled with silence are said to the operator, in both languages (the count is injected here)
  for (const [lang, words, outgoing] of [['en', 'sent silence in place of 3 units', /^Outgoing/], ['he', 'שקט במקום 3 יחידות', /^יוצאות/]]) {
    const q = await open(b, '/', lang);
    await q.route(/\/api\/v1\/voice(\?|$)/, async (route) => {
      const r = await route.fetch(), d = await r.json();
      d.items = d.items.map((v) => (v.direction === 'out' ? { ...v, evidence: { ...v.evidence, filled_units: 3 } } : v));
      await route.fulfill({ response: r, json: d });
    });
    await q.goto(`${b.base}/voice`);
    await q.getByRole('radio', { name: outgoing }).click();
    await q.getByTestId('voice-filled').first().getByText(words).waitFor();
    await q.context().close();
  }
  console.log('ok  filled silence is shown on the recording');
  // the window loses the focus while the key is held: the transmission ends by itself
  await p.waitForTimeout(3500);
  await channelFree(p, b.base);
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
} finally { await Promise.all(browser.contexts().map((c) => c.close())); await b.stop(); }

// HD LIVE and HD DATA both ways through a DM32 (simulated radio; the codec is the test stub, not IMBE)
const tmp = fs.mkdtempSync(path.join(os.tmpdir(), 'm17-stub-'));
process.env.M17LINK_HD_MBE = execFileSync(process.env.PYTHON || 'python3',
  ['-c', 'import sys, pathlib; sys.path.insert(0, sys.argv[1]); from hd_stub import build; print(build(pathlib.Path(sys.argv[2])) or "")', path.join(GATEWAY, 'tests/fixtures'), tmp], { encoding: 'utf8' }).trim();
b = await startBackend({ extra: ['--dm32', '--hdlive', '--hddata', '--hd-tx'] });
try {
  const sim = (action, value) => apiCall(b.base, 'POST', '/radio/dm32/sim', { action, value });
  const p = await open(b, '/voice'), he = await open(b, '/voice', 'he', { viewport: { width: 390, height: 800 } });
  await p.locator('[data-testid="ptt"][data-available="1"]').waitFor({ timeout: 20000 });
  await p.getByTestId('ptt-now').waitFor();                         // the radio is not armed yet, and the page says so before a press
  await he.locator('[data-testid="ptt-now"][data-why="radio_not_armed"]').waitFor();
  assert(/[א-ת]/.test(await he.getByTestId('ptt-now').innerText()));
  if (process.env.SHOTS) await he.screenshot({ path: path.join(process.env.SHOTS, 'hd-live-he.png'), fullPage: true });
  await apiCall(b.base, 'POST', '/radio/arm');
  await p.getByTestId('ptt-now').waitFor({ state: 'detached', timeout: 60000 });
  await p.getByTestId('ptt-dst').selectOption('@ALL');
  await p.getByTestId('ptt-mic').click();
  await until(p, 'ptt', 'data-phase', 'ready');
  await p.getByTestId('ptt-key').scrollIntoViewIfNeeded();
  await p.getByTestId('ptt-key').hover();
  await p.mouse.down();
  await until(p, 'ptt', 'data-phase', 'air');
  await p.waitForTimeout(1500);
  if (process.env.SHOTS) await p.screenshot({ path: path.join(process.env.SHOTS, 'hd-live-ptt-en.png'), fullPage: true });
  await p.mouse.up();
  await until(p, 'ptt', 'data-phase', 'ready');
  let v = [];
  for (let i = 0; i < 60 && !v.some((x) => x.direction === 'in' && x.codec === 'imbe_4400'); i++) { await p.waitForTimeout(250); v = (await apiCall(b.base, 'GET', '/voice')).items; }
  assert(v.some((x) => x.direction === 'out' && x.codec === 'imbe_4400' && x.simulated && x.evidence.radio.state === 'done'), JSON.stringify(v));
  assert(v.some((x) => x.direction === 'in' && x.codec === 'imbe_4400' && x.simulated), 'the partner\'s answer');
  console.log('ok  HD LIVE: spoken in the browser, on the (simulated) air as IMBE, and the answer recorded');

  // HD DATA: the reason while the radio is in the other mode, in both languages; then the transfer ends delivered
  await sim('hd_mode', 'hd_live');
  await p.goto(`${b.base}/hddata`); await he.goto(`${b.base}/hddata`);
  const { id } = await apiCall(b.base, 'POST', '/hddata/text', { text: 'בדיקה' });
  const row = `[data-testid="hd-transfer"][data-id="${id}"]`;
  await p.locator(row).getByText('not in HD DATA mode').waitFor({ timeout: 20000 });
  await he.locator(row).getByText('אינו במצב HD DATA').waitFor({ timeout: 20000 });
  if (process.env.SHOTS) await he.screenshot({ path: path.join(process.env.SHOTS, 'hd-data-refused-he.png'), fullPage: true });
  await sim('hd_mode', 'hd_data');
  await p.locator(`${row} [data-state="DELIVERED"]`).waitFor({ timeout: 40000 });
  for (const q of [p, he]) assert(await q.evaluate(() => document.documentElement.scrollWidth <= window.innerWidth + 1));
  console.log('ok  HD DATA: a refusal in Hebrew and English, then delivery');
} finally { await browser.close(); await b.stop(); fs.rmSync(tmp, { recursive: true, force: true }); }
assert.deepEqual(problems, []);
