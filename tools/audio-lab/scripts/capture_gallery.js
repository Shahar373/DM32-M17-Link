// SPDX-License-Identifier: MIT
// Captures genuine screenshots of the running audio lab (headless Chromium). The "live loopback" shot uses
// Chromium's built-in FAKE capture device (a synthetic beep), never a real microphone; audio output is muted.
const { chromium } = require('playwright');
const path = require('path');
const [url, outDir, wavPath, badPath] = process.argv.slice(2);
const shots = [];
async function shot(p, name, caption, captionHe, opts = {}) {
  const file = path.join(outDir, name + '.jpg');
  const o = { path: file, type: 'jpeg', quality: 82 };
  if (opts.selector) await (await p.$(opts.selector)).screenshot(o);
  else await p.screenshot({ ...o, fullPage: !!opts.full });
  shots.push({ file: name + '.jpg', caption, captionHe });
}
async function loadDemo(p, id) {
  await p.selectOption('#demo', id);
  const done = p.waitForResponse((r) => r.url().endsWith('/api/analyze'));
  await p.click('#load-demo'); await done;
  await p.waitForSelector('.track canvas.spec'); await p.waitForTimeout(400);
}
(async () => {
  const b = await chromium.launch({ args: ['--mute-audio', '--autoplay-policy=no-user-gesture-required',
    '--use-fake-device-for-media-stream', '--use-fake-ui-for-media-stream'] });
  const ctx = await b.newContext({ viewport: { width: 1440, height: 960 }, deviceScaleFactor: 1 });
  const p = await ctx.newPage();
  await p.goto(url); await p.waitForSelector('#demo option', { state: 'attached' }); await p.waitForTimeout(300);
  await shot(p, '01_main', 'Main screen before loading audio', 'המסך הראשי לפני טעינת שמע');
  // imported recording (a WAV whose file name is Hebrew with spaces)
  const up = p.waitForResponse((r) => r.url().endsWith('/api/analyze'));
  await p.setInputFiles('#file', wavPath); await up; await p.waitForSelector('.track canvas.spec'); await p.waitForTimeout(400);
  await shot(p, '02_imported', 'Imported 44.1 kHz stereo WAV with a Hebrew file name, processed to 3200 and 1600', 'קובץ WAV מיובא (44.1 kHz סטריאו, שם קובץ בעברית) לאחר עיבוד ל-3200 ול-1600', { full: true });
  // playback at the same position on each track
  await p.evaluate(() => { window.audiolab.seek(2.2); window.audiolab.switchTrack('original'); });
  await p.click('#play'); await p.waitForTimeout(700);
  await shot(p, '03_original_playback', 'Playing the original (playhead on all tracks)', 'ניגון המקור (סמן הניגון על כל הרצועות)');
  await p.keyboard.press('Digit3'); await p.waitForTimeout(500);
  await shot(p, '04_codec2_3200', 'Switched to Codec 2 3200 at the same position (key 3)', 'מעבר ל-Codec 2 3200 באותו מקום (מקש 3)');
  await p.keyboard.press('Digit4'); await p.waitForTimeout(500);
  await shot(p, '05_codec2_1600', 'Switched to Codec 2 1600 at the same position (key 4)', 'מעבר ל-Codec 2 1600 באותו מקום (מקש 4)');
  await p.click('#stop');
  await shot(p, '06_comparison_table', 'Original vs 3200 vs 1600: levels, STOI, LSD, timing, latency', 'מקור מול 3200 מול 1600: עוצמות, STOI, LSD, זמנים, השהיה', { selector: '#compare' });
  await loadDemo(p, 'demo_male');
  await shot(p, '07_spectrogram', 'Waveforms and spectrograms: original, 3200, 1600 (synthetic demo voice)', 'צורות גל וספקטרוגרמות: מקור, 3200, 1600 (קול הדגמה סינתטי)', { selector: '#tracks' });
  // noise comparison with the "noisy" preset
  await p.selectOption('#preset', 'noisy'); await p.selectOption('#demo', 'office_10db');
  let r = p.waitForResponse((x) => x.url().endsWith('/api/analyze')); await p.click('#load-demo'); await r;
  await p.waitForSelector('.track canvas.spec'); await p.waitForTimeout(400);
  await shot(p, '08_noise_comparison', 'Office noise at 10 dB SNR with the "noisy input" pre-processing (processed track in purple)', 'רעש משרד ב-SNR 10 dB עם עיבוד „כניסה רועשת” (הרצועה המעובדת בסגול)', { full: true });
  // clipping warning
  await p.selectOption('#preset', 'none');
  await p.evaluate(() => document.querySelectorAll('[data-stage]').forEach((c) => { c.checked = false; }));
  await loadDemo(p, 'clipped');
  await shot(p, '09_clipping_warning', 'Clipping warning: overdriven input (red marks on the waveform)', 'אזהרת קטיעה: כניסה בעומס יתר (סימונים אדומים על צורת הגל)');
  // export
  const ex = p.waitForResponse((x) => x.url().endsWith('/api/export')); await p.click('#export'); await ex; await p.waitForTimeout(300);
  await shot(p, '10_export', 'Export: WAV files and HTML/Markdown/JSON report written to the local results folder', 'ייצוא: קובצי WAV ודוח HTML/Markdown/JSON בתיקיית התוצאות המקומית');
  // error handling: invalid file
  const bad = p.waitForResponse((x) => x.url().endsWith('/api/source/upload')); await p.setInputFiles('#file', badPath); await bad; await p.waitForTimeout(300);
  await shot(p, '11_error_invalid_file', 'Error handling: an MP3 renamed to .wav is refused with a clear message', 'טיפול בשגיאות: קובץ MP3 ששמו שונה ל-‎.wav נדחה עם הודעה ברורה');
  // Hebrew UI
  await p.click('#lang'); await loadDemo(p, 'female'); await p.waitForTimeout(300);
  await shot(p, '12_hebrew_ui', 'Hebrew interface (right-to-left)', 'ממשק בעברית (מימין לשמאל)', { full: true });
  // live loopback with Chromium's fake capture device
  await p.click('[data-tab=monitor]'); await p.check('#mon-headphones'); await p.check('#mon-consent');
  await p.click('#mon-start'); await p.waitForTimeout(3500);
  await shot(p, '13_live_loopback_he', 'Live loopback (Hebrew), fed by Chromium\'s synthetic fake microphone; latency measured on this computer', 'האזנה חוזרת חיה (עברית), מוזנת ממיקרופון מדומה של Chromium; השהיה שנמדדה במחשב הזה');
  await p.click('#mon-stop'); await p.click('#lang'); await p.waitForTimeout(200);
  await shot(p, '14_live_loopback_gate', 'Live loopback (English) after stop: start needs the headphones and consent boxes', 'האזנה חוזרת (אנגלית) לאחר עצירה: ההפעלה דורשת אישור אוזניות והסכמה');
  await p.click('[data-tab=about]'); await p.waitForTimeout(200);
  await shot(p, '15_diagnostics', 'Diagnostics: backends, versions, environment (offline)', 'אבחון: מימושים, גרסאות, סביבה (לא מקוון)');
  console.log(JSON.stringify(shots));
  await b.close();
})().catch((e) => { console.error(e); process.exit(1); });
