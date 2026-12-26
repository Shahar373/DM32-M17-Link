// SPDX-License-Identifier: MIT
// The owner's demonstration: SHAHAR-1 (A), SHAHARG1 (B), gateway host "oldsdr". SYNTHETIC configuration and simulated
// radios. No serial port is opened and no gateway is contacted: the oldsdr address is typed and never tested.
//   cd gateway/frontend && npx vite build --config src/features/cps/studio/vite.config.ts && cd ../..
//   node tools/apps/owner_demo.mjs [screenshot folder]
import { execFileSync, spawn } from 'node:child_process';
import { mkdirSync, mkdtempSync, rmSync } from 'node:fs';
import { createRequire } from 'node:module';
import { tmpdir } from 'node:os';
import { join, resolve } from 'node:path';
import { strict as assert } from 'node:assert';

const { chromium } = createRequire(import.meta.url)('playwright');
const root = resolve(import.meta.dirname, '../..');
const out = resolve(process.argv[2] ?? join(root, 'docs/fp31/s2/screenshots/owner'));
const data = mkdtempSync(join(tmpdir(), 'm17studio-demo-'));
const env = { ...process.env, PYTHONPATH: [join(root, 'studio'), join(root, 'host/sdk/python')].join(process.platform === 'win32' ? ';' : ':') };
const app = spawn(process.env.PYTHON ?? 'python3', ['-m', 'm17link_studio.manager', '--demo', '--window', 'none', '--data', data], { env });
let errors = '';
app.stderr.on('data', (d) => (errors += d));
const url = await new Promise((ok, fail) => {
  app.stdout.once('data', (d) => ok(String(d).trim()));
  app.once('exit', (c) => fail(new Error(`Studio stopped (${c}): ${errors}`)));
});

const config = execFileSync(process.env.PYTHON ?? 'python3', [join(root, 'tools/apps/owner_demo_data.py')], { env });
mkdirSync(out, { recursive: true });

const browser = await chromium.launch();
try {
  const page = await browser.newPage({ viewport: { width: 1600, height: 900 }, deviceScaleFactor: 1.5 });
  const problems = [], outside = [];
  page.on('pageerror', (e) => problems.push(e.message));
  page.on('request', (r) => { if (!r.url().startsWith('http://127.0.0.1:') && !r.url().startsWith('blob:')) outside.push(r.url()); });
  page.on('dialog', (d) => d.accept());
  const shot = (name) => page.screenshot({ path: join(out, `${name}.png`) });
  const nav = (p) => page.click(`[data-page="${p}"]`);
  const tab = (t) => page.click(`[data-tab="${t}"]`);
  const see = (text) => page.getByText(text, { exact: false }).first().waitFor();
  const button = (name) => page.getByRole('button', { name, exact: true });
  const channel = (name) => page.locator(`[data-channel="${name}"]`);

  // wait for the finished change itself (a new draft version, nothing in flight), never for a word on the page
  const changed = async (action) => {
    await page.locator('[data-cps][data-busy="false"]:not([data-version=""])').waitFor();
    const version = await page.locator('[data-cps]').getAttribute('data-version');
    await action();
    await page.locator(`[data-cps][data-busy="false"]:not([data-version="${version}"]):not([data-version=""])`).waitFor();
  };
  // DEMO_DELAY_MS slows every answer to a change: a step that does not wait for it then fails
  const delay = Number(process.env.DEMO_DELAY_MS ?? 0);
  if (delay) await page.route('**/api/**', async (route) => {
    if (route.request().method() === 'POST') await new Promise((ok) => setTimeout(ok, delay));
    await route.continue();
  });

  await page.goto(url);
  await see('מכשיר A (נייד)');
  await page.getByLabel('מצב מתקדם').check();
  await nav('radios');
  await changed(() => button('קריאה מהמכשיר').click());
  await tab('transfer');
  await page.locator('input[type=file]').setInputFiles({ name: 'owner-demo.m17bak.json', mimeType: 'application/json', buffer: config });
  await see('תצוגה מקדימה: כלום עוד לא השתנה');
  await button('החלת הייבוא').click();
  await tab('channels');
  await channel('M17 Field').waitFor();
  await changed(() => button('שמירת גרסה').click());
  await channel('M17 Field').locator('button').click();
  await page.getByTestId('name-preview').waitFor();
  await shot('01-radio-a-channels');
  await tab('contacts');
  await see('SHAHARG1');
  await shot('02-contacts');
  await tab('zones');
  await see('Field');
  await shot('03-zones');

  await tab('device');
  await button('בדיקה לפני כתיבה').click();
  await see('טביעת התצורה במכשיר');
  await shot('04-differences-before-write');
  await button('אישור וכתיבה').click();
  await see('הכתיבה הושלמה ואומתה');

  await page.click('[data-radio="b"]');
  await tab('transfer');
  await page.getByLabel('להעתיק גם אנשי קשר', { exact: false }).check().catch(() => page.locator('input[type=checkbox]').last().check());
  await button('תצוגה מקדימה').click();
  await see('נוספו');
  await shot('05-copy-a-to-b');
  await button('החלה').click();
  await tab('channels');
  await channel('M17 Field').waitFor();

  await page.click('[data-radio="a"]');
  await channel('Air Listen').locator('input[type=checkbox]').check();
  await button('מחיקה').click();
  await channel('Air Listen').waitFor({ state: 'detached' });
  await tab('backups');
  await page.getByRole('button', { name: 'שחזור לטיוטה' }).first().waitFor();
  await shot('06-saved-versions');
  // the last button is in the saved versions, not the backup of what the radio held before the write
  await page.getByRole('button', { name: 'שחזור לטיוטה' }).last().click();
  await tab('channels');
  await channel('M17 Field').waitFor();

  await nav('gateway');
  await page.getByLabel('כתובת השער').fill('https://oldsdr.example.ts.net');
  await shot('07-gateway-oldsdr-not-contacted');
  await nav('firmware');
  await page.locator('[data-feature="recovery"][data-state]').waitFor();
  await shot('08-firmware');
  await nav('lab');
  await page.locator('[data-feature="rf_lab"][data-state]').waitFor();
  await shot('09-map-and-lab');

  // a 1366x768 laptop, and what Windows scaling leaves of it (browser emulation, not a Windows test)
  for (const [scale, width, height] of [[1, 1366, 650], [1.25, 1093, 520], [1.5, 911, 433]]) {
    const small = await browser.newPage({ viewport: { width, height }, deviceScaleFactor: scale });
    small.on('pageerror', (e) => problems.push(e.message));
    await small.goto(url);
    await small.click('[data-page="channels"]');
    await small.locator('[data-channel="M17 Field"]').waitFor();
    const overflow = await small.evaluate(() => document.documentElement.scrollWidth - window.innerWidth);
    assert.ok(overflow <= 0, `at ${scale * 100}% the page scrolls sideways by ${overflow}px`);
    await small.screenshot({ path: join(out, `10-laptop-${scale * 100}.png`) });
    await small.close();
  }
  assert.deepEqual(outside, [], 'the pages ask nothing outside this computer');
  assert.deepEqual(problems, []);
  console.log('owner demo OK, screenshots in', out);
} finally {
  await browser.close();
  app.kill();
  rmSync(data, { recursive: true, force: true });
}
