# SPDX-License-Identifier: MIT
"""Studio "HD DATA" tab: the HD DATA prototype (hddata/, docs/hd-data/README.md). SIMULATION only, there is no field for a serial port. Two modes:
a simulated partner (both directions), and receive only from a simulated radio through m17link_hd.rxsession.RxSession, the same class with which
the Gateway listens to a DM32.

Everything runs in the session's thread; this view reads snapshots. DELIVERED appears only after the other station checked and
stored the whole object. UNKNOWN is shown as unknown."""
from __future__ import annotations

import os
import pathlib
import sys
import tempfile
import time

from PySide6 import QtCore, QtGui, QtWidgets

from .panels import _banner, _table

ROOT = pathlib.Path(__file__).resolve().parents[2]


def available() -> bool:
    """False in a Studio that was installed without the prototype."""
    import importlib.util
    if importlib.util.find_spec("m17link_hd") is None and (ROOT / "hddata/m17link_hd/__init__.py").exists():
        sys.path.insert(0, str(ROOT / "hddata"))
    return importlib.util.find_spec("m17link_hd") is not None


COLS = ["#", "Kind", "Bytes", "State", "Confirmed", "Repeats", "On air s", "Meaning"]
RCOLS = ["#", "From", "Kind", "Content", "Receipt"]
WORD = {"REJECTED": "FAILED"}
COLOUR = {"DELIVERED": "#2fae66", "INTERRUPTED": "#1f8fd0", "REJECTED": "#e0483c", "UNKNOWN": "#d08a00", "HELD": "#d08a00"}
TODO = {"INTERRUPTED": "Resume sends only the missing parts.", "UNKNOWN": "Resume asks the other station first.",
        "REJECTED": "Solve the reason before you send it again.", "HELD": "Press Release."}
RADIO = {"waiting": "Contacting the radio", "listening": "Listening", "no_answer": "No answer from the radio: its firmware may not have the HD receiver",
         "lost": "The radio stopped answering", "unsupported": "The radio does not fit this program"}
EXAMPLES = (("text", "Text"), ("position", "Position"), ("telemetry", "Telemetry"), ("file", "File"), ("voice_imbe", "Voice (IMBE)"), ("voice_opus", "Voice (Opus)"))
HE = {
    "Mode": "מצב", "Simulated partner": "תחנה מדומה", "Receive only (simulated radio)": "קליטה בלבד (מכשיר מדומה)", "Simulated link": "קשר מדומה",
    "Own callsign": "אות הקריאה שלי", "Partner": "התחנה השנייה", "Link": "קשר", "Strong": "חזק", "Medium": "בינוני", "Fading": "דועך", "Interrupted": "אין קשר",
    "Weak (most longer M17 packets are lost)": "חלש (רוב חבילות ה-M17 הארוכות אובדות)", "Start simulation": "הפעלת סימולציה", "Stop simulation": "עצירת סימולציה",
    "Send": "שליחה", "Text": "טקסט", "Send text": "שליחת טקסט", "Send position": "שליחת מיקום", "Lat / Lon": "רוחב / אורך", "Send file…": "שליחת קובץ…",
    "Voice codec": "מקודד דיבור", "Send voice from WAV…": "שליחת קול מקובץ WAV…", "Rate": "קצב", "Fast": "מהיר", "Sturdy (weak links)": "עמיד (קשר חלש)",
    "Sent": "נשלח", "Received": "התקבל", "Cancel": "ביטול", "Resume": "המשך", "Release": "שחרור", "Send again": "שליחה מחדש",
    "Save selected file or voice message…": "שמירת הקובץ או ההודעה הקולית…", "Play voice message": "השמעת הודעה קולית", "Let the partner send:": "התחנה המדומה תשלח:",
    "Position": "מיקום", "Telemetry": "טלמטריה", "File": "קובץ", "Voice (IMBE)": "קול (IMBE)", "Voice (Opus)": "קול (Opus)",
    "Kind": "סוג", "Bytes": "בתים", "State": "מצב", "Confirmed": "אושר", "Repeats": "חזרות", "On air s": "שניות באוויר", "Meaning": "משמעות", "From": "מאת",
    "Content": "תוכן", "Receipt": "אישור", "sent": "נשלח", "not sent": "לא נשלח", "block": "בלוק", "text": "טקסט", "position": "מיקום", "telemetry": "טלמטריה",
    "file": "קובץ", "voice": "קול", "measured": "נמדד", "time unknown": "זמן לא ידוע", "typed in": "הוקלד", "battery": "סוללה", "satellites": "לוויינים",
    "QUEUED": "בתור", "HELD": "מוחזק", "SENDING": "נשלח כעת", "WAITING": "ממתין לתשובה", "DELIVERED": "נמסר", "INTERRUPTED": "נקטע", "FAILED": "נכשל",
    "UNKNOWN": "לא ידוע", "CANCELLED": "בוטל", "Partly received from": "התקבל חלקית מאת",
    "Contacting the radio": "יוצר קשר עם המכשיר", "Listening": "מאזין", "The radio stopped answering": "המכשיר הפסיק לענות",
    "No answer from the radio: its firmware may not have the HD receiver": "אין תשובה מהמכשיר: ייתכן שבקושחה שלו אין מקלט HD",
    "The radio does not fit this program": "המכשיר אינו מתאים לתוכנה הזו",
    "Select a received file or voice message.": "בחרו קובץ או הודעה קולית שהתקבלו.", "Select a received voice message.": "בחרו הודעה קולית שהתקבלה.",
    "No audio device here: save the message as a WAV file instead.": "אין כאן התקן שמע: שמרו את ההודעה כקובץ WAV.",
    "SIMULATION: HD DATA between this program and a simulated partner. Nothing is transmitted.": "סימולציה: HD DATA בין התוכנה הזו לתחנה מדומה. דבר אינו משודר.",
    "SIMULATION, RECEIVE ONLY: a simulated radio hands over what it hears. Nothing can be sent, so the other station gets no receipt.":
        "סימולציה, קליטה בלבד: מכשיר מדומה מוסר את מה שהוא קולט. אי אפשר לשלוח, ולכן התחנה השנייה אינה מקבלת אישור.",
}
HE_MEANING = {
    "QUEUED": "ממתין להישלח.", "HELD": "המתין כשהתוכנה נעצרה. דבר לא יישלח עד לחיצה על ״שחרור״.", "SENDING": "נשלח כעת. חלקים חסרים נשלחים שוב.",
    "WAITING": "נשלח; ממתין לתשובת התחנה הקולטת.", "DELIVERED": "התחנה הקולטת בדקה את הפריט כולו ושמרה אותו.",
    "UNKNOWN": "ייתכן שהגיע וייתכן שלא. ״המשך״ שואל תחילה את התחנה השנייה.", "INTERRUPTED": "לא הגיע בשלמותו. ״המשך״ שולח רק את החלקים החסרים.",
    "REJECTED": "התחנה הקולטת סירבה לפריט. טפלו בסיבה לפני שליחה מחדש.", "CANCELLED": "בוטל כאן."}


def ltr(s) -> str:
    """Numbers and names in a Hebrew line keep their order (Unicode isolate)."""
    return f"\u2066{s}\u2069"


class HdDataView(QtWidgets.QWidget):
    def __init__(self, parent=None, timer_ms: int = 250, speed: float | None = 1.0):
        super().__init__(parent)
        self.session, self.speed, self.language, self._radio, self._player = None, speed, "en", None, None
        lay = QtWidgets.QVBoxLayout(self)
        self.banner = _banner("")
        lay.addWidget(self.banner)
        lay.addWidget(self._top())
        lay.addWidget(self._send())
        self.table, self.inbox = _table(COLS), _table(RCOLS)
        for t in (self.table, self.inbox):
            t.verticalHeader().hide()
        self.table.setColumnWidth(1, 220)
        self.table.setColumnWidth(4, 160)
        self.inbox.horizontalHeader().setStretchLastSection(False)
        self.inbox.horizontalHeader().setSectionResizeMode(3, QtWidgets.QHeaderView.Stretch)
        self.table.itemSelectionChanged.connect(self._buttons)
        lay.addWidget(QtWidgets.QLabel("Sent"))
        lay.addWidget(self.table, 2)
        r = QtWidgets.QHBoxLayout()
        self.actions = {}
        for key, text, tip in (("cancel", "Cancel", ""), ("resume", "Resume", "Asks the other station what it has and sends only the rest."),
                               ("release", "Release", "Sends what was waiting when the program stopped."),
                               ("send_again", "Send again", "A new transfer. If the first one did arrive, the other station shows it once.")):
            b = self.actions[key] = QtWidgets.QPushButton(text)
            b.setToolTip(tip)
            b.clicked.connect(lambda _=False, k=key: self._act(k))
            r.addWidget(b)
        r.addStretch(1)
        lay.addLayout(r)
        lay.addWidget(QtWidgets.QLabel("Received"))
        lay.addWidget(self.inbox, 1)
        self.save_btn = QtWidgets.QPushButton("Save selected file or voice message…")
        self.save_btn.clicked.connect(self.save_received)
        self.play_btn = QtWidgets.QPushButton("Play voice message")
        self.play_btn.clicked.connect(self.play_received)
        r = QtWidgets.QHBoxLayout()
        r.addWidget(self.play_btn)
        r.addWidget(self.save_btn)
        r.addStretch(1)
        r.addWidget(QtWidgets.QLabel("Let the partner send:"))
        self.example = QtWidgets.QComboBox()
        for k, t in EXAMPLES:
            self.example.addItem(t, k)
        self.example_btn = QtWidgets.QPushButton("Send")
        self.example_btn.clicked.connect(lambda _=False: self.partner_sends(self.example.currentData()))
        r.addWidget(self.example)
        r.addWidget(self.example_btn)
        lay.addLayout(r)
        self.state = QtWidgets.QLabel("")
        lay.addWidget(self.state)
        self.info = QtWidgets.QLabel("")
        self.info.setWordWrap(True)
        lay.addWidget(self.info)
        self._rows: list[dict] = []
        self._rrows: list[dict] = []
        self.set_language("en")
        self.timer = QtCore.QTimer(self)
        self.timer.timeout.connect(self.refresh)
        if timer_ms:
            self.timer.start(timer_ms)
        self.refresh()

    # ---- layout -------------------------------------------------------------------------------------------------
    def _top(self):
        box = QtWidgets.QGroupBox("Simulated link")
        r = QtWidgets.QHBoxLayout(box)
        self.mode = QtWidgets.QComboBox()
        self.mode.addItem("Simulated partner", "both")
        self.mode.addItem("Receive only (simulated radio)", "rx")
        self.mode.currentIndexChanged.connect(lambda _: self.refresh())
        r.addWidget(QtWidgets.QLabel("Mode"))
        r.addWidget(self.mode)
        self.own, self.partner = QtWidgets.QLineEdit("N0CALL"), QtWidgets.QLineEdit("N0CALL-2")
        for name, w in (("Own callsign", self.own), ("Partner", self.partner)):
            w.setMaxLength(9)
            r.addWidget(QtWidgets.QLabel(name))
            r.addWidget(w)
        self.link = QtWidgets.QComboBox()
        for k, t in (("strong", "Strong"), ("medium", "Medium"), ("weak", "Weak (most longer M17 packets are lost)"), ("fading", "Fading"), (None, "Interrupted")):
            self.link.addItem(t, k)
        self.link.currentIndexChanged.connect(lambda _: self.session and not self.session.receive_only and self.session.set_link(self.link.currentData()))
        r.addWidget(QtWidgets.QLabel("Link"))
        r.addWidget(self.link)
        self.start_btn = QtWidgets.QPushButton("Start simulation")
        self.start_btn.clicked.connect(self.toggle)
        r.addWidget(self.start_btn)
        return box

    def _send(self):
        self.sendbox = QtWidgets.QGroupBox("Send")
        g = QtWidgets.QGridLayout(self.sendbox)
        self.text = QtWidgets.QLineEdit()
        self.text.setPlaceholderText("Text")
        b = QtWidgets.QPushButton("Send text")
        b.clicked.connect(self.send_text)
        self.text.returnPressed.connect(self.send_text)
        g.addWidget(self.text, 0, 0, 1, 4)
        g.addWidget(b, 0, 4)
        self.lat, self.lon = QtWidgets.QDoubleSpinBox(), QtWidgets.QDoubleSpinBox()
        for w, lim in ((self.lat, 90), (self.lon, 180)):
            w.setRange(-lim, lim)
            w.setDecimals(5)
        b = QtWidgets.QPushButton("Send position")
        b.setToolTip("Sent as a typed-in position, never as a GPS fix.")
        b.clicked.connect(self.send_position)
        g.addWidget(QtWidgets.QLabel("Lat / Lon"), 1, 0)
        g.addWidget(self.lat, 1, 1)
        g.addWidget(self.lon, 1, 2)
        g.addWidget(b, 1, 4)
        b = QtWidgets.QPushButton("Send file…")
        b.clicked.connect(self.choose_file)
        g.addWidget(b, 2, 4)
        self.codec = QtWidgets.QComboBox()
        from m17link_hd import voice
        for n in voice.CODECS:
            if voice.available(n):
                self.codec.addItem(n, n)
        self.voice_btn = QtWidgets.QPushButton("Send voice from WAV…")
        self.voice_btn.clicked.connect(self.choose_voice)
        self.voice_btn.setEnabled(self.codec.count() > 0)
        if not self.codec.count():
            self.codec.addItem("no codec library on this computer")
        g.addWidget(QtWidgets.QLabel("Voice codec"), 2, 0)
        g.addWidget(self.codec, 2, 1)
        g.addWidget(self.voice_btn, 2, 2)
        self.mcs = QtWidgets.QComboBox()
        for n, t in ((3, "Fast"), (2, "Medium"), (1, "Sturdy (weak links)")):
            self.mcs.addItem(t, n)
        g.addWidget(QtWidgets.QLabel("Rate"), 0, 5)
        g.addWidget(self.mcs, 0, 6)
        return self.sendbox

    # ---- actions ------------------------------------------------------------------------------------------------
    def _try(self, call):
        try:
            r = call()
            self.info.setText("")
            return r
        except Exception as e:  # noqa: BLE001 - shown to the operator
            self.info.setText(str(e) or type(e).__name__)
        finally:
            self.refresh()

    def toggle(self):
        if self.session:
            self.shutdown()
            return self.refresh()
        from m17link import bearer
        from m17link_hd.rxsession import RxSession
        from m17link_hd.session import SimSession
        from m17link_hd.sim import ListenLink

        def start():
            if self.mode.currentData() == "rx":
                bearer.encode_callsign(self.partner.text().upper())
                link = ListenLink(paced=self.speed is not None)
                self.session, self._radio = RxSession(self.own.text(), link), link.radio
                return
            self.session = SimSession(self.own.text(), self.partner.text(), speed=self.speed)
            self.session.set_link(self.link.currentData())
        self._try(start)

    def partner_sends(self, kind):
        """The simulated partner sends one example object."""
        def go():
            from m17link import bearer
            from m17link_hd import sim
            o = sim.example(kind, time.time())
            if self._radio:
                self._radio.hear_object(bearer.encode_callsign(self.partner.text().upper()), self.session.station.me, o)
            else:
                self.session.partner_sends(o)
        self._try(go)

    def _mcs(self):
        return self.mcs.currentData()

    def send_text(self):
        if self.session and self._try(lambda: self.session.send_text(self.text.text(), mcs=self._mcs())):
            self.text.clear()

    def send_position(self):
        from m17link_hd import objects
        self._try(lambda: self.session.send(objects.position(self.lat.value(), self.lon.value(), source="fixed"), mcs=self._mcs()))

    def choose_file(self):
        p, _ = QtWidgets.QFileDialog.getOpenFileName(self, "Send a file (up to 32 KB)")
        if p:
            self.send_file(p)

    def send_file(self, path):
        def go():
            if os.path.getsize(path) > 32768:
                raise ValueError("32 KB at most: a larger file would hold the channel for minutes")
            return self.session.send_file(os.path.basename(path), pathlib.Path(path).read_bytes(), mcs=self._mcs())
        return self._try(go)

    def choose_voice(self):
        p, _ = QtWidgets.QFileDialog.getOpenFileName(self, "Send a voice message", filter="WAV (*.wav)")
        if p:
            self.send_voice(p)

    def send_voice(self, path):
        from m17link.voice_msg import read_wav
        return self._try(lambda: self.session.send_voice(read_wav(pathlib.Path(path).read_bytes(), 60), self.codec.currentData(), mcs=self._mcs()))

    def _selected(self, table, rows):
        i = table.currentRow()
        return rows[i] if 0 <= i < len(rows) else None

    def _act(self, what):
        t = self._selected(self.table, self._rows)
        if t:
            self._try(lambda: getattr(self.session, what)(t["id"]))

    def save_received(self, _=False, path: str | None = None):
        r = self._selected(self.inbox, self._rrows)
        if not r or r["kind"] not in ("file", "voice"):
            self.info.setText(self._t("Select a received file or voice message."))
            return
        name = r["value"]["name"] if r["kind"] == "file" else f"hd-voice-{r['id']}.wav"
        path = path or QtWidgets.QFileDialog.getSaveFileName(self, "Save", name)[0]
        if not path:
            return

        def go():
            pathlib.Path(path).write_bytes(self.session.received_object(r["id"]).value()["content"] if r["kind"] == "file" else self._wav(r))
        self._try(go)

    def _wav(self, r) -> bytes:
        from m17link.voice_msg import write_wav
        from m17link_hd import voice
        return write_wav(voice.decode(voice.Recording.unpack(self.session.received_object(r["id"]).body)))

    def play_received(self, _=False):
        r = self._selected(self.inbox, self._rrows)
        if not r or r["kind"] != "voice":
            self.info.setText(self._t("Select a received voice message."))
            return

        def go():
            f = pathlib.Path(tempfile.gettempdir()) / f"m17link_hd_{os.getpid()}.wav"
            f.write_bytes(self._wav(r))
            from PySide6 import QtMultimedia
            if QtMultimedia.QMediaDevices.defaultAudioOutput().isNull():
                raise ValueError(self._t("No audio device here: save the message as a WAV file instead."))
            self._player = QtMultimedia.QSoundEffect(self)
            self._player.setSource(QtCore.QUrl.fromLocalFile(str(f)))
            self._player.play()
        self._try(go)

    # ---- language -----------------------------------------------------------------------------------------------
    def _t(self, s):
        return HE.get(s, s) if self.language == "he" else s

    def set_language(self, language):
        """Texts are written in English in the code; HE has the Hebrew. An unknown text stays as it is."""
        self.language = language
        for w in self.findChildren(QtWidgets.QWidget):
            put, get = ((w.setTitle, w.title) if isinstance(w, QtWidgets.QGroupBox) else
                        (w.setText, w.text) if isinstance(w, (QtWidgets.QLabel, QtWidgets.QPushButton)) and w not in (self.info, self.banner, self.state) else (None, None))
            if put:
                if w.property("en") is None:
                    w.setProperty("en", get())
                put(self._t(w.property("en")))
            elif isinstance(w, QtWidgets.QComboBox):
                for i in range(w.count()):
                    if w.itemData(i, QtCore.Qt.UserRole + 1) is None:
                        w.setItemData(i, w.itemText(i), QtCore.Qt.UserRole + 1)
                    w.setItemText(i, self._t(w.itemData(i, QtCore.Qt.UserRole + 1)))
        self.table.setHorizontalHeaderLabels([self._t(c) for c in COLS])
        self.inbox.setHorizontalHeaderLabels([self._t(c) for c in RCOLS])
        self.refresh()

    # ---- display ------------------------------------------------------------------------------------------------
    def _meaning(self, t):
        s = HE_MEANING.get(t["state"], t["meaning"]) if self.language == "he" else " ".join(x for x in (t["meaning"], TODO.get(t["state"])) if x)
        return s + (f" ({ltr(t['reason'])})" if t["reason"] else "") + (f" [{ltr(t['blocked'])}]" if t["blocked"] else "")

    def _content(self, r):
        v = r["value"]
        if r["kind"] == "text":
            return v["text"]
        if r["kind"] == "file":
            return f"{v['name']}, {v['size']} B"
        if r["kind"] == "voice":
            return f"{v['duration_s']:.1f} s, {v['codec']}"
        if r["kind"] == "position":
            at = f"{self._t('measured')} {ltr(time.strftime('%Y-%m-%d %H:%M', time.localtime(v['fix_time'])))}" if v["fix_time"] else self._t("time unknown")
            src = {"gps": "GPS", "fixed": self._t("typed in")}.get(v["position_source"], v["position_source"])
            return ", ".join([ltr(f"{v['latitude']:.5f}, {v['longitude']:.5f}")] + ([ltr(f"{v['altitude_m']:.0f} m")] if v["altitude_m"] is not None else []) + [src, at])
        if r["kind"] == "telemetry":
            out = [f"{self._t('battery')} {ltr(str(v['battery_pct']) + ' %')}"] if v["battery_pct"] is not None else []
            out += [ltr(f"{v['battery_mv'] / 1000:.2f} V")] if v["battery_mv"] is not None else []
            out += [ltr(f"GPS {v['gps']}")] if v["gps"] else []
            out += [f"{self._t('satellites')} {ltr(v['satellites'])}"] if v["satellites"] is not None else []
            return ", ".join(out + ([ltr(f"RSSI {v['rssi_dbm']} dBm")] if v["rssi_dbm"] is not None else []) + ([ltr(f"up {v['uptime_s'] // 60} min")] if v["uptime_s"] is not None else []))
        return r["kind"]

    @staticmethod
    def _fill(table, rows):
        table.setRowCount(len(rows))
        for i, row in enumerate(rows):
            for j, x in enumerate(row):
                it = table.item(i, j)
                if it is None:
                    it = QtWidgets.QTableWidgetItem()
                    it.setFlags(it.flags() & ~QtCore.Qt.ItemIsEditable)
                    table.setItem(i, j, it)
                if it.text() != str(x):
                    it.setText(str(x))

    def _buttons(self):
        t = self._selected(self.table, self._rows) if self.session else None
        for k, on in (("cancel", t and not t["final"]), ("resume", t and t["can_resume"]), ("release", t and t["state"] == "HELD"), ("send_again", t and t["can_send_again"])):
            self.actions[k].setEnabled(bool(on))

    def refresh(self):
        on = self.session is not None
        rx = self.session.receive_only if on else self.mode.currentData() == "rx"
        if self._radio:
            self._radio.poll()
        self.banner.setText(self._t("SIMULATION, RECEIVE ONLY: a simulated radio hands over what it hears. Nothing can be sent, so the other station gets no receipt." if rx else
                                    "SIMULATION: HD DATA between this program and a simulated partner. Nothing is transmitted."))
        self.sendbox.setEnabled(on and not rx)
        self.link.setEnabled(not rx)
        self.mode.setEnabled(not on)
        self.example_btn.setEnabled(on)
        self.play_btn.setEnabled(on)
        self.start_btn.setProperty("en", "Stop simulation" if on else "Start simulation")
        self.start_btn.setText(self._t(self.start_btn.property("en")))
        self.own.setEnabled(not on)
        self.partner.setEnabled(not on)
        self.save_btn.setEnabled(on)
        s = self.session.snapshot() if on else {"transfers": [], "received": []}
        parts = [self._t(RADIO[s["radio"]["state"]])] if "radio" in s else []
        self.state.setText(". ".join(parts + [f"{self._t('Partly received from')} {ltr(p['peer'])}: {ltr(str(p['percent']) + ' %')}" for p in s.get("receiving", ())]))
        self._rows, self._rrows = s["transfers"], s["received"]
        self._fill(self.table, [[t["id"], self._t(t["kind"]) + (f": {t['title']}" if t["title"] else ""), t["bytes"], self._t(WORD.get(t["state"], t["state"])),
                                 ltr(f"{t['percent']} % ({t['confirmed']}/{t['frames']})") + (f", {self._t('block')} {ltr(str(t['block']) + '/' + str(t['blocks']))}" if t["blocks"] > 1 else ""),
                                 t.get("repeats", 0), t["air_s"], self._meaning(t)] for t in self._rows])
        for i, t in enumerate(self._rows):
            self.table.item(i, 3).setForeground(QtGui.QColor(COLOUR[t["state"]]) if t["state"] in COLOUR else self.palette().text())
            self.table.item(i, 7).setToolTip(self.table.item(i, 7).text())
        self._fill(self.inbox, [[r["id"], r["from"], self._t(r["kind"]), self._content(r), self._t("sent" if s["receipts"] else "not sent")] for r in self._rrows])
        self._buttons()

    def shutdown(self):
        s, self.session, self._radio = self.session, None, None
        if s:
            s.close()
