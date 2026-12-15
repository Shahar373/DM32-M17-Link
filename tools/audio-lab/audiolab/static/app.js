// SPDX-License-Identifier: MIT
// M17Link audio lab UI. Talks only to the local server it was loaded from. No external resources.
"use strict";
(() => {
const $ = (id) => document.getElementById(id);
const S = {
  lang: localStorage.getItem("audiolab.lang") || "en", status: null, sid: null, report: null,
  tracks: [], buffers: {}, active: null, ctx: null, gain: null, src: null, playing: false,
  startedAt: 0, offset: 0, duration: 0, raf: 0, rec: null, mon: null,
};
const ORDER = ["source", "original", "processed", "c3200", "c1600"];
const COLORS = {source:"#90a4ae", original:"#4fc3f7", processed:"#ba68c8", c3200:"#81c784", c1600:"#ffb74d"};
const t = (k) => (window.I18N[S.lang] && window.I18N[S.lang][k]) || window.I18N.en[k] || k;

// ------------------------------------------------------------------ i18n
function applyLang() {
  document.documentElement.lang = S.lang;
  document.documentElement.dir = S.lang === "he" ? "rtl" : "ltr";
  document.querySelectorAll("[data-i18n]").forEach((el) => { el.textContent = t(el.dataset.i18n); });
  $("lang").textContent = S.lang === "he" ? "English" : "עברית";
  fillPresets(); fillDemos(); if (S.status) renderStages();
  if (S.report) { renderTracks(); renderCompare(); renderWarnings(); }
  renderAB(); renderLatency();
}

// ------------------------------------------------------------------ helpers
function toast(msg, ok) {
  const el = $("toast"); el.textContent = msg; el.className = "toast" + (ok ? " ok" : "");
  clearTimeout(toast.h); toast.h = setTimeout(() => el.classList.add("hidden"), ok ? 4000 : 9000);
}
async function api(path, body, opts = {}) {
  const init = { method: body === undefined ? "GET" : "POST", headers: opts.headers || {} };
  if (body !== undefined) {
    if (body instanceof ArrayBuffer || body instanceof Blob || ArrayBuffer.isView(body)) init.body = body;
    else { init.body = JSON.stringify(body); init.headers["Content-Type"] = "application/json"; }
  }
  const r = await fetch(path, init);
  if (opts.raw) { if (!r.ok) throw new Error((await r.json()).error); return r; }
  const j = await r.json();
  if (!r.ok) throw new Error(j.error || r.statusText);
  return j;
}
const fmtTime = (s) => { s = Math.max(0, s); const m = Math.floor(s / 60); return m + ":" + (s - m * 60).toFixed(1).padStart(4, "0"); };
const ltr = (s) => "\u2066" + s + "\u2069";  // bidi isolate: numbers and units keep their order in Hebrew
// in Hebrew text, keep "120 Hz", "+0.25 ms", "-60 dBFS" in reading order
const heFix = (s) => S.lang === "he" ? String(s).replace(/(?:(?<![\u0590-\u05FF])[+\u2212-])?\d[\d.,]*\s?(?:k?Hz|ms|dBFS|dB|%|s)\b/g, (m) => ltr(m)) : s;
const fmt = (v, d = 2) => (v === null || v === undefined) ? "–" : (typeof v === "number" ? v.toFixed(d) : v);
const dbfs = (x) => x > 0 ? 20 * Math.log10(x) : -Infinity;
function busy(on) { $("busy").classList.toggle("hidden", !on); $("process").disabled = on || !S.sid; }

// ------------------------------------------------------------------ status, presets, demos
async function loadStatus() {
  try {
    S.status = await api("/api/status");
    const sel = $("backend"); sel.innerHTML = "";
    for (const [k, v] of Object.entries(S.status.backends)) {
      const o = document.createElement("option"); o.value = k;
      o.textContent = v.label + (v.available ? "" : " (" + t("unavailable") + ")"); o.disabled = !v.available;
      o.title = v.detail; sel.appendChild(o);
    }
    sel.value = S.status.default_backend;
    const anyOk = Object.values(S.status.backends).some((b) => b.available);
    const pill = $("status-pill"); pill.textContent = anyOk ? "Codec 2 ✓ · offline" : "Codec 2 ✗";
    pill.className = "pill " + (anyOk ? "ok" : "bad");
    if (!anyOk) toast("No Codec 2 backend: " + Object.values(S.status.backends).map((b) => b.detail).join(" | "));
    $("diag").textContent = JSON.stringify(S.status, null, 2);
    renderStages(); fillPresets();
  } catch (e) { toast("Server not reachable: " + e.message); }
}
function fillPresets() {
  if (!S.status) return;
  const sel = $("preset"), cur = sel.value || "none"; sel.innerHTML = "";
  for (const k of [...Object.keys(S.status.presets), "custom"]) {
    const o = document.createElement("option"); o.value = k; o.textContent = t("preset_" + k); sel.appendChild(o);
  }
  sel.value = cur;
}
function renderStages() {
  const box = $("stages"); box.innerHTML = "";
  for (const st of S.status.stages) {
    const l = document.createElement("label"); l.className = "check small"; l.title = st.note;
    const c = document.createElement("input"); c.type = "checkbox"; c.value = st.id; c.dataset.stage = st.id;
    c.addEventListener("change", () => { $("preset").value = "custom"; });
    const sp = document.createElement("span");
    sp.textContent = heFix((S.lang === "he" ? st.title_he : st.title) + (st.causal ? "" : " *") + (st.latency_ms ? ` (+${st.latency_ms} ms)` : ""));
    l.append(c, sp); box.appendChild(l);
  }
}
function selectedStages() { return [...document.querySelectorAll("[data-stage]")].filter((c) => c.checked).map((c) => c.value); }
let corpusCache = null;
async function fillDemos() {
  if (!corpusCache) { try { corpusCache = await api("/api/corpus"); } catch (e) { return; } }
  const sel = $("demo"), cur = sel.value; sel.innerHTML = "";
  for (const it of corpusCache.items) {
    const o = document.createElement("option"); o.value = it.id; o.textContent = heFix(S.lang === "he" ? it.title_he : it.title); sel.appendChild(o);
  }
  for (const it of corpusCache.local) {
    const o = document.createElement("option"); o.value = it.id; o.textContent = "⟶ " + it.id + " (local)"; o.title = it.licence; sel.appendChild(o);
  }
  if (cur) sel.value = cur;
}

// ------------------------------------------------------------------ sources
function setSource(j, how) {
  S.sid = j.sid; S.report = null; stopPlayback(); S.buffers = {}; S.tracks = [];
  $("tracks").innerHTML = ""; $("compare").classList.add("hidden"); $("warnings").innerHTML = "";
  $("empty").classList.remove("hidden"); $("export").disabled = true; $("play").disabled = true; $("stop").disabled = true; $("pos").disabled = true;
  const s = j.source;
  $("src-info").textContent = `${t("loaded")}: ${s.name} · ${s.format} · ${s.rate} Hz · ${s.channels} ch · ${s.duration_s.toFixed(2)} s` +
    (s.warnings.length ? " · ⚠ " + s.warnings.join("; ") : "") + (j.saved ? ` · ${t("rec_saved")} ${j.saved}` : "");
  $("process").disabled = false; renderAB();
  if (how !== "silent") process();
}
async function uploadFile(f) {
  if (!f) return;
  try {
    const buf = await f.arrayBuffer();
    const j = await api("/api/source/upload", buf, { headers: { "X-File-Name": encodeURIComponent(f.name), "Content-Type": "audio/wav" } });
    setSource(j);
  } catch (e) { toast(e.message); }
}

// ------------------------------------------------------------------ processing
async function process() {
  if (!S.sid) return;
  const modes = [["m3200", 3200], ["m1600", 1600]].filter(([id]) => $(id).checked).map(([, m]) => m);
  if (!modes.length) { toast("Codec: choose 3200 and/or 1600"); return; }
  busy(true);
  try {
    const rep = await api("/api/analyze", { sid: S.sid, modes, backend: $("backend").value, stages: selectedStages() });
    S.report = rep; S.tracks = ORDER.filter((k) => rep.tracks[k]);
    await loadBuffers();
    $("empty").classList.add("hidden"); $("export").disabled = false;
    S.active = S.tracks.includes(S.active) ? S.active : (S.tracks.includes("original") ? "original" : S.tracks[0]);
    renderTracks(); renderCompare(); renderWarnings(); renderAB();
    $("play").disabled = false; $("stop").disabled = false; $("pos").disabled = false;
    toast(`${t("processed_in")} ${ltr((rep.elapsed_ms / 1000).toFixed(2) + " s")}`, true);
  } catch (e) { toast(e.message); } finally { busy(false); }
}
function ensureCtx() {
  if (!S.ctx) {
    const AC = window.AudioContext || window.webkitAudioContext;
    if (!AC) throw new Error(t("err_no_audio"));
    S.ctx = new AC(); S.gain = S.ctx.createGain(); S.gain.connect(S.ctx.destination); setVolume();
  }
  return S.ctx;
}
async function loadBuffers() {
  S.buffers = {};
  let ctx; try { ctx = ensureCtx(); } catch (e) { toast(e.message); return; }
  for (const k of S.tracks) {
    const r = await api(`/api/audio/${S.sid}/${k}.wav`, undefined, { raw: true });
    S.buffers[k] = await ctx.decodeAudioData(await r.arrayBuffer());
  }
  S.duration = Math.max(...Object.values(S.buffers).map((b) => b.duration));
  S.offset = 0; updateTime();
}

// ------------------------------------------------------------------ playback (A/B at the same position)
function position() { return S.playing ? Math.min(S.duration, S.offset + S.ctx.currentTime - S.startedAt) : S.offset; }
function startAt(pos) {
  const buf = S.buffers[S.active]; if (!buf) return;
  try {
    if (S.ctx.state === "suspended") S.ctx.resume();
    const src = S.ctx.createBufferSource(); src.buffer = buf; src.connect(S.gain);
    src.onended = () => { if (S.src === src && S.playing) { S.playing = false; S.offset = 0; S.src = null; updatePlayBtn(); } };
    src.start(0, Math.min(pos, Math.max(0, buf.duration - 0.001)));
    S.src = src; S.startedAt = S.ctx.currentTime; S.offset = pos; S.playing = true; updatePlayBtn(); loop();
  } catch (e) { S.playing = false; toast(t("err_play") + " " + e.message); }
}
function haltSource() { if (S.src) { const s = S.src; S.src = null; try { s.onended = null; s.stop(); } catch (e) { /* already stopped */ } } }
function stopPlayback() { if (S.ctx) { S.offset = 0; haltSource(); S.playing = false; updatePlayBtn(); updateTime(); drawPlayheads(); } }
function togglePlay() {
  if (!S.report) return;
  ensureCtx();
  if (S.playing) { S.offset = position(); haltSource(); S.playing = false; updatePlayBtn(); }
  else startAt(S.offset >= S.duration - 0.01 ? 0 : S.offset);
}
function switchTrack(k) {
  if (!S.buffers[k] && S.report) return;
  const pos = position(); const was = S.playing;
  S.active = k;
  if (was) { haltSource(); startAt(pos); } else S.offset = pos;
  renderAB(); document.querySelectorAll(".track").forEach((el) => el.classList.toggle("on", el.dataset.id === k));
}
function seek(pos) { pos = Math.max(0, Math.min(S.duration, pos)); if (S.playing) { haltSource(); startAt(pos); } else { S.offset = pos; updateTime(); drawPlayheads(); } }
function setVolume() { const v = $("vol").value / 100; $("vol-v").textContent = $("vol").value + "%"; if (S.gain) S.gain.gain.value = v * v; }
function updatePlayBtn() { $("play").textContent = S.playing ? "❚❚" : "▶"; }
function updateTime() {
  const p = position(); $("time").textContent = `${fmtTime(p)} / ${fmtTime(S.duration)}`;
  if (S.duration) $("pos").value = Math.round(1000 * p / S.duration);
}
function loop() { cancelAnimationFrame(S.raf); const f = () => { updateTime(); drawPlayheads(); if (S.playing) S.raf = requestAnimationFrame(f); }; S.raf = requestAnimationFrame(f); }
function renderAB() {
  const box = $("ab"); box.innerHTML = "";
  const list = S.tracks.length ? S.tracks : ["original", "c3200", "c1600"];
  list.forEach((k, i) => {
    const b = document.createElement("button"); b.dataset.k = k; b.setAttribute("role", "radio");
    const tr = S.report && S.report.tracks[k];
    const name = { source: S.lang === "he" ? "מקור מלא" : "Full band", original: S.lang === "he" ? "מקור" : "Original",
      processed: S.lang === "he" ? "מעובד" : "Processed", c3200: "3200", c1600: "1600" }[k];
    b.innerHTML = ""; b.append(name); const kk = document.createElement("span"); kk.className = "k"; kk.textContent = i + 1; b.append(kk);
    b.title = tr ? (S.lang === "he" ? tr.title_he : tr.title) : "";
    b.disabled = !S.report; if (k === S.active) b.classList.add("on");
    b.addEventListener("click", () => switchTrack(k)); box.appendChild(b);
  });
}

// ------------------------------------------------------------------ rendering
function chip(label, value, cls) { const c = document.createElement("span"); c.className = "chip " + (cls || ""); c.textContent = label ? label + " " + ltr(value) : ltr(value); return c; }
function renderTracks() {
  const box = $("tracks"); box.innerHTML = "";
  for (const k of S.tracks) {
    const tr = S.report.tracks[k], d = tr.describe, c = tr.compare_to_original || {}, cod = tr.codec;
    const el = document.createElement("div"); el.className = "track" + (k === S.active ? " on" : ""); el.dataset.id = k;
    el.style.setProperty("--tc", COLORS[k]);
    const head = document.createElement("div"); head.className = "track-head";
    const title = document.createElement("div"); title.className = "track-title";
    title.textContent = `${S.tracks.indexOf(k) + 1} · ` + heFix(S.lang === "he" ? tr.title_he : tr.title) + (cod ? " — " + cod.label : "");
    title.addEventListener("click", () => switchTrack(k));
    const chips = document.createElement("div"); chips.className = "chips";
    if (!d.empty) {
      chips.append(chip(t("peak"), `${fmt(d.peak_dbfs, 1)} dBFS`, d.peak_dbfs > -1 ? "warn" : ""));
      chips.append(chip(t("rms"), `${fmt(d.active_rms_dbfs, 1)} dBFS`));
      chips.append(chip(t("clip"), `${fmt(d.clipping_pct, 2)} %`, d.clipping_pct >= 0.1 ? "err" : "good"));
      chips.append(chip(t("dur"), `${fmt(d.duration_s, 2)} s`));
    }
    if (c.stoi !== undefined && c.stoi !== null) chips.append(chip(t("stoi"), fmt(c.stoi, 3)));
    if (cod) {
      chips.append(chip(t("latency"), `${fmt(cod.algorithmic_latency_ms, 0)} ms`));
      chips.append(chip("", `${cod.realtime_factor ? fmt(cod.realtime_factor, 0) : "–"}`)); chips.lastChild.textContent += " " + t("rt");
      if (cod.decode_failures) chips.append(chip(t("col_fail"), String(cod.decode_failures), "err"));
    }
    head.append(title, chips);
    const wv = document.createElement("canvas"); wv.className = "wave"; wv.height = 90; wv.dataset.id = k;
    const sp = document.createElement("canvas"); sp.className = "spec" + ($("show-spec").checked ? "" : " hidden"); sp.height = 110; sp.dataset.id = k;
    for (const cv of [wv, sp]) cv.addEventListener("click", (ev) => {
      const r = cv.getBoundingClientRect(); let f = (ev.clientX - r.left) / r.width; if (S.lang === "he") f = f; // time runs left→right in both languages
      switchTrack(k); seek(f * S.duration);
    });
    el.append(head, wv, sp); box.appendChild(el);
  }
  requestAnimationFrame(() => { drawAll(); });
}
function drawAll() {
  document.querySelectorAll("canvas.wave").forEach((cv) => drawWave(cv, S.report.tracks[cv.dataset.id]));
  document.querySelectorAll("canvas.spec").forEach((cv) => drawSpec(cv, S.report.tracks[cv.dataset.id]));
  drawPlayheads();
}
function sizeCanvas(cv) { const w = cv.clientWidth || 800, dpr = window.devicePixelRatio || 1; cv.width = Math.round(w * dpr); cv.style.height = cv.height / dpr + "px"; return [cv.width, cv.height]; }
const waveCache = new Map();
function drawWave(cv, tr) {
  const dpr = window.devicePixelRatio || 1; cv.height = 90 * dpr; const [W, H] = sizeCanvas(cv);
  const g = cv.getContext("2d"); g.fillStyle = "#0b0f14"; g.fillRect(0, 0, W, H);
  const w = tr.waveform, n = w.min.length; if (!n) return;
  // clip bands: samples at full scale are marked red
  g.strokeStyle = "#30363d"; g.beginPath(); g.moveTo(0, H / 2); g.lineTo(W, H / 2); g.stroke();
  const durTrack = tr.describe.duration_s, frac = S.duration ? durTrack / S.duration : 1;
  g.fillStyle = COLORS[cv.dataset.id];
  for (let i = 0; i < n; i++) {
    const x = (i / n) * W * frac, y1 = H / 2 - w.max[i] * H / 2, y2 = H / 2 - w.min[i] * H / 2;
    g.fillRect(x, y1, Math.max(1, W * frac / n), Math.max(1, y2 - y1));
    if (w.max[i] >= 0.999 || w.min[i] <= -0.999) { g.fillStyle = "#f85149"; g.fillRect(x, 0, Math.max(1, W / n), 4 * dpr); g.fillStyle = COLORS[cv.dataset.id]; }
  }
  g.fillStyle = "rgba(255,255,255,.35)"; g.font = `${10 * dpr}px sans-serif`; g.fillText("0 dBFS", 4, 11 * dpr);
  waveCache.set(cv, g.getImageData(0, 0, W, H));
}
const LUT = (() => { const stops = [[0,0,4],[40,15,90],[120,30,110],[200,60,80],[250,140,40],[252,250,160]], out = [];
  for (let i = 0; i < 256; i++) { const p = i / 255 * (stops.length - 1), a = Math.floor(p), f = p - a, s0 = stops[a], s1 = stops[Math.min(a + 1, stops.length - 1)];
    out.push([0, 1, 2].map((j) => Math.round(s0[j] + (s1[j] - s0[j]) * f))); } return out; })();
function drawSpec(cv, tr) {
  const dpr = window.devicePixelRatio || 1; cv.height = 110 * dpr; const [W, H] = sizeCanvas(cv);
  const g = cv.getContext("2d"), sp = tr.spectrogram;
  const raw = atob(sp.data), F = sp.frames, B = sp.bins;
  const img = g.createImageData(F, B);
  for (let f = 0; f < F; f++) for (let b = 0; b < B; b++) {
    const v = raw.charCodeAt(f * B + b), c = LUT[v], o = ((B - 1 - b) * F + f) * 4;
    img.data[o] = c[0]; img.data[o + 1] = c[1]; img.data[o + 2] = c[2]; img.data[o + 3] = 255;
  }
  const off = document.createElement("canvas"); off.width = F; off.height = B; off.getContext("2d").putImageData(img, 0, 0);
  g.fillStyle = "#0b0f14"; g.fillRect(0, 0, W, H); g.imageSmoothingEnabled = true;
  const frac = S.duration ? tr.describe.duration_s / S.duration : 1;
  g.drawImage(off, 0, 0, W * frac, H);
  g.fillStyle = "rgba(255,255,255,.5)"; g.font = `${10 * dpr}px sans-serif`;
  g.fillText(`${sp.rate / 2000} kHz`, 4, 11 * dpr); g.fillText("0", 4, H - 3 * dpr);
  waveCache.set(cv, g.getImageData(0, 0, W, H));
}
function drawPlayheads() {
  const p = S.duration ? position() / S.duration : 0;
  document.querySelectorAll("canvas.wave, canvas.spec").forEach((cv) => {
    const img = waveCache.get(cv); if (!img) return; const g = cv.getContext("2d"); g.putImageData(img, 0, 0);
    const x = p * cv.width; g.fillStyle = cv.dataset.id === S.active ? "#ffffff" : "rgba(255,255,255,.4)"; g.fillRect(x, 0, Math.max(1, (window.devicePixelRatio || 1) * 1.5), cv.height);
  });
}
function renderCompare() {
  const tb = $("cmp"); tb.innerHTML = ""; $("compare").classList.remove("hidden");
  const cols = ["col_track", "col_peak", "col_rms", "col_clip", "col_snr", "col_stoi", "col_lsd", "col_env", "col_sisdr", "col_enc", "col_dec", "col_lat", "col_bytes", "col_fail"];
  const hr = document.createElement("tr"); cols.forEach((c) => { const th = document.createElement("th"); th.textContent = t(c); hr.appendChild(th); }); tb.appendChild(hr);
  for (const k of S.tracks) {
    const tr = S.report.tracks[k], d = tr.describe, c = tr.compare_to_original || {}, cod = tr.codec || {};
    const vals = [heFix(S.lang === "he" ? tr.title_he : tr.title), fmt(d.peak_dbfs, 1), fmt(d.active_rms_dbfs, 1), fmt(d.clipping_pct, 2), fmt(d.snr_estimate_db, 1),
      fmt(c.stoi, 3), fmt(c.lsd_db, 2), fmt(c.envelope_corr, 3), fmt(c.si_sdr_db, 1),
      cod.encode ? `${fmt(cod.encode.median_us, 0)} / ${fmt(cod.encode.p99_us, 0)}` : "–",
      cod.decode ? `${fmt(cod.decode.median_us, 0)} / ${fmt(cod.decode.p99_us, 0)}` : "–",
      cod.algorithmic_latency_ms !== undefined ? fmt(cod.algorithmic_latency_ms, 0) : "–", cod.payload_bytes !== undefined ? cod.payload_bytes : "–",
      cod.decode_failures !== undefined ? cod.decode_failures : "–"];
    const row = document.createElement("tr"); vals.forEach((v, i) => { const td = document.createElement("td"); td.textContent = v; if (i) td.className = "num"; row.appendChild(td); });
    row.firstChild.style.color = COLORS[k]; tb.appendChild(row);
  }
}
function renderWarnings() {
  const box = $("warnings"); box.innerHTML = ""; box.className = "warns";
  for (const w of S.report.warnings) { const d = document.createElement("div"); d.className = "wmsg " + w.level; d.dataset.code = w.code;
    d.textContent = (w.level === "error" ? "⛔ " : w.level === "warn" ? "⚠ " : "ℹ ") + w.text; box.appendChild(d); }
}

// ------------------------------------------------------------------ export
async function doExport() {
  try { const j = await api("/api/export", { sid: S.sid }); S.lastExport = j.path;
    $("export-info").textContent = `${t("exported")}: ${j.path} — ${j.files.join(", ")}`; toast(`${t("exported")}: ${j.path}`, true);
  } catch (e) { toast(e.message); }
}

// ------------------------------------------------------------------ microphone (explicit, consented)
function micError(e) {
  if (e && (e.name === "NotAllowedError" || e.name === "SecurityError")) return t("err_mic_denied");
  if (e && (e.name === "NotFoundError" || e.name === "OverconstrainedError")) return t("err_mic_none");
  return t("err_mic_other") + " " + (e && e.message ? e.message : e);
}
async function openMic(constraints, rate, block, onBlock) {
  if (!navigator.mediaDevices || !navigator.mediaDevices.getUserMedia) throw Object.assign(new Error("getUserMedia unavailable"), { name: "NotFoundError" });
  const stream = await navigator.mediaDevices.getUserMedia({ audio: constraints, video: false });
  const AC = window.AudioContext || window.webkitAudioContext;
  let ctx; try { ctx = rate ? new AC({ sampleRate: rate }) : new AC(); } catch (e) { ctx = new AC(); }
  await ctx.audioWorklet.addModule("/static/recorder-worklet.js");
  const srcNode = ctx.createMediaStreamSource(stream);
  const node = new AudioWorkletNode(ctx, "collector", { processorOptions: { block } });
  node.port.onmessage = (ev) => onBlock(ev.data, ctx.sampleRate);
  srcNode.connect(node); // the collector produces no audible output
  return { stream, ctx, node, close() { try { node.disconnect(); srcNode.disconnect(); } catch (e) { /* closed */ } stream.getTracks().forEach((tr) => tr.stop()); ctx.close(); } };
}
function encodeWav(chunks, rate) {
  const n = chunks.reduce((a, c) => a + c.length, 0), buf = new ArrayBuffer(44 + n * 2), v = new DataView(buf);
  const w = (o, s) => { for (let i = 0; i < s.length; i++) v.setUint8(o + i, s.charCodeAt(i)); };
  w(0, "RIFF"); v.setUint32(4, 36 + n * 2, true); w(8, "WAVE"); w(12, "fmt "); v.setUint32(16, 16, true); v.setUint16(20, 1, true); v.setUint16(22, 1, true);
  v.setUint32(24, rate, true); v.setUint32(28, rate * 2, true); v.setUint16(32, 2, true); v.setUint16(34, 16, true); w(36, "data"); v.setUint32(40, n * 2, true);
  let o = 44; for (const c of chunks) for (let i = 0; i < c.length; i++) { v.setInt16(o, Math.max(-32768, Math.min(32767, Math.round(c[i] * 32768))), true); o += 2; }
  return buf;
}
async function recStart() {
  if (!$("rec-consent").checked) return;
  stopPlayback();
  const chunks = []; let rate = 48000; const t0 = performance.now();
  try {
    S.rec = await openMic({ echoCancellation: false, noiseSuppression: false, autoGainControl: false, channelCount: 1 }, 0, 1024, (b, r) => {
      chunks.push(b); rate = r; let pk = 0; for (const x of b) pk = Math.max(pk, Math.abs(x));
      $("rec-meter").style.width = Math.max(0, Math.min(100, (dbfs(pk) + 60) / 60 * 100)) + "%";
      const el = (performance.now() - t0) / 1000; $("rec-time").textContent = ltr(el.toFixed(1) + " s"); if (el > 120) recStop();
    });
    S.rec.chunks = chunks; S.rec.getRate = () => rate;
    $("rec-start").disabled = true; $("rec-stop").disabled = false;
  } catch (e) { S.rec = null; toast(micError(e)); }
}
async function recStop() {
  if (!S.rec) return; const r = S.rec; S.rec = null; r.close();
  $("rec-start").disabled = !$("rec-consent").checked; $("rec-stop").disabled = true; $("rec-meter").style.width = "0";
  if (!r.chunks.length) { toast("Empty recording"); return; }
  try {
    const j = await api("/api/source/recording", encodeWav(r.chunks, r.getRate()), { headers: { "X-Consent": "yes", "X-Save-Local": $("rec-keep").checked ? "yes" : "no", "Content-Type": "audio/wav" } });
    setSource(j);
  } catch (e) { toast(e.message); }
}

// ------------------------------------------------------------------ live monitor (mode B)
function renderLatency() {
  const tb = $("mon-lat"); if (!tb) return; tb.innerHTML = ""; const m = S.mon && S.mon.lat;
  const rows = [["lat_block", m && m.block], ["lat_rtt", m && m.rtt], ["lat_proc", m && m.proc], ["lat_codec", m && m.codec], ["lat_buffer", m && m.buffer], ["lat_total", m && m.total]];
  for (const [k, v] of rows) { const tr = document.createElement("tr"); const a = document.createElement("td"); a.textContent = t(k); const b = document.createElement("td"); b.className = "num"; b.textContent = v === undefined || v === null ? "–" : v.toFixed(1) + " ms"; tr.append(a, b); tb.appendChild(tr); }
  const tr = document.createElement("tr"); const td = document.createElement("td"); td.colSpan = 2; td.className = "muted small"; td.textContent = t("lat_note"); tr.appendChild(td); tb.appendChild(tr);
}
function monGate() { $("mon-start").disabled = !!S.mon || !($("mon-headphones").checked && $("mon-consent").checked); if (!S.mon) { $("mon-msg").textContent = $("mon-start").disabled ? t("mon_need") : ""; $("mon-msg").className = "msg"; } }
async function monStart() {
  if (!($("mon-headphones").checked && $("mon-consent").checked)) return;
  stopPlayback();
  const mode = +$("mon-mode").value, BLOCK = 1280; // 160 ms at 8 kHz = 8 (3200) or 4 (1600) frames
  let info; try { info = await api("/api/monitor/open", { mode, backend: $("backend").value }); } catch (e) { toast(e.message); return; }
  const M = S.mon = { info, rtts: [], procs: [], loud: 0, next: 0, lat: { block: BLOCK / 8, codec: info.codec_delay_ms }, inflight: 0 };
  M.out = null; M.outGain = null;
  const send = async (pcm16) => {
    if (S.mon !== M) return; M.inflight++; const t0 = performance.now();
    try {
      const r = await fetch(`/api/monitor/${info.mid}/chunk`, { method: "POST", body: pcm16.buffer, headers: { "Content-Type": "application/octet-stream" } });
      if (!r.ok) throw new Error((await r.json()).error);
      const rtt = performance.now() - t0; M.rtts.push(rtt); if (M.rtts.length > 50) M.rtts.shift();
      M.procs.push(+r.headers.get("X-Proc-Us") / 1000); if (M.procs.length > 50) M.procs.shift();
      const y = new Int16Array(await r.arrayBuffer()); if (!y.length || S.mon !== M) return;
      const ctx = M.mic.ctx, b = ctx.createBuffer(1, y.length, 8000), ch = b.getChannelData(0); let pk = 0;
      for (let i = 0; i < y.length; i++) { ch[i] = y[i] / 32768; pk = Math.max(pk, Math.abs(ch[i])); }
      $("mon-out").style.width = Math.max(0, Math.min(100, (dbfs(pk) + 60) / 60 * 100)) + "%"; $("mon-out-v").textContent = ltr(fmt(dbfs(pk), 1) + " dBFS");
      const s = ctx.createBufferSource(); s.buffer = b; s.connect(M.outGain);
      const now = ctx.currentTime; if (M.next < now + 0.04) M.next = now + 0.08; // re-prime after an underrun
      s.start(M.next); M.lat.buffer = (M.next - now) * 1000; M.next += b.duration;
      const med = (a) => [...a].sort((p, q) => p - q)[Math.floor(a.length / 2)];
      M.lat.rtt = med(M.rtts); M.lat.proc = med(M.procs); M.lat.total = M.lat.block + M.lat.rtt + M.lat.buffer + M.lat.codec; renderLatency();
    } catch (e) { $("mon-msg").textContent = e.message; $("mon-msg").className = "msg err"; monStop(); }
    finally { M.inflight--; }
  };
  try {
    M.mic = await openMic({ echoCancellation: true, noiseSuppression: false, autoGainControl: false, channelCount: 1 }, 8000, BLOCK, (blk, rate) => {
      if (S.mon !== M) return;
      let x = blk; if (rate !== 8000) { const r = rate / 8000, n = Math.floor(blk.length / r); x = new Float32Array(n); for (let i = 0; i < n; i++) { let a = 0; const s = Math.floor(i * r), e = Math.floor((i + 1) * r); for (let j = s; j < e; j++) a += blk[j]; x[i] = a / (e - s); } }
      const pcm = new Int16Array(x.length); let pk = 0, ss = 0;
      for (let i = 0; i < x.length; i++) { pcm[i] = Math.max(-32768, Math.min(32767, Math.round(x[i] * 32768))); pk = Math.max(pk, Math.abs(x[i])); ss += x[i] * x[i]; }
      const rms = Math.sqrt(ss / Math.max(1, x.length));
      $("mon-in").style.width = Math.max(0, Math.min(100, (dbfs(pk) + 60) / 60 * 100)) + "%"; $("mon-in-v").textContent = ltr(fmt(dbfs(pk), 1) + " dBFS");
      // howl guard: sustained very loud input while monitoring suggests acoustic feedback
      M.loud = dbfs(rms) > -12 ? M.loud + x.length / 8000 : 0;
      if (M.loud > 1.5) { monStop(); $("mon-msg").textContent = t("mon_howl"); $("mon-msg").className = "msg err"; return; }
      if (M.inflight < 4) send(pcm);
    });
    M.outGain = M.mic.ctx.createGain(); M.outGain.connect(M.mic.ctx.destination); monVolume();
    $("mon-start").disabled = true; $("mon-stop").disabled = false; $("mon-msg").textContent = t("mon_running"); $("mon-msg").className = "msg ok";
  } catch (e) { S.mon = null; api(`/api/monitor/${info.mid}/close`, {}).catch(() => {}); toast(micError(e)); monGate(); }
}
function monVolume() { const v = $("mon-vol").value / 100; $("mon-vol-v").textContent = $("mon-vol").value + "%"; if (S.mon && S.mon.outGain) S.mon.outGain.gain.value = v * v; }
function monStop() {
  const M = S.mon; if (!M) return; S.mon = null;
  if (M.mic) M.mic.close(); api(`/api/monitor/${M.info.mid}/close`, {}).catch(() => {});
  $("mon-stop").disabled = true; $("mon-in").style.width = "0"; $("mon-out").style.width = "0";
  if ($("mon-msg").className !== "msg err") { $("mon-msg").textContent = t("mon_stopped"); $("mon-msg").className = "msg"; }
  monGate();
}

// ------------------------------------------------------------------ wiring
function wire() {
  $("lang").addEventListener("click", () => { S.lang = S.lang === "he" ? "en" : "he"; localStorage.setItem("audiolab.lang", S.lang); applyLang(); });
  document.querySelectorAll(".tab").forEach((b) => b.addEventListener("click", () => {
    document.querySelectorAll(".tab").forEach((x) => x.classList.toggle("active", x === b));
    document.querySelectorAll(".tabpane").forEach((p) => p.classList.toggle("active", p.id === "tab-" + b.dataset.tab));
    if (b.dataset.tab !== "monitor") monStop(); else monGate();
    if (b.dataset.tab === "analyze" && S.report) requestAnimationFrame(drawAll);
  }));
  $("pick").addEventListener("click", () => $("file").click());
  $("file").addEventListener("change", (e) => { uploadFile(e.target.files[0]); e.target.value = ""; });
  const drop = $("drop");
  ["dragenter", "dragover"].forEach((ev) => drop.addEventListener(ev, (e) => { e.preventDefault(); drop.classList.add("over"); }));
  ["dragleave", "drop"].forEach((ev) => drop.addEventListener(ev, (e) => { e.preventDefault(); drop.classList.remove("over"); }));
  drop.addEventListener("drop", (e) => uploadFile(e.dataTransfer.files[0]));
  $("load-demo").addEventListener("click", async () => { try { setSource(await api("/api/source/corpus", { id: $("demo").value })); } catch (e) { toast(e.message); } });
  $("preset").addEventListener("change", () => { const p = S.status.presets[$("preset").value]; if (!p) return;
    document.querySelectorAll("[data-stage]").forEach((c) => { c.checked = p.includes(c.value); }); });
  $("process").addEventListener("click", process);
  $("play").addEventListener("click", togglePlay); $("stop").addEventListener("click", stopPlayback);
  $("pos").addEventListener("input", () => seek($("pos").value / 1000 * S.duration));
  $("vol").addEventListener("input", setVolume);
  $("show-spec").addEventListener("change", () => { document.querySelectorAll("canvas.spec").forEach((c) => c.classList.toggle("hidden", !$("show-spec").checked)); drawAll(); });
  $("export").addEventListener("click", doExport);
  $("open-results").addEventListener("click", () => api("/api/open-results", { path: S.lastExport || null }).catch((e) => toast(e.message)));
  $("rec-consent").addEventListener("change", () => { $("rec-start").disabled = !$("rec-consent").checked || !!S.rec; });
  $("rec-start").addEventListener("click", recStart); $("rec-stop").addEventListener("click", recStop);
  $("mon-headphones").addEventListener("change", monGate); $("mon-consent").addEventListener("change", monGate);
  $("mon-start").addEventListener("click", monStart); $("mon-stop").addEventListener("click", monStop); $("mon-vol").addEventListener("input", monVolume);
  window.addEventListener("resize", () => { if (S.report) drawAll(); });
  document.addEventListener("keydown", (e) => {
    if (e.target.tagName === "INPUT" && e.target.type !== "range" || e.target.tagName === "SELECT") return;
    if (e.code === "Space") { e.preventDefault(); togglePlay(); }
    else if (/^Digit[1-5]$/.test(e.code)) { const k = S.tracks[+e.code.slice(5) - 1]; if (k) switchTrack(k); }
    else if (e.code === "ArrowRight") seek(position() + 1); else if (e.code === "ArrowLeft") seek(position() - 1);
  });
  window.addEventListener("beforeunload", () => { monStop(); if (S.rec) S.rec.close(); });
}
window.audiolab = { state: S, switchTrack, position, process, seek };  // for automated UI tests
wire(); applyLang(); loadStatus().then(() => { fillDemos(); monGate(); renderLatency(); });
})();
