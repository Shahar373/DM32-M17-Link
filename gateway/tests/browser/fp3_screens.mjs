// SPDX-License-Identifier: MIT
// Dashboard screenshots for docs/fp3-gateway (desktop and phone, Hebrew and English) from the real app against a SIMULATED gateway.
//   node gateway/tests/browser/fp3_screens.mjs OUTPUT_DIR
import fs from 'node:fs';
import path from 'node:path';
import { require, startBackend, apiCall, sleep } from './lib.mjs';

const { chromium, devices } = require('playwright');
const OUT = process.argv[2];
if (!OUT) throw new Error('give the output directory');
fs.mkdirSync(OUT, { recursive: true });
const PAGES = [['dashboard', '/'], ['map', '/map'], ['messages', '/messages'], ['voice', '/voice'], ['hddata', '/hddata'], ['dataonly', '/data'],
  ['radio', '/radio'], ['stations', '/stations'], ['telegram', '/telegram'], ['diagnostics', '/diagnostics']];
const PHONE = new Set(['dashboard', 'map', 'messages', 'voice', 'hddata']);

const b = await startBackend({ extra: ['--hddata', '4'] });
const browser = await chromium.launch();
const problems = [];
try {
  const sim = (x) => apiCall(b.base, 'POST', '/sim', x);
  await sim({ action: 'text', station: '4X1ABC', text: 'הגעתי לחניון, הכול תקין' });
  await apiCall(b.base, 'POST', '/messages', { station: '4X1ABC', text: 'מעולה, ממתינים ליד הרכב. ETA 10 min?' });
  await sim({ action: 'text', station: '4X5DEF', text: 'Trail junction, signal good' });
  await sim({ action: 'voice', station: '4X1ABC', value: 4 });
  await sim({ action: 'voice', station: '4Z4XYZ', value: 6 });
  for (const kind of ['text', 'telemetry', 'file']) await apiCall(b.base, 'POST', `/hddata/sim/${kind}`);
  await apiCall(b.base, 'POST', '/hddata/text', { text: 'שלום, נפגשים ב-14:30 ליד השער' });
  await sleep(Number(process.env.SEED_SECONDS ?? 25) * 1000);
  const shots = [];
  for (const [name, url] of PAGES) for (const lang of ['he', 'en']) { shots.push([name, url, lang, false]); if (PHONE.has(name)) shots.push([name, url, lang, true]); }
  const one = async ([name, url, lang, phone]) => {
    const ctx = await browser.newContext(phone ? { ...devices['Pixel 7'] } : { viewport: { width: 1440, height: 900 }, deviceScaleFactor: 2 });
    await ctx.addInitScript(() => { if (!localStorage.getItem('m17gw.level')) localStorage.setItem('m17gw.level', 'advanced'); });
    await ctx.addInitScript((l) => { localStorage.setItem('m17gw.lang', l); localStorage.setItem('m17gw.theme', 'dark'); }, lang);
    const p = await ctx.newPage();
    p.on('pageerror', (e) => problems.push(`${url} ${lang}: ${e}`));
    await p.goto(b.base + url);
    await p.getByTestId('statusbar').waitFor();
    await p.waitForTimeout(2000);
    const over = await p.evaluate(() => document.documentElement.scrollWidth - window.innerWidth);
    if (over > 1) problems.push(`${url} ${lang} ${phone ? 'phone' : 'desktop'}: ${over} px sideways`);
    await p.screenshot({ path: path.join(OUT, `${name}-${lang}${phone ? '-phone' : ''}.jpg`), type: 'jpeg', quality: 45 });
    await ctx.close();
  };
  const next = async () => { for (let s = shots.shift(); s; s = shots.shift()) await one(s); };
  await Promise.all([next(), next(), next()]);
} finally { await browser.close(); await b.stop(); }
if (problems.length) { console.error(problems.join('\n')); process.exit(1); }
console.log(`screenshots in ${OUT}`);
