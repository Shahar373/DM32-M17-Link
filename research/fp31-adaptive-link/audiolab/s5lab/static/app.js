// SPDX-License-Identifier: MIT
"use strict";
const $ = id => document.getElementById(id);
const TOKEN = document.querySelector("meta[name=lab-token]").content;
const RATINGS = [
  ["quality", "איכות הקול", ["גרועה", "ירודה", "סבירה", "טובה", "מצוינת"]],
  ["intelligibility", "כמה מהדיבור היה מובן", ["כלום", "מילים בודדות", "רוב הדברים", "כמעט הכול", "הכול"]],
  ["effort", "מאמץ ההקשבה", ["לא מובן גם במאמץ", "מאמץ רב", "מאמץ בינוני", "מאמץ קל", "בלי מאמץ"]]];
const WHAT = "מה נאמר? יש להקליד את המילים ששמעת, גם אם רק חלק מהן";
let S = null, trial = null, playing = null, buffers = new Map();

function el(tag, props = {}, ...kids) {
  const e = Object.assign(document.createElement(tag), props);
  e.append(...kids);
  return e;
}
function say(text, bad = false) {
  $("msg").textContent = text;
  $("msg").className = bad ? "error" : "";
  $("msg").hidden = !text;
}
async function call(path, body, raw) {
  const r = await fetch("/api/" + path, { method: body === undefined ? "GET" : "POST", headers: { "X-Lab-Token": TOKEN }, body: body === undefined ? undefined : raw ? body : JSON.stringify(body) });
  if (!r.ok) throw new Error((await r.json().catch(() => ({}))).error || "המעבדה לא עונה. ייתכן שהחלון השחור נסגר");
  return (r.headers.get("Content-Type") || "").startsWith("application/json") ? r.json() : r.arrayBuffer();
}
const guard = f => async (...a) => { try { say(""); await f(...a); } catch (e) { say(e.message, true); } };

// ---------------------------------------------------------------- sound
let ctx = null;
const audio = () => ctx || (ctx = new AudioContext());
async function buffer(path) {
  if (!buffers.has(path)) {
    if (buffers.size > 12) buffers.clear();
    buffers.set(path, await audio().decodeAudioData(await call(path)));
  }
  return buffers.get(path);
}
function stop() {
  if (playing) { playing.src.onended = null; playing.src.stop(); const p = playing; playing = null; p.done(false); }
}
async function play(path, done = () => {}, from = 0) {
  const b = await buffer(path);
  await audio().resume();
  stop();
  const src = audio().createBufferSource();
  src.buffer = b;
  src.connect(audio().destination);
  src.onended = () => { playing = null; done(true); };
  src.start(0, from);
  playing = { src, done, t0: audio().currentTime - from };
}

// ---------------------------------------------------------------- tabs and state
function show(tab) {
  stop();
  for (const s of document.querySelectorAll("main > section")) s.hidden = s.id !== tab;
  for (const b of document.querySelectorAll("nav button")) b.setAttribute("aria-selected", b.dataset.tab === tab);
  say("");
}
const checked = box => [...box.querySelectorAll("input:checked")].map(i => i.value);
function checks(box, items, on) {
  const old = box.childElementCount ? new Set(checked(box)) : null, had = new Set([...box.querySelectorAll("input")].map(i => i.value));
  box.replaceChildren(...items.map(([v, label, off]) => el("label", {}, el("input", { type: "checkbox", value: v, disabled: !!off, checked: !off && (old && had.has(v) ? old.has(v) : on(v)) }), label)));
}
const codecName = id => id === "original" ? "מקור, בלי קודק" : S.codecs.find(c => c.id === id).name;
async function refresh() {
  S = await call("state");
  const mine = S.clips.some(c => c.origin !== "builtin");
  checks($("p-clips"), S.clips.map(c => [c.id, `${c.name} (${c.seconds} שנ׳)`]), v => { const c = S.clips.find(x => x.id === v); return mine ? c.origin !== "builtin" : c.lang === "he"; });
  checks($("p-codecs"), S.codecs.map(c => [c.id, c.state === "unavailable" ? `${c.name} – לא זמין` : c.name, c.state === "unavailable"]), () => true);
  checks($("p-conds"), Object.entries(S.conditions), v => ["clean", "loss10", "burst"].includes(v));
  $("p-open").replaceChildren(...S.sessions.filter(s => s.state === "open").map(s => el("p", { className: "note" }, `מבחן פתוח מ־${when(s.created)}, ${s.answered} תשובות. `, el("button", { textContent: "המשך", onclick: guard(() => run(s.id)) }))));
  $("x-clip").replaceChildren(...S.clips.map(c => el("option", { value: c.id, textContent: c.name })));
  $("k-folder").textContent = S.folder;
  clipList(); codecTable(); sessionList();
  await estimate();
}
const when = t => new Date(t).toLocaleString("he-IL", { dateStyle: "short", timeStyle: "short" });

// ---------------------------------------------------------------- the blind test
const choice = () => ({ clips: checked($("p-clips")), codecs: checked($("p-codecs")), conditions: checked($("p-conds")), minutes: +$("p-min").value });
async function estimate() {
  $("p-start").disabled = true;
  try {
    const e = await call("pilot/estimate", choice());
    $("p-est").textContent = `${e.trials} השמעות, בערך ${Math.round(e.minutes)} דקות. ${e.words ? `ב־${e.words} מהן תהיה משימת זיהוי מילים.` : "בלי זיהוי מילים: אין קטע עם טקסט שאינו מוכר לך."}${e.minutes > 16 ? " זה ארוך. כדאי להוריד מצב קליטה או קודק." : ""}`;
    $("p-start").disabled = false;
  } catch (e) { $("p-est").textContent = e.message; }
}
async function run(id) {
  trial = { s: await call("pilot/" + id), i: 0 };
  trial.i = trial.s.trials.findIndex(t => !t.done);
  if (trial.i < 0) return end();
  $("setup").hidden = true; $("trial").hidden = false;
  step();
}
function step() {
  const t = trial.s.trials[trial.i], n = trial.s.trials.length;
  trial.plays = 0; trial.ended = false;
  $("t-pos").textContent = `קטע ${trial.i + 1} מתוך ${n}`;
  $("t-bar").value = trial.i / n;
  $("t-practice").hidden = !t.practice;
  $("t-words").hidden = !t.words;
  $("t-form").reset();
  for (const f of $("t-ratings").children) f.hidden = !t.ask.includes(f.dataset.key);
  $("t-words").querySelector("label").textContent = t.prompt ? "מהי המילה החסרה? " + t.prompt : WHAT;
  $("t-play").disabled = false;
  $("t-play").textContent = "השמעה";
  gate(); $("t-play").focus();
}
const isFormal = id => S.sessions.some(s => s.id === id && s.kind === "formal");
function gate() { if (trial) $("t-next").disabled = !(trial.ended && trial.s.trials[trial.i].ask.every(k => $("t-form").elements[k].value)); }
async function send(skip) {
  $("t-next").disabled = true;
  const t = trial.s.trials[trial.i], f = $("t-form").elements, a = { comment: $("t-comment").value, plays: trial.plays, typed: null };
  for (const [k] of RATINGS) a[k] = skip || !t.ask.includes(k) ? null : +f[k].value;
  if (t.words && !skip) a.typed = $("t-typed").value;
  await call("pilot/answer", { session: trial.s.id, trial: t.id, answer: a });
  stop();
  if (++trial.i < trial.s.trials.length) step(); else await end();
}
async function end() {
  stop();
  await call("pilot/finish", { session: trial.s.id });
  const id = trial.s.id, formal = isFormal(id);
  trial = null;
  $("setup").hidden = false; $("trial").hidden = true;
  await refresh();
  if (formal) return say("תודה. החלק הזה הסתיים והתשובות נשמרו.");
  show("results");
  for (const i of $("r-sessions").querySelectorAll("input")) i.checked = i.value === id;
  await results();
}

// ---------------------------------------------------------------- results
function sessionList() {
  const done = S.sessions.filter(s => s.state === "closed" && s.kind !== "formal");
  checks($("r-sessions"), done.map(s => [s.id, `${when(s.created)}${s.listener ? " · " + s.listener : ""}`]), v => v === done.at(-1).id);
  if (!done.length) $("r-table").textContent = "עדיין אין מבחן שהסתיים.";
  if (!done.length) $("r-trials").replaceChildren();
}
function table(head, rows) {
  return el("div", { className: "scroll" }, el("table", {}, el("thead", {}, el("tr", {}, ...head.map(h => el("th", { textContent: h, scope: "col" })))), el("tbody", {}, ...rows.map(r => el("tr", {}, ...r.map(c => c instanceof Node ? el("td", { className: "num" }, c) : el("td", { textContent: c ?? "–" })))))));
}
function bar(v, max) {
  if (v == null) return document.createTextNode("–");
  const i = el("i");
  i.style.width = 100 * v / max + "%";
  return el("span", {}, el("span", { className: "bar" }, i), String(v));
}
async function results() {
  const ids = checked($("r-sessions"));
  if (!ids.length) return $("r-table").replaceChildren(), $("r-trials").replaceChildren();
  const r = await call("results?ids=" + ids.join(","));
  const down = (id, kind) => el("button", { textContent: kind.toUpperCase(), onclick: guard(async () => { const a = el("a", { href: URL.createObjectURL(new Blob([await call(`export/${id}/${kind}`)])), download: `audio-lab-${id}.${kind}` }); a.click(); setTimeout(() => URL.revokeObjectURL(a.href), 5000); }) });
  $("r-table").replaceChildren(
    table(["קודק", "מצב", "תשובות", "איכות", "מובנות", "קלות הקשבה", "מילים נכונות"], r.table.map(t => [codecName(t.codec), S.conditions[t.condition], t.n, bar(t.quality, 5), bar(t.intelligibility, 5), bar(t.effort, 5), t.words ? `${t.correct}${t.review ? ` (+${t.review} שאלות כתיב)` : ""} מתוך ${t.words}` : "–"])),
    el("div", { className: "row" }, "ייצוא:", ...ids.flatMap(i => [down(i, "csv"), down(i, "json")])));
  $("r-trials").replaceChildren(el("details", {}, el("summary", { textContent: "כל ההשמעות לפי הסדר" }), table(["", "קטע", "קודק", "מצב", "אובדן בפועל", "איכות", "מובנות", "קלות", "מה הוקלד", "הערה"], r.trials.map(t => [t.practice ? "אימון" : t.order, t.clip_name, codecName(t.codec), S.conditions[t.condition], t.lost_pct + "%", t.quality, t.intelligibility, t.effort, t.typed, t.comment]))));
}

// ---------------------------------------------------------------- clips
function clipList() {
  $("c-list").replaceChildren(table(["קטע", "אורך", "הטקסט שנאמר, מילה במילה", "הטקסט מוכר לי", ""], S.clips.map(c => {
    const own = c.origin !== "builtin", save = guard(async () => { await call("clips/update", { id: c.id, text: text.value, known: known.checked }); await refresh(); });
    const text = el("input", { type: "text", value: c.text, disabled: !own, ariaLabel: "הטקסט של " + c.name, onchange: save }), known = el("input", { type: "checkbox", checked: c.known, disabled: !own, ariaLabel: "הטקסט של " + c.name + " מוכר לי", onchange: save });
    // the text of a sample is not shown: reading it would spoil the word test
    return [c.name, `${c.seconds} שנ׳`, own ? text : c.text ? "קיים, מוסתר עד אחרי המבחן" : "אין", own ? known : "לא", el("span", {}, el("button", { textContent: "השמעה", onclick: guard(() => play("clip/" + c.id)) }), own ? el("button", { textContent: "מחיקה", onclick: guard(async () => { if (confirm("למחוק את הקטע?")) { await call("clips/delete", { id: c.id }); await refresh(); } }) }) : "")];
  })));
}
async function upload(blob, name, origin) {
  if (!$("c-consent").checked) throw new Error("קודם יש לסמן שהדובר או הדוברת הסכימו");
  const q = new URLSearchParams({ name, origin, consent: 1, known: +$("c-known").checked, cut: +$("c-cut").checked });
  const r = await call("clips?" + q, blob, true);
  await refresh();
  say(r.ids.length > 1 ? `נוספו ${r.ids.length} קטעים. אפשר להקליד לכל אחד את הטקסט שנאמר` : "הקטע נוסף");
}
function wav(chunks, rate) {
  const n = chunks.reduce((a, c) => a + c.length, 0), v = new DataView(new ArrayBuffer(44 + 2 * n)), str = (o, s) => [...s].forEach((c, i) => v.setUint8(o + i, c.charCodeAt(0)));
  str(0, "RIFF"); v.setUint32(4, 36 + 2 * n, true); str(8, "WAVEfmt "); v.setUint32(16, 16, true); v.setUint16(20, 1, true); v.setUint16(22, 1, true);
  v.setUint32(24, rate, true); v.setUint32(28, 2 * rate, true); v.setUint16(32, 2, true); v.setUint16(34, 16, true); str(36, "data"); v.setUint32(40, 2 * n, true);
  let o = 44;
  for (const c of chunks) for (const x of c) { v.setInt16(o, Math.max(-1, Math.min(1, x)) * 32767, true); o += 2; }
  return new Blob([v.buffer]);
}
let rec = null;
async function record() {
  if (rec) {
    const r = rec;
    rec = null;
    clearInterval(r.timer); r.stream.getTracks().forEach(t => t.stop()); r.src.disconnect();
    $("c-rec").textContent = "התחלת הקלטה"; $("c-time").textContent = "";
    return upload(wav(r.chunks, audio().sampleRate), "הקלטה " + new Date().toLocaleTimeString("he-IL"), "mic");
  }
  if (!$("c-consent").checked) throw new Error("קודם יש לסמן שהדובר או הדוברת הסכימו");
  stop();
  await audio().audioWorklet.addModule("/recorder.js");
  let stream;
  try { stream = await navigator.mediaDevices.getUserMedia({ audio: { echoCancellation: false, noiseSuppression: false, autoGainControl: false } }); } catch { throw new Error("הדפדפן לא קיבל גישה למיקרופון"); }
  await audio().resume();
  const src = audio().createMediaStreamSource(stream), tap = new AudioWorkletNode(audio(), "tap", { numberOfOutputs: 0 }), chunks = [], t0 = Date.now();
  tap.port.onmessage = e => { if (rec) chunks.push(e.data); };
  src.connect(tap);
  rec = { stream, src, chunks, timer: setInterval(() => { const s = Math.floor((Date.now() - t0) / 1000); $("c-time").textContent = `${s} שנ׳`; if (s >= 300) $("c-rec").click(); }, 250) };
  $("c-rec").textContent = "עצירה ושמירה";
}

// ---------------------------------------------------------------- open comparison, codecs
async function prepare() {
  $("x-go").disabled = true;
  try {
    const kind = $("x-kind").value, r = await call("compare", { clip: $("x-clip").value, codecs: S.codecs.map(c => c.id), kind, rate: +$("x-rate").value, seed: +$("x-seed").value || 1 });
    await Promise.all(r.map(x => buffer("compared/" + x.id)));
    stop();
    $("x-list").replaceChildren(...r.map(x => {
      const b = el("button", { textContent: x.name, onclick: guard(async () => {
        const from = playing ? Math.min(audio().currentTime - playing.t0, playing.src.buffer.duration) : 0;
        await play("compared/" + x.id, () => { b.classList.remove("on"); $("x-stop").hidden = true; }, from);
        b.classList.add("on"); $("x-stop").hidden = false;
      }) });
      return b;
    }));
    $("x-facts").replaceChildren(table(["גרסה", "מסגרות שאבדו", "רצף ארוך ביותר", "תיקון עוצמה קבוע"], r.map(x => [x.name, `${x.lost} מתוך ${x.frames} (${x.lost_pct}%)`, `${x.longest_ms} מ״ש`, `\u2066${x.gain_db} dB\u2069`])));
  } finally { $("x-go").disabled = false; }
}
function codecTable() {
  const state = { radio: "קוד הרדיו", host: "מימוש תואם במחשב", unavailable: "לא זמין" };
  $("k-table").replaceChildren(table(["קודק", "מצב ברדיו", "זמינות", "מקור", "הסבר"], S.codecs.map(c => [c.name, c.mode, state[c.state], `${c.source} @ ${c.commit}`, c.reason || c.note])));
}

// ---------------------------------------------------------------- wiring
function scale(key, ...kids) { const f = el("fieldset", { className: "scale" }, ...kids); f.dataset.key = key; return f; }
$("t-ratings").append(...RATINGS.map(([k, title, names]) => scale(k, el("legend", { textContent: title }), el("div", {}, ...names.map((n, i) => el("label", {}, el("input", { type: "radio", name: k, value: i + 1 }), el("b", { textContent: i + 1 }), n))))));
for (const b of document.querySelectorAll("nav button")) b.onclick = () => { if (trial && b.dataset.tab !== "pilot") return say("המבחן באמצע. אפשר לסיים אותו, או לבחור בסיום מוקדם", true); show(b.dataset.tab); };
for (const id of ["p-clips", "p-codecs", "p-conds", "p-min"]) $(id).onchange = estimate;
$("p-start").onclick = guard(async () => { $("p-start").disabled = true; say("מכין את ההשמעות..."); try { const r = await call("pilot/new", { ...choice(), listener: $("p-who").value, gear: $("p-gear").value }); say(""); await run(r.id); } finally { $("p-start").disabled = false; } });
$("t-play").onclick = guard(async () => { $("t-play").disabled = true; try { await play(`pilot/${trial.s.id}/${trial.s.trials[trial.i].id}`, full => { if (!trial) return; $("t-play").disabled = trial.s.trials[trial.i].once; if (full) { trial.ended = true; $("t-play").textContent = trial.s.trials[trial.i].once ? "הושמע" : "השמעה חוזרת"; gate(); } }); trial.plays++; } catch (e) { $("t-play").disabled = false; throw e; } });
$("t-form").onchange = gate;
$("t-form").onsubmit = e => { e.preventDefault(); guard(() => send(false))(); };
$("t-typed").onkeydown = e => { if (e.key === "Enter" && !e.shiftKey) { e.preventDefault(); if (!$("t-next").disabled) $("t-form").requestSubmit(); } };
$("t-skip").onclick = guard(() => send(true));
$("t-stop").onclick = guard(async () => { if (confirm(isFormal(trial.s.id) ? "לסיים עכשיו? אי אפשר להמשיך את החלק הזה אחר כך." : "לסיים עכשיו ולחשוף את שמות הקודקים? אי אפשר להמשיך את המבחן אחר כך.")) await end(); });
$("r-sessions").onchange = guard(results);
$("c-file").onchange = guard(async () => { const f = [...$("c-file").files]; try { for (const x of f) await upload(x, x.name.replace(/\.wav$/i, ""), "import"); } finally { $("c-file").value = ""; } });
$("c-rec").onclick = guard(record);
$("c-wipe").onclick = guard(async () => { if (confirm("למחוק את כל ההקלטות, המבחנים והתשובות מהמחשב הזה? אי אפשר לשחזר.")) { await call("wipe", { sure: true }); buffers.clear(); await refresh(); say("נמחק"); } });
$("x-go").onclick = guard(prepare);
$("x-stop").onclick = stop;
$("k-build").onclick = guard(async () => { say("בונה..."); await call("codecs", {}); await refresh(); say(""); });
show("pilot");
guard(async () => { await refresh(); await results(); })();
