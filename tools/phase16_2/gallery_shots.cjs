// SPDX-License-Identifier: MIT
// Browser half of tools/phase16_2/gallery.py (Playwright, Chromium). Usage: node gallery_shots.cjs <config.json>.
// Prints one JSON line {shots:[[file,en,he],...]}. Everything shown is SIMULATED.
'use strict';
const fs = require('fs');
const path = require('path');
const { chromium, devices } = require('playwright');

(async () => {
  const cfg = JSON.parse(fs.readFileSync(process.argv[2], 'utf8'));
  const { gw, mp, hm, gwTok, hmTok, out, n0 } = cfg;
  let n = n0;
  const shots = [];
  const br = await chromium.launch();
  const post = (url) => fetch(url, { method: 'POST', body: '{}',
    headers: { Authorization: `Bearer ${hmTok}`, 'Content-Type': 'application/json' } });

  async function ctx(lang, mobile) {
    const opts = mobile ? { ...devices[mobile] } : { viewport: { width: 1440, height: 900 }, deviceScaleFactor: 2 };
    const c = await br.newContext(opts);
    await c.addInitScript(([l]) => {
      localStorage.setItem('m17hs.lang', l); localStorage.setItem('m17gw.lang', l); localStorage.setItem('m17map.lang', l);
    }, [lang]);
    return c;
  }
  async function shot(page, slug, en, he, wait = 2, full = false) {
    await page.waitForTimeout(wait * 1000);
    const name = `${String(n++).padStart(2, '0')}-${slug}.png`;
    await page.screenshot({ path: path.join(out, name), fullPage: full });
    shots.push([name, en, he]);
    console.error('shot', name);
  }

  // ---- Home Station: the Studio hand-off (#token= fragment, Phase 16.2 K11), English ----
  let c = await ctx('en');
  let p = await c.newPage();
  await p.goto(`${hm}/#token=${encodeURIComponent(hmTok)}`);
  await p.waitForTimeout(2500);
  const addr = p.url();
  await shot(p, 'home-overview-en', `Home Station opened from Studio: signed in by the link, token removed from the address bar (${addr.includes('token=') ? 'NOT removed' : 'removed'})`,
    'תחנת הבית נפתחה מ-Studio: כניסה דרך הקישור, הטוקן הוסר משורת הכתובת', 3);
  await p.goto(hm + '/#/messages');
  await shot(p, 'home-messages-en', 'Home Station message center (simulated receiver)', 'מרכז ההודעות של תחנת הבית (מקלט מדומה)');
  await p.goto(hm + '/#/conversations');
  await shot(p, 'home-conversations-en', 'Conversations (the query made 3.6x faster in 16.2H)', 'שיחות (השאילתה הואצה פי 3.6 בשלב 16.2H)');
  await p.goto(hm + '/#/stations');
  await shot(p, 'home-stations-en', 'Station directory with locations and the Station Map card', 'ספריית התחנות עם מיקומים וכרטיס מפת התחנות', 3);
  await post(hm + '/api/v1/sim/disconnect');
  await p.goto(hm + '/#/receiver');
  await shot(p, 'home-receiver-failure-en', 'Simulated failure: the receiver lost its device', 'תקלה מדומה: המקלט איבד את ההתקן', 6);
  await post(hm + '/api/v1/sim/reconnect');
  await p.goto(hm + '/#/receiver');
  await shot(p, 'home-receiver-recovered-en', 'Recovery: the receiver reconnected by itself', 'התאוששות: המקלט התחבר מחדש בעצמו', 8);
  await c.close();

  c = await ctx('he'); p = await c.newPage();
  await p.goto(`${hm}/#token=${encodeURIComponent(hmTok)}`);
  await p.waitForTimeout(2500);
  await p.goto(hm + '/#/overview');
  await shot(p, 'home-overview-he', 'Home Station dashboard, Hebrew (right to left)', 'לוח הבקרה של תחנת הבית, עברית (מימין לשמאל)', 3);
  await p.goto(hm + '/#/messages');
  await shot(p, 'home-messages-he', 'Message center, Hebrew', 'מרכז ההודעות, עברית');
  await c.close();

  // ---- Station Map ----
  for (const lang of ['en', 'he']) {
    c = await ctx(lang); p = await c.newPage();
    await p.goto(`${mp}/?lang=${lang}&home=${encodeURIComponent(hm + '/#/stations')}`);
    await shot(p, `map-live-${lang}`, `Station Map, ${lang === 'en' ? 'English' : 'Hebrew'}: SIMULATION label, one marker per station`,
      `מפת התחנות, ${lang === 'en' ? 'אנגלית' : 'עברית'}: תווית הדמיה, סמן אחד לכל תחנה`, 6);
    if (lang === 'en') {
      try {
        await p.evaluate(() => { const M = window.__m17map; const ids = [...M.S.views.keys()];
          const mv = ids.find((id) => (M.S.views.get(id).trail || []).length > 1) || ids[0]; M.select(mv, true); });
        await shot(p, 'map-station-detail-en', 'A selected station: details and location history', 'תחנה נבחרת: פרטים והיסטוריית מיקום', 3);
      } catch (e) { console.error('detail shot skipped:', e.message); }
      await p.click('#btn-settings');
      await p.waitForTimeout(1500);
      const arch = p.locator('#s-archive');
      await arch.scrollIntoViewIfNeeded();
      await shot(p, 'map-settings-archive-en', 'Settings: archived stations with Restore (K18: favorites are never archived)',
        'הגדרות: תחנות בארכיון עם שחזור (K18: מועדפים לעולם לא עוברים לארכיון)', 1);
      const btn = p.locator('[data-restore]').first();
      if (await btn.count()) {
        await btn.click();
        await shot(p, 'map-archive-restored-en', 'After Restore: the station is back on the map', 'אחרי שחזור: התחנה חזרה למפה', 2);
      }
      await p.keyboard.press('Escape');
      await p.goto(`${mp}/?lang=en`);
      await p.waitForTimeout(3000);
      await p.click('#btn-replay').catch(() => {});
      await shot(p, 'map-replay-en', 'Replay of the stored history', 'הפעלה חוזרת של ההיסטוריה השמורה', 3);
    }
    await c.close();
  }

  // ---- Gateway ----
  c = await ctx('en'); p = await c.newPage();
  await p.goto(`${gw}/#token=${encodeURIComponent(gwTok)}`);
  await p.waitForTimeout(2000);
  await p.goto(`${gw}/#conversations`);
  await shot(p, 'gateway-conversations-en', 'Gateway message center (simulated radio)', 'מרכז ההודעות של השער (מכשיר קשר מדומה)', 3);
  await p.goto(`${gw}/#queue`);
  await shot(p, 'gateway-queue-en', "Gateway queue: messages wait for the operator's authorization (never automatic)",
    'תור השער: הודעות ממתינות לאישור המפעיל (לעולם לא אוטומטי)', 2);
  await c.close();

  // ---- mobile ----
  c = await ctx('he', 'iPhone 13'); p = await c.newPage();
  await p.goto(`${hm}/#token=${encodeURIComponent(hmTok)}`);
  await p.waitForTimeout(2500);
  await p.goto(hm + '/#/overview');
  await shot(p, 'mobile-home-he', 'Mobile (iPhone 13 emulation), Home Station in Hebrew', 'נייד (הדמיית iPhone 13), תחנת הבית בעברית', 3);
  await c.close();
  c = await ctx('en', 'Pixel 7'); p = await c.newPage();
  await p.goto(`${mp}/?lang=en`);
  await shot(p, 'mobile-map-en', 'Mobile (Pixel 7 emulation), Station Map', 'נייד (הדמיית Pixel 7), מפת התחנות', 5);
  await c.close();
  await br.close();
  console.log(JSON.stringify({ shots }));
})().catch((e) => { console.error(e); process.exit(1); });
