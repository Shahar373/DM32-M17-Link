// SPDX-License-Identifier: MIT
// End-to-end demonstration of M17Link Studio on SYNTHETIC radios, with screenshots. No radio, port or network.
//   cd gateway/frontend && npx vite build --config src/features/cps/studio/vite.config.ts && cd ../..
//   node tools/apps/studio_demo.mjs [screenshot folder]
import { spawn } from 'node:child_process';
import { mkdtempSync, rmSync } from 'node:fs';
import { createRequire } from 'node:module';
import { tmpdir } from 'node:os';
import { join, resolve } from 'node:path';
import { strict as assert } from 'node:assert';

const { chromium } = createRequire(import.meta.url)('playwright');
const root = resolve(import.meta.dirname, '../..');
const out = resolve(process.argv[2] ?? join(root, 'docs/fp31/s2/screenshots'));
const data = mkdtempSync(join(tmpdir(), 'm17studio-demo-'));
const env = { ...process.env, PYTHONPATH: [join(root, 'studio'), join(root, 'host/sdk/python')].join(process.platform === 'win32' ? ';' : ':') };
const app = spawn(process.env.PYTHON ?? 'python3', ['-m', 'm17link_studio.manager', '--demo', '--window', 'none', '--data', data], { env });
let errors = '';
app.stderr.on('data', (d) => (errors += d));
const url = await new Promise((ok, fail) => {
  app.stdout.once('data', (d) => ok(String(d).trim()));
  app.once('exit', (c) => fail(new Error(`Studio stopped (${c}): ${errors}`)));
});

const browser = await chromium.launch();
try {
  const page = await browser.newPage({ viewport: { width: 1360, height: 860 }, deviceScaleFactor: 2 });
  const problems = [];
  page.on('pageerror', (e) => problems.push(e.message));
  page.on('dialog', (d) => d.accept());
  const shot = (name) => page.screenshot({ path: join(out, `${name}.png`) });
  const nav = (p) => page.click(`[data-page="${p}"]`);
  const tab = (t) => page.click(`[data-tab="${t}"]`);
  const see = (text) => page.getByText(text, { exact: false }).first().waitFor();
  const button = (name) => page.getByRole('button', { name, exact: true });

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
  assert.equal(new URL(page.url()).hash, '', 'the token leaves the address bar');
  await page.getByLabel('מצב מתקדם').check();
  await see('יציאות טוריות');
  await shot('01-overview');

  await nav('radios');
  await changed(() => button('קריאה מהמכשיר').click());
  await tab('channels');
  await page.locator('[data-channel="M17 Lab"]').waitFor();
  await button('הוספה').click();
  await page.getByLabel('שם').last().fill('Relay 70cm');
  await page.getByLabel('כינוי (במחשב בלבד)').fill('ממסר 70 ס״מ');
  await page.getByLabel('קליטה (MHz)').fill('438.800');
  await page.getByLabel('שידור (MHz)').fill('431.200');
  await button('החלה').last().click();
  await page.locator('[data-channel="Relay 70cm"]').waitFor();
  await page.locator('[data-channel="Local FM"] input[type=checkbox]').check();
  await button('שכפול').click();
  await page.locator('[data-channel="Local FM 2"]').waitFor();
  await button('בטל').click();
  await page.locator('[data-channel="Local FM 2"]').waitFor({ state: 'detached' });
  await page.locator('[data-channel="Relay 70cm"] button').click();
  await shot('02-channel-editor');

  await tab('compare');
  await see('נוספו');
  await shot('03-compare');

  await tab('device');
  await button('בדיקה לפני כתיבה').click();
  await see('טביעת התצורה במכשיר');
  await shot('04-write-preview');
  await button('אישור וכתיבה').click();
  await see('הכתיבה הושלמה ואומתה');
  await shot('05-written-and-read-back');
  await button('שמירת גרסה').click();
  await tab('backups');
  await see('before write').catch(() => {});
  await button('גיבוי עכשיו').click();
  await shot('06-backups');

  await page.click('[data-radio="b"]');
  await tab('transfer');
  await button('תצוגה מקדימה').click();
  await see('נוספו');
  await shot('07-copy-a-to-b');
  await button('החלה').click();
  await tab('channels');
  await page.locator('[data-channel="Relay 70cm"]').waitFor();
  await see('SHAHARG1');

  await tab('transfer');
  const csv = '\ufeffname,rx_hz,tx_hz,mode,power,can\r\nLocal FM,145500000,145500000,FM,High,\r\nתדר חירום 2,433500000,433500000,M17,Low,3\r\n';
  await page.locator('input[type=file]').setInputFiles({ name: 'ערוצים.csv', mimeType: 'text/csv', buffer: Buffer.from(csv) });
  await see('תצוגה מקדימה: כלום עוד לא השתנה');
  await shot('08-csv-import-preview');

  // the stored configuration: a read-only read of synthetic memory, its report, and a preview before the editor
  await nav('radios');
  await tab('device');
  await page.click('[data-action="codeplug-read"]');
  await see('הקריאה הושלמה והגיבוי אומת');
  await page.locator('[data-section="codeplug-report"]').waitFor();
  await page.locator('[data-section="codeplug-report"]').scrollIntoViewIfNeeded();
  await shot('10-stored-configuration');
  await page.click('[data-action="codeplug-preview"]');
  await page.locator('[data-action="codeplug-apply"]').waitFor();
  await page.locator('[data-action="codeplug-apply"]').scrollIntoViewIfNeeded();
  await shot('11-load-preview');
  await page.click('[data-action="codeplug-apply"]');
  await page.locator('[data-action="codeplug-apply"]').waitFor({ state: 'detached' });
  await tab('channels');
  await page.locator('[data-channel="M17 Home"]').waitFor();

  await nav('gateway');
  await page.getByLabel('כתובת השער').fill('http://127.0.0.1:1');
  await button('שמירה ובדיקה').click();
  await see('השער לא עונה');
  await nav('firmware');
  await page.locator('[data-feature="firmware_update"][data-state]').waitFor();

  await page.setViewportSize({ width: 390, height: 844 });
  await nav('channels');
  await page.locator('[data-channel="M17 Lab"]').waitFor();
  const overflow = await page.evaluate(() => document.documentElement.scrollWidth - window.innerWidth);
  assert.ok(overflow <= 0, `the phone layout scrolls sideways by ${overflow}px`);
  await shot('09-phone-channels');
  await nav('radios');
  await page.click('[data-radio="b"]');
  await tab('device');
  await page.locator('[data-section="codeplug-report"]').waitFor();
  assert.ok(await page.evaluate(() => document.documentElement.scrollWidth - window.innerWidth) <= 0, 'the read report scrolls sideways');
  assert.deepEqual(problems, []);
  console.log('demo OK, screenshots in', out);
} finally {
  await browser.close();
  app.kill();
  rmSync(data, { recursive: true, force: true });
}
