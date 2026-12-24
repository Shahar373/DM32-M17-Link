// SPDX-License-Identifier: MIT
// RC2.2: real browser screenshots of the telemetry UI against the SIMULATED gateway (--telemetry-demo: one gateway,
// one field handheld, the deterministic synthetic route). Everything shown is SYNTHETIC / SIMULATION.
//   node gateway/tests/browser/telemetry_screens.mjs   ->  docs/rc2-2/screenshots/*.png and contact-sheet.png
import fs from 'node:fs';
import path from 'node:path';
import { require, startBackend, apiCall, sleep, REPO } from './lib.mjs';

const { chromium, devices } = require('playwright');
const OUT = path.join(REPO, 'docs', 'rc2-2', 'screenshots');
fs.mkdirSync(OUT, { recursive: true });

const SHOTS = [
  { name: 'he-desktop-map', title: 'מפה (עברית, מחשב)', url: '/map?station=N0FIELD&tm=1', ready: 'tm-layers', wait: 3500 },
  { name: 'he-station-details', title: 'פרטי תחנה (עברית)', url: '/stations/N0FIELD', ready: 'telemetry-card' },
  { name: 'he-telemetry-history', title: 'היסטוריית טלמטריה', url: '/stations/N0FIELD/telemetry', ready: 'telemetry-history' },
  { name: 'he-mobile-station', title: 'טלפון (עברית)', url: '/stations/N0FIELD', ready: 'telemetry-card', mobile: true, scroll: true },
];

const be = await startBackend({ extra: ['--telemetry-demo'] });
const browser = await chromium.launch();
try {
  await apiCall(be.base, 'POST', '/telemetry/demo', {});
  for (let i = 0; i < 50 && (await apiCall(be.base, 'GET', '/stations/N0FIELD/telemetry')).reports < 60; i++) await sleep(200);
  for (const s of SHOTS) {
    const ctx = s.mobile ? await browser.newContext({ ...devices['Pixel 7'] })
      : await browser.newContext({ viewport: { width: 1440, height: 900 }, deviceScaleFactor: 2 });
    await ctx.addInitScript(() => { if (!localStorage.getItem('m17gw.level')) localStorage.setItem('m17gw.level', 'advanced'); });
    await ctx.addInitScript(() => { localStorage.setItem('m17gw.lang', 'he'); localStorage.setItem('m17gw.theme', 'dark'); });
    const p = await ctx.newPage();
    await p.goto(be.base + s.url);
    await p.getByTestId(s.ready).waitFor();
    await p.waitForTimeout(s.wait ?? 2000);
    if (s.scroll) { await p.getByTestId(s.ready).evaluate((e) => e.scrollIntoView({ block: 'start' })); await p.evaluate(() => window.scrollBy(0, -70)); await p.waitForTimeout(300); }
    await p.screenshot({ path: path.join(OUT, `${s.name}.png`), fullPage: !!s.full });
    await ctx.close();
    console.log('captured', s.name);
  }
  // contact sheet: the four real screenshots on one page, rendered by the same browser
  const imgs = SHOTS.map((s) => ({ t: s.title, d: fs.readFileSync(path.join(OUT, `${s.name}.png`)).toString('base64') }));
  const html = `<html dir="rtl"><body style="margin:0;background:#0b0f14;color:#e2e8f0;font:14px system-ui">
    <h1 style="font-size:20px;margin:16px">M17Link RC2.2 · טלמטריה · SIMULATION / SYNTHETIC — שער אחד, מכשיר שטח אחד (N0FIELD)</h1>
    <div style="display:grid;grid-template-columns:1fr 1fr 0.45fr;gap:12px;padding:0 16px 16px;align-items:start">
    ${imgs.map((x, i) => `<figure style="margin:0;${i === 3 ? 'grid-column:3;grid-row:1/3' : ''}"><img style="width:100%;border:1px solid #334155" src="data:image/png;base64,${x.d}"><figcaption style="padding:4px 0">${x.t}</figcaption></figure>`).join('')}
    </div></body></html>`;
  const ctx = await browser.newContext({ viewport: { width: 1800, height: 900 }, deviceScaleFactor: 1 });
  const p = await ctx.newPage();
  await p.setContent(html);
  await p.waitForTimeout(500);
  await p.screenshot({ path: path.join(OUT, 'contact-sheet.png'), fullPage: true });
  await ctx.close();
  console.log('captured contact-sheet');
} finally {
  await browser.close();
  await be.stop();
}
