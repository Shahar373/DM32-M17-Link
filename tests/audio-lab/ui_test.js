// SPDX-License-Identifier: MIT
// Browser test of the audio lab UI (headless Chromium via Playwright). Never uses a real microphone or speaker:
// getUserMedia is replaced by a rejecting stub, and the page is muted at the audio-context level.
const { chromium } = require('playwright');
const url = process.argv[2];
(async () => {
  const b = await chromium.launch({ args: ['--mute-audio', '--autoplay-policy=no-user-gesture-required'] });
  const p = await b.newPage({ viewport: { width: 1280, height: 900 } });
  const errs = [];
  p.on('pageerror', (e) => errs.push(String(e)));
  p.on('console', (m) => { if (m.type() === 'error') errs.push(m.text()); });
  await p.addInitScript(() => {
    navigator.mediaDevices.getUserMedia = () => Promise.reject(Object.assign(new Error('denied by test'), { name: 'NotAllowedError' }));
  });
  const out = {};
  await p.goto(url);
  await p.waitForSelector('#demo option', { state: 'attached' });
  await p.click('#load-demo');
  await p.waitForSelector('.track canvas.spec', { timeout: 60000 });
  out.tracks = await p.$$eval('.track', (e) => e.map((x) => x.dataset.id));
  // A/B: switching keeps the position
  await p.evaluate(() => { window.audiolab.seek(2.5); window.audiolab.switchTrack('c3200'); });
  out.posAfterSwitch = await p.evaluate(() => window.audiolab.position());
  out.active = await p.evaluate(() => window.audiolab.state.active);
  await p.keyboard.press('Digit3');
  out.activeKey3 = await p.evaluate(() => window.audiolab.state.active);
  out.posAfterKey = await p.evaluate(() => window.audiolab.position());
  // playback starts and can be cancelled
  await p.click('#play'); await p.waitForTimeout(300);
  out.playing = await p.evaluate(() => window.audiolab.state.playing);
  await p.click('#stop');
  out.stopped = !(await p.evaluate(() => window.audiolab.state.playing));
  // microphone permission refused: clear message, nothing recorded
  await p.check('#rec-consent'); await p.click('#rec-start');
  await p.waitForSelector('#toast:not(.hidden)');
  out.micToast = await p.textContent('#toast');
  out.recStartEnabled = await p.isEnabled('#rec-start');
  // monitor needs both confirmations
  await p.click('[data-tab=monitor]');
  out.monDisabled = await p.isDisabled('#mon-start');
  await p.check('#mon-headphones'); await p.check('#mon-consent');
  out.monEnabled = await p.isEnabled('#mon-start');
  // Hebrew UI
  await p.click('[data-tab=analyze]');
  await p.click('#lang');
  out.dir = await p.evaluate(() => document.documentElement.dir);
  out.heTitle = await p.textContent('h1');
  out.errors = errs;
  console.log(JSON.stringify(out));
  await b.close();
})().catch((e) => { console.error(e); process.exit(1); });
