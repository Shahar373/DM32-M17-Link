// SPDX-License-Identifier: MIT
// Phase 22B Audio Test simulator page. Talks only to the local lab server. Never opens the microphone: the
// simulated microphone is synthetic (server side) or a recording the user already loaded in the lab.
"use strict";
const $ = (id) => document.getElementById(id);
const TXT = {
  he: {
    title: "סימולטור בדיקת שמע (שלב 22B)", subtitle: "תפריט ההאזנה העצמית המקומית של המכשיר, בסימולציה על המחשב",
    back_lab: "מעבדת השמע", banner: "סימולציה במחשב. ללא מכשיר, ללא RF, ללא שידור. המיקרופון סינתטי, אלא אם בחרת הקלטה שטענת בעצמך במעבדה.",
    m_mic: "בדיקת מיקרופון", m_orig: "השמעת מקור", m_cmp: "הקלטת השוואה (זיכרון גדול)", m_lev: "רמות שמע",
    m_diag: "אבחון שמע", m_exit: "יציאה", setup: "הגדרות הסימולציה", source: "מיקרופון",
    src_syn: "קול סינתטי דרך שרשרת המיקרופון של המכשיר", src_lab: "ההקלטה האחרונה שנטענה במעבדה (ככניסת הקודק)",
    voice: "קול", male: "גבר (סינתטי)", female: "אישה (סינתטי)", silence: "שקט (היסט DC ורצפת רעש בלבד)",
    level: "עוצמת הדיבור במיקרופון הגולמי", step: "שלב הגבר מיקרופון (0–10, 5 = ברירת מחדל)", chain: "שרשרת המיקרופון",
    pool: "זיכרון הקלטה", pool_none: "אין (זיכרון לא זמין)",
    codec_ok: "זיכרון קודק זמין (בטל כדי לדמות כשל באתחול הקודק)", engine: "מנוע",
    eng_auto: "מודול ה-C של המכשיר אם נבנה, אחרת המודל", eng_py: "מודל Python",
    start: "הפעלה / הפעלה מחדש של המכשיר המדומה", spk: "השמע את ההשמעה ברמקולי המחשב", vol: "עוצמה",
    hint: "השתמש בכפתורי התפריט או ב-OK / חזרה. ההקלטה נעצרת לבד כשהזיכרון מתמלא. דבר אינו נשמר.",
    status: "מצב המנוע", lang: "English",
  },
  en: { lang: "עברית" },
};
const S = { lang: localStorage.getItem("sl-lang") || "en", snap: null, q: Promise.resolve(), pending: 0, sel: 0, lastKind: "3200",
  ctx: null, next: 0, timer: null };
const MENU = ["monitor", "original", "3200", "1600", "levels", "diagnostics", "exit"];   // the radio menu, in order

function applyLang() {
  document.documentElement.lang = S.lang;
  document.documentElement.dir = S.lang === "he" ? "rtl" : "ltr";
  document.querySelectorAll("[data-t]").forEach((el) => {
    if (!el.dataset.en) el.dataset.en = el.textContent;
    const t = TXT[S.lang][el.dataset.t];
    el.textContent = S.lang === "he" && t ? t : el.dataset.en;
  });
  $("lang").textContent = TXT[S.lang].lang;
  $("k-back").textContent = S.lang === "he" ? "חזרה" : "Back";
}

async function post(what, body) {
  const r = await fetch(`/api/selflisten/${what}`, { method: "POST", headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ ...body, lang: S.lang, sel: S.sel }) });
  const j = await r.json();
  if (!r.ok) throw new Error(j.error || r.statusText);
  return j;
}

function show(j) {
  S.snap = j;
  $("err").textContent = "";
  if (j.screen_png) { $("screen").src = j.screen_png; $("screen").classList.remove("hidden"); $("screen-text").classList.add("hidden"); }
  else { $("screen").classList.add("hidden"); $("screen-text").classList.remove("hidden");
    $("screen-text").textContent = `${j.screen}\n(${j.screen_error || "screen renderer unavailable"})`; }
  $("engine").textContent = `${j.engine} · ${j.evidence}`;
  const s = j.status;
  const src = j.source || {};
  $("src-info").textContent = src.type === "synthetic"
    ? `SYNTHETIC: ${src.voice}, ${src.level}, step ${src.step} (${src.gain_db} dB), chain ${src.chain}`
    : `${src.label || ""} ${src.name || ""}`;
  const rows = [["state", s.state], ["error", s.err], ["test", s.kind], ["warnings", s.warnings.join(", ") || "-"],
    ["recorded", `${(s.rec_samples / 8000).toFixed(2)} s / ${(s.cap_samples / 8000).toFixed(2)} s`],
    ["remaining", `${(s.remaining_ms / 1000).toFixed(2)} s`], ["progress", `${s.pos} / ${s.total}`],
    ["peak / rms", `${s.peak_db10 / 10} / ${s.rms_db10 / 10} dBFS`], ["raw peak", `${s.raw_peak_db10 / 10} dBFS`],
    ["take peak / rms", `${s.take_peak_db10 / 10} / ${s.take_rms_db10 / 10} dBFS`],
    ["output peak", `${s.out_peak_db10 / 10} dBFS`],
    ["clipped (codec in / raw / out)", `${s.clip_samples} / ${s.raw_clip_samples} / ${s.out_clip_samples}`],
    ["completed tests", s.cycles], ["pool", `${j.pool} B`],
    ["capacity (ms)", Object.entries(j.capacity_ms).map(([k, v]) => `${k} ${v}`).join(", ")]];
  $("st").replaceChildren(...rows.map(([k, v]) => { const tr = document.createElement("tr");
    const a = document.createElement("td"); a.textContent = k; const b = document.createElement("td");
    b.textContent = String(v); b.className = "mono"; tr.append(a, b); return tr; }));
  document.querySelectorAll("#menu button").forEach((b) => b.classList.toggle("on",
    j.screen === "menu" && MENU[S.sel] === (b.dataset.k || b.dataset.a)));
}

function playPcm(b64) {
  if (!b64 || !$("spk").checked) return;
  const bin = atob(b64); const n = bin.length >> 1; if (!n) return;
  if (!S.ctx) S.ctx = new AudioContext();
  const buf = S.ctx.createBuffer(1, n, 8000); const ch = buf.getChannelData(0); const vol = +$("vol").value;
  for (let i = 0; i < n; i++) { let v = bin.charCodeAt(2 * i) | (bin.charCodeAt(2 * i + 1) << 8); if (v > 32767) v -= 65536; ch[i] = vol * v / 32768; }
  const src = S.ctx.createBufferSource(); src.buffer = buf; src.connect(S.ctx.destination);
  const t = Math.max(S.ctx.currentTime + 0.05, S.next); src.start(t); S.next = t + n / 8000;
}

// every request goes through one queue, so a key press is never lost behind a tick and never overtakes one
function run(fn) {
  S.pending++;
  S.q = S.q.then(async () => {
    try { const j = await fn(); show(j); playPcm(j.pcm_b64); } catch (e) { $("err").textContent = String(e.message || e); }
    finally { S.pending--; }
  });
  return S.q;
}

function tick() {
  const st = S.snap && S.snap.status.state;
  if (S.pending || !st || !["MONITOR", "RECORDING", "PROCESSING", "PLAYING"].includes(st)) return;
  // 5 blocks = 100 ms of audio per 100 ms tick (real time); processing is not real time on a radio either
  run(() => post("tick", { blocks: st === "PROCESSING" ? 10 : 5 }));
}

function action(name, extra = {}) { if (name !== "play") S.sel = 0; return run(() => post("action", { name, ...extra })); }

function menuPick(i) {
  const a = MENU[i];
  if (a === "monitor" || a === "levels" || a === "diagnostics" || a === "exit") return action(a);
  S.lastKind = a; return action("record", { kind: a });
}

function plays() { return (S.snap && S.snap.screen_kw.plays) || []; }

function ok() {
  if (!S.snap) return;
  const st = S.snap.status.state, scr = S.snap.screen;
  if (scr === "menu") return menuPick(S.sel);
  if (st === "MONITOR") return action("record", { kind: S.lastKind });
  if (st === "RECORDING" || st === "PLAYING") return action("stop");
  if (st === "READY") { const p = plays(); if (S.sel < p.length) { S.next = 0; return action("play", { what: p[S.sel] }); }
    return action("record", { kind: S.snap.status.kind }); }
  if (st === "ERROR") return action("record", { kind: S.lastKind });
}

function back() {
  if (!S.snap) return;
  const st = S.snap.status.state;
  if (st === "IDLE" && S.snap.screen === "menu") return action("exit");
  return action(st === "IDLE" || st === "ERROR" ? "exit" : "cancel");
}

function move(d) {
  if (!S.snap) return;
  const n = S.snap.screen === "menu" ? MENU.length : plays().length + 1;
  S.sel = (S.sel + d + n) % n; run(() => post("view", {}));
}

async function start() {
  const source = $("src").value === "lab" ? { type: "lab" }
    : { type: "synthetic", voice: $("voice").value, level: $("level").value, step: +$("step").value, chain: $("chain").value };
  S.sel = 0;
  await run(() => post("configure", { engine: $("eng").value, pool: $("pool").value, codec_ok: $("codec").checked, source }));
}

async function init() {
  applyLang();
  const c = await (await fetch("/api/selflisten/chains")).json();
  for (const ch of c.chains) { const o = document.createElement("option"); o.value = ch.id;
    o.textContent = (ch.production ? "★ " : "") + ch.title; if (ch.id === "existing") o.selected = true; $("chain").append(o); }
  $("lang").onclick = () => { S.lang = S.lang === "he" ? "en" : "he"; localStorage.setItem("sl-lang", S.lang); applyLang();
    if (S.snap) run(() => post("tick", { blocks: 1 })); };
  $("start").onclick = start;
  $("k-ok").onclick = ok; $("k-back").onclick = back; $("k-up").onclick = () => move(-1); $("k-down").onclick = () => move(1);
  document.querySelectorAll("#menu button").forEach((b) => { b.onclick = () => {
    const a = b.dataset.k || b.dataset.a; const i = MENU.indexOf(a); S.sel = Math.max(0, i);
    if (i < 0) { S.lastKind = a; return action("record", { kind: a }); } return menuPick(i); }; });
  $("src").onchange = () => $("syn").classList.toggle("hidden", $("src").value !== "synthetic");
  document.addEventListener("keydown", (e) => { if (e.target.tagName === "INPUT" || e.target.tagName === "SELECT") return;
    if (e.key === "Enter") ok(); else if (e.key === "Escape" || e.key === "Backspace") back();
    else if (e.key === "ArrowUp") move(-1); else if (e.key === "ArrowDown") move(1); });
  S.timer = setInterval(tick, 100);
  await start();
}
init();
