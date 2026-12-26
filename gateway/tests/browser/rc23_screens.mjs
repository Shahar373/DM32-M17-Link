// SPDX-License-Identifier: MIT
// RC2.3 C3: real browser screenshots of the field-handheld telemetry against the SIMULATED gateway (--rc23-demo), fed
// with the last hour of FIRMWARE-generated packets (rc23_feed.mjs). Everything shown is SIMULATION.
//   node gateway/tests/browser/rc23_screens.mjs   ->  docs/rc2-3/screenshots/c3-*.png and c3-contact-sheet.png
import fs from 'node:fs';
import path from 'node:path';
import { require, startBackend, apiCall, sleep, REPO } from './lib.mjs';
import { feed } from './rc23_feed.mjs';

const { chromium, devices } = require('playwright');
const OUT = path.join(REPO, 'docs', 'rc2-3', 'screenshots');
fs.mkdirSync(OUT, { recursive: true });
const ST = '4X1XYZ';
const SHOTS = [
  { name: 'c3-en-desktop-dashboard', lang: 'en', title: 'Dashboard: field handheld (EN, desktop)', url: '/', ready: 'tm-field-overview' },
  { name: 'c3-he-desktop-station', lang: 'he', title: 'פרטי מכשיר השטח (עברית, מחשב)', url: `/stations/${ST}`, ready: 'telemetry-card' },
  { name: 'c3-he-desktop-map', lang: 'he', title: 'מפה ומסלול (עברית, מחשב)', url: `/map?station=${ST}&tm=1`, ready: 'tm-layers', wait: 3500 },
  { name: 'c3-en-desktop-history', lang: 'en', title: 'Telemetry history (EN, desktop)', url: `/stations/${ST}/telemetry`, ready: 'telemetry-history' },
  { name: 'c3-he-mobile-station', lang: 'he', title: 'טלפון (עברית)', url: `/stations/${ST}`, ready: 'telemetry-card', mobile: true, scroll: true },
  { name: 'c3-en-mobile-dashboard', lang: 'en', title: 'Phone (EN)', url: '/', ready: 'tm-field-overview', mobile: true, scroll: true },
];

const be = await startBackend({ extra: ['--rc23-demo'] });
const browser = await chromium.launch();
try {
  const n = await feed(be.base, { minutes: 60 });
  for (let i = 0; i < 100 && ((await apiCall(be.base, 'GET', '/telemetry/rc23')).counters.frames ?? 0) < n; i++) await sleep(200);
  await apiCall(be.base, 'PATCH', `/stations/${ST}`, { display_name: 'Field team 1' });
  for (const s of SHOTS) {
    const ctx = s.mobile ? await browser.newContext({ ...devices['Pixel 7'] })
      : await browser.newContext({ viewport: { width: 1440, height: 900 }, deviceScaleFactor: 2 });
    await ctx.addInitScript(() => { if (!localStorage.getItem('m17gw.level')) localStorage.setItem('m17gw.level', 'advanced'); });
    await ctx.addInitScript((lang) => { localStorage.setItem('m17gw.lang', lang); localStorage.setItem('m17gw.theme', 'dark'); }, s.lang);
    const p = await ctx.newPage();
    await p.goto(be.base + s.url);
    await p.getByTestId(s.ready).waitFor();
    await p.waitForTimeout(s.wait ?? 2000);
    if (s.scroll) { await p.getByTestId(s.ready).evaluate((e) => e.scrollIntoView({ block: 'start' })); await p.evaluate(() => window.scrollBy(0, -70)); await p.waitForTimeout(300); }
    await p.screenshot({ path: path.join(OUT, `${s.name}.png`) });
    await ctx.close();
    console.log('captured', s.name);
  }
  const imgs = SHOTS.map((s) => ({ t: s.title, m: !!s.mobile, d: fs.readFileSync(path.join(OUT, `${s.name}.png`)).toString('base64') }));
  const desk = imgs.filter((x) => !x.m), mob = imgs.filter((x) => x.m);
  const fig = (x) => `<figure style="margin:0"><img style="width:100%;border:1px solid #334155" src="data:image/png;base64,${x.d}"><figcaption style="padding:4px 0">${x.t}</figcaption></figure>`;
  const html = `<html><body style="margin:0;background:#0b0f14;color:#e2e8f0;font:14px system-ui">
    <h1 style="font-size:20px;margin:16px">M17Link RC2.3 C3 · field telemetry · SIMULATION (firmware-generated packets, last hour of the C2 24 h log) — one gateway 4X1ABC, one field handheld 4X1XYZ</h1>
    <div style="display:grid;grid-template-columns:1fr 1fr 0.3fr 0.3fr;gap:12px;padding:0 16px 16px;align-items:start">
    <div style="grid-column:1/3;display:grid;grid-template-columns:1fr 1fr;gap:12px">${desk.map(fig).join('')}</div>
    ${mob.map(fig).join('')}</div></body></html>`;
  const ctx = await browser.newContext({ viewport: { width: 1800, height: 900 }, deviceScaleFactor: 1 });
  const p = await ctx.newPage();
  await p.setContent(html);
  await p.waitForTimeout(500);
  await p.screenshot({ path: path.join(OUT, 'c3-contact-sheet.png'), fullPage: true });
  await ctx.close();
  console.log('captured c3-contact-sheet');
} finally {
  await browser.close();
  await be.stop();
}
