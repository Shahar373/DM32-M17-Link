// SPDX-License-Identifier: MIT
// Screenshots of the lab page (SYNTHETIC data) from tools/station_map/lab_preview.py, and checks that fail loudly:
// Hebrew RTL, no page errors, no horizontal overflow on a phone, no request leaving 127.0.0.1.
//   BASE=http://127.0.0.1:8499 OUT=<dir> node tools/station_map/lab_screens.mjs
import { createRequire } from 'node:module';
const { chromium } = createRequire(import.meta.url)('playwright');

const BASE = process.env.BASE ?? 'http://127.0.0.1:8499';
const OUT = process.env.OUT ?? '.';
const problems = [];
const browser = await chromium.launch();

async function run(name, viewport, steps) {
  const page = await browser.newPage({ viewport, deviceScaleFactor: 2 });
  page.on('pageerror', (e) => problems.push(`${name}: ${e.message}`));
  page.on('console', (m) => { if (m.type() === 'error') problems.push(`${name}: console ${m.text()}`); });
  page.on('request', (r) => { if (!r.url().startsWith(BASE) && !r.url().startsWith('data:')) problems.push(`${name}: left the machine: ${r.url()}`); });
  await page.goto(BASE, { waitUntil: 'networkidle' });
  await steps(page);
  const overflow = await page.evaluate(() => document.querySelector('[data-testid=lab]').scrollWidth - window.innerWidth);
  if (overflow > 1) problems.push(`${name}: ${overflow}px horizontal overflow`);
  const dir = await page.getAttribute('[data-testid=lab]', 'dir');
  if (dir !== 'rtl') problems.push(`${name}: not RTL`);
  await page.close();
}

const MAP = process.env.MAP_LABEL ?? 'real';        // which background is installed: real | synthetic
const shot = async (page, file) => { await page.waitForTimeout(600); await page.screenshot({ path: `${OUT}/${file}.png`, fullPage: true }); };
const tab = (page, n) => page.getByRole('tab').nth(n).click();

await run('desktop', { width: 1100, height: 900 }, async (page) => {
  await page.getByRole('button', { name: 'ניסוי סינתטי: IMBE 4400' }).click();
  await page.getByRole('button', { name: 'ניסוי סינתטי: מדיניות היפותטית' }).click();
  await page.waitForSelector('.m17-pin[data-station=A]', { state: 'attached' });
  await page.waitForSelector('.leaflet-tile-loaded');
  await page.getByTestId('packages').locator('summary').click();
  await page.getByRole('button', { name: 'בדיקת תקינות החבילה' }).first().click();
  await page.waitForSelector('[data-testid=package-check]');
  const tiles = await page.evaluate(() => [...document.querySelectorAll('img.leaflet-tile')].filter((i) => i.naturalWidth === 256).length);
  if (!tiles) problems.push('desktop: no tile background was drawn');
  await shot(page, `1-map-${MAP}-tiles`);
  await page.getByTestId('packages').locator('summary').click();
  await page.getByTestId('metric-select').selectOption('rssi');
  await page.getByRole('button', { name: 'B אל A', exact: true }).click();
  await shot(page, '2-map-rssi-b-to-a');
  await page.getByRole('button', { name: 'ייצוא CSV' }).click();
  await page.waitForSelector('[data-testid=export-dialog] ul');
  await shot(page, '3-export');
  await page.getByRole('button', { name: 'ביטול' }).click();
  await tab(page, 1);
  await page.waitForSelector('[data-testid=graph-frame_loss] svg');
  const box = await page.locator('[data-testid=graph-frame_loss] svg').boundingBox();
  await page.mouse.move(box.x + box.width * 0.55, box.y + box.height / 2);
  await shot(page, '4-graphs');
  await tab(page, 2);
  await page.waitForSelector('[data-testid=events] li');
  await page.screenshot({ path: `${OUT}/5-events.png` });
  await tab(page, 3);
  for (const box2 of await page.locator('[data-testid=compare] input[type=checkbox]').all()) await box2.check();
  await page.waitForSelector('[data-testid=ranges] table');
  await shot(page, '6-compare-ranges');
  await tab(page, 4);
  await page.waitForSelector('[data-testid=report] table');
  await shot(page, '7-report');
  const rep = await browser.newPage({ viewport: { width: 900, height: 900 }, deviceScaleFactor: 2 });
  const html = await (await page.request.get(`${BASE}/api/v1/lab/experiments/synthetic-fixed-1/report.html`)).text();
  await rep.setContent(html);
  await rep.screenshot({ path: `${OUT}/8-report-print.png`, fullPage: true });
  await rep.close();
  await tab(page, 5);
  // S5's results are optional: with none installed the tab says so, and the run goes on
  await page.waitForSelector('[data-testid=research], [data-testid=research-none]');
  const none = page.getByTestId('research-none');
  if (await none.count() && !/[א-ת]/.test(await none.innerText())) problems.push('research: no Hebrew unavailable text');
  await shot(page, '9-research');
  await tab(page, 6);
  await page.waitForSelector('canvas');
  await shot(page, '10-sdr');
});

await run('phone', { width: 390, height: 844 }, async (page) => {
  await page.getByTestId('experiment-select').selectOption({ index: 0 });
  await page.waitForSelector('.m17-pin[data-station=A]', { state: 'attached' });
  const slider = page.locator('input[type=range]');
  const [min, max] = [Number(await slider.getAttribute('min')), Number(await slider.getAttribute('max'))];
  await slider.fill(String(Math.floor(min + (max - min) * 0.4)));       // replay: an earlier moment
  await page.waitForSelector('.leaflet-tile-loaded');
  await shot(page, `11-phone-${MAP}-tiles`);
});

await browser.close();
console.log(problems.length ? problems.join('\n') : 'all checks passed');
process.exit(problems.length ? 1 : 0);
