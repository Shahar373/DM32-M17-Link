// SPDX-License-Identifier: MIT
// Before / after screenshots of the control center against the SIMULATED gateway (--rc23-demo), fed with
// FIRMWARE-generated packets (docs/rc2-3). Everything shown is SIMULATION: no radio, no RF, mock Telegram.
//   node gateway/tests/browser/control_center_screens.mjs before|after
import fs from 'node:fs';
import path from 'node:path';
import { require, startBackend, apiCall, sleep, REPO, GATEWAY } from './lib.mjs';
import { feed } from './rc23_feed.mjs';

const { chromium } = require('playwright');
const phase = process.argv[2] === 'before' ? 'before' : 'after';
const OUT = path.join(GATEWAY, 'docs', 'screenshots', 'control-center');
fs.mkdirSync(OUT, { recursive: true });
const ST = '4X1XYZ';
const SIZES = { fhd: { width: 1920, height: 1080 }, laptop: { width: 1366, height: 768 }, tablet: { width: 820, height: 1180 },
  mobile: { width: 390, height: 844 } };

const golden = JSON.parse(fs.readFileSync(path.join(REPO, 'docs', 'rc2-3', 'golden', 'c2_golden_packets.json'), 'utf8'));
const browser = await chromium.launch();

async function shot(base, name, { url = '/', lang = 'he', size = 'fhd', wait = 2500, full = false } = {}) {
  const ctx = await browser.newContext({ viewport: SIZES[size], isMobile: size === 'mobile', hasTouch: size === 'mobile' || size === 'tablet' });
  await ctx.addInitScript(() => { if (!localStorage.getItem('m17gw.level')) localStorage.setItem('m17gw.level', 'advanced'); });
  await ctx.addInitScript((l) => { localStorage.setItem('m17gw.lang', l); localStorage.setItem('m17gw.theme', 'dark'); }, lang);
  const p = await ctx.newPage();
  await p.goto(base + url);
  await p.waitForTimeout(wait);
  await p.screenshot({ path: path.join(OUT, `${phase}-${name}.png`), fullPage: full });
  await ctx.close();
  console.log('captured', `${phase}-${name}`);
}

async function frames(be, n) {
  for (let i = 0; i < 100 && ((await apiCall(be.base, 'GET', '/telemetry/rc23')).counters.frames ?? 0) < n; i++) await sleep(200);
}

// populated
let be = await startBackend({ extra: ['--rc23-demo'] });
try {
  await apiCall(be.base, 'POST', '/telemetry/rc23/inject', { frames: [{ src: ST, dst: '4Z5GW', hex: golden.d1[0].hex }, { src: ST, dst: '@ALL', hex: golden.dt1[0].hex }] });
  const n = await feed(be.base, { minutes: 60 });
  await frames(be, n + 2);
  await apiCall(be.base, 'PATCH', `/stations/${ST}`, { display_name: 'צוות שטח 1' });
  await apiCall(be.base, 'POST', '/messages', { station: ST, text: 'שלום, כאן הבית. Battery check 433.475 MHz' });
  await sleep(3000);
  await shot(be.base, 'dashboard-he-1920', {});
  await shot(be.base, 'dashboard-en-1366', { lang: 'en', size: 'laptop' });
  await shot(be.base, 'dashboard-he-tablet', { size: 'tablet' });
  await shot(be.base, 'dashboard-he-mobile', { size: 'mobile' });
  await shot(be.base, 'map-he-1920', { url: `/map?station=${ST}`, wait: 3500 });
  await shot(be.base, 'map-en-mobile', { url: `/map?station=${ST}`, lang: 'en', size: 'mobile', wait: 3500 });
  await shot(be.base, 'telemetry-en-1920', { url: `/stations/${ST}/telemetry`, lang: 'en' });
  await shot(be.base, 'messages-he-1366', { url: `/messages/${ST}`, size: 'laptop' });
  if (phase === 'after') {
    await shot(be.base, 'voice-he-1366', { url: '/voice', size: 'laptop' });
    await shot(be.base, 'diagnostics-he-1920', { url: '/telemetry' });
    await shot(be.base, 'diagnostics-en-mobile', { url: '/telemetry', lang: 'en', size: 'mobile' });
  }
} finally { await be.stop(); }

// only device telemetry (DT1), no position report at all
be = await startBackend({ extra: ['--rc23-demo'] });
try {
  await apiCall(be.base, 'POST', '/telemetry/rc23/inject', { frames: [{ src: ST, dst: '4X1ABC', hex: golden.dt1[0].hex }] });
  await frames(be, 1);
  await shot(be.base, 'dt1-only-he-1366', { size: 'laptop' });
  if (phase === 'after') await shot(be.base, 'dt1-only-en-mobile', { lang: 'en', size: 'mobile' });
} finally { await be.stop(); }

if (phase === 'after') {
  // nothing received yet
  be = await startBackend({ extra: ['--rc23-demo'] });
  try {
    await shot(be.base, 'empty-en-1366', { lang: 'en', size: 'laptop' });
    // the last reports are two hours old
    const now = Date.now() / 1000;
    await apiCall(be.base, 'POST', '/telemetry/rc23/inject', { frames: [
      { src: ST, dst: '4X1ABC', hex: golden.d1[0].hex, rx_time: now - 7260 }, { src: ST, dst: '4X1ABC', hex: golden.dt1[0].hex, rx_time: now - 7200 }] });
    await frames(be, 2);
    await shot(be.base, 'stale-he-1366', { size: 'laptop' });
    // the browser loses the gateway: what is on screen is marked as old
    const ctx = await browser.newContext({ viewport: SIZES.laptop });
    await ctx.addInitScript(() => { if (!localStorage.getItem('m17gw.level')) localStorage.setItem('m17gw.level', 'advanced'); });
    await ctx.addInitScript(() => localStorage.setItem('m17gw.lang', 'he'));
    const p = await ctx.newPage();
    await p.goto(be.base + '/');
    await p.waitForTimeout(2500);
    await be.stop();
    await p.waitForTimeout(6000);
    await p.screenshot({ path: path.join(OUT, `${phase}-offline-he-1366.png`) });
    await ctx.close();
    console.log('captured', `${phase}-offline-he-1366`);
  } finally { await be.stop(); }
}

await browser.close();
