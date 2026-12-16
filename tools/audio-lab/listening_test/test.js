// SPDX-License-Identifier: MIT
// Offline blinded listening test. No network code: the ratings stay in this browser (localStorage) until the
// listener downloads them. The variant names are revealed only on the results screen.
"use strict";
const $ = (id) => document.getElementById(id);
const M = window.LT_MANIFEST;
const NAMES = {
  he: { original: "מקור", "3200": "Codec2 3200", "1600": "Codec2 1600", processed_3200: "מעובד 3200",
    processed_1600: "מעובד 1600" },
  en: { original: "Original", "3200": "Codec2 3200", "1600": "Codec2 1600", processed_3200: "Processed 3200",
    processed_1600: "Processed 1600" },
};
const EN = {
  title: "Blinded listening test (Codec 2)", how: "How to take the test",
  i1: "Use headphones in a quiet room, at a comfortable volume that you keep for the whole test.",
  i2: "Each item has five versions of the same recording, marked A to E in random order. You cannot tell which is which.",
  i3: "Listen to every version (as often as you like) and rate each from 1 (very bad) to 5 (excellent): how clear, natural and pleasant the speech is.",
  i4: "Mark the version you prefer. You can add a note (e.g. hiss, harshness, metallic sound, swallowed syllables).",
  i5: "At the end the table shows the version names. Results are kept only in this browser; download a file to keep them.",
  privacy: "This page sends nothing anywhere. It has no network code. Recordings and ratings stay on your computer.",
  listener: "Listener nickname (optional, kept locally only)", begin: "Start", pref: "Preferred version", note: "Note",
  prev: "Previous", next: "Next", missing: "Rate all five versions before continuing.",
  results: "Results (revealed after rating)", per_item: "Per item", dl_json: "Download results (JSON)",
  dl_csv: "Download results (CSV)", again: "New test (new item order)", clear: "Delete the results from this browser",
  note_small: "One listener's mean score is not an absolute measure. Compare versions against each other, and collect several listeners.",
  item: "Item", of: "of", finish: "Finish", variant: "Version", mean: "Mean score", n: "Ratings", wins: "Preferred",
  scale: ["very bad", "bad", "fair", "good", "excellent"],
};
const HE_SCALE = ["גרוע מאוד", "גרוע", "סביר", "טוב", "מצוין"];
const KEY = "m17-lt-" + (M ? M.items.map((t) => t.clips.map((c) => c.file).join()).join().length + "-" + M.items.length : "x");
let lang = "he";
let S = load();

function load() {
  try { return JSON.parse(localStorage.getItem(KEY)) || fresh(); } catch (e) { return fresh(); }
}
function fresh() {
  const order = M ? M.items.map((_, i) => i) : [];
  for (let i = order.length - 1; i > 0; i--) { const j = Math.floor(Math.random() * (i + 1)); [order[i], order[j]] = [order[j], order[i]]; }
  return { order, pos: 0, answers: {}, listener: "", started: null, finished: null };
}
function save() { localStorage.setItem(KEY, JSON.stringify(S)); }
const tr = (k) => (lang === "en" ? EN[k] : null);

function applyLang() {
  document.documentElement.lang = lang; document.documentElement.dir = lang === "he" ? "rtl" : "ltr";
  document.querySelectorAll("[data-t]").forEach((el) => {
    if (!el.dataset.he) el.dataset.he = el.textContent;
    el.textContent = tr(el.dataset.t) || el.dataset.he;
  });
  $("lang").textContent = lang === "he" ? "English" : "עברית";
  if (!$("trial").classList.contains("hidden")) showTrial();
  if (!$("done").classList.contains("hidden")) showDone();
}

function showTrial() {
  const t = M.items[S.order[S.pos]];
  const a = S.answers[t.id] || (S.answers[t.id] = { ratings: {}, pref: "", note: "" });
  $("trial-title").textContent = `${lang === "en" ? EN.item : "פריט"} ${S.pos + 1}`;
  $("trial-n").textContent = `${S.pos + 1} ${lang === "en" ? EN.of : "מתוך"} ${M.items.length}`;
  const scale = lang === "en" ? EN.scale : HE_SCALE;
  $("clips").replaceChildren(...t.clips.map((c) => {
    const row = document.createElement("div"); row.className = "clip";
    const l = document.createElement("div"); l.className = "letter"; l.textContent = c.letter;
    const au = document.createElement("audio"); au.controls = true; au.preload = "none"; au.src = c.file;
    au.addEventListener("play", () => document.querySelectorAll("audio").forEach((o) => { if (o !== au) o.pause(); }));
    const r = document.createElement("div"); r.className = "rating";
    for (let v = 1; v <= 5; v++) {
      const lab = document.createElement("label"); lab.title = scale[v - 1];
      const inp = document.createElement("input"); inp.type = "radio"; inp.name = "r" + c.letter; inp.value = v;
      inp.checked = a.ratings[c.letter] === v;
      inp.onchange = () => { a.ratings[c.letter] = v; save(); };
      lab.append(inp, document.createTextNode(String(v))); r.append(lab);
    }
    row.append(l, au, r); return row;
  }));
  $("pref").replaceChildren(...["", ...t.clips.map((c) => c.letter)].map((x) => {
    const o = document.createElement("option"); o.value = x; o.textContent = x || "—"; o.selected = a.pref === x; return o; }));
  $("pref").onchange = () => { a.pref = $("pref").value; save(); };
  $("note").value = a.note; $("note").oninput = () => { a.note = $("note").value; save(); };
  $("prev").disabled = S.pos === 0;
  $("next").textContent = S.pos === M.items.length - 1 ? (lang === "en" ? EN.finish : "סיום") : (lang === "en" ? EN.next : "הבא");
  $("missing").classList.add("hidden");
}

function results() {
  const per = {};
  const rows = [];
  for (const t of M.items) {
    const a = S.answers[t.id]; if (!a) continue;
    for (const c of t.clips) {
      const v = c.variant; per[v] = per[v] || { sum: 0, n: 0, wins: 0 };
      const r = a.ratings[c.letter]; if (r) { per[v].sum += r; per[v].n++; }
      if (a.pref === c.letter) per[v].wins++;
      rows.push({ listener: S.listener, item: t.title, item_label: t.label, letter: c.letter, variant: v,
        rating: r || "", preferred: a.pref === c.letter ? 1 : 0, note: a.note || "" });
    }
  }
  return { per, rows };
}

function showDone() {
  const { per } = results(); const names = NAMES[lang];
  const head = [lang === "en" ? EN.variant : "גרסה", lang === "en" ? EN.mean : "ציון ממוצע", lang === "en" ? EN.n : "דירוגים",
    lang === "en" ? EN.wins : "הועדפה"];
  const tb = [head, ...Object.keys(NAMES.en).filter((v) => per[v]).map((v) =>
    [names[v], per[v].n ? (per[v].sum / per[v].n).toFixed(2) : "-", per[v].n, per[v].wins])];
  $("summary").replaceChildren(...tb.map((r, i) => { const trr = document.createElement("tr");
    r.forEach((x, j) => { const c = document.createElement(i ? "td" : "th"); c.textContent = String(x); if (j) c.className = "num"; trr.append(c); });
    return trr; }));
  $("detail").replaceChildren(...M.items.map((t) => { const a = S.answers[t.id] || { ratings: {} };
    const p = document.createElement("p");
    p.textContent = `${t.title} (${t.label}): ` + t.clips.map((c) => `${c.letter}=${names[c.variant]} ${a.ratings[c.letter] || "-"}${a.pref === c.letter ? " ★" : ""}`).join(" · ");
    return p; }));
}

function download(name, text, type) {
  const url = URL.createObjectURL(new Blob([text], { type }));
  const a = document.createElement("a"); a.href = url; a.download = name; document.body.append(a); a.click(); a.remove();
  setTimeout(() => URL.revokeObjectURL(url), 1000);
}

function stamp() { return new Date().toISOString().replace(/[:.]/g, "-").slice(0, 19); }

function init() {
  if (!M) { document.body.textContent = "manifest.js missing: build the test with scripts/make_listening_test.py"; return; }
  $("label").textContent = `${M.label} · backend ${M.backend} · raw level ${M.level}, mic step ${M.step}, loudness-matched to ${M.target_db} dBFS`;
  $("lang").onclick = () => { lang = lang === "he" ? "en" : "he"; applyLang(); };
  $("listener").value = S.listener || "";
  $("begin").onclick = () => { S.listener = $("listener").value.trim(); S.started = S.started || new Date().toISOString(); save();
    $("intro").classList.add("hidden"); $("trial").classList.remove("hidden"); showTrial(); };
  $("prev").onclick = () => { if (S.pos > 0) { S.pos--; save(); showTrial(); } };
  $("next").onclick = () => {
    const t = M.items[S.order[S.pos]]; const a = S.answers[t.id];
    if (!a || t.clips.some((c) => !a.ratings[c.letter])) { $("missing").classList.remove("hidden"); return; }
    if (S.pos < M.items.length - 1) { S.pos++; save(); showTrial(); return; }
    S.finished = new Date().toISOString(); save();
    $("trial").classList.add("hidden"); $("done").classList.remove("hidden"); showDone();
  };
  $("dl-json").onclick = () => download(`listening-results-${stamp()}.json`,
    JSON.stringify({ manifest_label: M.label, backend: M.backend, level: M.level, step: M.step, listener: S.listener,
      started: S.started, finished: S.finished, summary: results().per, rows: results().rows }, null, 1), "application/json");
  $("dl-csv").onclick = () => { const rows = results().rows; const cols = Object.keys(rows[0] || { item: "" });
    const esc = (v) => `"${String(v).replace(/"/g, '""')}"`;
    download(`listening-results-${stamp()}.csv`, "﻿" + [cols.join(","), ...rows.map((r) => cols.map((c) => esc(r[c])).join(","))].join("\n"), "text/csv"); };
  $("again").onclick = () => { S = fresh(); save(); location.reload(); };
  $("clear").onclick = () => { localStorage.removeItem(KEY); S = fresh(); location.reload(); };
  if (S.finished) { $("intro").classList.add("hidden"); $("done").classList.remove("hidden"); showDone(); }
  applyLang();
}
init();
