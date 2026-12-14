// SPDX-License-Identifier: MIT
// M17Link Gateway dashboard. No framework, no CDN. Every text from the gateway goes in through textContent (h()).
"use strict";

const S = { token: sessionStorage.getItem("m17gw.token") || "", lang: localStorage.getItem("m17gw.lang") || "en",
  page: "overview", status: null, seq: 0, ws: null, wsOn: false, peer: null, evtab: "system", cache: {} };

// ---- helpers ------------------------------------------------------------------------------------------------------
function t(s) { return (S.lang === "he" && window.I18N.he[s]) || s; }
function h(tag, attrs, ...kids) {
  const e = document.createElement(tag);
  for (const [k, v] of Object.entries(attrs || {})) {
    if (v === null || v === undefined || v === false) continue;
    if (k === "class") e.className = v;
    else if (k === "style") e.style.cssText = v;   // CSSOM: allowed by the CSP (style attributes are not)
    else if (k.startsWith("on")) e.addEventListener(k.slice(2), v);
    else e.setAttribute(k, v === true ? "" : v);
  }
  for (const c of kids.flat(Infinity)) {
    if (c === null || c === undefined || c === false) continue;
    e.append(c instanceof Node ? c : document.createTextNode(String(c)));
  }
  return e;
}
const $ = (id) => document.getElementById(id);
function unavailable() { return h("span", { class: "unavail" }, t("unavailable")); }
function val(v, unit) { return v === null || v === undefined || v === "" ? unavailable() : unit ? `${v} ${unit}` : String(v); }
function yn(v) { return v === null || v === undefined ? unavailable() : v ? t("yes") : t("no"); }
function bytes(s) { return new TextEncoder().encode(s).length; }
function ago(iso) {
  if (!iso) return t("never");
  const s = Math.max(0, (Date.now() - Date.parse(iso)) / 1000);
  if (s < 60) return t("{n} s ago").replace("{n}", Math.round(s));
  if (s < 3600) return t("{n} min ago").replace("{n}", Math.round(s / 60));
  if (s < 86400) return t("{n} h ago").replace("{n}", Math.round(s / 3600));
  return new Date(iso).toLocaleString(S.lang === "he" ? "he-IL" : "en-GB");
}
function time(iso) { return iso ? new Date(iso).toLocaleTimeString(S.lang === "he" ? "he-IL" : "en-GB") : ""; }
function kv(rows) {
  return h("dl", { class: "kv" }, rows.map(([k, v]) => [h("dt", null, t(k)), h("dd", null, typeof v === "string" || typeof v === "number" ? h("bdi", {}, v) : v)]));
}
function card(title, ...body) { return h("section", { class: "card" }, title ? h("h2", null, t(title)) : null, ...body); }
function note(s) { return h("p", { class: "note" }, t(s)); }
function sim(on) { return on ? h("span", { class: "pill sim" }, t("SIMULATION")) : null; }
const STATE_CLASS = { DELIVERED: "ok", RECEIVED: "info", SENT: "ok", AWAITING_ACK: "info", FAILED: "bad", EXPIRED: "bad",
  CANCELLED: "warn", WAITING_FOR_AUTHORIZATION: "warn", WAITING_FOR_RADIO: "warn", QUEUED: "info",
  SUBMITTED: "info", TRANSMITTING: "info", CREATED: "info", UNCERTAIN: "warn" };
function statePill(s) { return h("span", { class: "pill " + (STATE_CLASS[s] || "") }, t(s)); }
function toast(msg, bad) {
  const e = $("toast"); e.textContent = msg; e.classList.remove("hidden");
  e.style.borderColor = bad ? "var(--bad)" : "";
  clearTimeout(toast.tm); toast.tm = setTimeout(() => e.classList.add("hidden"), 4000);
}

// ---- API ----------------------------------------------------------------------------------------------------------
async function api(path, opts = {}) {
  const headers = Object.assign({ Authorization: "Bearer " + S.token }, opts.headers || {});
  let body = opts.body;
  if (body && !(body instanceof Blob) && !(body instanceof ArrayBuffer) && typeof body !== "string") {
    body = JSON.stringify(body); headers["Content-Type"] = "application/json";
  }
  const r = await fetch("/api/v1" + path, { method: opts.method || "GET", headers, body });
  if (r.status === 401) { logout(); throw new Error(t("Sign in again")); }
  if (opts.raw) { if (!r.ok) throw new Error(r.statusText); return r; }
  const j = await r.json().catch(() => ({}));
  if (!r.ok) throw new Error((j.error && j.error.message) || r.statusText);
  return j;
}
async function act(fn, ok) {
  try { const r = await fn(); if (ok) toast(t(ok)); refresh(); return r; } catch (e) { toast(e.message, true); }
}

// ---- live updates -------------------------------------------------------------------------------------------------
function connectWs() {
  if (!S.token) return;
  const ws = new WebSocket((location.protocol === "https:" ? "wss://" : "ws://") + location.host + "/api/v1/ws");
  S.ws = ws;
  ws.onopen = () => ws.send(JSON.stringify({ type: "auth", token: S.token, since: S.seq || undefined }));
  ws.onmessage = (m) => {
    const d = JSON.parse(m.data);
    if (d.type === "hello") { S.wsOn = true; liveBadge(); if (!S.seq) S.seq = d.seq; }
    else if (d.type === "resync") refresh();
    else if (d.type === "event") { S.seq = d.seq; onEvent(d); }
  };
  ws.onclose = () => { S.wsOn = false; liveBadge(); if (S.token) setTimeout(connectWs, 2000); };
}
function liveBadge() {
  const e = $("live"); e.classList.toggle("on", S.wsOn); e.textContent = S.wsOn ? t("Live") : t("Reconnecting…");
}
let pending = null;
function onEvent(ev) {
  if (ev.event === "message.received" && ev.data && ev.data.text) toast(`${ev.data.src_ref}: ${ev.data.text}`);
  if (ev.event === "metrics.updated" && S.page !== "health" && S.page !== "link") return;
  clearTimeout(pending); pending = setTimeout(refresh, 250);
}
setInterval(() => { if (S.ws && S.ws.readyState === 1) S.ws.send("ping"); }, 20000);

// ---- pages --------------------------------------------------------------------------------------------------------
const PAGES = [
  ["overview", "Overview"], ["conversations", "Conversations"], ["contacts", "Contacts"], ["devices", "Devices"],
  ["link", "Link Quality"], ["transfers", "Transfer Center"], ["voice", "Voice"], ["queue", "Queue"],
  ["radio", "Radio Health"], ["health", "Gateway Health"], ["telegram", "Telegram"], ["events", "Event Log"],
  ["settings", "Settings"]];

function nav() {
  const n = $("nav"); n.replaceChildren();
  const q = S.status ? S.status.queue.total : 0;
  const w = S.status ? S.status.radio.waiting_authorization : 0;
  for (const [id, name] of PAGES) {
    const extra = id === "queue" && q ? h("span", { class: "count" }, w ? `${q} · ${w}⚠` : q) : null;
    n.append(h("a", { href: "#" + id, class: S.page === id ? "on" : "" }, h("span", null, t(name)), extra));
  }
}

async function refresh() {
  if (!S.token) return;
  try { S.status = await api("/status"); } catch (e) { return; }
  $("simbadge").classList.toggle("hidden", !S.status.gateway.simulated);
  $("simbadge").textContent = t("SIMULATION");
  $("gwname").textContent = S.status.gateway.name;
  nav();
  const fn = RENDER[S.page] || RENDER.overview;
  let view;
  try { view = await fn(); } catch (e) { view = card("Error", h("p", null, e.message)); }
  const main = $("main"); const y = window.scrollY;
  const keep = document.activeElement && document.activeElement.dataset.keep;
  const kept = keep ? document.activeElement.value : null;
  main.replaceChildren(h("h1", null, t(PAGES.find((p) => p[0] === S.page)[1])), view);
  if (keep) { const e = main.querySelector(`[data-keep="${keep}"]`); if (e) { e.value = kept; e.focus(); e.dispatchEvent(new Event("input")); } }
  window.scrollTo(0, y);
}

function radioCard(r) {
  const conn = r.connection === "connected" ? "ok" : r.connection === "unsupported" ? "bad" : "warn";
  return card("Gateway radio", kv([
    ["Connection", h("span", { class: "pill " + conn }, t(r.connection))],
    ["Callsign", r.callsign], ["Transport", r.transport],
    ["Firmware", val(r.info.firmware)], ["Status extension", r.status_ext ? "v" + r.status_ext : t("none (legacy)")],
    ["Host TX armed", yn(r.armed)], ["TX inhibit", yn(r.tx_inhibit)], ["Channel CAN", val(r.channel_can)],
    ["Channel busy", h("span", { class: "unavail" }, t("not reported"))],
    ["Status age", r.last_status_age_s === null ? unavailable() : r.last_status_age_s + " s" + (r.stale ? " ⚠" : "")]]),
    r.simulated ? note("Simulated radio: a protocol model, no RF.") : null);
}

const RENDER = {
  async overview() {
    const s = S.status; const r = s.radio; const hl = s.health;
    const [msgs, cts, ev, hh] = await Promise.all([api("/messages?limit=8"), api("/contacts"),
      api("/events?kind=system&limit=6"), api("/health")]);
    const host = hh.host || {};
    const g = h("div", { class: "grid" },
      card("Gateway", kv([["Status", h("span", { class: "pill " + (hl.status === "ok" ? "ok" : "warn") }, t(hl.status))],
        ["Uptime", fmtDur(hl.uptime_s)], ["Version", s.gateway.version], ["Mode", s.gateway.simulated ? t("SIMULATION") : t("radio")]]),
        hl.problems.length ? h("ul", { class: "note" }, hl.problems.map((p) => h("li", {}, h("bdi", {}, p)))) : null),
      radioCard(r),
      card("Messages today", h("div", { class: "stat" },
        [["received", s.today.received], ["sent", s.today.sent_requests], ["delivered", s.today.delivered], ["failed", s.today.failed]]
          .map(([k, v]) => h("div", null, h("span", { class: "big" }, v), h("small", null, t(k)))))),
      card("Queue", h("div", { class: "stat" }, h("div", null, h("span", { class: "big" }, s.queue.total), h("small", null, t("waiting"))),
        h("div", null, h("span", { class: "big" }, r.waiting_authorization), h("small", null, t("need authorization")))),
        h("p", null, h("a", { href: "#queue" }, t("Open the queue")))),
      card("Telegram", s.telegram.enabled === false ? note("Disabled") :
        kv([["Mode", s.telegram.mode === "mock" ? t("mock (offline)") : t("bot")], ["Problem", s.telegram.problem || "—"],
          ["Updates", s.telegram.stats.updates], ["Sent", s.telegram.stats.sent]])),
      card("Host", kv([["CPU", val(host.cpu_pct, "%")], ["Memory", val(host.mem_pct, "%")],
        ["Temperature", val(host.temp_c, "°C")], ["Disk", val(host.disk_pct, "%")]]),
        note("Measured on this computer, whatever it is.")));
    const heard = cts.items.slice(0, 6);
    const lower = h("div", { class: "grid two" },
      card("Last heard", heard.length ? h("table", null, h("tbody", null, heard.map((c) => h("tr", null,
        h("td", null, h("a", { href: "#conversations", onclick: () => { S.peer = c.callsign; } }, c.callsign)),
        h("td", { dir: "auto" }, c.name), h("td", null, ago(c.last_heard)), h("td", null, sim(c.simulated)))))) : note("No station heard yet."),
        note("Heard is not online: M17 has no presence. This only says when the gateway last received the station.")),
      card("Recent messages", msgTable(msgs.items, true)),
      card("Recent events", h("table", null, h("tbody", null, ev.items.map((e) => h("tr", null,
        h("td", null, time(e.at)), h("td", null, h("span", { class: "pill " + (e.level === "error" ? "bad" : e.level === "warning" ? "warn" : "") }, e.level)),
        h("td", { dir: "auto" }, e.text)))))));
    return h("div", null, s.gateway.simulated ? simPanel() : null, g, h("div", { style: "height:12px" }), lower);
  },

  async conversations() {
    const conv = await api("/conversations");
    if (!S.peer && conv.items.length) S.peer = conv.items[0].peer;
    const peers = h("div", { class: "peers" },
      h("div", { class: "row", style: "margin-bottom:8px" }, h("input", { id: "newpeer", placeholder: t("Callsign"), size: 10, "data-keep": "newpeer" }),
        h("button", { class: "btn small", onclick: () => { const v = $("newpeer").value.trim().toUpperCase(); if (v) { S.peer = v; refresh(); } } }, t("Open"))),
      conv.items.map((c) => h("button", { class: "peer" + (c.peer === S.peer ? " on" : ""), onclick: () => { S.peer = c.peer; refresh(); } },
        h("div", { class: "row" }, h("b", null, c.peer), h("span", { class: "pill" }, t(c.channel)), sim(c.simulated)),
        h("div", { class: "last", dir: "auto" }, c.last ? c.last.text : ""), h("div", { class: "note" }, ago(c.last_at)))));
    let thread = note("Pick a conversation.");
    if (S.peer) {
      const m = await api(`/messages?peer=${encodeURIComponent(S.peer)}&limit=100`);
      const box = h("div", { class: "thread", id: "thread" }, m.items.slice().reverse().filter((x) => x.kind !== "receipt" && (x.direction === "in" ? x.src_ref === S.peer : x.dst_ref === S.peer)).map((x) =>
        h("div", { class: "bubble " + x.direction },
          h("div", { dir: "auto" }, x.text),
          h("div", { class: "meta" }, time(x.created_at), statePill(x.state), x.src_channel !== "radio" && x.direction === "out" ? `${t("via")} ${t(x.src_channel)}` : null,
            sim(x.simulated)),
          x.detail && x.direction === "out" ? h("div", { class: "note", dir: "auto" }, x.detail) : null)));
      const ta = h("textarea", { id: "compose", "data-keep": "compose", dir: "auto", placeholder: t("Message to") + " \u2068" + S.peer + "\u2069" });
      const counter = h("span", { class: "bytes" });
      const upd = () => { const n = bytes(ta.value); counter.textContent = `${n} / 80 ${t("bytes")}`; counter.classList.toggle("over", n > 80); };
      ta.addEventListener("input", upd); upd();
      const send = () => act(async () => {
        await api("/messages", { method: "POST", body: { to: S.peer, text: ta.value }, headers: { "Idempotency-Key": crypto.randomUUID ? crypto.randomUUID() : String(Date.now()) } });
        ta.value = "";
      }, "Queued: waiting for authorization");
      thread = h("div", null, h("div", { class: "row" }, h("h2", { style: "margin:0" }, S.peer), h("a", { href: "#link", onclick: () => { S.cache.lq = S.peer; } }, t("Link quality"))),
        box, h("div", { style: "margin-top:10px" }, ta, h("div", { class: "row" }, counter, h("div", { class: "spacer" }),
          h("button", { class: "btn", onclick: send }, t("Send")))),
        note("Hebrew and English are counted in UTF-8 bytes: a Hebrew letter takes 2. Nothing is cut: a longer text is refused."),
        note("Sending puts the message in the queue. It goes on air only after a person authorizes it and the radio's operator confirms Host TX on the radio."));
      setTimeout(() => { const b = $("thread"); if (b) b.scrollTop = b.scrollHeight; }, 0);
    }
    return h("div", { class: "conv" }, peers, card(null, thread));
  },

  async contacts() {
    const c = await api("/contacts");
    const edit = (x) => {
      const name = prompt(t("Name for") + " " + x.callsign, x.name || ""); if (name === null) return;
      const tg = prompt(t("Telegram user id to notify (number, empty for none)"), (x.mappings.find((m) => m.channel === "telegram") || {}).ref || "");
      act(() => api("/contacts/" + encodeURIComponent(x.callsign), { method: "PUT", body: { name, note: x.note || "", saved: true, telegram_user: tg ? Number(tg) : null } }), "Saved");
    };
    return card(null, h("div", { class: "tablewrap" }, h("table", null,
      h("thead", null, h("tr", null, ["Callsign", "Name", "Last heard", "Received", "Delivered", "Failed", "Telegram", ""].map((x) => h("th", null, t(x))))),
      h("tbody", null, c.items.map((x) => h("tr", null, h("td", null, h("b", null, x.callsign), " ", sim(x.simulated)), h("td", { dir: "auto" }, x.name),
        h("td", null, ago(x.last_heard)), h("td", null, x.rx_messages), h("td", null, x.delivered), h("td", null, x.failed),
        h("td", null, x.mappings.filter((m) => m.channel === "telegram").map((m) => m.ref).join(", ")),
        h("td", null, h("button", { class: "btn small", onclick: () => edit(x) }, t("Edit")))))))),
      note("Last heard is when the gateway last received the station. It is not a presence or online indicator."));
  },

  async devices() {
    const d = await api("/devices");
    return h("div", { class: "grid two" },
      card("Radios connected to the gateway", d.items.map((x) => kv([["Device", x.id], ["Transport", x.transport], ["Callsign", x.callsign],
        ["Firmware", val(x.firmware)], ["Profile", val(x.profile)], ["Status extension", x.status_ext ? "v" + x.status_ext : t("none (legacy)")],
        ["Capabilities", (S.status.radio.info.capability_names || []).join(", ")], ["Last seen", ago(x.last_seen)]])), sim(S.status.gateway.simulated)),
      card("Stations heard", h("table", null, h("tbody", null, d.stations.map((x) => h("tr", null, h("td", null, x.callsign),
        h("td", null, ago(x.last_heard)), h("td", null, x.battery_pct !== null && x.battery_pct !== undefined ? `🔋 ${x.battery_pct}%` : ""),
        h("td", null, x.lat !== null && x.lat !== undefined ? `${x.lat.toFixed(4)}, ${x.lon.toFixed(4)}` : ""))))),
        note(d.note)));
  },

  async link() {
    const cts = await api("/contacts");
    if (!S.cache.lq) { const m = await api("/metrics?limit=1"); if (m.radio_last) S.cache.lq = m.radio_last.src; }
    const cs = S.cache.lq || (cts.items[0] && cts.items[0].callsign);
    const pick = h("select", { onchange: (e) => { S.cache.lq = e.target.value; refresh(); } },
      cts.items.map((c) => h("option", { value: c.callsign, selected: c.callsign === cs }, c.callsign)));
    if (!cs) return card(null, note("No station heard yet."));
    const q = await api("/link/" + encodeURIComponent(cs));
    const last = q.transmissions[0];
    const pct = (v) => v === null || v === undefined ? unavailable() : (v * 100).toFixed(1) + " %";
    return h("div", null, h("div", { class: "row", style: "margin-bottom:10px" }, t("Station"), pick, sim(q.simulated)),
      h("div", { class: "grid" },
        card("Gateway evidence", kv([["Last heard", ago(q.last_heard)], ["Packets received", q.packets_received],
          ["Delivered to the station", q.delivered], ["Failed", q.failed]])),
        card("Last voice transmission (radio's counts)", last ? h("div", null, kv([
          ["Frames", val(last.frames)], ["Good frames", pct(last.frame_success)], ["Bad frames", val(last.frames_lost)],
          ["LICH failures", val(last.lich_failures)], ["Corrected bits", val(last.bits_corrected)], ["RSSI average", val(last.rssi_dbm, "dBm")]]),
          last.scaled ? h("p", null, h("span", { class: "pill info" }, t("SCALED")), " ", t("Counts were scaled down during a long transmission. The percentages are still accurate. This is not a reception fault.")) : null)
          : note("Unavailable: the radio has not measured a voice transmission from this station."))),
      card("Transmissions", q.transmissions.length ? h("div", { class: "tablewrap" }, h("table", null,
        h("thead", null, h("tr", null, ["Time", "Frames", "Good", "LICH", "RSSI", ""].map((x) => h("th", null, t(x))))),
        h("tbody", null, q.transmissions.map((x) => h("tr", null, h("td", null, time(x.at)), h("td", null, val(x.frames)),
          h("td", null, pct(x.frame_success)), h("td", null, val(x.lich_failures)), h("td", null, val(x.rssi_dbm, "dBm")),
          h("td", null, x.scaled ? h("span", { class: "pill info" }, t("SCALED")) : null, " ", sim(x.simulated))))))) : note("None.")),
      note("Every value comes from the radio's own counters. Nothing is estimated: BER, SNR and distance are not measured and are not shown."));
  },

  async transfers() {
    const [x, ak] = await Promise.all([api("/transfers"), api("/transfers/acks").catch(() => ({ pending: [], mode: "-" }))]);
    const to = h("input", { placeholder: t("Callsign"), size: 10, "data-keep": "fto" });
    const file = h("input", { type: "file" });
    const send = () => act(async () => {
      const f = file.files[0]; if (!f) throw new Error(t("Choose a file"));
      await api(`/transfers?to=${encodeURIComponent(to.value.trim())}&name=${encodeURIComponent(f.name)}`, { method: "POST", body: f, headers: { "Content-Type": "application/octet-stream" } });
    }, "File queued: waiting for authorization");
    const op = (id, what, ok) => act(() => api(`/transfers/${id}/${what}`, { method: "POST" }), ok);
    return h("div", null, h("div", { class: "grid two" },
      card("Send a file", h("div", { class: "row" }, to, file, h("button", { class: "btn", onclick: send }, t("Send"))),
        note("Up to 256 KB, sent as an M17Link application-layer transfer: fragments, a selective acknowledgement, CRC-32 over the whole file. It waits for authorization like any transmission.")),
      card("Acknowledgements this gateway owes", kv([["Mode", t(ak.mode)], ["Waiting", ak.pending.length]]),
        h("button", { class: "btn", disabled: !ak.pending.length, onclick: () => act(() => api("/transfers/acks/send", { method: "POST" }), "Acknowledgements sent") }, t("Send acknowledgements")),
        note("An acknowledgement is a transmission too: with manual authorization a person sends it."))),
      h("div", { style: "height:12px" }),
      card(null, x.items.length ? h("div", { class: "tablewrap" }, h("table", null,
        h("thead", null, h("tr", null, ["Time", "Direction", "Station", "Name", "Size", "Progress", "State", ""].map((c) => h("th", null, t(c))))),
        h("tbody", null, x.items.map((f) => h("tr", null, h("td", null, time(f.created_at)), h("td", null, t(f.direction)), h("td", null, f.peer),
          h("td", { dir: "auto" }, f.name), h("td", null, f.size + " B"),
          h("td", { style: "min-width:120px" }, h("div", { class: "bar" }, h("i", { style: `width:${Math.round((f.progress || 0) * 100)}%` })),
            f.fragments ? h("div", { class: "note" }, `${f.fragments} ${t("fragments")}`) : null),
          h("td", null, h("span", { class: "pill " + (["delivered", "received"].includes(f.state) ? "ok" : ["failed", "rejected"].includes(f.state) ? "bad" : f.state === "cancelled" ? "warn" : "info") }, t(f.state)), " ", sim(f.simulated),
            h("div", { class: "note", dir: "auto" }, f.detail)),
          h("td", { class: "row" },
            f.direction === "out" && f.state === "waiting_authorization" ? h("button", { class: "btn small", onclick: () => op(f.id, "authorize", "Authorized") }, t("Authorize")) : null,
            f.direction === "out" && ["waiting_authorization", "waiting_radio", "sending"].includes(f.state) ? h("button", { class: "btn small danger", onclick: () => op(f.id, "cancel", "Cancelled") }, t("Cancel")) : null,
            f.direction === "out" && ["failed", "cancelled", "sent_unconfirmed"].includes(f.state) ? h("button", { class: "btn small", onclick: () => op(f.id, "retry", "Queued again") }, t("Retry")) : null)))))) : note("No transfers yet.")));
  },

  async voice() {
    const v = await api("/voice");
    const info = v.info || {};
    if (!v.available) return card(null, note("Voice messages need libcodec2 on the gateway: not found."), info.problem ? h("p", { class: "note" }, info.problem) : null);
    const to = h("input", { id: "vto", placeholder: t("Callsign"), size: 10, "data-keep": "vto", value: S.cache.vto || "" });
    to.addEventListener("input", () => { S.cache.vto = to.value; });
    const codec = h("select", { id: "vcodec" }, h("option", { value: "3200" }, "Codec2 3200"), h("option", { value: "1600" }, "Codec2 1600"));
    const secs = h("select", { id: "vsecs" }, [3, 5, 10, 15, 30, 60].map((s) => h("option", { value: s }, s + " s")));
    const file = h("input", { type: "file", accept: ".wav,audio/wav" });
    const est = h("div", { class: "note" });
    const upd = () => { const c = Number(codec.value), s = Number(secs.value); const p = c === 3200 ? s * 400 : s * 200;
      est.textContent = `${t("Payload")}: ${p} B · ${t("on air at the packet rate")}: ≈ ${Math.ceil((p + 40) / 25 * 0.04 * 1.15)} s (${t("estimate")})`; };
    codec.onchange = upd; secs.onchange = upd; upd();
    const synth = () => act(() => api(`/voice/synthetic?codec=${codec.value}&seconds=${secs.value}&to=${encodeURIComponent(to.value.trim())}`, { method: "POST" }), "Voice message queued");
    const upload = () => act(async () => {
      const f = file.files[0]; if (!f) throw new Error(t("Choose a WAV file"));
      await api(`/voice?codec=${codec.value}&to=${encodeURIComponent(to.value.trim())}`, { method: "POST", body: f, headers: { "Content-Type": "audio/wav" } });
    }, "Voice message queued");
    const play = async (id) => {
      const r = await api(`/voice/${id}/wav`, { raw: true }); const u = URL.createObjectURL(await r.blob());
      const a = $("player"); a.src = u; a.play();
    };
    return h("div", null, h("div", { class: "grid two" },
      card("New voice message", h("div", { class: "row" }, to, codec, secs), est,
        h("div", { class: "row", style: "margin-top:8px" }, h("button", { class: "btn", onclick: synth }, t("Send a synthetic test message")),
          file, h("button", { class: "btn", onclick: upload }, t("Send WAV"))),
        note("Encoded on the gateway with Codec2 and sent as a file transfer. Test audio is synthetic: no recordings of people are used."),
        note("Every transmission still needs a person's authorization and the radio's Host TX confirmation.")),
      card("Codec", kv([["Library", val(info.library)], ["Modes", (info.modes || []).join(", ")], ["Container", "VMSG v" + (info.container_version || 1)]]))),
      h("audio", { id: "player", controls: true, style: "width:100%;margin:10px 0" }),
      card("Voice messages", v.items.length ? h("div", { class: "tablewrap" }, h("table", null,
        h("thead", null, h("tr", null, ["Time", "Direction", "Station", "Codec", "Duration", "Bytes", "Integrity", ""].map((c) => h("th", null, t(c))))),
        h("tbody", null, v.items.map((x) => h("tr", null, h("td", null, time(x.created_at)), h("td", null, t(x.direction)), h("td", null, x.peer),
          h("td", null, x.codec), h("td", null, (x.duration_ms / 1000).toFixed(1) + " s"), h("td", null, x.container_bytes),
          h("td", { class: "mono" }, x.crc32), h("td", null, h("button", { class: "btn small", onclick: () => play(x.id) }, "▶ " + t("Play")), " ", sim(x.simulated))))))) : note("No voice messages yet.")));
  },

  async queue() {
    const q = await api("/queue"); const r = S.status.radio;
    const auth = (id) => act(() => api(`/messages/${id}/authorize`, { method: "POST" }), "Authorized");
    return h("div", null,
      card("Transmission control", h("div", { class: "row" },
        h("span", null, t("Radio") + ": "), h("span", { class: "pill " + (r.connection === "connected" ? "ok" : "warn") }, t(r.connection)),
        h("span", null, t("Host TX armed") + ": "), h("b", null, yn(r.armed)), h("span", null, t("TX inhibit") + ": "), h("b", null, yn(r.tx_inhibit)),
        h("div", { class: "spacer" }),
        h("button", { class: "btn", onclick: () => act(() => api("/radio/request-arm", { method: "POST" }), "The radio shows its Host TX question") }, t("Ask the radio for Host TX"))),
        note("Two separate permissions: a person here authorizes each transmission, and the radio's operator confirms Host TX on the radio. The gateway can never arm the radio."),
        note("After a gateway restart, every waiting message needs a new authorization. Nothing is sent automatically.")),
      h("div", { style: "height:12px" }),
      card(null, q.items.length ? h("div", { class: "tablewrap" }, h("table", null,
        h("thead", null, h("tr", null, ["Created", "To", "Text", "State", "Authorized", "Attempts", "Expires", ""].map((c) => h("th", null, t(c))))),
        h("tbody", null, q.items.map((m) => h("tr", null, h("td", null, time(m.created_at)), h("td", null, `${t(m.dst_channel)}:${m.dst_ref}`),
          h("td", { dir: "auto" }, m.kind === "receipt" ? t("(receipt)") : m.text), h("td", null, statePill(m.state), h("div", { class: "note", dir: "auto" }, m.detail)),
          h("td", null, m.authorized_by ? h("span", { class: "pill ok" }, m.authorized_by) : "—"), h("td", null, m.attempts),
          h("td", null, ago(m.expires_at).replace(t("ago"), "")),
          h("td", { class: "row" },
            m.dst_channel === "radio" && !m.authorized_by && ["QUEUED", "WAITING_FOR_RADIO", "WAITING_FOR_AUTHORIZATION"].includes(m.state)
              ? h("button", { class: "btn small", onclick: () => auth(m.id) }, t("Authorize")) : null,
            !["TRANSMITTING", "AWAITING_ACK"].includes(m.state) ? h("button", { class: "btn small danger", onclick: () => act(() => api(`/messages/${m.id}/cancel`, { method: "POST" }), "Cancelled") }, t("Cancel")) : null)))))) : note("The queue is empty.")),
      h("div", { style: "height:12px" }),
      card("Failed, expired and uncertain", await (async () => {
        const f = await api("/messages?state=FAILED,EXPIRED,UNCERTAIN&limit=20");
        return f.items.length ? h("table", null, h("tbody", null, f.items.map((m) => h("tr", null, h("td", null, time(m.updated_at)), h("td", null, m.dst_ref),
          h("td", { dir: "auto" }, m.text), h("td", null, statePill(m.state), h("div", { class: "note", dir: "auto" }, m.detail)),
          h("td", { class: "row" }, h("button", { class: "btn small", onclick: () => act(() => api(`/messages/${m.id}/retry`, { method: "POST" }), "Queued again") }, t("Retry")),
            m.state === "UNCERTAIN" ? h("button", { class: "btn small", onclick: () => act(() => api(`/messages/${m.id}/confirm-sent`, { method: "POST" }), "Marked as sent") }, t("It arrived")) : null,
            m.state === "UNCERTAIN" ? h("button", { class: "btn small danger", onclick: () => act(() => api(`/messages/${m.id}/cancel`, { method: "POST" }), "Cancelled") }, t("Dismiss")) : null))))) : note("None.");
      })()));
  },

  async radio() {
    const r = await api("/radio");
    const rh = r.radio_health;
    return h("div", null, h("div", { class: "grid" }, radioCard(r),
      card("Counters", kv(Object.entries(r.counters).map(([k, v]) => [k.replace(/_/g, " "), val(v)]))),
      card("Last result", kv([["Last result", val(r.last_result && JSON.stringify(r.last_result))], ["Last refusal", val(r.last_refusal)],
        ["Queued in the radio", val(r.queued)], ["Restarts seen", r.restarts_seen], ["Reconnects", r.reconnects], ["Last error", val(r.last_error)]])),
      card("Radio's own health view", rh.source === "none" ? note("Not configured: set [radio] view_url to read the radio's HTTP view.") :
        h("div", null, kv(rh.fields.map((f) => [f.label, val(f.value)])), sim(rh.simulated)))),
      h("div", { style: "height:12px" }),
      card("Connection history", h("table", null, h("tbody", null, r.connections.map((c) => h("tr", null, h("td", null, ago(c.at)), h("td", null, t(c.state)), h("td", { dir: "auto" }, c.detail)))))),
      note("Channel busy and receive activity are not reported: squelch is not M17 activity, and the firmware's channel fields are not validated on hardware yet."));
  },

  async health() {
    const x = await api("/health"); const host = x.host;
    const spark = (key, max) => {
      const pts = x.telemetry.slice().reverse().map((r) => r[key]).filter((v) => v !== null && v !== undefined);
      if (pts.length < 2) return note("Not enough samples yet.");
      const m = max || Math.max(...pts, 1);
      const d = pts.map((v, i) => `${i ? "L" : "M"}${(i / (pts.length - 1) * 300).toFixed(1)},${(58 - v / m * 56).toFixed(1)}`).join("");
      const s = document.createElementNS("http://www.w3.org/2000/svg", "svg"); s.setAttribute("viewBox", "0 0 300 60"); s.setAttribute("class", "spark");
      s.setAttribute("preserveAspectRatio", "none");
      const p = document.createElementNS("http://www.w3.org/2000/svg", "path"); p.setAttribute("d", d); s.append(p); return s;
    };
    return h("div", null, h("div", { class: "grid" },
      card("Gateway", kv([["Status", t(x.status)], ["Uptime", fmtDur(x.uptime_s)], ["Pump", x.pump_alive ? t("running") : t("stopped")],
        ["Slowest pump pass", x.pump_ms_max + " ms"], ["WebSocket clients", x.ws_clients], ["Events published", x.events_published]]),
        x.problems.length ? h("ul", { class: "note" }, x.problems.map((p) => h("li", { dir: "auto" }, p))) : null),
      card("Host", kv([["Machine", val(host.model || host.machine)], ["CPU (all)", val(host.cpu_pct, "%")], ["CPU (gateway)", val(host.proc_cpu_pct, "%")],
        ["Memory", val(host.mem_pct, "%")], ["Gateway memory", val(host.rss_kb && Math.round(host.rss_kb / 1024), "MB")],
        ["Temperature", val(host.temp_c, "°C")], ["Disk", val(host.disk_pct, "%")], ["Load", val(host.load1)]])),
      card("Database", kv([["Size", Math.round(x.db.bytes / 1024) + " KB"], ["WAL", Math.round((x.db.wal_bytes || 0) / 1024) + " KB"],
        ["Writes", x.db_writes]]), kv(Object.entries(x.counters).map(([k, v]) => [k, v])))),
      h("div", { style: "height:12px" }),
      h("div", { class: "grid two" }, card("CPU (all) %", spark("cpu_pct", 100)), card("Memory %", spark("mem_pct", 100)),
        card("Queue depth", spark("queue_depth")), card("Temperature °C", spark("temp_c"))),
      note("Measured on the computer the gateway runs on. Numbers from a development PC are not Raspberry Pi numbers."));
  },

  async telegram() {
    const x = await api("/telegram");
    if (x.enabled === false) return card(null, note("The Telegram channel is disabled. See docs/phase10/TELEGRAM.md to enable it."));
    const mock = x.mode === "mock";
    let mockPanel = null;
    if (mock && S.status.gateway.simulated) {
      const uid = h("select", null, [["1001", "admin 1001"], ["1002", "operator 1002"], ["1003", "read-only 1003"], ["4242", "stranger 4242"]].map(([v, l]) => h("option", { value: v }, l)));
      const txt = h("input", { "data-keep": "tgsay", dir: "auto", placeholder: "/status, /send 4X1AAA שלום", style: "flex:1;min-width:200px" });
      const sim2 = await api("/sim");
      mockPanel = card("Mock Telegram (offline)", h("div", { class: "row" }, uid, txt,
        h("button", { class: "btn", onclick: () => act(() => api("/sim/telegram", { method: "POST", body: { user_id: Number(uid.value), text: txt.value, username: "user" + uid.value } }), "Sent to the mock bot") }, t("Say"))),
        h("div", { class: "thread", style: "max-height:300px;margin-top:10px" }, (sim2.telegram_sent || []).slice(-15).map((m) =>
          h("div", { class: "bubble in" }, h("div", { class: "mono", dir: "auto", style: "white-space:pre-wrap" }, m.text), h("div", { class: "meta" }, `→ ${m.chat_id}`)))),
        note("Nothing here reaches Telegram: the bot and its users are simulated."));
    }
    return h("div", null, h("div", { class: "grid" },
      card("Status", kv([["Mode", mock ? t("mock (offline)") : t("bot")], ["Problem", x.problem || "—"], ...Object.entries(x.stats).map(([k, v]) => [k.replace(/_/g, " "), v])])),
      card("Accounts", h("table", null, h("tbody", null, x.accounts.map((a) => h("tr", null, h("td", null, a.user_id), h("td", { dir: "auto" }, a.username || a.display_name),
        h("td", null, h("span", { class: "pill " + (a.role === "none" ? "bad" : "") }, t(a.role))), h("td", null, ago(a.last_seen)))))),
        note("Access is by numeric Telegram user id only."))),
      h("div", { style: "height:12px" }), mockPanel, h("div", { style: "height:12px" }),
      card("Recent Telegram traffic", msgTable(x.recent)));
  },

  async events() {
    const tabs = h("div", { class: "tabs" }, ["system", "radio", "connection", "audit"].map((k) =>
      h("button", { class: S.evtab === k ? "on" : "", onclick: () => { S.evtab = k; refresh(); } }, t(k))));
    const e = await api(`/events?kind=${S.evtab}&limit=200`);
    const cols = { system: ["at", "level", "kind", "text"], radio: ["at", "kind", "data"], connection: ["at", "channel", "state", "detail"],
      audit: ["at", "actor", "action", "target", "data"] }[S.evtab];
    return h("div", null, tabs, card(null, h("div", { class: "tablewrap" }, h("table", null,
      h("thead", null, h("tr", null, cols.map((c) => h("th", null, t(c))))),
      h("tbody", null, e.items.map((r) => h("tr", null, cols.map((c) => h("td", { dir: "auto", class: c === "data" ? "mono" : "" }, c === "at" ? new Date(r.at).toLocaleString() : String(r[c] ?? "")))))))))
    );
  },

  async settings() {
    const s = await api("/settings");
    const qr = RENDER_QR ? await RENDER_QR() : null;
    return h("div", null, h("div", { class: "grid two" },
      card("Configuration (read only)", h("pre", { class: "mono", dir: "ltr", style: "white-space:pre-wrap;max-height:420px;overflow:auto;text-align:left" }, JSON.stringify(s.config, null, 2)),
        note("Edit /etc/m17link-gateway/gateway.toml and restart the service. Secrets are never shown.")),
      card("Database and tokens", kv([["Schema", "v" + s.schema], ["Size", Math.round(s.db.bytes / 1024) + " KB"]]),
        s.tokens ? h("table", null, h("tbody", null, s.tokens.map((x) => h("tr", null, h("td", { class: "mono" }, x.prefix), h("td", null, x.name), h("td", null, t(x.role)),
          h("td", null, x.revoked ? t("revoked") : ago(x.last_used)))))) : null,
        h("div", { class: "row", style: "margin-top:10px" }, h("button", { class: "btn", onclick: () => act(() => api("/backup", { method: "POST" }), "Backup written") }, t("Back up the database"))),
        note("Tokens are created with: m17link-gateway token create NAME ROLE"))),
      h("div", { style: "height:12px" }), qr);
  },
};
async function RENDER_QR() {
  const ps = await api("/qr/profiles");
  let radio = null, rerr = null;
  try { radio = await api("/qr/radio"); } catch (e) { rerr = e.message; }
  const sel = S.cache.qrsel && ps.items.find((p) => p.id === S.cache.qrsel) ? S.cache.qrsel : (ps.items[0] && ps.items[0].id);
  const cmp = S.cache.qrcmp && S.cache.qrcmp.profile.id === sel ? S.cache.qrcmp : null;
  const replies = (doc) => doc ? h("ol", { class: "mono" }, doc.replies.map((r) => h("li", {}, h("bdi", {}, `[${r.id}] ${r.text}`)))) : note("None.");
  const nameIn = h("input", { placeholder: t("Profile name"), "data-keep": "qrname" });
  const listIn = h("textarea", { placeholder: t("One reply per line"), dir: "auto", "data-keep": "qrlist" });
  const lim = h("select", null, h("option", { value: "standard" }, "standard (8 × 24 B)"), h("option", { value: "extended" }, "extended (12 × 48 B)"));
  const create = () => act(() => api("/qr/profiles", { method: "POST", body: { name: nameIn.value, replies: listIn.value.split("\n").map((x) => x.trim()).filter(Boolean), limits: lim.value } }), "Saved");
  const compare = async () => { try { S.cache.qrcmp = await api(`/qr/profiles/${sel}/compare`); refresh(); } catch (e) { toast(e.message, true); } };
  const restore = () => {
    if (!cmp || !confirm(t("Write these quick replies to the radio? Its current list is replaced."))) return;
    act(async () => { await api(`/qr/profiles/${sel}/restore`, { method: "POST", body: { confirm: true, expect_sha256: cmp.profile.sha256, radio_sha256: cmp.radio.sha256 } }); S.cache.qrcmp = null; }, "Restore written and read back: identical");
  };
  const exp = async () => { const r = await api(`/qr/profiles/${sel}/export`, { raw: true }); const a = h("a", { href: URL.createObjectURL(await r.blob()), download: `quick-replies-${sel.slice(0, 8)}.json` }); a.click(); };
  const imp = () => { const txt = prompt(t("Paste profile JSON")); if (txt) act(() => api("/qr/import", { method: "POST", body: { text: txt } }), "Imported"); };
  const STATUS = { same: "diff-same", changed: "diff-del", only_profile: "diff-add", only_radio: "diff-del", order: "diff-del" };
  return h("div", { class: "grid two" },
    card("Radio's quick replies", rerr ? h("p", { class: "note" }, rerr) : h("div", null, replies(radio.doc),
      kv([["Limits", radio.limits ? `${radio.limits.slots} × ${radio.limits.max_bytes} B` : unavailable()], ["Kept after power-off", yn(radio.persistent)],
        ["Last write", radio.last_set_status]]), sim(radio.simulated),
      h("div", { class: "row", style: "margin-top:8px" }, h("input", { id: "qrbk", placeholder: t("Profile name"), "data-keep": "qrbk" }),
        h("button", { class: "btn small", onclick: () => act(() => api("/qr/radio/save", { method: "POST", body: { name: $("qrbk").value || "radio backup" } }), "Saved") }, t("Save as profile"))))),
    card("Quick reply profiles", ps.items.length ? h("div", null,
      h("div", { class: "row" }, h("select", { onchange: (e) => { S.cache.qrsel = e.target.value; S.cache.qrcmp = null; refresh(); } },
        ps.items.map((p) => h("option", { value: p.id, selected: p.id === sel }, `${p.name} · v${p.version} · ${p.limits}`))),
        h("button", { class: "btn small", onclick: compare }, t("Compare")), h("button", { class: "btn small", onclick: exp }, t("Export")),
        h("button", { class: "btn small", onclick: imp }, t("Import")),
        h("button", { class: "btn small danger", onclick: () => confirm(t("Delete")) && act(() => api(`/qr/profiles/${sel}`, { method: "DELETE" }), "Deleted") }, t("Delete"))),
      replies(ps.items.find((p) => p.id === sel).doc),
      cmp ? h("div", null, h("h2", null, t("Difference")), h("table", null, h("tbody", null,
        h("tr", null, h("th", null, t("Slot")), h("th", null, t("Profile ")), h("th", null, t("Radio")), h("th", null, "")),
        cmp.diff.map((d) => h("tr", { class: STATUS[d.status] }, h("td", null, d.id ?? "—"), h("td", { dir: "auto" }, d.profile ?? "—"), h("td", { dir: "auto" }, d.radio ?? "—"),
          h("td", null, t({ same: "same", changed: "changed", only_profile: "only in the profile", only_radio: "only in the radio", order: "order differs" }[d.status])))))),
        cmp.problems.length ? h("p", { class: "note" }, cmp.problems.join("; ")) : null,
        h("button", { class: "btn", disabled: cmp.identical || !cmp.fits_radio, onclick: restore }, cmp.identical ? t("same") : t("Restore to the radio"))) : null)
      : h("div", { class: "row" }, h("button", { class: "btn small", onclick: imp }, t("Import"))),
      h("h2", { style: "margin-top:14px" }, t("New profile")), h("div", { class: "row" }, nameIn, lim), listIn,
      h("button", { class: "btn small", onclick: create }, t("Save")),
      note("Nothing is written to a radio automatically. A restore needs your confirmation and is verified by reading it back.")));
}

function msgTable(items, compact) {
  if (!items.length) return note("No messages.");
  return h("div", { class: "tablewrap" }, h("table", null, h("tbody", null, items.map((m) => h("tr", null,
    h("td", null, time(m.created_at)), h("td", null, m.direction === "in" ? `${m.src_ref} →` : `→ ${m.dst_ref}`),
    h("td", { dir: "auto" }, m.kind === "receipt" ? t("(receipt)") : m.text), h("td", null, statePill(m.state), " ", compact ? null : sim(m.simulated)))))));
}
function fmtDur(s) {
  s = Math.round(s); const d = Math.floor(s / 86400), hh = Math.floor(s % 86400 / 3600), m = Math.floor(s % 3600 / 60);
  return d ? `${d}d ${hh}h` : hh ? `${hh}h ${m}m` : `${m}m ${s % 60}s`;
}

function simPanel() {
  const st = Object.keys((S.status.radio.simulation || {}).stations || {});
  const who = h("select", null, st.map((c) => h("option", { value: c }, c)));
  const txt = h("input", { "data-keep": "simtxt", dir: "auto", placeholder: t("A station's message"), style: "flex:1;min-width:180px" });
  const r = S.status.radio;
  return h("div", null, h("section", { class: "card simpanel" }, h("h2", null, t("Simulation controls"), " ", sim(true)),
    h("div", { class: "row" }, who, txt,
      h("button", { class: "btn", onclick: () => act(() => api(`/sim/stations/${who.value}/send`, { method: "POST", body: { text: txt.value || "שלום מהשטח 73" } }), "The simulated station transmitted") }, t("Station sends")),
      h("button", { class: "btn", disabled: !r.arm_pending, onclick: () => act(() => api("/sim/operator/confirm", { method: "POST" }), "Host TX confirmed on the simulated radio") }, t("Radio operator: confirm Host TX")),
      h("button", { class: "btn ghost", onclick: () => act(() => api("/sim/fault/unplug", { method: "POST", body: { on: r.connection === "connected" } })) }, r.connection === "connected" ? t("Unplug radio") : t("Plug radio in"))),
    note("These buttons play the remote stations and the gateway radio's operator. They exist only in a simulated gateway.")), h("div", { style: "height:12px" }));
}

// ---- shell --------------------------------------------------------------------------------------------------------
function applyLang() {
  document.documentElement.lang = S.lang; document.documentElement.dir = S.lang === "he" ? "rtl" : "ltr";
  $("lang").textContent = S.lang === "he" ? "English" : "עברית"; $("logout").textContent = t("Sign out"); liveBadge();
}
function logout() { S.token = ""; sessionStorage.removeItem("m17gw.token"); if (S.ws) S.ws.close(); login(); }
function login() {
  $("nav").replaceChildren();
  const inp = h("input", { type: "password", placeholder: "m17gw_…", style: "width:100%", autocomplete: "off" });
  const go = () => { S.token = inp.value.trim(); sessionStorage.setItem("m17gw.token", S.token); start(); };
  inp.addEventListener("keydown", (e) => { if (e.key === "Enter") go(); });
  $("main").replaceChildren(h("div", { class: "login card" }, h("h1", null, t("Sign in")), inp,
    h("div", { class: "row", style: "margin-top:10px" }, h("button", { class: "btn", onclick: go }, t("Sign in"))),
    note("Use an API token. Create one on the gateway: m17link-gateway token create NAME ROLE")));
}
function route() {
  const m = location.hash.match(/^#token=(.+)$/);
  if (m) { S.token = decodeURIComponent(m[1]); sessionStorage.setItem("m17gw.token", S.token); history.replaceState(null, "", "#overview"); }
  const p = (location.hash || "#overview").slice(1);
  S.page = PAGES.some((x) => x[0] === p) ? p : "overview";
  $("nav").classList.remove("open");
  if (S.token) refresh(); else login();
}
function start() { if (!S.ws || S.ws.readyState > 1) connectWs(); route(); }
window.addEventListener("hashchange", route);
$("lang").onclick = () => { S.lang = S.lang === "he" ? "en" : "he"; localStorage.setItem("m17gw.lang", S.lang); applyLang(); refresh(); };
$("logout").onclick = logout;
$("menu").onclick = () => $("nav").classList.toggle("open");
applyLang();
route();
if (S.token) connectWs();
setInterval(() => { if (S.token && !S.wsOn) refresh(); }, 5000);
