# SPDX-License-Identifier: MIT
"""Studio "HD DATA" tab: the HD DATA prototype (hddata/, docs/hd-data/README.md) between this station and one simulated partner. SIMULATION only:
there is no field for a serial port because no radio carries HD DATA and real transmission is disabled in the prototype's code.

Everything runs in m17link_hd.session.SimSession's thread; this view reads snapshots. DELIVERED appears only after the other station checked and
stored the whole object. UNKNOWN is shown as unknown."""
from __future__ import annotations

import os
import pathlib
import sys
import wave

from PySide6 import QtCore, QtWidgets

from .panels import _banner, _table

ROOT = pathlib.Path(__file__).resolve().parents[2]


def available() -> bool:
    """False in a Studio that was installed without the prototype."""
    import importlib.util
    if importlib.util.find_spec("m17link_hd") is None and (ROOT / "hddata/m17link_hd/__init__.py").exists():
        sys.path.insert(0, str(ROOT / "hddata"))
    return importlib.util.find_spec("m17link_hd") is not None


COLS = ["#", "Kind", "Bytes", "State", "Confirmed", "Repeats", "On air s", "Meaning"]
RCOLS = ["#", "From", "Kind", "Content"]


class HdDataView(QtWidgets.QWidget):
    def __init__(self, parent=None, timer_ms: int = 250, speed: float | None = 1.0):
        super().__init__(parent)
        self.session, self.speed = None, speed
        lay = QtWidgets.QVBoxLayout(self)
        lay.addWidget(_banner("SIMULATION: HD DATA between this program and a simulated partner. No radio carries HD DATA yet and nothing is transmitted."))
        lay.addWidget(self._top())
        lay.addWidget(self._send())
        self.table, self.inbox = _table(COLS), _table(RCOLS)
        for t in (self.table, self.inbox):
            t.verticalHeader().hide()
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
        lay.addWidget(self.save_btn)
        self.info = QtWidgets.QLabel("")
        self.info.setWordWrap(True)
        lay.addWidget(self.info)
        self._rows: list[dict] = []
        self._rrows: list[dict] = []
        self.timer = QtCore.QTimer(self)
        self.timer.timeout.connect(self.refresh)
        if timer_ms:
            self.timer.start(timer_ms)
        self.refresh()

    # ---- layout -------------------------------------------------------------------------------------------------
    def _top(self):
        box = QtWidgets.QGroupBox("Simulated link")
        r = QtWidgets.QHBoxLayout(box)
        self.own, self.partner = QtWidgets.QLineEdit("N0CALL"), QtWidgets.QLineEdit("N0CALL-2")
        for name, w in (("Own callsign", self.own), ("Partner", self.partner)):
            w.setMaxLength(9)
            r.addWidget(QtWidgets.QLabel(name))
            r.addWidget(w)
        self.link = QtWidgets.QComboBox()
        for k, t in (("strong", "Strong"), ("medium", "Medium"), ("weak", "Weak (most longer M17 packets are lost)"), ("fading", "Fading"), (None, "Interrupted")):
            self.link.addItem(t, k)
        self.link.currentIndexChanged.connect(lambda _: self.session and self.session.set_link(self.link.currentData()))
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
        from m17link_hd.session import SimSession

        def start():
            self.session = SimSession(self.own.text(), self.partner.text(), speed=self.speed)
            self.session.set_link(self.link.currentData())
        self._try(start)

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
            self.info.setText("Select a received file or voice message.")
            return
        name = r["value"]["name"] if r["kind"] == "file" else f"hd-voice-{r['id']}.wav"
        path = path or QtWidgets.QFileDialog.getSaveFileName(self, "Save", name)[0]
        if not path:
            return

        def go():
            from m17link_hd import voice
            o = self.session.received_object(r["id"])
            if r["kind"] == "file":
                pathlib.Path(path).write_bytes(o.value()["content"])
                return
            pcm = voice.decode(voice.Recording.unpack(o.body))
            with wave.open(path, "wb") as w:
                w.setparams((1, 2, voice.RATE, 0, "NONE", ""))
                w.writeframes(pcm.astype("<i2").tobytes())
        self._try(go)

    # ---- display ------------------------------------------------------------------------------------------------
    @staticmethod
    def _content(r):
        v = r["value"]
        if r["kind"] == "text":
            return v["text"]
        if r["kind"] == "file":
            return f"{v['name']}, {v['size']} B"
        if r["kind"] == "voice":
            return f"{v['duration_s']:.1f} s, {v['codec']}"
        return ", ".join(f"{k} {x}" for k, x in v.items() if x not in (None, [], False))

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
        self.sendbox.setEnabled(on)
        self.start_btn.setText("Stop simulation" if on else "Start simulation")
        self.own.setEnabled(not on)
        self.partner.setEnabled(not on)
        self.save_btn.setEnabled(on)
        s = self.session.snapshot() if on else {"transfers": [], "received": []}
        self._rows, self._rrows = s["transfers"], s["received"]
        self._fill(self.table, [[t["id"], t["kind"], t["bytes"], t["state"], f"{t['confirmed']}/{t['frames']}", t.get("repeats", 0), t["air_s"],
                                 t["meaning"] + (f" ({t['reason']})" if t["reason"] else "")] for t in self._rows])
        self._fill(self.inbox, [[r["id"], r["from"], r["kind"], self._content(r)] for r in self._rrows])
        self._buttons()

    def shutdown(self):
        s, self.session = self.session, None
        if s:
            s.close()
