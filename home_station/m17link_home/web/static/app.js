// SPDX-License-Identifier: MIT
// M17Link Home Station dashboard. Plain JavaScript, no framework, no CDN. Reads the station's REST API with a
// bearer token and follows live events over one WebSocket. It has no radio controls: nothing here can transmit.
"use strict";
(() => {
  const $ = (s, el = document) => el.querySelector(s);
  const $$ = (s, el = document) => [...el.querySelectorAll(s)];
  const store = () => (localStorage.getItem("m17hs.remember") === "1" ? localStorage : sessionStorage);
  const S = {
    token: localStorage.getItem("m17hs.token") || sessionStorage.getItem("m17hs.token") || "",
    lang: localStorage.getItem("m17hs.lang") || "", theme: localStorage.getItem("m17hs.theme") || "dark",
    user: null, page: "overview", ws: null, seq: 0, wsState: "offline", retry: 1000, refreshTimer: null,
    msg: { q: "", fwd: "", label: "", dup: "show", view: "inbox", items: [], next: null, total: 0, src: "" },
    st: { q: "", favorites: false }, logs: { level: "", items: [], next: null }, overview: null, simulated: false,
  };
  const PAGES = [["overview", "◉"], ["messages", "✉"], ["receiver", "📡"], ["stations", "☷"], ["telegram", "➤"],
    ["system", "♥"], ["diagnostics", "⚙"], ["logs", "≡"], ["backups", "⛁"], ["settings", "⚒"], ["about", "ⓘ"]];

  // ---- i18n ------------------------------------------------------------------------------------------------
  const t = (k) => (I18N[S.lang] && I18N[S.lang][k]) || I18N.en[k] || k;
  function applyLang() {
    const he = S.lang === "he";
    document.documentElement.lang = S.lang;
    document.documentElement.dir = he ? "rtl" : "ltr";
    $$("[data-t]").forEach((el) => { el.textContent = t(el.dataset.t); });
    $$("[data-lang-toggle]").forEach((b) => { b.textContent = he ? "English" : "עברית"; });
    $("#dlg-cancel").textContent = t("cancel");
    $("#dlg-ok").textContent = t("confirm");
    applyTheme();
  }
  function applyTheme() {
    document.documentElement.dataset.theme = S.theme;
    $$("[data-theme-toggle]").forEach((b) => { b.textContent = t(S.theme === "dark" ? "light" : "dark"); });
  }
  const esc = (s) => String(s ?? "").replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;",
    "'": "&#39;" }[c]));
  const iso = (s) => `<span class="ltr">${esc(s)}</span>`;
  const num = (n, d = 0) => (n === null || n === undefined ? "—" : Number(n).toLocaleString(S.lang === "he" ? "he-IL" : "en-GB",
    { maximumFractionDigits: d, minimumFractionDigits: d }));
  function when(s) {
    if (!s) return "—";
    const d = new Date(s);
    if (isNaN(d)) return esc(s);
    const loc = S.lang === "he" ? "he-IL" : "en-GB";
    const today = new Date().toDateString() === d.toDateString();
    return `<time class="ltr" datetime="${esc(s)}" title="${esc(d.toISOString())}">${esc(today ? d.toLocaleTimeString(loc)
      : d.toLocaleString(loc, { dateStyle: "short", timeStyle: "medium" }))}</time>`;
  }
  function dur(s) {
    if (s === null || s === undefined) return "—";
    s = Math.floor(s);
    const d = Math.floor(s / 86400), h = Math.floor((s % 86400) / 3600), m = Math.floor((s % 3600) / 60);
    return `<span class="ltr">${d ? d + "d " : ""}${h}h ${String(m).padStart(2, "0")}m</span>`;
  }
  const bytes = (b) => (b === null || b === undefined ? "—" : b > 1 << 20 ? `${num(b / (1 << 20), 1)} MB` :
    `${num(b / 1024, 1)} kB`);

  // ---- status pills: icon (dot) + text label + colour --------------------------------------------------------
  const RX_CLASS = { PACKET_VALID: "good", M17_DETECTED: "good", NO_M17_SYNC: "good", RECEIVING_IQ: "good",
    CONNECTED: "good", NOT_RESPONDING: "warning", IQ_STALLED: "warning", STARTING: "warning", UNKNOWN: "neutral" };
  const FWD_CLASS = { forwarded: "good", pending: "neutral", retrying: "warning", uncertain: "serious", failed: "critical",
    interrupted: "critical", filtered: "neutral", not_configured: "neutral" };
  const pill = (cls, text, big) => `<span class="pill ${cls}${big ? " big" : ""}"><span class="dot"></span>${esc(text)}</span>`;
  const rxPill = (st, big) => pill(RX_CLASS[st] || "critical", t("status_" + st) !== "status_" + st ? t("status_" + st) : st, big);
  const fwdPill = (st) => pill(FWD_CLASS[st] || "neutral", t("fwd_" + st));
  const labelTag = (l) => (l && l !== "LIVE" ? `<span class="tag sim">◆ ${esc(t("label_" + l))}</span>` :
    `<span class="tag">${esc(t("label_LIVE"))}</span>`);
  const healthPill = (h) => pill(h.status === "ok" ? "good" : h.status === "warning" ? "warning" : "critical",
    h.status === "ok" ? t("ok") : h.status === "warning" ? t("warning") : t("degraded"));

  // ---- API ---------------------------------------------------------------------------------------------------
  async function api(path, opts = {}) {
    const headers = { Authorization: `Bearer ${S.token}`, ...(opts.body && typeof opts.body === "string" ?
      { "Content-Type": "application/json" } : {}) };
    const r = await fetch(path, { ...opts, headers: { ...headers, ...(opts.headers || {}) } });
    if (r.status === 401) { logout(true); throw new Error("unauthorized"); }
    if (opts.raw) return r;
    const j = await r.json().catch(() => ({}));
    if (!r.ok) throw new Error((j.error && j.error.message) || `HTTP ${r.status}`);
    return j;
  }
  function toast(text) {
    const el = document.createElement("div");
    el.className = "toast bidi";
    el.textContent = text;
    $("#toasts").append(el);
    setTimeout(() => el.remove(), 4200);
  }
  function confirmDlg(title, html, okText) {
    return new Promise((res) => {
      const d = $("#dlg");
      $("#dlg-title").textContent = title;
      $("#dlg-body").innerHTML = html;
      $("#dlg-ok").textContent = okText || t("confirm");
      d.onclose = () => res(d.returnValue === "ok");
      d.showModal();
    });
  }

  // ---- login -------------------------------------------------------------------------------------------------
  async function login(tok, remember) {
    S.token = tok;
    const me = await api("/api/v1/auth/whoami");
    S.user = me;
    localStorage.setItem("m17hs.remember", remember ? "1" : "0");
    (remember ? localStorage : sessionStorage).setItem("m17hs.token", tok);
    $("#login").classList.add("hidden");
    $("#app").classList.remove("hidden");
    connectWs();
    route();
  }
  function logout(expired) {
    localStorage.removeItem("m17hs.token");
    sessionStorage.removeItem("m17hs.token");
    S.token = "";
    S.user = null;
    if (S.ws) { S.ws.onclose = null; S.ws.close(); S.ws = null; }
    $("#app").classList.add("hidden");
    $("#login").classList.remove("hidden");
    $("#login-err").textContent = expired ? "token expired, revoked or unknown" : "";
  }

  // ---- WebSocket: live updates with resume ----------------------------------------------------------------------
  function connectWs() {
    if (!S.token) return;
    const ws = new WebSocket(`${location.protocol === "https:" ? "wss" : "ws"}://${location.host}/api/v1/ws`);
    S.ws = ws;
    setConn("reconnecting");
    ws.onopen = () => ws.send(JSON.stringify({ type: "auth", token: S.token, since: S.seq || undefined }));
    ws.onmessage = (e) => {
      const m = JSON.parse(e.data);
      if (m.type === "hello") { setConn("live"); S.retry = 1000; S.seq = S.seq || m.seq; S.simulated = m.simulated; }
      else if (m.type === "event") { S.seq = m.seq; onEvent(m); }
      else if (m.type === "resync") { S.seq = m.seq || S.seq; toast(t("resync")); scheduleRefresh(0); }
      else if (m.type === "ping") ws.send("ping");
    };
    ws.onclose = (e) => {
      S.ws = null;
      setConn("offline");
      if (e.code === 4401) { logout(true); return; }
      setTimeout(connectWs, S.retry);
      S.retry = Math.min(S.retry * 2, 30000);
    };
  }
  function setConn(s) {
    S.wsState = s;
    $("#conn").innerHTML = pill(s === "live" ? "good" : s === "offline" ? "critical" : "warning", t(s));
  }
  const LIVE = { overview: ["message.received", "message.forwarding", "receiver.status", "station.health", "metrics.updated"],
    messages: ["message.received", "message.forwarding"], receiver: ["receiver.status", "event.logged"],
    stations: ["stations.updated"], telegram: ["message.forwarding", "telegram.status"], system: ["metrics.updated",
      "component.state"], logs: ["event.logged"], backups: ["backup.created"] };
  function onEvent(m) {
    if (m.event === "station.health") $("#health-pill").innerHTML = healthPill(m.data);
    if ((LIVE[S.page] || []).includes(m.event)) {
      if (S.page === "messages" && (S.msg.items.length > 60 || $("#content input:focus"))) return;
      scheduleRefresh(1500);
    }
  }
  function scheduleRefresh(ms) {
    if (S.refreshTimer) return;
    S.refreshTimer = setTimeout(() => { S.refreshTimer = null; load(true); }, ms);
  }

  // ---- router ------------------------------------------------------------------------------------------------
  function nav() {
    $("#nav").innerHTML = PAGES.map(([p, ic]) => `<a href="#/${p}" class="${p === S.page ? "active" : ""}"
      data-page="${p}"><span class="ic" aria-hidden="true">${ic}</span><span>${esc(t("nav_" + p))}</span>${p === "telegram" &&
      S.attention ? `<span class="count">${S.attention}</span>` : ""}</a>`).join("");
  }
  function route() {
    const p = (location.hash.replace(/^#\/?/, "") || "overview").split("?")[0];
    S.page = PAGES.some(([x]) => x === p) ? p : "overview";
    $("#side").classList.remove("open");
    nav();
    $("#page-title").textContent = t("nav_" + S.page);
    document.title = `${t("nav_" + S.page)} · ${t("product")}`;
    $("#content").innerHTML = (VIEWS[S.page].shell || (() => '<div id="pdata"></div>'))();
    VIEWS[S.page].bind && VIEWS[S.page].bind();
    load(false);
  }
  async function load(live) {
    try {
      await VIEWS[S.page].load(live);
    } catch (e) {
      if (String(e.message) !== "unauthorized") $("#pdata") && !live && ($("#pdata").innerHTML = `<div class="empty">${esc(t("error"))}: ${esc(e.message)}</div>`);
    }
  }
  const isAdmin = () => S.user && S.user.role === "admin";

  // ---- charts: single-series sparkline (one hue, 2 px line, hover crosshair + tooltip) -------------------------
  function spark(id, rows, key, unit, max) {
    const pts = rows.filter((r) => r[key] !== null && r[key] !== undefined).reverse();
    if (pts.length < 2) return `<div class="empty small">${esc(t("none"))}</div>`;
    const W = 300, H = 90, P = 4;
    const top = max || Math.max(...pts.map((r) => r[key])) * 1.1 || 1;
    const x = (i) => P + (i * (W - 2 * P)) / (pts.length - 1);
    const y = (v) => H - 14 - ((H - 22) * v) / top;
    const d = pts.map((r, i) => `${i ? "L" : "M"}${x(i).toFixed(1)},${y(r[key]).toFixed(1)}`).join("");
    SPARK[id] = { pts, key, unit, x, y, W, H };
    return `<div class="spark" data-spark="${id}"><svg viewBox="0 0 ${W} ${H}" preserveAspectRatio="none" role="img"
      aria-label="${esc(key)}"><line class="gridline" x1="0" x2="${W}" y1="${y(top / 2)}" y2="${y(top / 2)}"/>
      <line class="gridline" x1="0" x2="${W}" y1="${H - 14}" y2="${H - 14}"/><path class="line" d="${d}"/>
      <line class="cross hidden" y1="4" y2="${H - 14}"/><circle class="pt hidden" r="4"/>
      <text class="axis" x="${W - 2}" y="${H - 2}" text-anchor="end">${esc(num(top / 2, 0))}${esc(unit)} ┄</text></svg>
      <div class="tip hidden"></div></div>`;
  }
  const SPARK = {};
  function bindSparks() {
    $$("[data-spark]").forEach((el) => {
      const s = SPARK[el.dataset.spark];
      if (!s) return;
      const svg = $("svg", el), tip = $(".tip", el), cr = $(".cross", el), pt = $(".pt", el);
      el.onmousemove = (e) => {
        const r = svg.getBoundingClientRect();
        const fx = ((e.clientX - r.left) / r.width) * s.W;
        let i = Math.round(((fx - 4) / (s.W - 8)) * (s.pts.length - 1));
        i = Math.max(0, Math.min(s.pts.length - 1, i));
        const p = s.pts[i];
        cr.setAttribute("x1", s.x(i)); cr.setAttribute("x2", s.x(i));
        pt.setAttribute("cx", s.x(i)); pt.setAttribute("cy", s.y(p[s.key]));
        [cr, pt, tip].forEach((n) => n.classList.remove("hidden"));
        tip.innerHTML = `${esc(num(p[s.key], 1))}${esc(s.unit)} · ${when(p.at)}`;
        tip.style.left = `${(s.x(i) / s.W) * 100}%`;
        tip.style.top = `${(s.y(p[s.key]) / s.H) * 100}%`;
      };
      el.onmouseleave = () => [cr, pt, tip].forEach((n) => n.classList.add("hidden"));
    });
  }
  function meter(label, pct, valText, warnAt = 80, critAt = 95) {
    const cls = pct === null || pct === undefined ? "" : pct >= critAt ? "critical" : pct >= warnAt ? "warning" : "";
    return `<div class="meter"><div class="lbl"><span>${esc(label)}</span><b class="ltr">${valText}</b></div>
      <div class="bar ${cls}"><i data-w="${pct === null || pct === undefined ? 0 : Math.min(100, pct)}"></i></div></div>`;
  }
  const fillBars = () => $$(".bar > i[data-w]").forEach((i) => { i.style.width = `${i.dataset.w}%`; });

  // ---- message rendering ---------------------------------------------------------------------------------------
  function msgHtml(m) {
    return `<div class="msg${m.duplicate ? " dup" : ""}" data-id="${esc(m.id)}">
      <div><span class="who ltr">${esc(m.src)}</span>${m.alias ? `<span class="alias bidi">${esc(m.alias)}</span>` : ""}
        <span class="muted small"> → <span class="ltr">${esc(m.dst || "—")}</span></span></div>
      <div class="actions"><button class="btn small" data-copy="${esc(m.id)}">${esc(t("copy"))}</button></div>
      <div class="body bidi" dir="auto">${esc(m.text)}</div>
      <div class="meta">${when(m.received_at)} ${labelTag(m.label)} ${fwdPill(m.fwd_state)}
        ${m.duplicate ? `<span class="tag">${esc(t("duplicate_of"))}</span>` : ""}
        <span class="tag ltr">${esc(m.format)}</span><span title="${esc(m.validation)}">✔ ${esc(t("validation"))}</span>
        ${m.receiver ? `<span class="bidi">${esc(m.receiver)}</span>` : ""}
        ${m.level_dbfs !== null && m.level_dbfs !== undefined ? `<span class="ltr">${num(m.level_dbfs, 1)} dBFS</span>` : ""}
        ${m.fwd_detail ? `<span class="bidi small" title="${esc(m.fwd_detail)}">ⓘ ${esc(m.fwd_detail.slice(0, 90))}</span>` : ""}
      </div></div>`;
  }

  // ---- views -------------------------------------------------------------------------------------------------
  const VIEWS = {};
  VIEWS.overview = {
    async load() {
      const o = await api("/api/v1/overview");
      S.overview = o;
      $("#station-name").textContent = o.station.name;
      $("#health-pill").innerHTML = healthPill(o.health);
      $("#simbar").classList.toggle("hidden", !o.station.simulated);
      const tg = o.telegram || {};
      const h = o.host || {}, dk = o.disk || {}, net = o.network || {};
      const lm = o.last_message;
      $("#content").innerHTML = `<div class="grid g4 kpis">
        <div class="card kpi"><h2>${esc(t("receiver"))}</h2><div>${rxPill(o.receiver.status, true)}</div>
          <div class="s bidi">${esc(o.receiver.device || o.receiver.detail || "")}</div></div>
        <div class="card kpi"><h2>${esc(t("messages_today"))}</h2><div class="v">${num(o.today.messages)}</div>
          <div class="s">${num(o.today.unique)} ${esc(t("unique"))} · ${num(o.today.forwarded)} ${esc(t("forwarded"))}</div></div>
        <div class="card kpi"><h2>${esc(t("telegram"))}</h2><div>${tg.configured ? pill(tg.state === "TELEGRAM_ERROR" ?
          "critical" : "good", tg.state === "TELEGRAM_ERROR" ? t("error") : t("ok"), true) : pill("neutral", t("disabled"), true)}</div>
          <div class="s">${esc(t("queue"))}: ${num(tg.queue_depth)} · ${esc(t("tg_mode"))}: <span class="ltr">${esc(tg.mode || "—")}</span></div></div>
        <div class="card kpi"><h2>${esc(t("uptime"))}</h2><div class="v">${dur(o.station.uptime_s)}</div>
          <div class="s">${esc(t("version"))} <span class="ltr">${esc(o.station.version)}</span> · ${esc(o.station.profile ===
          "gateway" ? t("gateway_profile") : t("receive_only"))}</div></div></div>
      <div class="grid g3 section">
        <div class="card"><h2>${esc(t("last_message"))}</h2>${lm ? `<div class="list">${msgHtml(lm)}</div>` :
          `<div class="empty">${esc(t("no_messages"))}</div>`}</div>
        <div class="card"><h2>${esc(t("system"))}</h2>
          ${meter(t("cpu"), h.cpu_pct, `${num(h.cpu_pct, 0)}%`)}${meter(t("memory"), h.mem_pct, `${num(h.mem_pct, 0)}%`)}
          ${meter(t("temperature"), h.temp_c === null ? null : h.temp_c, h.temp_c === null ? "—" : `${num(h.temp_c, 1)} °C`, 70, 80)}
          ${meter(t("storage"), dk.pct, `${num(dk.pct, 0)}% · ${num(dk.free_mb)} MB ${esc(t("disk_free"))}`, dk.warn_pct, dk.critical_pct)}
          <div class="row small muted">${esc(t("network"))}: ${pill(net.status === "ok" ? "good" : net.status === "local_only" ?
            "warning" : "critical", net.status === "ok" ? t("ok") : net.status || "—")}
            ${(net.interfaces || []).filter((i) => i.state === "up").map((i) => `<span class="tag ltr">${esc(i.name)}</span>`).join(" ")}</div></div>
        <div class="card"><h2>${esc(t("health"))}</h2>
          ${o.health.problems.length + o.health.warnings.length === 0 ? `<p>${pill("good", t("all_ok"))}</p>` :
            `<ul class="small bidi">${o.health.problems.map((p) => `<li>${pill("critical", t("degraded"))} ${esc(p)}</li>`).join("")}
            ${o.health.warnings.map((p) => `<li>${pill("warning", t("warning"))} ${esc(p)}</li>`).join("")}</ul>`}
          <h2 class="section">${esc(t("hardware"))}</h2>
          ${(o.hardware || []).length ? o.hardware.map((x) => `<span class="tag">${esc(x.model)}</span>`).join(" ") :
            `<span class="muted small">${esc(t("no_hardware"))}</span>`}
          <h2 class="section">${esc(t("components"))}</h2>
          <div class="row">${o.components.map((c) => pill(c.state === "running" ? "good" : c.state === "backing_off" ?
            "warning" : "critical", c.name)).join(" ")}</div></div></div>
      <div class="card section"><h2>${esc(t("recent_alerts"))}</h2>${o.recent.length ? `<div class="table-wrap"><table class="log">
        <tbody>${o.recent.map((e) => `<tr><td class="when">${when(e.at)}</td><td>${pill(e.level === "error" ? "critical" :
        "warning", e.level)}</td><td>${esc(e.component)}</td><td class="bidi">${esc(e.text)}</td></tr>`).join("")}</tbody></table></div>`
        : `<div class="muted">${esc(t("none"))}</div>`}</div>`;
      fillBars();
      bindCopy();
    },
  };

  VIEWS.messages = {
    shell: () => `<div class="filters">
      <input class="input grow" id="mq" type="search" placeholder="${esc(t("search"))}" value="${esc(S.msg.q)}">
      <select class="input" id="mfwd"><option value="">${esc(t("all_states"))}</option>${["forwarded", "pending", "retrying",
        "uncertain", "failed", "interrupted", "filtered", "not_configured"].map((s) => `<option value="${s}"${S.msg.fwd === s ?
        " selected" : ""}>${esc(t("fwd_" + s))}</option>`).join("")}</select>
      <select class="input" id="mlabel"><option value="">${esc(t("all_labels"))}</option>${["LIVE", "SIMULATED", "REPLAY",
        "SYNTHETIC"].map((s) => `<option value="${s}"${S.msg.label === s ? " selected" : ""}>${esc(t("label_" + s))}</option>`).join("")}</select>
      <select class="input" id="mdup">${["show", "hide", "only"].map((s) => `<option value="${s}"${S.msg.dup === s ?
        " selected" : ""}>${esc(t(s + "_dups"))}</option>`).join("")}</select>
      <span class="seg"><button data-view="inbox" class="${S.msg.view === "inbox" ? "on" : ""}">${esc(t("inbox"))}</button>
        <button data-view="conv" class="${S.msg.view === "conv" ? "on" : ""}">${esc(t("conversations"))}</button></span>
      ${isAdmin() ? `<button class="btn" id="mexport">${esc(t("export"))}</button>` : ""}</div>
      ${S.msg.src ? `<div class="row small section">${esc(t("station"))}: <b class="ltr">${esc(S.msg.src)}</b>
        <button class="btn small" id="mclear">✕</button></div>` : ""}
      <div id="pdata"></div>`,
    bind() {
      let deb;
      $("#mq").oninput = (e) => { clearTimeout(deb); deb = setTimeout(() => { S.msg.q = e.target.value; load(false); }, 300); };
      $("#mfwd").onchange = (e) => { S.msg.fwd = e.target.value; load(false); };
      $("#mlabel").onchange = (e) => { S.msg.label = e.target.value; load(false); };
      $("#mdup").onchange = (e) => { S.msg.dup = e.target.value; load(false); };
      $$("[data-view]").forEach((b) => { b.onclick = () => { S.msg.view = b.dataset.view; route(); }; });
      if ($("#mclear")) $("#mclear").onclick = () => { S.msg.src = ""; route(); };
      if ($("#mexport")) $("#mexport").onclick = exportMessages;
    },
    async load(live, more) {
      if (S.msg.view === "conv" && !S.msg.src) {
        const c = await api("/api/v1/conversations");
        $("#pdata").innerHTML = c.items.length ? `<div class="card table-wrap"><table><thead><tr><th>${esc(t("callsign"))}</th>
          <th>${esc(t("name_alias"))}</th><th class="num">${esc(t("count"))}</th><th>${esc(t("last_seen"))}</th>
          <th class="hide-sm">${esc(t("last_message"))}</th><th>${esc(t("attention"))}</th></tr></thead><tbody>${c.items.map((r) =>
          `<tr><td><a href="#/messages" class="ltr" data-src="${esc(r.callsign)}">${r.favorite ? "★ " : ""}${esc(r.callsign)}</a></td>
          <td class="bidi">${esc(r.alias || "")}</td><td class="num">${num(r.messages)}</td><td>${when(r.last_at)}</td>
          <td class="hide-sm bidi">${esc(r.last ? r.last.text : "")}</td><td>${r.attention ? pill("critical", String(r.attention))
          : ""}</td></tr>`).join("")}</tbody></table></div>` : `<div class="empty">${esc(t("no_messages"))}</div>`;
        $$("[data-src]").forEach((a) => { a.onclick = (e) => { e.preventDefault(); S.msg.src = a.dataset.src; S.msg.view = "inbox"; route(); }; });
        return;
      }
      const p = new URLSearchParams({ q: S.msg.q, fwd: S.msg.fwd, label: S.msg.label, dup: S.msg.dup, src: S.msg.src,
        limit: 50 });
      if (more && S.msg.next) p.set("before", S.msg.next);
      const r = await api(`/api/v1/messages?${p}`);
      S.msg.items = more ? S.msg.items.concat(r.items) : r.items;
      S.msg.next = r.next;
      S.msg.total = r.total;
      $("#pdata").innerHTML = `<div class="card list">${S.msg.items.length ? S.msg.items.map(msgHtml).join("") :
        `<div class="empty">${esc(t("no_messages"))}</div>`}</div>
        <div class="row between section small muted"><span>${esc(t("showing"))} ${num(S.msg.items.length)} ${esc(t("of"))}
        ${num(S.msg.total)}</span>${S.msg.next ? `<button class="btn" id="mmore">${esc(t("load_more"))}</button>` : ""}</div>`;
      if ($("#mmore")) $("#mmore").onclick = () => VIEWS.messages.load(false, true);
      bindCopy();
    },
  };
  function bindCopy() {
    $$("[data-copy]").forEach((b) => {
      b.onclick = async () => {
        const el = b.closest(".msg");
        const text = $(".body", el).textContent;
        try { await navigator.clipboard.writeText(text); } catch (_) {
          const r = document.createRange(); r.selectNodeContents($(".body", el));
          const s = getSelection(); s.removeAllRanges(); s.addRange(r); document.execCommand("copy");
        }
        b.textContent = t("copied");
        setTimeout(() => { b.textContent = t("copy"); }, 1500);
      };
    });
  }
  async function exportMessages() {
    const html = `<p class="bidi">${esc(t("export_text"))}</p><div class="field"><label>${esc(t("format"))}</label>
      <select class="input" id="xfmt"><option value="json">JSON</option><option value="csv">CSV</option></select></div>`;
    const d = $("#dlg");
    const pending = confirmDlg(t("export_title"), html, t("export_json"));
    const fmtSel = $("#xfmt");
    if (!(await pending)) return;
    const body = JSON.stringify({ confirm: true, format: fmtSel.value, q: S.msg.q, fwd: S.msg.fwd, label: S.msg.label,
      src: S.msg.src });
    const r = await api("/api/v1/messages/export", { method: "POST", body, raw: true });
    if (!r.ok) { toast(t("error")); return; }
    const blob = await r.blob();
    const a = document.createElement("a");
    a.href = URL.createObjectURL(blob);
    a.download = (r.headers.get("content-disposition") || "").split('filename="')[1]?.replace('"', "") || "messages";
    a.click();
    setTimeout(() => URL.revokeObjectURL(a.href), 5000);
    void d;
  }

  VIEWS.receiver = {
    async load() {
      const r = await api("/api/v1/receiver");
      const rx = r.receiver || {}, w = r.worker || {}, st = rx.stages || {};
      const hw = (r.hardware && r.hardware.items) || [];
      const stages = ["iq_blocks", "rf_detected", "m17_sync", "lsf_valid", "crc_valid", "crc_fail", "message_decoded",
        "duplicates", "discontinuities"];
      const maxStage = Math.max(1, ...stages.slice(1).map((k) => st[k] || 0));
      $("#content").innerHTML = `<div class="grid g3">
        <div class="card"><h2>${esc(t("rx_status"))}</h2><p>${rxPill(r.status, true)}</p><p class="bidi small">${esc(r.detail || "")}</p>
          <dl class="kv"><dt>${esc(t("device"))}</dt><dd class="bidi">${esc(rx.device || "—")}</dd>
          <dt>${esc(t("source"))}</dt><dd class="ltr">${esc(rx.source || r.adapter || "—")}</dd>
          <dt>${esc(t("channel"))}</dt><dd class="ltr">${rx.channel_hz ? num(rx.channel_hz / 1e6, 4) + " MHz" : "—"}</dd>
          <dt>${esc(t("sample_rate"))}</dt><dd class="ltr">${rx.rate ? num(rx.rate / 1e3, 0) + " kS/s" : "—"}</dd>
          <dt>${esc(t("iq_samples"))}</dt><dd class="ltr">${num(rx.iq_samples)}</dd>
          <dt>${esc(t("signal"))}</dt><dd class="ltr">${rx.level_dbfs !== null && rx.level_dbfs !== undefined ?
            `${num(rx.level_dbfs, 1)} dBFS` : "—"}</dd></dl>
          <p class="note">${esc(t("rx_note"))}</p></div>
        <div class="card"><h2>${esc(t("signal_path"))}</h2><div class="funnel">${stages.map((k) => `<span class="ltr small">${k}</span>
          <div class="bar"><i data-w="${k === "iq_blocks" ? 100 : Math.round((100 * (st[k] || 0)) / maxStage)}"></i></div>
          <b class="ltr">${num(st[k] || 0)}</b>`).join("")}</div></div>
        <div class="card"><h2>${esc(t("worker"))}</h2><dl class="kv"><dt>${esc(t("state"))}</dt><dd>${esc(w.state || "—")}</dd>
          <dt>${esc(t("heartbeat"))}</dt><dd class="ltr">${r.heartbeat_age_s !== undefined ? `${num(r.heartbeat_age_s, 1)} ${esc(t("seconds_ago"))}` : "—"}</dd>
          <dt>${esc(t("restarts"))}</dt><dd>${num(w.restarts)}</dd><dt>${esc(t("lock"))}</dt><dd class="ltr">${esc(w.lock || "—")}</dd>
          <dt>PID</dt><dd class="ltr">${esc(w.pid || "—")}</dd><dt>${esc(t("version"))}</dt><dd class="ltr">${esc(w.version || "—")}</dd></dl>
          ${r.sim ? `<h2 class="section">${esc(t("sim_controls"))}</h2><div class="row">${isAdmin() ? ["disconnect", "reconnect",
            "telegram-outage", "telegram-restore", "telegram-timeout", "burst", "restart", "crash"].map((a) =>
            `<button class="btn small" data-sim="${a}">${esc(a)}</button>`).join("") : `<span class="muted small">${esc(t("admin_only"))}</span>`}</div>` : ""}</div></div>
      <div class="grid g2 section"><div class="card"><h2>${esc(t("receiver_events"))}</h2><div class="table-wrap"><table class="log"><tbody>
        ${(r.events || []).map((e) => `<tr><td class="when">${when(e.at)}</td><td>${pill(e.level === "error" ? "critical" : e.level ===
          "warning" ? "warning" : "neutral", e.level)}</td><td class="bidi">${esc(e.text)}</td></tr>`).join("") ||
          `<tr><td>${esc(t("none"))}</td></tr>`}</tbody></table></div></div>
        <div class="card"><h2>${esc(t("discovery"))}</h2>${hw.length ? `<div class="table-wrap"><table class="log"><tbody>${hw.map((i) =>
          `<tr><td>${pill(i.level === "ok" ? "good" : i.level === "problem" ? "critical" : i.level === "warning" ? "warning" :
          "neutral", i.level)}</td><td>${esc(i.what)}</td><td class="small muted ltr">${esc(i.detail)}</td></tr>`).join("")}</tbody></table></div>`
          : `<div class="muted">…</div>`}</div></div>`;
      fillBars();
      $$("[data-sim]").forEach((b) => { b.onclick = async () => { await api(`/api/v1/sim/${b.dataset.sim}`, { method: "POST" });
        toast(`SIMULATED: ${b.dataset.sim}`); scheduleRefresh(800); }; });
    },
  };

  VIEWS.stations = {
    shell: () => `<div class="filters"><input class="input grow" id="sq" type="search" placeholder="${esc(t("search"))}"
      value="${esc(S.st.q)}"><label class="row small"><input type="checkbox" id="sfav"${S.st.favorites ? " checked" : ""}>
      ${esc(t("favorites"))}</label><button class="btn" id="sexp">${esc(t("export_json"))}</button>
      ${isAdmin() ? `<label class="btn">${esc(t("import"))}<input type="file" id="simp" accept="application/json" class="hidden"></label>` : ""}</div>
      <div id="pdata"></div><div id="mapcard"></div>`,
    bind() {
      let deb;
      $("#sq").oninput = (e) => { clearTimeout(deb); deb = setTimeout(() => { S.st.q = e.target.value; load(false); }, 300); };
      $("#sfav").onchange = (e) => { S.st.favorites = e.target.checked; load(false); };
      $("#sexp").onclick = async () => {
        // positions leave the station only after an explicit confirmation (Phase 16)
        let q = "";
        const P = await api("/api/v1/location-policy");
        if (P.export_coordinates && await confirmDlg(t("export_json"), `<p class="bidi">${esc(t("export_loc_q"))}</p>`, t("export_loc_yes")))
          q = "?include_locations=true";
        const r = await api("/api/v1/stations-export" + q, { raw: true });
        const blob = await r.blob(), kept = q ? 0 : JSON.parse(await blob.text()).positions_withheld;
        const a = document.createElement("a"); a.href = URL.createObjectURL(blob); a.download = "m17link-stations.json"; a.click();
        if (kept) toast(`${t("loc_not_in_file")}: ${num(kept)}`);
      };
      if ($("#simp")) $("#simp").onchange = async (e) => {
        const f = e.target.files[0]; if (!f) return;
        try { const r = await api("/api/v1/stations/import", { method: "POST", body: await f.text() });
          toast(`${t("saved")}: ${r.imported}`); load(false); } catch (err) { toast(`${t("error")}: ${err.message}`); }
      };
    },
    async load() {
      const p = new URLSearchParams({ q: S.st.q, favorites: S.st.favorites });
      const r = await api(`/api/v1/stations?${p}`);
      const L = r.location || {};
      S.st.locOn = !!L.enabled;
      const mapHref = L.map_url ? `${L.map_url}?lang=${encodeURIComponent(S.lang || "en")}&home=${encodeURIComponent(location.origin + "/#/stations")}` : "";
      $("#mapcard").innerHTML = !L.enabled
        ? `<div class="card section placeholder"><h2>${esc(t("location"))} · ${pill("neutral", t("loc_hidden"))}</h2>
           <p class="muted small bidi">${esc(t("loc_hidden_text"))}</p></div>`
        : L.map_url
        ? `<div class="card section"><h2>${esc(t("map_title"))} · ${pill("good", t("enabled"))}</h2>
           <p class="muted small bidi">${esc(t("map_on_text"))}</p><p><a class="btn" href="${esc(mapHref)}" rel="noopener noreferrer">${esc(t("open_map"))}</a>
           <code class="ltr small">m17link.location.v1</code></p></div>`
        : `<div class="card section placeholder"><h2>${esc(t("map_title"))} · ${pill("neutral", t("disabled"))}</h2>
           <p class="muted small bidi">${esc(t("map_text"))}</p><code class="ltr">[integrations] station_map = true</code></div>`;
      const locCell = (s) => {
        const l = s.location;
        if (!l) return "—";
        if (l.position_withheld) return pill("neutral", t("loc_hidden"));
        const tag = !l.fix_valid ? pill("warning", t(l.position_source === "fixed" ? "loc_typed" : "loc_nofix"))
          : l.fresh ? pill("good", t("loc_fresh")) : pill("neutral", t("loc_stale"));
        return `<span class="ltr small">${num(l.latitude, 5)}, ${num(l.longitude, 5)}</span> ${tag}
          <div class="small muted">${when(l.age_basis === "fix_time" ? l.fix_time : l.received_at)} · ${esc(t(l.age_basis === "fix_time" ? "loc_fix_time" : "loc_received"))} · <span class="ltr">${esc(l.position_source)}</span></div>`;
      };
      $("#pdata").innerHTML = r.items.length ? `<div class="card table-wrap"><table><thead><tr><th></th><th>${esc(t("callsign"))}</th>
        <th>${esc(t("name_alias"))}</th><th class="hide-sm">${esc(t("first_seen"))}</th><th>${esc(t("last_seen"))}</th>
        <th class="num">${esc(t("count"))}</th><th class="hide-sm">${esc(t("last_message"))}</th><th class="hide-sm">${esc(t("receiver_name"))}</th>
        <th class="num hide-sm">${esc(t("best_level"))}</th><th class="num hide-sm">${esc(t("battery"))}</th>${S.st.locOn ? `<th>${esc(t("location"))}</th>` : ""}<th></th></tr></thead><tbody>
        ${r.items.map((s) => `<tr><td><button class="star${s.favorite ? " on" : ""}" data-fav="${esc(s.callsign)}" ${isAdmin() ? "" :
          "disabled"} aria-label="${esc(t("favorite"))}">★</button></td><td><span class="ltr"><b>${esc(s.callsign)}</b></span>
          ${s.simulated ? labelTag("SIMULATED") : ""}</td><td class="bidi">${esc(s.alias)}${s.notes ? `<div class="small muted bidi">${esc(s.notes)}</div>` : ""}</td>
          <td class="hide-sm">${when(s.first_seen)}</td><td>${when(s.last_seen)}</td><td class="num">${num(s.messages)}</td>
          <td class="hide-sm bidi">${esc(s.last_message)}</td><td class="hide-sm small bidi">${esc(s.last_receiver)}</td>
          <td class="num hide-sm ltr">${s.best_level_dbfs !== null ? num(s.best_level_dbfs, 1) + " dBFS" : "—"}</td>
          <td class="num hide-sm ltr">${s.battery_pct !== null && s.battery_pct !== undefined ? num(s.battery_pct) + "%" : s.battery_mv ?
            num(s.battery_mv / 1000, 2) + " V" : "—"}</td>${S.st.locOn ? `<td>${locCell(s)}</td>` : ""}
          <td>${isAdmin() ? `<button class="btn small" data-edit="${esc(s.callsign)}">${esc(t("edit"))}</button>` : ""}</td></tr>`).join("")}
        </tbody></table></div>` : `<div class="empty">${esc(t("none"))}</div>`;
      const byCall = Object.fromEntries(r.items.map((s) => [s.callsign, s]));
      $$("[data-fav]").forEach((b) => { b.onclick = async () => { const s = byCall[b.dataset.fav];
        await api(`/api/v1/stations/${encodeURIComponent(s.callsign)}`, { method: "PATCH", body: JSON.stringify({ favorite: !s.favorite }) });
        load(false); }; });
      $$("[data-edit]").forEach((b) => { b.onclick = async () => {
        const s = byCall[b.dataset.edit];
        const pending = confirmDlg(`${t("edit")} · ${s.callsign}`, `<div class="field"><label>${esc(t("name_alias"))}</label>
          <input class="input bidi" id="ealias" maxlength="64" value="${esc(s.alias)}"></div><div class="field"><label>${esc(t("notes"))}</label>
          <textarea class="input bidi" id="enotes" rows="3" maxlength="1000">${esc(s.notes)}</textarea></div>`, t("save"));
        const al = $("#ealias"), nt = $("#enotes");
        if (!(await pending)) return;
        await api(`/api/v1/stations/${encodeURIComponent(s.callsign)}`, { method: "PATCH", body: JSON.stringify({ alias: al.value,
          notes: nt.value }) });
        toast(t("saved")); load(false); }; });
    },
  };

  VIEWS.telegram = {
    async load() {
      const g = await api("/api/v1/telegram");
      S.attention = (g.attention || []).length;
      nav();
      const c = g.counters || {}, cf = g.config || {};
      $("#content").innerHTML = `<p class="note bidi">${esc(t("tg_note"))}</p><div class="grid g4 kpis section">
        <div class="card kpi"><h2>${esc(t("tg_state"))}</h2>${g.configured ? pill(g.state === "TELEGRAM_ERROR" ? "critical" :
          g.state === "TELEGRAM_SENDING" ? "neutral" : "good", g.state, true) : pill("neutral", t("disabled"), true)}
          <div class="s">${esc(t("tg_mode"))}: <span class="ltr">${esc(g.mode || "—")}</span></div></div>
        <div class="card kpi"><h2>${esc(t("queue"))}</h2><div class="v">${num(g.queue_depth)}</div></div>
        <div class="card kpi"><h2>${esc(t("last_ok"))}</h2><div class="v small">${when(g.last_ok)}</div></div>
        <div class="card kpi"><h2>${esc(t("forwarded"))}</h2><div class="v">${num(c.api_accepted)}</div>
          <div class="s">${esc(t("retries"))} ${num(c.retries)} · ${esc(t("uncertain"))} ${num(c.uncertain)} · ${esc(t("rate_limited"))}
          ${num(g.rate_limited)}</div></div></div>
      <div class="grid g2 section"><div class="card"><h2>${esc(t("config_valid"))}</h2><dl class="kv">
        <dt>enabled</dt><dd>${cf.enabled ? "✔" : "✘"}</dd><dt>chat</dt><dd>${cf.chat_configured ? "✔" : "✘"}</dd>
        <dt>token file</dt><dd>${cf.token_file_set ? "✔ (" + esc(t("admin_only")) + ")" : "—"}</dd>
        <dt>${esc(t("allow_list"))}</dt><dd>${num(cf.allowed_sources)}</dd>
        <dt>${esc(t("config_check"))}</dt><dd class="bidi">${(cf.problems || []).length ? cf.problems.map(esc).join("; ") : pill("good", t("ok"))}</dd></dl>
        <h2 class="section">${esc(t("messages_today"))}</h2><div class="row">${Object.entries(g.today || {}).map(([k, v]) =>
          `${fwdPill(k)} <b>${num(v)}</b>`).join(" ") || esc(t("none"))}</div></div>
        <div class="card"><h2>${esc(t("recent_errors"))}</h2>${(g.recent_errors || []).length ? `<table class="log"><tbody>${g.recent_errors
          .slice().reverse().map((e) => `<tr><td class="when">${when(e.at)}</td><td class="ltr">${esc(e.kind)}</td><td class="small">${esc(e.error)}</td></tr>`)
          .join("")}</tbody></table>` : `<div class="muted">${esc(t("none"))}</div>`}
          ${g.last_error ? `<p class="small muted">${esc(g.last_error)}</p>` : ""}</div></div>
      <div class="card section"><h2>${esc(t("attention"))}</h2>${(g.attention || []).length ? `<div class="list">${g.attention.map(msgHtml).join("")}</div>`
        : `<div class="muted">${esc(t("none"))}</div>`}</div>`;
      bindCopy();
    },
  };

  VIEWS.system = {
    async load() {
      const s = await api("/api/v1/system");
      const h = s.host || {}, d = s.disk || {}, db = s.database || {}, p = s.process || {};
      const thr = h.throttled;
      $("#content").innerHTML = `<div class="grid g3"><div class="card"><h2>${esc(t("cpu"))} · ${esc(t("history"))}</h2>
        ${spark("cpu", s.samples, "cpu_pct", "%", 100)}<div class="small muted">${esc(t("load"))} <span class="ltr">${num(h.load1, 2)}</span></div></div>
        <div class="card"><h2>${esc(t("memory"))} · ${esc(t("history"))}</h2>${spark("mem", s.samples, "mem_pct", "%", 100)}
          <div class="small muted">RSS <span class="ltr">${num((p.vmrss_kb || 0) / 1024, 1)} MB</span> · threads ${num(p.threads)} · fds ${num(p.fds)}</div></div>
        <div class="card"><h2>${esc(t("temperature"))} · ${esc(t("history"))}</h2>${spark("temp", s.samples, "temp_c", "°C", 90)}
          <div class="small muted">${thr ? (thr.under_voltage_now || thr.throttled_now ? pill("critical", "throttled / under-voltage") :
            pill("good", "no throttling")) : esc(t("unknown"))}</div></div></div>
      <div class="grid g3 section"><div class="card"><h2>${esc(t("storage"))}</h2>${meter(t("storage"), d.pct, `${num(d.pct, 0)}%`, d.warn_pct, d.critical_pct)}
        <dl class="kv"><dt>${esc(t("disk_free"))}</dt><dd class="ltr">${num(d.free_mb)} MB</dd><dt>${esc(t("state"))}</dt><dd>${pill(d.level === "ok" ? "good" :
          d.level === "warning" ? "warning" : "critical", d.level)}</dd></dl></div>
        <div class="card"><h2>${esc(t("database"))}</h2><dl class="kv"><dt>size</dt><dd class="ltr">${bytes(db.bytes)} (+WAL ${bytes(db.wal_bytes)})</dd>
          <dt>${esc(t("messages"))}</dt><dd>${num(db.messages)}</dd><dt>schema</dt><dd>${esc(db.schema)}</dd>
          <dt>${esc(t("integrity"))}</dt><dd>${db.integrity && db.integrity.result ? pill(db.integrity.result === "ok" ? "good" : "critical",
            db.integrity.result) : "—"}</dd><dt>writes</dt><dd>${db.writes_paused ? pill("critical", db.writes_paused) : num(db.writes)}</dd></dl></div>
        <div class="card"><h2>${esc(t("network"))}</h2><dl class="kv">${(s.network.interfaces || []).map((i) => `<dt class="ltr">${esc(i.name)}</dt>
          <dd>${pill(i.state === "up" ? "good" : "neutral", i.state)} <span class="small muted">${esc(i.kind)}</span></dd>`).join("")}
          <dt>default route</dt><dd>${s.network.default_route ? "✔" : "✘"}</dd></dl></div></div>
      <div class="grid g2 section"><div class="card"><h2>${esc(t("components"))}</h2><div class="table-wrap"><table><thead><tr><th>${esc(t("component"))}</th>
        <th>${esc(t("state"))}</th><th class="num">runs</th><th class="num">fail</th><th class="hide-sm">${esc(t("error"))}</th><th></th></tr></thead><tbody>
        ${s.components.map((c) => `<tr><td class="ltr">${esc(c.name)}</td><td>${pill(c.state === "running" ? "good" : c.state === "backing_off" ?
          "warning" : "critical", c.state)}</td><td class="num">${num(c.runs)}</td><td class="num">${num(c.total_failures)}</td>
          <td class="hide-sm small">${esc(c.last_error)}</td><td>${isAdmin() ? `<button class="btn small" data-restart="${esc(c.name)}">${esc(t("restart"))}</button>` : ""}</td></tr>`).join("")}
        </tbody></table></div></div>
        <div class="card"><h2>${esc(t("units"))}</h2>${s.units.length ? `<table><tbody>${s.units.map((u) => `<tr><td class="ltr">${esc(u.unit)}</td>
          <td>${pill(u.active === "active" ? "good" : u.active === "unknown" ? "neutral" : "critical", u.active)}</td><td class="small muted">${esc(u.sub || u.detail || "")}
          ${u.restarts !== null && u.restarts !== undefined ? `· ${esc(t("restarts"))} ${num(u.restarts)}` : ""}${u.process ? ` · RSS ${num(u.process.vmrss_kb / 1024, 1)} MB` : ""}</td></tr>`).join("")}</tbody></table>`
          : `<div class="muted">${esc(t("none"))}</div>`}
          <dl class="kv section"><dt>${esc(t("ws_clients"))}</dt><dd>${num(s.bus.ws_clients)}</dd><dt>${esc(t("events_dropped"))}</dt><dd>${num(s.bus.dropped)}</dd></dl></div></div>`;
      fillBars(); bindSparks();
      $$("[data-restart]").forEach((b) => { b.onclick = async () => {
        if (!(await confirmDlg(t("restart"), `<p class="bidi">${esc(t("restart_confirm"))}</p>`))) return;
        await api(`/api/v1/admin/components/${b.dataset.restart}/restart`, { method: "POST", body: JSON.stringify({ confirm: true }) });
        toast(`${t("restart")}: ${b.dataset.restart}`); scheduleRefresh(500); }; });
    },
  };

  VIEWS.diagnostics = {
    async load() {
      const r = await api("/api/v1/discovery");
      const items = r.items || [];
      $("#content").innerHTML = `<div class="card"><h2>${esc(t("diag_bundle"))}</h2><p class="small muted bidi">${esc(t("diag_text"))}</p>
        ${isAdmin() ? `<button class="btn primary" id="dgen">${esc(t("download"))}</button>` : `<span class="muted">${esc(t("admin_only"))}</span>`}</div>
        <div class="card section"><h2>${esc(t("discovery"))} <span class="muted small">${when(r.at)}</span></h2>
        <p class="small muted">read only: nothing was opened, changed or started</p><div class="table-wrap"><table class="log"><tbody>
        ${items.map((i) => `<tr><td>${pill(i.level === "ok" ? "good" : i.level === "problem" ? "critical" : i.level === "warning" ? "warning" :
          "neutral", i.level)}</td><td class="ltr small">${esc(i.section)}</td><td>${esc(i.what)}</td><td class="small ltr">${esc(i.detail)}
          ${i.fix ? `<div class="muted">→ ${esc(i.fix)}</div>` : ""}</td></tr>`).join("")}</tbody></table></div></div>`;
      if ($("#dgen")) $("#dgen").onclick = async () => {
        const d = await api("/api/v1/diagnostics");
        const a = document.createElement("a");
        a.href = URL.createObjectURL(new Blob([JSON.stringify(d, null, 1)], { type: "application/json" }));
        a.download = `m17link-home-diagnostics-${Date.now()}.json`; a.click();
      };
    },
  };

  VIEWS.logs = {
    shell: () => `<div class="filters"><select class="input" id="llevel"><option value="">${esc(t("all_levels"))}</option>
      <option value="warning,error"${S.logs.level === "warning,error" ? " selected" : ""}>${esc(t("warnings_errors"))}</option>
      <option value="error"${S.logs.level === "error" ? " selected" : ""}>${esc(t("errors_only"))}</option></select></div><div id="pdata"></div>`,
    bind() { $("#llevel").onchange = (e) => { S.logs.level = e.target.value; load(false); }; },
    async load(live, more) {
      const p = new URLSearchParams({ level: S.logs.level, limit: 100 });
      if (more && S.logs.next) p.set("before", S.logs.next);
      const r = await api(`/api/v1/events?${p}`);
      S.logs.items = more ? S.logs.items.concat(r.items) : r.items;
      S.logs.next = r.next;
      $("#pdata").innerHTML = `<div class="card table-wrap"><table class="log"><thead><tr><th>${esc(t("time"))}</th><th>${esc(t("level"))}</th>
        <th>${esc(t("component"))}</th><th>${esc(t("text"))}</th></tr></thead><tbody>${S.logs.items.map((e) => `<tr><td class="when">${when(e.at)}</td>
        <td>${pill(e.level === "error" ? "critical" : e.level === "warning" ? "warning" : "neutral", e.level)}</td><td class="ltr">${esc(e.component)}</td>
        <td class="bidi">${esc(e.text)}</td></tr>`).join("")}</tbody></table></div>
        ${S.logs.next ? `<div class="section"><button class="btn" id="lmore">${esc(t("load_more"))}</button></div>` : ""}`;
      if ($("#lmore")) $("#lmore").onclick = () => VIEWS.logs.load(false, true);
    },
  };

  VIEWS.backups = {
    async load() {
      const b = await api("/api/v1/backups");
      $("#content").innerHTML = `<div class="grid g2"><div class="card"><h2>${esc(t("policy"))}</h2><dl class="kv">
        <dt>${esc(t("keep"))}</dt><dd>${num(b.keep)}</dd><dt>${esc(t("every"))}</dt><dd>${b.interval_hours ? `${num(b.interval_hours)} ${esc(t("hours"))}` :
        esc(t("on_demand"))}</dd><dt>${esc(t("created"))}</dt><dd>${when(b.last_at)}</dd></dl>
        <p class="note small bidi section">${esc(t("backup_note"))}</p></div>
        <div class="card"><h2>${esc(t("backups"))}</h2>${isAdmin() ? `<button class="btn primary" id="bnew">${esc(t("create_backup"))}</button>` :
          `<span class="muted">${esc(t("admin_only"))}</span>`}</div></div>
        <div class="card section table-wrap">${b.items.length ? `<table><thead><tr><th>${esc(t("created"))}</th><th>file</th><th class="num">${esc(t("size"))}</th>
          <th></th></tr></thead><tbody>${b.items.map((x) => `<tr><td class="ltr">${esc(x.created)}</td><td class="ltr small">${esc(x.file)}</td>
          <td class="num">${bytes(x.bytes)}</td><td>${isAdmin() ? `<button class="btn small" data-verify="${esc(x.file)}">${esc(t("verify"))}</button>` : ""}
          <span data-vres="${esc(x.file)}"></span></td></tr>`).join("")}</tbody></table>` : `<div class="empty">${esc(t("none"))}</div>`}</div>`;
      if ($("#bnew")) $("#bnew").onclick = async () => { $("#bnew").disabled = true;
        try { const r = await api("/api/v1/backups", { method: "POST" }); toast(`${t("saved")}: ${r.file}`); } catch (e) { toast(`${t("error")}: ${e.message}`); }
        load(false); };
      $$("[data-verify]").forEach((btn) => { btn.onclick = async () => {
        const r = await api(`/api/v1/backups/${encodeURIComponent(btn.dataset.verify)}/verify`, { method: "POST" });
        $(`[data-vres="${CSS.escape(btn.dataset.verify)}"]`).innerHTML = r.ok ? pill("good", t("verified_ok")) :
          pill("critical", `${t("verify_failed")}: ${r.error}`); }; });
    },
  };

  // the four location switches (docs/fp31/LOCATION_POLICY.md): independent; the last three need a person's word
  const LOC_SWITCHES = ["local_display", "store_history", "external_sharing", "export_coordinates"];
  function locationCard(P) {
    const row = (k) => {
      const used = k !== "external_sharing" || P.sends_positions_outside;
      const button = `<button class="btn small" data-locsw="${k}" data-on="${P[k] ? 0 : 1}">${esc(t(P[k] ? "switch_off" : "switch_on"))}</button>`;
      return `<tr><td class="bidi"><b>${esc(t(`locsw_${k}`))}</b><div class="small muted bidi">${esc(t(used ? `locsw_${k}_what` : "locsw_unused"))}</div></td>
        <td>${pill(P[k] ? "good" : "neutral", t(P[k] ? "enabled" : "disabled"))}</td><td>${isAdmin() ? button : ""}</td></tr>`;
    };
    const stored = P.stored_points
      ? `<p class="small bidi">${esc(t(P.store_history ? "loc_stored" : "loc_stored_off"))}: ${num(P.stored_points)}, ${esc(t("loc_until"))} ${when(P.stored_until)}</p>` : "";
    return `<div class="card section" id="loccard"><h2>${esc(t("loc_title"))}</h2>
      ${P.notice ? `<p class="bidi">${pill("warning", t("loc_new"))} ${esc(t("loc_notice"))}</p>` : ""}
      <div class="table-wrap"><table><tbody>${LOC_SWITCHES.map(row).join("")}</tbody></table></div>${stored}
      <p class="small muted bidi">${esc(t("loc_keep").replace("{n}", P.retention_days))}</p></div>`;
  }

  VIEWS.settings = {
    async load() {
      const [s, P] = await Promise.all([api("/api/v1/settings"), api("/api/v1/location-policy")]);
      $("#content").innerHTML = `<div class="grid g2"><div class="card"><h2>${esc(t("language"))} · ${esc(t("theme"))}</h2>
        <div class="row"><span class="seg"><button data-setlang="en" class="${S.lang === "en" ? "on" : ""}">English</button>
        <button data-setlang="he" class="${S.lang === "he" ? "on" : ""}">עברית</button></span>
        <span class="seg"><button data-settheme="dark" class="${S.theme === "dark" ? "on" : ""}">${esc(t("dark"))}</button>
        <button data-settheme="light" class="${S.theme === "light" ? "on" : ""}">${esc(t("light"))}</button></span></div>
        <p class="small muted section">${esc(S.user.name)} · ${esc(S.user.role)} · ${esc(t("expires"))} ${when(S.user.expires_at)}</p>
        ${isAdmin() ? `<button class="btn" id="reload">${esc(t("reload_config"))}</button>` : ""}</div>
        ${isAdmin() ? `<div class="card"><h2>${esc(t("tokens"))}</h2><div class="row"><input class="input" id="tname" placeholder="name" maxlength="64">
          <select class="input" id="trole"><option>viewer</option><option>admin</option></select>
          <input class="input" id="tttl" type="number" min="1" placeholder="${esc(t("hours"))}">
          <button class="btn primary" id="tnew">${esc(t("new_token"))}</button></div>
          <div class="table-wrap section"><table><thead><tr><th>name</th><th>${esc(t("role"))}</th><th>${esc(t("state"))}</th><th>${esc(t("expires"))}</th><th></th></tr></thead>
          <tbody>${(s.tokens || []).map((k) => `<tr><td><span class="ltr">${esc(k.name)}</span> <span class="small muted ltr">${esc(k.prefix)}</span></td>
          <td>${esc(k.role)}</td><td>${pill(k.state === "active" ? "good" : "neutral", k.state)}</td><td>${when(k.expires_at)}</td>
          <td>${k.state === "active" ? `<button class="btn small danger" data-revoke="${esc(k.prefix)}">${esc(t("revoke"))}</button>` : ""}</td></tr>`).join("")}
          </tbody></table></div></div>` : ""}</div>
        ${locationCard(P)}
        <div class="card section"><h2>${esc(t("config"))}</h2><pre class="mono small ltr">${esc(JSON.stringify(s.config, null, 2))}</pre></div>`;
      $$("[data-setlang]").forEach((b) => { b.onclick = () => { S.lang = b.dataset.setlang; localStorage.setItem("m17hs.lang", S.lang); applyLang(); route(); }; });
      $$("[data-settheme]").forEach((b) => { b.onclick = () => { S.theme = b.dataset.settheme; localStorage.setItem("m17hs.theme", S.theme); applyTheme(); route(); }; });
      $$("[data-locsw]").forEach((b) => { b.onclick = async () => {
        const name = b.dataset.locsw, on = b.dataset.on === "1";
        if (!(await confirmDlg(t(`locsw_${name}`), `<p class="bidi">${esc(t(`locsw_${name}_${on ? "on" : "off"}`))}</p>`, t(on ? "switch_on" : "switch_off")))) return;
        try {
          await api("/api/v1/location-policy", { method: "POST", body: JSON.stringify({ switch: name, on, confirm: true }) });
          toast(t("saved")); load(false);
        } catch (e) { toast(`${t("error")}: ${e.message}`); } }; });
      if ($("#reload")) $("#reload").onclick = async () => { try { const r = await api("/api/v1/admin/reload-config", { method: "POST" });
        toast(`${t("saved")}: ${r.applied.length} / restart: ${r.needs_restart.length}`); } catch (e) { toast(e.message); } };
      if ($("#tnew")) $("#tnew").onclick = async () => {
        try {
          const r = await api("/api/v1/admin/tokens", { method: "POST", body: JSON.stringify({ name: $("#tname").value, role: $("#trole").value,
            ttl_hours: $("#tttl").value ? Number($("#tttl").value) : null }) });
          await confirmDlg(t("new_token"), `<p>${esc(t("token_shown_once"))}</p><pre class="mono ltr small">${esc(r.token)}</pre>`, t("ok"));
          load(false);
        } catch (e) { toast(e.message); }
      };
      $$("[data-revoke]").forEach((b) => { b.onclick = async () => {
        if (!(await confirmDlg(t("revoke"), `<p class="ltr">${esc(b.dataset.revoke)}</p>`))) return;
        await api(`/api/v1/admin/tokens/${b.dataset.revoke}`, { method: "DELETE" }); load(false); }; });
    },
  };

  VIEWS.about = {
    async load() {
      const a = await api("/api/v1/about");
      $("#content").innerHTML = `<div class="grid g2"><div class="card"><h2>${esc(t("product"))}</h2><p class="bidi">${esc(t("about_text"))}</p>
        <h2 class="section">${esc(t("reused"))}</h2><ul class="small">${a.reused.map((r) => `<li class="ltr">${esc(r)}</li>`).join("")}</ul>
        <p class="small">${esc(t("licence"))}: MIT</p></div><div class="card"><h2>${esc(t("version"))}</h2><dl class="kv">
        ${Object.entries(a.versions).map(([k, v]) => `<dt class="ltr">${esc(k)}</dt><dd class="ltr">${esc(v ?? "—")}</dd>`).join("")}</dl></div></div>`;
    },
  };

  // ---- start -------------------------------------------------------------------------------------------------
  function init() {
    if (!S.lang) S.lang = (document.documentElement.dataset.defaultLang || (navigator.language || "en").startsWith("he")) ? "he" : "en";
    if (!["en", "he"].includes(S.lang)) S.lang = "en";
    applyLang(); applyTheme();
    $$("[data-lang-toggle]").forEach((b) => { b.onclick = () => { S.lang = S.lang === "he" ? "en" : "he";
      localStorage.setItem("m17hs.lang", S.lang); applyLang(); if (S.user) route(); }; });
    $$("[data-theme-toggle]").forEach((b) => { b.onclick = () => { S.theme = S.theme === "dark" ? "light" : "dark";
      localStorage.setItem("m17hs.theme", S.theme); applyTheme(); }; });
    $("#menu").onclick = () => $("#side").classList.toggle("open");
    $("#logout").onclick = () => logout(false);
    $("#login-form").onsubmit = async (e) => {
      e.preventDefault();
      try { await login($("#tok").value.trim(), $("#remember").checked); } catch (err) { $("#login-err").textContent = err.message; }
    };
    window.addEventListener("hashchange", () => S.user && route());
    setInterval(() => { if (S.user && ["overview", "system", "receiver", "telegram"].includes(S.page)) scheduleRefresh(0); }, 15000);
    // Phase 16.2: Studio (and the demo launcher) open the page with #token=... once; the token goes to session
    // storage only (not remembered), and the address bar is cleaned before anything else runs. A fragment is never
    // sent to the server, so it does not reach a log.
    const hm = location.hash.match(/^#token=([^&]+)$/);
    if (hm) {
      S.token = decodeURIComponent(hm[1]);
      history.replaceState(null, "", location.pathname + location.search + "#overview");
      login(S.token, false).catch(() => logout(true));
    } else if (S.token) login(S.token, localStorage.getItem("m17hs.remember") === "1").catch(() => logout(false));
    else $("#login").classList.remove("hidden");
  }
  init();
})();
