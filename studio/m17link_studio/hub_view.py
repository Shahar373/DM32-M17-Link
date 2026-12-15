# SPDX-License-Identifier: MIT
"""Studio's start page (Phase 16.2, K11): the applications, the integrated simulation, navigation and diagnostics.

Studio is the desktop entry point. The web applications keep their own processes and pages; this page starts them
(simulation) or finds them (real), shows their health-checked state and opens them in the browser. Nothing here
opens a radio, an SDR or a serial port, and nothing transmits.
"""
from __future__ import annotations

import json
import os
import re
import threading

from PySide6 import QtCore, QtGui, QtWidgets

from . import services as SV

TEXT = {
    "en": {
        "title": "M17Link applications", "mode": "Mode", "simulation": "Simulation (offline, synthetic)",
        "real": "Real (local Station Map; Home Station and Gateway on the Raspberry Pi)",
        "start_sim": "Start integrated simulation", "open_map": "Open Station Map",
        "map_failed": "The Station Map did not start:", "stop_all": "Stop what Studio started", "sim_tag": "SIMULATION",
        "sim_banner": "SIMULATION — simulated radio, receiver and stations, mock Telegram. Nothing is real and "
                      "nothing is transmitted.",
        "start": "Start", "stop": "Stop", "open": "Open", "log": "Log", "data": "Data folder", "url": "Address",
        "nav": "Go to", "diag": "Diagnostics", "support": "Create support report", "logs": "Open logs folder",
        "datadir": "Open Studio data folder", "check": "Check components", "settings": "Addresses…",
        "radio": "Radio connection", "messages": "Messages", "receiver": "SDR receiver", "health": "Radio health",
        "cps": "CPS", "linktest": "Link test", "signal": "Signal analysis", "research": "Recordings",
        "no_browser": "The browser could not be opened. Copy this address:", "report_done": "Support report written:",
        "owned": "started by Studio", "external": "not started by Studio",
        "stopped": "Stopped", "starting": "Starting…", "running": "Running", "connected": "Connected",
        "disconnected": "Disconnected", "reconnecting": "Reconnecting…", "unavailable": "Unavailable",
        "error": "Error", "configuration_required": "Configuration required",
        "home_url": "Home Station address (Raspberry Pi)", "gw_url": "Gateway address (Raspberry Pi)",
        "map_port": "Station Map port (this computer)",
        "desc_map": "Positions of stations on an offline map, history and replay.",
        "desc_home": "The receiving station's dashboard: messages, stations, receiver, Telegram.",
        "desc_gateway": "The radio gateway: message queue, contacts, link quality.",
    },
    "he": {
        "title": "יישומי M17Link", "mode": "מצב", "simulation": "סימולציה (לא מקוון, נתונים סינתטיים)",
        "real": "אמיתי (מפת תחנות מקומית; תחנת בית ושער ב-Raspberry Pi)",
        "start_sim": "הפעלת סימולציה משולבת", "open_map": "פתיחת מפת התחנות",
        "map_failed": "מפת התחנות לא הופעלה:", "stop_all": "עצירת השירותים שהופעלו מכאן", "sim_tag": "סימולציה",
        "sim_banner": "סימולציה — מכשיר קשר, מקלט ותחנות מדומים, טלגרם מדומה. שום דבר אינו אמיתי ושום דבר אינו "
                      "משודר.",
        "start": "הפעלה", "stop": "עצירה", "open": "פתיחה", "log": "יומן", "data": "תיקיית נתונים",
        "url": "כתובת", "nav": "מעבר אל", "diag": "אבחון", "support": "יצירת דוח תמיכה",
        "logs": "פתיחת תיקיית היומנים", "datadir": "פתיחת תיקיית הנתונים של Studio", "check": "בדיקת רכיבים",
        "settings": "כתובות…", "radio": "חיבור למכשיר הקשר", "messages": "הודעות", "receiver": "מקלט SDR",
        "health": "מצב המכשיר", "cps": "תכנות (CPS)", "linktest": "בדיקת קישור", "signal": "ניתוח אות",
        "research": "הקלטות", "no_browser": "לא ניתן לפתוח את הדפדפן. העתיקו את הכתובת:",
        "report_done": "דוח התמיכה נשמר:", "owned": "הופעל על ידי Studio", "external": "לא הופעל על ידי Studio",
        "stopped": "עצור", "starting": "מופעל…", "running": "פועל", "connected": "מחובר", "disconnected": "מנותק",
        "reconnecting": "מתחבר מחדש…", "unavailable": "לא זמין", "error": "שגיאה",
        "configuration_required": "נדרשת הגדרה", "home_url": "כתובת תחנת הבית (Raspberry Pi)",
        "gw_url": "כתובת השער (Raspberry Pi)", "map_port": "פורט מפת התחנות (מחשב זה)",
        "desc_map": "מיקומי תחנות על מפה לא מקוונת, היסטוריה והפעלה חוזרת.",
        "desc_home": "לוח הבקרה של תחנת הקליטה: הודעות, תחנות, מקלט, טלגרם.",
        "desc_gateway": "שער הרדיו: תור הודעות, אנשי קשר, איכות קישור.",
        "name_map": "מפת תחנות", "name_home": "תחנת בית", "name_gateway": "שער (Gateway)",
    },
}
COLORS = {"running": "ok", "connected": "ok", "starting": "warn", "reconnecting": "warn", "disconnected": "bad",
          "error": "bad", "unavailable": "dim", "configuration_required": "warn", "stopped": "dim"}
NAV = [("radio", "Communication"), ("messages", "Messenger"), ("receiver", "SDR monitor (RX)"),
       ("health", "Radio health"), ("linktest", "Link test"), ("cps", "CPS"), ("signal", "Signal"),
       ("research", "SDR research")]


def load_settings(base_dir: str) -> dict:
    try:
        with open(os.path.join(base_dir, "studio-settings.json"), encoding="utf-8") as f:
            d = json.load(f)
        return d if isinstance(d, dict) else {}
    except (OSError, ValueError):
        return {}


def save_settings(base_dir: str, d: dict) -> None:
    os.makedirs(base_dir, exist_ok=True)
    p = os.path.join(base_dir, "studio-settings.json")
    with open(p + ".tmp", "w", encoding="utf-8") as f:
        json.dump(d, f, indent=1)
    os.replace(p + ".tmp", p)


def open_folder(path: str) -> bool:
    os.makedirs(path, exist_ok=True)
    return QtGui.QDesktopServices.openUrl(QtCore.QUrl.fromLocalFile(path))


# Phase 16.2J: the service manager's status details are English; the fixed ones are shown in Hebrew too. Anything
# else (paths, error text from Python) stays as it is.
DETAIL_HE = [
    (r"^answering health checks$", "עונה לבדיקות בריאות"),
    (r"^waiting for the first health check$", "ממתין לבדיקת הבריאות הראשונה"),
    (r"^started process (\d+)$", r"תהליך \1 הופעל"),
    (r"^stopped \(exit code (-?\d+)\)$", r"נעצר (קוד יציאה \1)"),
    (r"^stopped answering$", "הפסיק לענות"),
    (r"^answering \(not started by this Studio\)$", "עונה (לא הופעל על ידי Studio הזה)"),
    (r"^not started by this Studio: it is left running$", "לא הופעל על ידי Studio הזה: הוא ממשיך לפעול"),
    (r"^already running \(not started by this Studio: it is left running\)$",
     "כבר פועל (לא הופעל על ידי Studio הזה: הוא ממשיך לפעול)"),
    (r"^port (\d+) is used by another program: using (\d+)$", r"פורט \1 תפוס על ידי תוכנה אחרת: נעשה שימוש בפורט \2"),
    (r"^port (\d+) is used by another program \(not .*\)$", r"פורט \1 תפוס על ידי תוכנה אחרת"),
    (r"^something else answers on port (\d+)$", r"תוכנה אחרת עונה בפורט \1"),
]


def detail_text(detail: str, lang: str) -> str:
    if lang != "he" or not detail:
        return detail
    for rx, he in DETAIL_HE:
        if re.match(rx, detail):
            return re.sub(rx, he, detail)
    return detail


class ServiceCard(QtWidgets.QFrame):
    def __init__(self, hub: "HubView", key: str):
        super().__init__()
        self.hub, self.key = hub, key
        self.setObjectName(f"card-{key}")
        self.setFrameShape(QtWidgets.QFrame.StyledPanel)
        lay = QtWidgets.QVBoxLayout(self)
        top = QtWidgets.QHBoxLayout()
        self.name = QtWidgets.QLabel()
        f = self.name.font()
        f.setPointSize(f.pointSize() + 3)
        f.setBold(True)
        self.name.setFont(f)
        self.state = QtWidgets.QLabel()
        self.state.setObjectName(f"state-{key}")
        top.addWidget(self.name)
        top.addStretch(1)
        top.addWidget(self.state)
        lay.addLayout(top)
        self.desc = QtWidgets.QLabel()
        self.desc.setWordWrap(True)
        lay.addWidget(self.desc)
        self.url = QtWidgets.QLabel()
        self.url.setTextInteractionFlags(QtCore.Qt.TextSelectableByMouse)
        self.url.setLayoutDirection(QtCore.Qt.LeftToRight)
        lay.addWidget(self.url)
        self.detail = QtWidgets.QLabel()
        self.detail.setWordWrap(True)
        self.detail.setTextInteractionFlags(QtCore.Qt.TextSelectableByMouse)
        lay.addWidget(self.detail)
        row = QtWidgets.QHBoxLayout()
        self.b_start = QtWidgets.QPushButton()
        self.b_stop = QtWidgets.QPushButton()
        self.b_open = QtWidgets.QPushButton()
        self.b_log = QtWidgets.QPushButton()
        self.b_data = QtWidgets.QPushButton()
        for b, fn in ((self.b_start, self.start), (self.b_stop, self.stop), (self.b_open, self.open),
                      (self.b_log, self.open_log), (self.b_data, self.open_data)):
            b.clicked.connect(fn)
            row.addWidget(b)
        row.addStretch(1)
        lay.addLayout(row)

    def retranslate(self, T: dict) -> None:
        svc = self.hub.manager.services[self.key]
        self.name.setText(T.get(f"name_{self.key}", svc.spec.name))
        self.desc.setText(T[f"desc_{self.key}"])
        self.b_start.setText(T["start"])
        self.b_stop.setText(T["stop"])
        self.b_open.setText(T["open"])
        self.b_log.setText(T["log"])
        self.b_data.setText(T["data"])

    def show_status(self, st: dict, T: dict, t: dict) -> None:
        state = st["state"]
        color = t.get(COLORS.get(state, "dim"), "#888")
        label = T.get(state, state)
        if st.get("simulated") and state in SV.HEALTHY:
            label += " · " + T.get("sim_tag", "SIMULATION")
        self.state.setText(label)
        self.state.setStyleSheet(f"color: {color}; font-weight: bold;")
        own = T["owned"] if st["owned"] else (T["external"] if state == SV.CONNECTED else "")
        ver = f" · v{st['version']}" if st.get("version") else ""
        self.url.setText(f"{T['url']}: {st['url']}{ver}" + (f" · {own}" if own else ""))
        self.detail.setText(SV.redact(detail_text(st.get("detail") or "", self.hub.language)))
        busy = state in (SV.STARTING,)
        self.b_start.setEnabled(not busy and state not in SV.HEALTHY)
        self.b_stop.setEnabled(bool(st["owned"]))
        self.b_open.setEnabled(state in SV.HEALTHY)

    def start(self):
        self.hub.run_bg(lambda: self.hub.manager.start(self.key))

    def stop(self):
        self.hub.run_bg(lambda: self.hub.manager.stop(self.key))

    def open(self):
        ok, url = self.hub.manager.services[self.key].open_page()
        if not ok:
            self.hub.show_message(self.hub.T["no_browser"] + "\n" + url.split("#", 1)[0])

    def open_log(self):
        p = self.hub.manager.services[self.key].log_path
        if os.path.isfile(p):
            QtGui.QDesktopServices.openUrl(QtCore.QUrl.fromLocalFile(p))
        else:
            open_folder(os.path.dirname(p))

    def open_data(self):
        s = self.hub.manager.services[self.key]
        open_folder(s.data_dir if s.mode == "simulation" else (s.data_dir_real or s.base_dir))


class HubView(QtWidgets.QWidget):
    """The start page. ``navigate(tab_title)`` switches Studio's main tabs."""

    def __init__(self, theme: dict, *, navigate=None, language: str = "en", manager: SV.ServiceManager | None = None,
                 base_dir: str | None = None):
        super().__init__()
        self.t = theme
        self.navigate = navigate or (lambda _title: None)
        self.base_dir = base_dir or SV.default_base_dir()
        self.settings = load_settings(self.base_dir)
        self.language = language if language in TEXT else "en"
        self.T = TEXT[self.language]
        self.manager = manager or SV.ServiceManager(self.base_dir, mode=self.settings.get("mode", "simulation"),
                                                    language=self.language, settings=self.settings)
        self.manager.language = self.language
        self.last_message = ""
        self._pending: list[str] = []          # messages from background actions, shown by the GUI thread
        outer = QtWidgets.QVBoxLayout(self)
        head = QtWidgets.QHBoxLayout()
        self.title = QtWidgets.QLabel()
        f = self.title.font()
        f.setPointSize(f.pointSize() + 6)
        f.setBold(True)
        self.title.setFont(f)
        head.addWidget(self.title)
        head.addStretch(1)
        self.mode_label = QtWidgets.QLabel()
        self.mode = QtWidgets.QComboBox()
        self.mode.setObjectName("mode")
        self.mode.addItem("", "simulation")
        self.mode.addItem("", "real")
        self.mode.setCurrentIndex(0 if self.manager.mode == "simulation" else 1)
        self.mode.currentIndexChanged.connect(self._mode_changed)
        head.addWidget(self.mode_label)
        head.addWidget(self.mode)
        self.b_settings = QtWidgets.QPushButton()
        self.b_settings.clicked.connect(self.edit_addresses)
        head.addWidget(self.b_settings)
        outer.addLayout(head)
        self.banner = QtWidgets.QLabel()
        self.banner.setObjectName("sim-banner")
        self.banner.setWordWrap(True)
        outer.addWidget(self.banner)
        row = QtWidgets.QHBoxLayout()
        self.b_sim = QtWidgets.QPushButton()
        self.b_sim.setObjectName("start-simulation")
        self.b_sim.setMinimumHeight(36)
        self.b_sim.clicked.connect(self.start_simulation)
        self.b_stop_all = QtWidgets.QPushButton()
        self.b_stop_all.clicked.connect(lambda: self.run_bg(self.manager.stop_all))
        self.b_map = QtWidgets.QPushButton()
        self.b_map.setObjectName("open-station-map")
        self.b_map.setMinimumHeight(36)
        self.b_map.clicked.connect(self.open_station_map)
        row.addWidget(self.b_sim)
        row.addWidget(self.b_map)
        row.addWidget(self.b_stop_all)
        row.addStretch(1)
        outer.addLayout(row)
        grid = QtWidgets.QGridLayout()
        self.cards = {}
        for i, key in enumerate(SV.START_ORDER):
            c = ServiceCard(self, key)
            self.cards[key] = c
            grid.addWidget(c, 0, i)
        outer.addLayout(grid)
        lower = QtWidgets.QHBoxLayout()
        self.nav_box = QtWidgets.QGroupBox()
        nl = QtWidgets.QGridLayout(self.nav_box)
        self.nav_buttons = {}
        for i, (k, title) in enumerate(NAV):
            b = QtWidgets.QPushButton()
            b.clicked.connect(lambda _=False, tt=title: self.navigate(tt))
            nl.addWidget(b, i // 4, i % 4)
            self.nav_buttons[k] = b
        lower.addWidget(self.nav_box, 2)
        self.diag_box = QtWidgets.QGroupBox()
        dl = QtWidgets.QVBoxLayout(self.diag_box)
        self.b_support = QtWidgets.QPushButton()
        self.b_support.clicked.connect(self.support_report)
        self.b_logs = QtWidgets.QPushButton()
        self.b_logs.clicked.connect(lambda: open_folder(os.path.join(self.base_dir, "logs")))
        self.b_datadir = QtWidgets.QPushButton()
        self.b_datadir.clicked.connect(lambda: open_folder(self.base_dir))
        self.b_check = QtWidgets.QPushButton()
        self.b_check.clicked.connect(self.check_components)
        for b in (self.b_check, self.b_support, self.b_logs, self.b_datadir):
            dl.addWidget(b)
        lower.addWidget(self.diag_box, 1)
        outer.addLayout(lower)
        self.out = QtWidgets.QPlainTextEdit()
        self.out.setReadOnly(True)
        self.out.setMaximumHeight(110)
        outer.addWidget(self.out)
        outer.addStretch(1)
        self.retranslate()
        self.refresh()
        self.timer = QtCore.QTimer(self)
        self.timer.timeout.connect(self.refresh)
        self.timer.start(1000)
        self.manager.start_monitor(1.5)

    # ---- language and theme ----------------------------------------------------------------------------------
    def set_language(self, lang: str) -> None:
        self.language = lang if lang in TEXT else "en"
        self.T = TEXT[self.language]
        self.manager.language = self.language
        self.retranslate()
        self.refresh()

    def retranslate(self) -> None:
        T = self.T
        self.setLayoutDirection(QtCore.Qt.RightToLeft if self.language == "he" else QtCore.Qt.LeftToRight)
        self.title.setText(T["title"])
        self.mode_label.setText(T["mode"])
        self.mode.setItemText(0, T["simulation"])
        self.mode.setItemText(1, T["real"])
        self.b_sim.setText(T["start_sim"])
        self.b_map.setText(T["open_map"])
        self.b_stop_all.setText(T["stop_all"])
        self.b_settings.setText(T["settings"])
        self.banner.setText(T["sim_banner"])
        self.nav_box.setTitle(T["nav"])
        self.diag_box.setTitle(T["diag"])
        for k, b in self.nav_buttons.items():
            b.setText(T[k])
        self.b_support.setText(T["support"])
        self.b_logs.setText(T["logs"])
        self.b_datadir.setText(T["datadir"])
        self.b_check.setText(T["check"])
        for c in self.cards.values():
            c.retranslate(T)

    def apply_theme(self, t: dict) -> None:
        self.t = t
        self.refresh()

    # ---- actions ---------------------------------------------------------------------------------------------
    def run_bg(self, fn) -> None:
        threading.Thread(target=fn, daemon=True, name="studio-service-action").start()

    def start_simulation(self) -> None:
        self.mode.blockSignals(True)
        self.mode.setCurrentIndex(0)
        self.mode.blockSignals(False)
        self.settings["mode"] = "simulation"
        save_settings(self.base_dir, self.settings)
        self.run_bg(self.manager.start_simulation)

    def open_station_map(self) -> None:
        """One action: use a Station Map that already answers, or start one (in the current mode), then open it."""
        def job():
            s = self.manager.services["map"]
            if s.poll().state not in SV.HEALTHY:
                s.start()
                self.manager.wait_until(["map"], timeout=s.START_TIMEOUT_S + 5)
            if s.status.state in SV.HEALTHY:
                ok, url = s.open_page()
                if not ok:
                    self._pending.append(self.T["no_browser"] + "\n" + url)
            else:
                self._pending.append(f"{self.T['map_failed']} {self.T.get(s.status.state, s.status.state)}: "
                                     f"{SV.redact(s.status.detail)}")
        self.run_bg(job)

    def _mode_changed(self, _i: int) -> None:
        mode = self.mode.currentData()
        self.settings["mode"] = mode
        save_settings(self.base_dir, self.settings)
        self.run_bg(lambda: self.manager.set_mode(mode))

    def edit_addresses(self) -> None:
        d = QtWidgets.QDialog(self)
        d.setLayoutDirection(self.layoutDirection())
        form = QtWidgets.QFormLayout(d)
        home = QtWidgets.QLineEdit(self.settings.get("home", {}).get("url", ""))
        home.setPlaceholderText("http://homestation.local:8020")
        gw = QtWidgets.QLineEdit(self.settings.get("gateway", {}).get("url", ""))
        gw.setPlaceholderText("http://gateway.local:8017")
        port = QtWidgets.QSpinBox()
        port.setRange(1024, 65535)
        port.setValue(int(self.settings.get("map", {}).get("port", 8417)))
        for w in (home, gw):
            w.setLayoutDirection(QtCore.Qt.LeftToRight)
        form.addRow(self.T["home_url"], home)
        form.addRow(self.T["gw_url"], gw)
        form.addRow(self.T["map_port"], port)
        bb = QtWidgets.QDialogButtonBox(QtWidgets.QDialogButtonBox.Ok | QtWidgets.QDialogButtonBox.Cancel)
        bb.accepted.connect(d.accept)
        bb.rejected.connect(d.reject)
        form.addRow(bb)
        if d.exec() != QtWidgets.QDialog.Accepted:
            return
        self.apply_addresses(home.text().strip(), gw.text().strip(), port.value())

    def apply_addresses(self, home_url: str, gw_url: str, map_port: int) -> None:
        for key, url in (("home", home_url), ("gateway", gw_url)):
            if url and not url.startswith(("http://", "https://")):
                url = "http://" + url
            self.settings.setdefault(key, {})["url"] = url
            self.manager.services[key].remote_url = url or None
        self.settings.setdefault("map", {})["port"] = map_port
        if self.manager.services["map"].proc is None:
            self.manager.services["map"].port = map_port
        save_settings(self.base_dir, self.settings)

    def support_report(self) -> None:
        try:
            p = self.manager.support_report()
            self.show_message(f"{self.T['report_done']} {p}")
            open_folder(os.path.dirname(p))
        except OSError as e:
            self.show_message(str(e))

    def check_components(self) -> None:
        lines = []
        for k, s in self.manager.services.items():
            miss = s.missing_dependencies()
            lines.append(f"{s.spec.name}: " + ("OK" if not miss else "missing " + ", ".join(miss)))
        try:
            from m17link import core  # noqa: F401
            lines.append("M17 core library: OK")
        except Exception as e:  # noqa: BLE001
            lines.append(f"M17 core library: {type(e).__name__}: {e}"[:200])
        self.show_message("\n".join(lines))

    def show_message(self, text: str) -> None:
        self.last_message = text
        self.out.setPlainText(text)

    # ---- periodic ---------------------------------------------------------------------------------------------
    def refresh(self) -> None:
        while self._pending:
            self.show_message(self._pending.pop(0))
        snap = self.manager.snapshot()
        sim = self.manager.mode == "simulation"
        self.banner.setVisible(sim)
        self.banner.setStyleSheet(f"background: {self.t['warn']}; color: black; padding: 6px; font-weight: bold;")
        for k, c in self.cards.items():
            c.show_status(snap[k], self.T, self.t)

    def shutdown(self) -> None:
        self.timer.stop()
        self.manager.shutdown()
