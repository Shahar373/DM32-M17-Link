// SPDX-License-Identifier: MIT
// Browser half of tools/phase16/gallery.py: takes the screenshots with Playwright (Chromium) against apps the Python
// half already started. Usage: node gallery_shots.cjs <config.json>; prints one JSON line {shots:[[file,en,he],...]}.
// Everything shown is SIMULATED (simulated radio and receiver, mock Telegram, synthetic positions).
'use strict';
const fs = require('fs');
const path = require('path');
const { chromium, devices } = require('playwright');

(async () => {
  const cfg = JSON.parse(fs.readFileSync(process.argv[2], 'utf8'));
  const { gw, mp, hm, gwTok, hmTok, out } = cfg;
  const shots = [];
  const br = await chromium.launch();
  const post = (url) => fetch(url, { method: 'POST', body: '{}',
    headers: { Authorization: `Bearer ${hmTok}`, 'Content-Type': 'application/json' } });

  async function ctx(lang, mobile) {
    const opts = mobile ? { ...devices[mobile] } : { viewport: { width: 1440, height: 900 }, deviceScaleFactor: 2 };
    const c = await br.newContext(opts);
    await c.addInitScript(([tok, l]) => {
      localStorage.setItem('m17hs.token', tok); localStorage.setItem('m17hs.remember', '1');
      localStorage.setItem('m17hs.lang', l); localStorage.setItem('m17gw.lang', l); localStorage.setItem('m17map.lang', l);
    }, [hmTok, lang]);
    return c;
  }
  async function shot(page, name, en, he, wait = 2, full = false) {
    await page.waitForTimeout(wait * 1000);
    await page.screenshot({ path: path.join(out, name), fullPage: full });
    shots.push([name, en, he]);
    console.error('shot', name);
  }

  // ---- Home Station, English ----
  let c = await ctx('en');
  let p = await c.newPage();
  await p.goto(hm + '/#/overview');
  await shot(p, '01-home-overview-en.png', 'Home Station dashboard, English (SIMULATED receiver and Telegram)',
    'לוח הבקרה של תחנת הבית, אנגלית (מקלט וטלגרם מדומים)', 4);
  await p.goto(hm + '/#/messages');
  await shot(p, '02-home-message-center-en.png', 'Message center: received messages with forwarding state',
    'מרכז ההודעות: הודעות שהתקבלו ומצב ההעברה שלהן');
  await p.goto(hm + '/#/stations');
  await shot(p, '03-home-station-directory-en.png',
    'Station directory with the location column (fresh / old / no fix) and the Station Map card',
    'ספריית התחנות עם עמודת המיקום (עדכני / ישן / ללא קיבוע) וכרטיס מפת התחנות', 3, true);
  await p.goto(hm + '/#/receiver');
  await shot(p, '04-home-receiver-status-en.png', 'Receiver status (simulated SDR worker)', 'מצב המקלט (עובד SDR מדומה)');
  await post(hm + '/api/v1/sim/disconnect');
  await p.goto(hm + '/#/receiver');
  await shot(p, '05-home-simulated-failure-en.png', 'Simulated failure: the receiver lost its device',
    'תקלה מדומה: המקלט איבד את ההתקן', 6);
  await post(hm + '/api/v1/sim/reconnect');
  await p.goto(hm + '/#/receiver');
  await shot(p, '06-home-recovery-en.png', 'Recovery: the receiver reconnected by itself',
    'התאוששות: המקלט התחבר מחדש בעצמו', 8);
  await p.goto(hm + '/#/stations');
  await p.waitForTimeout(2500);
  const link = p.locator('a', { hasText: 'Open the Station Map' });
  if (await link.count()) {
    const target = await link.first().getAttribute('target');
    let m = p;
    if (target === '_blank') [m] = await Promise.all([c.waitForEvent('page'), link.first().click()]);
    else await Promise.all([p.waitForURL((u) => u.toString().startsWith(mp)), link.first().click()]);
    await m.waitForLoadState();
    await shot(m, '07-navigation-map-from-home-en.png',
      'Navigation: the Station Map opened from the Home Station, with a link back',
      'ניווט: מפת התחנות נפתחה מתחנת הבית, עם קישור חזרה', 5);
  } else console.error('navigation link not found; shot 07 skipped');
  await c.close();

  // ---- Home Station, Hebrew ----
  c = await ctx('he'); p = await c.newPage();
  await p.goto(hm + '/#/overview');
  await shot(p, '08-home-overview-he.png', 'Home Station dashboard, Hebrew (right to left)',
    'לוח הבקרה של תחנת הבית, עברית (מימין לשמאל)', 4);
  await p.goto(hm + '/#/stations');
  await shot(p, '09-home-station-directory-he.png', 'Station directory, Hebrew', 'ספריית התחנות, עברית', 3);
  await c.close();

  // ---- Station Map ----
  for (const [lang, n] of [['en', '10'], ['he', '11']]) {
    c = await ctx(lang); p = await c.newPage();
    await p.goto(`${mp}/?lang=${lang}&home=${encodeURIComponent(hm + '/#/stations')}`);
    await shot(p, `${n}-station-map-${lang}.png`,
      `Station Map, ${lang === 'en' ? 'English' : 'Hebrew'}, simulated stations`,
      `מפת התחנות, ${lang === 'en' ? 'אנגלית' : 'עברית'}, תחנות מדומות`, 6);
    if (lang === 'en') {
      try {
        await p.evaluate(() => { const M = window.__m17map; const ids = [...M.S.views.keys()];
          const mv = ids.find((id) => (M.S.views.get(id).trail || []).length > 1) || ids[0]; M.select(mv, true); });
        await shot(p, '12-location-history-en.png', 'Location history of a selected (simulated) station',
          'היסטוריית המיקום של תחנה נבחרת (מדומה)', 3);
      } catch (e) { console.error('history shot skipped:', e.message); }
    }
    await c.close();
  }

  // ---- Gateway message center ----
  c = await ctx('en'); p = await c.newPage();
  await p.goto(`${gw}/#token=${encodeURIComponent(gwTok)}`);
  await p.waitForTimeout(2000);
  await p.goto(`${gw}/#conversations`);
  await shot(p, '13-gateway-conversations-en.png', 'Gateway message center: conversations (simulated radio)',
    'מרכז ההודעות של השער: שיחות (מכשיר קשר מדומה)', 3);
  await p.goto(`${gw}/#queue`);
  await shot(p, '14-gateway-queue-en.png', "Gateway queue: radio messages wait for the operator's authorization",
    'תור השער: הודעות רדיו ממתינות לאישור המפעיל', 2);
  await c.close();

  // ---- mobile ----
  c = await ctx('he', 'iPhone 13'); p = await c.newPage();
  await p.goto(hm + '/#/overview');
  await shot(p, '15-mobile-home-he.png', 'Mobile (iPhone 13 emulation), Home Station in Hebrew',
    'נייד (הדמיית iPhone 13), תחנת הבית בעברית', 4);
  await c.close();
  c = await ctx('en', 'Pixel 7'); p = await c.newPage();
  await p.goto(`${mp}/?lang=en`);
  await shot(p, '16-mobile-map-en.png', 'Mobile (Pixel 7 emulation), Station Map', 'נייד (הדמיית Pixel 7), מפת התחנות', 5);
  await c.close();
  await br.close();
  console.log(JSON.stringify({ shots }));
})().catch((e) => { console.error(e); process.exit(1); });
