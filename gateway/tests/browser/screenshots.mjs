// SPDX-License-Identifier: MIT
// Regenerates gateway/docs/screenshots/*.png from the REAL running app against the SIMULATED gateway.
//   node gateway/tests/browser/screenshots.mjs              start a sim backend (time scale 5), seed traffic, capture
//   BASE=http://127.0.0.1:8480 node .../screenshots.mjs     use an already running (open, no-auth) sim backend
// Build the app first (gateway/scripts/build_frontend.sh). Everything shown is SIMULATED data.
import fs from 'node:fs';
import path from 'node:path';
import { require, startBackend, apiCall, sleep, GATEWAY } from './lib.mjs';

const { chromium, devices } = require('playwright');
const OUT = path.join(GATEWAY, 'docs', 'screenshots');
const SEED_S = Number(process.env.SEED_SECONDS ?? 100); // > stale_after_s (90 s) so a stale fix is visible

function wav(seconds = 2) {
  const rate = 8000, n = rate * seconds, b = Buffer.alloc(44 + n * 2);
  b.write('RIFF', 0); b.writeUInt32LE(36 + n * 2, 4); b.write('WAVEfmt ', 8); b.writeUInt32LE(16, 16); b.writeUInt16LE(1, 20);
  b.writeUInt16LE(1, 22); b.writeUInt32LE(rate, 24); b.writeUInt32LE(rate * 2, 28); b.writeUInt16LE(2, 32); b.writeUInt16LE(16, 34);
  b.write('data', 36); b.writeUInt32LE(n * 2, 40);
  for (let i = 0; i < n; i++) {
    const env = 0.5 + 0.5 * Math.sin(2 * Math.PI * 3 * i / rate);
    b.writeInt16LE(Math.round(9000 * env * Math.sin(2 * Math.PI * (300 + 200 * Math.sin(i / 900)) * i / rate)), 44 + i * 2);
  }
  return b;
}

async function seed(base) {
  const sim = (b) => apiCall(base, 'POST', '/sim', b);
  const send = (station, text) => apiCall(base, 'POST', '/messages', { station, text });
  await sim({ action: 'gps', station: '4X1QRP', value: 0 }); // gps: 1 = fix, 0 = fix lost
  await sim({ action: 'text', station: '4X1ABC', text: 'הגעתי לחניון, הכול תקין' });
  await send('4X1ABC', 'מעולה, ממתינים ליד הרכב. ETA 10 min?');
  await sim({ action: 'text', station: '4X1ABC', text: 'Yes, about 10 min. מגיע עם דנה' });
  await sim({ action: 'text', station: '4X5DEF', text: 'Trail junction at 433.475 MHz, signal good' });
  await send('4X5DEF', 'Copy. Keep going north / ממשיכים צפונה');
  await sim({ action: 'voice', station: '4X1ABC', value: 4 });
  await sim({ action: 'voice', station: '4Z4XYZ', value: 6 });
  await send('4X9NEW', 'Test call to a station without GPS');
  await sim({ action: 'telegram_fail', value: 2, text: 'maybe_sent' });
  await sim({ action: 'text', station: '4Z4XYZ', text: 'צריך עזרה עם הציוד' });
  await sim({ action: 'telegram_user_text', text: 'שלום מהבסיס, מה המצב?' });
  const fd = new FormData();
  fd.append('station', '4X1ABC');
  fd.append('audio', new Blob([wav(3)], { type: 'audio/wav' }), 'note.wav');
  const r = await fetch(`${base}/api/v1/voice`, { method: 'POST', body: fd });
  if (!r.ok) console.warn('voice upload:', r.status, await r.text());
}

async function shoot(browser, base, { name, url, lang, mobile, prep }) {
  const ctx = mobile
    ? await browser.newContext({ ...devices['Pixel 7'], deviceScaleFactor: 2 })
    : await browser.newContext({ viewport: { width: 1440, height: 900 }, deviceScaleFactor: 2 });
  await ctx.addInitScript(() => { if (!localStorage.getItem('m17gw.level')) localStorage.setItem('m17gw.level', 'advanced'); });
  await ctx.addInitScript((l) => { localStorage.setItem('m17gw.lang', l); localStorage.setItem('m17gw.theme', 'dark'); }, lang);
  const p = await ctx.newPage();
  await p.goto(base + url);
  await p.getByTestId('statusbar').waitFor();
  await p.waitForTimeout(2500);
  if (prep) await prep(p);
  const file = path.join(OUT, `${name}.png`);
  await p.screenshot({ path: file });
  await ctx.close();
  console.log('  ', path.relative(GATEWAY, file));
}

const own = !process.env.BASE;
const be = own ? await startBackend({ timeScale: 5 }) : null;
const base = process.env.BASE || be.base;
try {
  console.log(`backend ${base} (SIMULATION); seeding traffic for ${SEED_S} s`);
  await sleep(3000);
  await seed(base);
  await sleep(SEED_S * 1000);
  // fresh outgoing traffic so the thread screenshots show web-originated messages and their states
  await apiCall(base, 'POST', '/messages', { station: '4X1ABC', text: 'מעולה, ממתינים ליד הרכב. ETA 10 min?' });
  await apiCall(base, 'POST', '/sim', { action: 'text', station: '4X1ABC', text: 'Yes, about 10 min. מגיע עם דנה' });
  await apiCall(base, 'POST', '/messages', { station: '4X1ABC', text: 'Copy. Keep going north / ממשיכים צפונה' });
  await sleep(3000);
  fs.mkdirSync(OUT, { recursive: true });
  const browser = await chromium.launch();
  const selectThread = async (p) => { await p.getByTestId('thread').waitFor(); await p.waitForTimeout(500); };
  const shots = [
    ['dashboard', '/'], ['map', '/map?station=4X1ABC'], ['messages', '/messages/4X1ABC'], ['voice', '/voice'], ['radio', '/radio'],
    ['stations', '/stations'], ['telegram', '/telegram'], ['network', '/network'], ['diagnostics', '/diagnostics'],
    ['settings', '/settings'], ['simulator', '/simulator'],
  ];
  for (const [n, u] of shots) await shoot(browser, base, { name: `desktop-en-${n}`, url: u, lang: 'en', prep: n === 'messages' ? selectThread : undefined });
  for (const [n, u] of [['dashboard', '/'], ['messages', '/messages/4X1ABC'], ['map', '/map?station=4X1ABC']]) {
    await shoot(browser, base, { name: `desktop-he-${n}`, url: u, lang: 'he' });
  }
  for (const lang of ['en', 'he']) {
    for (const [n, u] of [['dashboard', '/'], ['messages', '/messages/4X1ABC'], ['map', '/map']]) {
      await shoot(browser, base, { name: `mobile-${lang}-${n}`, url: u, lang, mobile: true });
    }
  }
  await browser.close();
} finally {
  if (be) await be.stop();
}
