# SPDX-License-Identifier: MIT
"""Studio panels: Communication, Networking, SDR research (analyzer, waterfall, raw bits) and the full CPS editor.

Every panel uses the shared SDK (m17link.apl / bearer / ipnet / webstatus / cps) and the shared analyzer core; none
has its own protocol code. Anything not from a real radio or recording is labelled SIMULATION.

What these panels never do: transmit by themselves, arm a radio, key PTT, or write a codeplug to hardware. The
Communication panel's only built-in link is a simulated one; sending over a real TNC is done through the same SDK
(the Messenger tab, or `tools/diagnostics/m17kiss.py`), where the radio's own arming gate applies.
"""
from __future__ import annotations

import json
import pathlib
import sys
import threading
import time

import numpy as np
from PySide6 import QtCore, QtGui, QtWidgets

from m17link import apl as A
from m17link import bearer as B
from m17link import cps
from m17link import ipnet as IP
from m17link import webstatus as W

ROOT = pathlib.Path(__file__).resolve().parents[2]


def _analyzer():
    """The shared analyzer (tools/analyzer/m17analyze.py), or None when Studio runs without the repository tools."""
    p = ROOT / "tools" / "analyzer"
    if p.is_dir() and str(p) not in sys.path:
        sys.path.insert(0, str(p))
    try:
        import m17analyze
        return m17analyze
    except Exception:   # noqa: BLE001 - optional component
        return None


def _banner(text: str, colour: str = "#ffbe28") -> QtWidgets.QLabel:
    lab = QtWidgets.QLabel(text)
    lab.setWordWrap(True)
    lab.setStyleSheet(f"background: {colour}; color: black; padding: 4px; font-weight: bold;")
    return lab


def _table(cols, editable=False) -> QtWidgets.QTableWidget:
    t = QtWidgets.QTableWidget(0, len(cols))
    t.setHorizontalHeaderLabels(cols)
    t.horizontalHeader().setStretchLastSection(True)
    t.setSelectionBehavior(QtWidgets.QAbstractItemView.SelectRows)
    if not editable:
        t.setEditTriggers(QtWidgets.QAbstractItemView.NoEditTriggers)
    return t


def _set_row(t: QtWidgets.QTableWidget, r: int, values) -> None:
    for c, v in enumerate(values):
        it = t.item(r, c)
        s = "" if v is None else str(v)
        if it is None:
            t.setItem(r, c, QtWidgets.QTableWidgetItem(s))
        elif it.text() != s:
            it.setText(s)


# =====================================================================================================================
# Communication
# =====================================================================================================================
class SimLink:
    """Two simulated stations on one simulated M17 packet channel (SIMULATION: no radio, no RF)."""

    def __init__(self, own: str = "N0CALL", peer: str = "SIM-1", loss: float = 0.0, time_scale: float = 20.0):
        ch = B.SimChannel(loss=loss, bps=4800 * 2 * 0.5, overhead_s=0.12, seed=7)
        self.a, self.b = B.SimBearer.pair(own, peer, ch, time_scale=time_scale)
        self.a.open(), self.b.open()
        self.own = A.Endpoint(self.a, own, ack_timeout=0.4, seed=11)
        self.peer = A.Endpoint(self.b, peer, ack_timeout=0.4, seed=12)
        self.peer_name = peer
        self._stop = threading.Event()
        self.peer_log: list[A.Message] = []
        self._echo = threading.Thread(target=self._peer_loop, daemon=True, name="studio-sim-peer")
        self._echo.start()

    def _peer_loop(self):
        """The simulated peer answers each text message with a short confirmation text."""
        while not self._stop.is_set():
            m = self.peer.receive(0.1)
            if m is None:
                continue
            self.peer_log.append(m)
            if m.kind == A.KIND_TEXT:
                self.peer.send_text(m.src, f"[{self.peer_name}] got {len(m.data)} B: {m.text[:40]}")

    def set_loss(self, loss: float):
        for x in (self.a, self.b):
            x.ch.loss = loss

    def close(self):
        self._stop.set()
        for o in (self.own, self.peer, self.a, self.b):
            o.close()


class CommView(QtWidgets.QWidget):
    """Text and binary messages over the application-layer protocol: queue with progress, cancel, resume, history."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.link: SimLink | None = None
        self.out: list[A.OutMessage] = []
        lay = QtWidgets.QVBoxLayout(self)
        lay.addWidget(_banner("SIMULATION — a simulated M17 packet link between two stations in this program. "
                              "No radio, no RF. Over a real TNC the same protocol runs through the SDK "
                              "(the Messenger tab, or tools/diagnostics/m17kiss.py), and the radio's own arming gate applies."))
        top = QtWidgets.QHBoxLayout()
        self.own = QtWidgets.QLineEdit("N0CALL")
        self.dst = QtWidgets.QLineEdit("SIM-1")
        for w in (self.own, self.dst):
            w.setMaximumWidth(110)
        self.loss = QtWidgets.QSpinBox()
        self.loss.setRange(0, 90)
        self.loss.setSuffix(" % loss")
        self.loss.valueChanged.connect(lambda v: self.link and self.link.set_loss(v / 100))
        self.confirmed = QtWidgets.QCheckBox("confirmed (ACK)")
        self.confirmed.setChecked(True)
        self.btn_start = QtWidgets.QPushButton("Start simulated link")
        self.btn_start.clicked.connect(self.start_sim)
        for lab, w in (("Own", self.own), ("To", self.dst)):
            top.addWidget(QtWidgets.QLabel(lab))
            top.addWidget(w)
        top.addWidget(self.loss)
        top.addWidget(self.confirmed)
        top.addWidget(self.btn_start)
        top.addStretch()
        lay.addLayout(top)
        row = QtWidgets.QHBoxLayout()
        self.text = QtWidgets.QLineEdit()
        self.text.setPlaceholderText("message text")
        self.text.returnPressed.connect(self.send_text)
        row.addWidget(self.text, 1)
        for label, fn in (("Send text", self.send_text), ("Send file…", self.send_file), ("Cancel", self.cancel_sel),
                          ("Resume", self.resume_sel)):
            b = QtWidgets.QPushButton(label)
            b.clicked.connect(fn)
            row.addWidget(b)
        lay.addLayout(row)
        split = QtWidgets.QSplitter(QtCore.Qt.Vertical)
        self.queue = _table(["id", "to", "kind", "bytes", "fragments", "state", "progress", "wire bytes", "error"])
        split.addWidget(self.queue)
        self.history = _table(["time", "direction", "station", "kind", "bytes", "content"])
        split.addWidget(self.history)
        lay.addWidget(split, 1)
        self.stats = QtWidgets.QLabel("–")
        self.stats.setTextInteractionFlags(QtCore.Qt.TextSelectableByMouse)
        lay.addWidget(self.stats)

    # ---- actions ------------------------------------------------------------------------------------------------
    def start_sim(self):
        self.close_link()
        self.link = SimLink(self.own.text().strip().upper() or "N0CALL", self.dst.text().strip().upper() or "SIM-1",
                            self.loss.value() / 100)
        self.btn_start.setText("Restart simulated link")

    def _require(self) -> bool:
        if self.link is None:
            self.start_sim()
        return True

    def _track(self, m: A.OutMessage, content: str):
        self.out.append(m)
        self._hist("sent", m.dst, m.kind, len(m.data), content)

    def send_text(self):
        t = self.text.text()
        if not t or not self._require():
            return
        m = self.link.own.send_text(self.dst.text().strip().upper(), t, confirmed=self.confirmed.isChecked())
        self._track(m, t)
        self.text.clear()

    def send_file(self, path: str | None = None):
        path = path or QtWidgets.QFileDialog.getOpenFileName(self, "Send file")[0]
        if not path or not self._require():
            return
        m = self.link.own.send_file(self.dst.text().strip().upper(), path, confirmed=self.confirmed.isChecked())
        self._track(m, pathlib.Path(path).name)

    def _selected(self) -> A.OutMessage | None:
        rows = self.queue.selectionModel().selectedRows()
        return self.out[rows[0].row()] if rows else None

    def cancel_sel(self):
        m = self._selected()
        if m and not m.done:
            m.cancel()

    def resume_sel(self):
        m = self._selected()
        if m and m.state == A.MsgState.FAILED and self.link:
            self.out.append(self.link.own.resume(m))

    # ---- view ---------------------------------------------------------------------------------------------------
    def _hist(self, direction, station, kind, n, content):
        r = self.history.rowCount()
        if r >= 2000:
            self.history.removeRow(0)
            r -= 1
        self.history.insertRow(r)
        kname = {A.KIND_TEXT: "text", A.KIND_FILE: "file", A.KIND_BINARY: "binary"}.get(kind, str(kind))
        _set_row(self.history, r, (time.strftime("%H:%M:%S"), direction, station, kname, n, content))

    def tick(self):
        if self.link is None:
            return
        while True:
            m = self.link.own.receive(0)
            if m is None:
                break
            self._hist("received", m.src, m.kind, len(m.data), m.text if m.kind == A.KIND_TEXT else m.name or "")
        self.queue.setRowCount(len(self.out))
        for r, m in enumerate(self.out):
            _set_row(self.queue, r, (f"{m.id:#06x}", m.dst, m.kind, len(m.data), m.count, m.state.value,
                                     f"{m.progress:.0%}", m.wire_bytes, m.error or ""))
        s = self.link.own.stats
        ov = s.overhead()
        self.stats.setText(f"application bytes sent {s.app_bytes_sent}, wire bytes {s.wire_bytes_sent} "
                           f"(overhead {'–' if ov is None else f'{ov:.1%}'}), retransmitted fragments "
                           f"{s.fragments_resent}, received {s.messages_received}, duplicates dropped "
                           f"{s.duplicates_dropped}, simulated losses {self.link.a.lost + self.link.b.lost} "
                           "— SIMULATION")

    def close_link(self):
        if self.link:
            self.link.close()
            self.link = None

    def closeEvent(self, e):
        self.close_link()
        super().closeEvent(e)


# =====================================================================================================================
# Networking
# =====================================================================================================================
class NetView(QtWidgets.QWidget):
    """Bearer capabilities, the radio's read-only status model, and an IP-over-M17 simulation."""

    def __init__(self, parent=None):
        super().__init__(parent)
        lay = QtWidgets.QVBoxLayout(self)
        caps = _table(["bearer", "MTU", "can transmit", "integrity", "nominal bit/s", "addressing", "notes"])
        rows = [("M17 packet (KISS port 1)", 822, "if the image and the radio's arming allow", "crc16 per packet",
                 "~4.5 k (model)", "m17-callsign", "packet mode: CRC per packet"),
                ("M17 data stream (KISS port 2)", 3836, "if the image and the radio's arming allow",
                 "host framing CRC16 only", "~3.1 k (model)", "m17-callsign",
                 "stream mode has NO per-packet CRC on air; host adds one"),
                ("DMR IP Gateway (PPP/UDP)", 556, "radio-side gateway", "udp-checksum", "DMR data rates",
                 "ipv4", "not M17; exists in firmware, separate from M17"),
                ("IPv4 over M17 packets", 822, "SIMULATION only", "crc16 + IP/UDP checksums", "≤ packet rate",
                 "ipv4 (10/8 plan)", "M17 type 0x04; not implemented in firmware"),
                ("Replay (recordings)", 0, "never", "as recorded", "–", "m17-callsign", "receive only")]
        caps.setRowCount(len(rows))
        for r, v in enumerate(rows):
            _set_row(caps, r, v)
        caps.setMaximumHeight(190)
        lay.addWidget(QtWidgets.QLabel("Bearers (figures marked 'model' are calculated, not measured):"))
        lay.addWidget(caps)

        g = QtWidgets.QGroupBox("Radio status (read only: GET /status and /api/view)")
        gl = QtWidgets.QVBoxLayout(g)
        row = QtWidgets.QHBoxLayout()
        self.url = QtWidgets.QLineEdit("http://192.168.17.1")
        row.addWidget(QtWidgets.QLabel("Radio URL"))
        row.addWidget(self.url, 1)
        for label, fn in (("Read", self.read_radio), ("Simulated values", self.read_sim)):
            b = QtWidgets.QPushButton(label)
            b.clicked.connect(fn)
            row.addWidget(b)
        gl.addLayout(row)
        self.sim_banner = _banner("SIMULATION — values below are made up for the demo, not read from a radio.")
        self.sim_banner.setVisible(False)
        gl.addWidget(self.sim_banner)
        self.status = _table(["section", "field", "value", "source"])
        gl.addWidget(self.status)
        lay.addWidget(g, 2)

        h = QtWidgets.QGroupBox("IPv4/UDP over M17 packets — SIMULATION (no firmware support yet)")
        hl = QtWidgets.QHBoxLayout(h)
        self.ip_size = QtWidgets.QSpinBox()
        self.ip_size.setRange(1, 60000)
        self.ip_size.setValue(2000)
        self.ip_size.setSuffix(" B UDP payload")
        b = QtWidgets.QPushButton("Run simulation")
        b.clicked.connect(self.run_ip_sim)
        hl.addWidget(self.ip_size)
        hl.addWidget(b)
        self.ip_out = QtWidgets.QLabel("–")
        self.ip_out.setWordWrap(True)
        self.ip_out.setTextInteractionFlags(QtCore.Qt.TextSelectableByMouse)
        hl.addWidget(self.ip_out, 1)
        lay.addWidget(h)
        self.model: dict | None = None

    def show_model(self, model: dict):
        self.model = model
        self.sim_banner.setVisible(bool(model.get("simulated")))
        rows = [(sec, k, f.get("value"), f.get("source", ""))
                for sec, fields in model["sections"].items() for k, f in fields.items()]
        self.status.setRowCount(len(rows))
        for r, v in enumerate(rows):
            _set_row(self.status, r, v)
            if v[2] == "unavailable":
                self.status.item(r, 2).setForeground(QtGui.QColor("#888888"))

    def read_radio(self):
        try:
            radio = W.RadioHttpSource(self.url.text().strip(), timeout=2.0).read()
        except Exception as e:  # noqa: BLE001 - shown to the user
            radio = {"error": str(e)}
        self.show_model(W.build_model(radio=radio))

    def read_sim(self):
        self.show_model(W.build_model(radio=W.SimSource().read(), simulated=True))

    def run_ip_sim(self):
        n = self.ip_size.value()
        med = B.SimMedium(B.SimChannel(), tx_queue=256)
        plan = IP.AddressPlan()
        xa, xb = med.join("N0CALL"), med.join("AB1CD")
        xa.open(), xb.open()
        na, nb = IP.IpNode(xa, "N0CALL", plan), IP.IpNode(xb, "AB1CD", plan)
        nb.bind(5000)
        try:
            data = bytes(range(256)) * (n // 256 + 1)
            na.sendto(data[:n], nb.ip, 5000)
            got = nb.recvfrom(5000, timeout=10)
            ok = got is not None and got[0] == data[:n]
            o = IP.udp_over_m17_overhead(n)
            self.ip_out.setText(f"{na.ip} → {nb.ip}: {'delivered intact' if ok else 'NOT delivered'}; "
                                f"{o['fragments']} IP fragment(s), {na.stats.ip_bytes_out} IP bytes for {n} B UDP; "
                                f"model air time {o['air_s']:.2f} s, goodput {o['goodput_bps'] / 1000:.2f} kbit/s "
                                "— SIMULATION / model, not measured")
        finally:
            for x in (xa, xb):
                x.close()


# =====================================================================================================================
# SDR research: analyzer, waterfall, raw bits
# =====================================================================================================================
class WaterfallView(QtWidgets.QWidget):
    """Scrolling spectrogram from the engine's spectrum snapshots."""

    def __init__(self, theme, rows: int = 200, bins: int = 512):
        super().__init__()
        self.t = theme
        self.rows, self.bins = rows, bins
        self.img = np.zeros((rows, bins), dtype=np.uint8)
        self.lines = 0
        self.setMinimumHeight(160)

    def push(self, db: np.ndarray, lo: float = -100.0, hi: float = -20.0):
        if len(db) == 0:
            return
        x = np.interp(np.linspace(0, len(db) - 1, self.bins), np.arange(len(db)), db)
        v = np.clip((x - lo) / (hi - lo), 0, 1)
        self.img = np.roll(self.img, 1, axis=0)
        self.img[0] = (v * 255).astype(np.uint8)
        self.lines += 1
        self.update()

    def paintEvent(self, _):
        p = QtGui.QPainter(self)
        h, w = self.img.shape
        rgb = np.zeros((h, w, 4), dtype=np.uint8)
        v = self.img.astype(np.uint16)
        rgb[..., 0] = np.clip(v * 2 - 255, 0, 255)       # blue -> cyan -> yellow ramp (B, G, R, A for Format_RGB32)
        rgb[..., 1] = np.clip(v * 2 - 100, 0, 255)
        rgb[..., 2] = np.clip(255 - np.abs(v * 2 - 255), 0, 255) * (v < 200)
        rgb[..., 3] = 255
        q = QtGui.QImage(rgb.data, w, h, 4 * w, QtGui.QImage.Format_RGB32)
        p.drawImage(self.rect(), q)
        p.setPen(QtGui.QColor(self.t["fg"]))
        p.drawText(6, 14, "Waterfall (newest at top)")
        p.end()


def bits_text(data: bytes, width: int = 8) -> str:
    """Offset, hex and bit view of a byte string."""
    out = []
    for i in range(0, len(data), width):
        chunk = data[i:i + width]
        out.append(f"{i:06x}  {chunk.hex(' '):<{3 * width}} {' '.join(f'{b:08b}' for b in chunk)}")
    return "\n".join(out)


class ResearchView(QtWidgets.QWidget):
    """Offline analysis of a recording with the shared analyzer: transmissions, raw bits, playback, export."""

    def __init__(self, theme, parent=None):
        super().__init__(parent)
        self.t = theme
        self.mod = _analyzer()
        self.res: dict | None = None
        lay = QtWidgets.QVBoxLayout(self)
        row = QtWidgets.QHBoxLayout()
        self.path = QtWidgets.QLineEdit()
        self.path.setPlaceholderText("SigMF .sigmf-meta, .cf32/.ci16/.cu8 IQ or .f32 baseband")
        self.rate = QtWidgets.QLineEdit()
        self.rate.setPlaceholderText("sample rate (blank: from metadata)")
        self.rate.setMaximumWidth(200)
        self.freq = QtWidgets.QLineEdit()
        self.freq.setPlaceholderText("channel offset from IQ centre, Hz")
        self.freq.setMaximumWidth(140)
        row.addWidget(self.path, 1)
        row.addWidget(self.rate)
        row.addWidget(self.freq)
        for label, fn in (("Browse…", self.browse), ("Analyze", self.run), ("Export JSONL…", self.export_jsonl),
                          ("Export CSV…", self.export_csv), ("Export payloads…", self.export_payloads),
                          ("Play voice", self.play)):
            b = QtWidgets.QPushButton(label)
            b.clicked.connect(fn)
            row.addWidget(b)
        lay.addLayout(row)
        self.label = QtWidgets.QLabel("" if self.mod else "Analyzer not found (tools/analyzer missing).")
        self.label.setWordWrap(True)
        lay.addWidget(self.label)
        split = QtWidgets.QSplitter(QtCore.Qt.Vertical)
        self.txt = _table(["n", "start s", "dur s", "src", "dst", "mode", "CAN", "frames", "FN gaps", "EOS",
                           "packets", "CRC fail", "bytes", "voice frames", "text"])
        self.txt.itemSelectionChanged.connect(self.show_raw)
        split.addWidget(self.txt)
        self.raw = QtWidgets.QPlainTextEdit()
        self.raw.setReadOnly(True)
        self.raw.setFont(QtGui.QFontDatabase.systemFont(QtGui.QFontDatabase.FixedFont))
        split.addWidget(self.raw)
        lay.addWidget(split, 1)
        self._player = None

    def browse(self):
        f = QtWidgets.QFileDialog.getOpenFileName(self, "Recording", "",
                                                  "Recordings (*.sigmf-meta *.sigmf-data *.cf32 *.ci16 *.cu8 *.f32)")[0]
        if f:
            self.path.setText(f)

    def run(self, path: str | None = None) -> dict | None:
        if not self.mod:
            return None
        path = path or self.path.text().strip()
        if not path:
            return None
        self.path.setText(path)
        rate = float(self.rate.text()) if self.rate.text().strip() else None
        tune = float(self.freq.text()) if self.freq.text().strip() else None
        self.res = self.mod.analyze(path, rate=rate, tune=tune, rate_scan=True)
        s = self.res.get("summary") or {}
        msg = [self.res.get("error") or ""] + list(self.res.get("warnings", []))
        label = s.get("source", "")
        synthetic = "SYNTHETIC" in str(label).upper()
        head = f"{label}: {len(self.res['transmissions'])} transmission(s)" if s else "no result"
        self.label.setText(("SYNTHETIC recording — " if synthetic else "") + head +
                           ("; " + "; ".join(m for m in msg if m) if any(msg) else ""))
        self.label.setStyleSheet("background: #ffbe28; color: black; padding: 3px;" if synthetic else "")
        tx = self.res["transmissions"]
        if not tx and not self.res.get("error"):
            self.label.setText(self.label.text() + " — nothing decoded: check the sample rate and the channel offset "
                               "(an M17 signal must sit within a few kHz of the offset given)")
        self.txt.setRowCount(len(tx))
        for r, t in enumerate(tx):
            _set_row(self.txt, r, (t["n"], t.get("start_s"), t.get("duration_s"), t["src"], t["dst"], t["mode"],
                                   t["can"], t["frames"], t["fn_gaps"], t["eos"], t["packets"], t["packet_crc_fail"],
                                   t["payload_bytes"], t["voice_frames"], t["text"]))
        if tx:
            self.txt.selectRow(0)
        return self.res

    def _sel(self, voice=False):
        if not self.res:
            return None
        txs = self.res["analyzer"].tx
        rows = self.txt.selectionModel().selectedRows()
        if rows and rows[0].row() < len(txs):
            t = txs[rows[0].row()]
            if not voice or t["_voice"]:
                return t
        # Play voice with no voice row selected: take the first transmission that carries voice
        return next((t for t in txs if t["_voice"]), None) if voice else None

    def show_raw(self):
        t = self._sel()
        if not t:
            return
        parts = [json.dumps({k: v for k, v in t.items() if not k.startswith("_")}, indent=1, default=str)]
        for i, p in enumerate(t["_packets"]):
            parts.append(f"--- packet {i} ({len(p)} B incl. type byte)\n{bits_text(p)}")
        if t["_data"]:
            parts.append(f"--- data stream payload ({len(t['_data'])} B)\n{bits_text(bytes(t['_data'][:512]))}")
        if t["_voice"]:
            vb = b"".join(t["_voice"][:16])
            parts.append(f"--- Codec 2 frames (first {min(16, len(t['_voice']))} of {len(t['_voice'])})\n{bits_text(vb)}")
        self.raw.setPlainText("\n\n".join(parts))

    def _save(self, filt):
        return QtWidgets.QFileDialog.getSaveFileName(self, "", "", filt)[0]

    def export_jsonl(self, path=None):
        if self.res and (path := path or self._save("JSONL (*.jsonl)")):
            self.mod.export(self.res, jsonl=path)

    def export_csv(self, path=None):
        if self.res and (path := path or self._save("CSV (*.csv)")):
            self.mod.export(self.res, csv_path=path)

    def export_payloads(self, path=None):
        if self.res and (path := path or QtWidgets.QFileDialog.getExistingDirectory(self, "Payload folder")):
            self.mod.export(self.res, payload_dir=path)

    def voice_wav(self, t) -> bytes | None:
        if not t or not t["_voice"]:
            return None
        pcm = self.mod.Voice().decode(t["_voice"], 1600 if t["data_type"] == 3 else 3200)
        return self.mod.wav_bytes(pcm) if pcm else None

    def play(self):
        t = self._sel(voice=True)
        if not t:
            self.label.setText("No voice in this recording: Analyze a recording with a voice (3200) or voice+data "
                               "(1600) transmission first.")
            return
        v = self.mod.Voice()
        if not v.ok:
            self.label.setText("Codec 2 is not available, so voice cannot be decoded: " + (v.error or "unknown reason"))
            return
        wav = self.voice_wav(t)
        if not wav:
            self.label.setText("Codec 2 loaded but produced no audio for this transmission.")
            return
        f = pathlib.Path(QtCore.QStandardPaths.writableLocation(QtCore.QStandardPaths.TempLocation)) / "m17link_play.wav"
        f.write_bytes(wav)
        try:
            from PySide6 import QtMultimedia
            self._player = QtMultimedia.QSoundEffect(self)
            self._player.setSource(QtCore.QUrl.fromLocalFile(str(f)))
            self._player.play()
        except Exception:  # noqa: BLE001 - no audio backend: hand the file to the system player
            QtGui.QDesktopServices.openUrl(QtCore.QUrl.fromLocalFile(str(f)))


# =====================================================================================================================
# CPS
# =====================================================================================================================
class ListEditor(QtWidgets.QWidget):
    """Editable table over a list of dicts. Columns holding lists are edited as comma-separated names."""

    def __init__(self, cols: list[str], list_cols=(), int_cols=(), parent=None):
        super().__init__(parent)
        self.cols, self.list_cols, self.int_cols = cols, set(list_cols), set(int_cols)
        lay = QtWidgets.QVBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        row = QtWidgets.QHBoxLayout()
        for label, fn in (("Add row", self.add_row), ("Delete row", self.del_row)):
            b = QtWidgets.QPushButton(label)
            b.clicked.connect(fn)
            row.addWidget(b)
        row.addStretch()
        lay.addLayout(row)
        self.table = _table(cols, editable=True)
        lay.addWidget(self.table)

    def load(self, rows: list[dict]):
        self.table.setRowCount(len(rows))
        for r, d in enumerate(rows):
            _set_row(self.table, r, [", ".join(d.get(k) or []) if k in self.list_cols else d.get(k)
                                     for k in self.cols])

    def rows(self) -> list[dict]:
        out = []
        for r in range(self.table.rowCount()):
            d = {}
            for c, k in enumerate(self.cols):
                it = self.table.item(r, c)
                v = it.text().strip() if it else ""
                if k in self.list_cols:
                    d[k] = [x.strip() for x in v.split(",") if x.strip()]
                elif k in self.int_cols:
                    d[k] = int(v) if v else None
                else:
                    d[k] = v or None
            out.append(d)
        return out

    def add_row(self):
        self.table.insertRow(self.table.rowCount())

    def del_row(self):
        for r in sorted({i.row() for i in self.table.selectedIndexes()}, reverse=True):
            self.table.removeRow(r)


class CpsView(QtWidgets.QWidget):
    """Codeplug editor: channels (FM/DMR simplex and repeater, M17, airband AM-RX and broadcast WFM-RX memories),
    zones, contacts and M17 destinations, DMR talkgroups, scan lists; JSON, CSV, verified backups. Validation only:
    the hardware write stays behind a typed approval and is not implemented."""

    COLS = ["name", "rx_hz", "tx_hz", "mode", "power", "bandwidth_khz", "ctcss_tx", "ctcss_rx", "color_code",
            "timeslot", "contact", "can"]
    CONV = {"rx_hz": int, "tx_hz": int, "bandwidth_khz": float, "ctcss_tx": float, "ctcss_rx": float,
            "color_code": int, "timeslot": int, "can": int}

    def __init__(self, parent=None):
        super().__init__(parent)
        self.cp = cps.demo_codeplug()
        lay = QtWidgets.QVBoxLayout(self)
        top = QtWidgets.QHBoxLayout()
        self.callsign = QtWidgets.QLineEdit(self.cp.callsign)
        self.callsign.setMaximumWidth(120)
        self.dmr_id = QtWidgets.QLineEdit(str(self.cp.dmr_id or ""))
        self.dmr_id.setMaximumWidth(100)
        top.addWidget(QtWidgets.QLabel("Callsign"))
        top.addWidget(self.callsign)
        top.addWidget(QtWidgets.QLabel("DMR ID"))
        top.addWidget(self.dmr_id)
        for text, fn in (("Validate", self.validate), ("Open JSON…", self.open_json), ("Save JSON…", self.save_json),
                         ("Backup…", self.backup), ("Restore backup…", self.restore),
                         ("Import CSV…", self.import_csv), ("Export CSV…", self.export_csv),
                         ("Export qdmr YAML (experimental)…", self.export_qdmr), ("Write to radio…", self.write_radio)):
            b = QtWidgets.QPushButton(text)
            b.clicked.connect(fn)
            top.addWidget(b)
        top.addStretch()
        lay.addLayout(top)
        self.sub = QtWidgets.QTabWidget()
        self.table = _table(self.COLS, editable=True)
        self.table.horizontalHeader().setSectionResizeMode(QtWidgets.QHeaderView.ResizeToContents)
        ch = QtWidgets.QWidget()
        cl = QtWidgets.QVBoxLayout(ch)
        cl.setContentsMargins(0, 0, 0, 0)
        crow = QtWidgets.QHBoxLayout()
        for label, fn in (("Add channel", lambda: self.table.insertRow(self.table.rowCount())),
                          ("Add repeater (FM)", lambda: self.add_template("FM RPT", 145_600_000, 145_000_000, "FM")),
                          ("Add repeater (DMR)", lambda: self.add_template("DMR RPT", 439_000_000, 431_400_000, "DMR")),
                          ("Add airband RX", lambda: self.add_template("AIR", 118_000_000, None, "AM-RX")),
                          ("Delete channel", lambda: [self.table.removeRow(r) for r in sorted(
                              {i.row() for i in self.table.selectedIndexes()}, reverse=True)])):
            b = QtWidgets.QPushButton(label)
            b.clicked.connect(fn)
            crow.addWidget(b)
        crow.addStretch()
        cl.addLayout(crow)
        cl.addWidget(self.table)
        self.sub.addTab(ch, "Channels")
        self.zones = ListEditor(["name", "channels"], list_cols=("channels",))
        self.contacts = ListEditor(["name", "kind", "address"])
        self.talkgroups = ListEditor(["name", "id", "timeslot"], int_cols=("id", "timeslot"))
        self.scans = ListEditor(["name", "channels", "priority"], list_cols=("channels",))
        self.sub.addTab(self.zones, "Zones")
        self.sub.addTab(self.contacts, "Contacts / M17 destinations")
        self.sub.addTab(self.talkgroups, "DMR talkgroups")
        self.sub.addTab(self.scans, "Scan lists")
        lay.addWidget(self.sub, 3)
        self.issues = QtWidgets.QPlainTextEdit()
        self.issues.setReadOnly(True)
        self.issues.setMaximumHeight(140)
        lay.addWidget(self.issues, 1)
        self.load_table()

    def add_template(self, name, rx, tx, mode):
        r = self.table.rowCount()
        self.table.insertRow(r)
        d = {"name": f"{name} {r + 1}", "rx_hz": rx, "tx_hz": tx, "mode": mode, "power": "Low",
             "bandwidth_khz": 25 if mode == "AM-RX" else 12.5, "color_code": 1 if mode == "DMR" else None,
             "timeslot": 1 if mode == "DMR" else None}
        _set_row(self.table, r, [d.get(k) for k in self.COLS])

    def load_table(self):
        self.callsign.setText(self.cp.callsign)
        self.dmr_id.setText(str(self.cp.dmr_id or ""))
        self.table.setRowCount(len(self.cp.channels))
        for r, ch in enumerate(self.cp.channels):
            _set_row(self.table, r, [getattr(ch, k) for k in self.COLS])
        self.zones.load(self.cp.zones)
        self.contacts.load(self.cp.contacts)
        self.talkgroups.load(self.cp.talkgroups)
        self.scans.load(self.cp.scan_lists)

    def read_table(self):
        chans = []
        for r in range(self.table.rowCount()):
            row = {k: (self.table.item(r, c).text().strip() if self.table.item(r, c) else "")
                   for c, k in enumerate(self.COLS)}
            kw = {k: (None if v == "" and k not in ("name", "mode", "power") else self.CONV[k](v) if k in self.CONV
                      else v) for k, v in row.items()}
            kw["rx_hz"] = kw["rx_hz"] if kw["rx_hz"] is not None else 0
            kw["bandwidth_khz"] = kw["bandwidth_khz"] if kw["bandwidth_khz"] is not None else 12.5
            chans.append(cps.Channel(**kw))
        self.cp.channels = chans
        self.cp.callsign = self.callsign.text().strip().upper()
        self.cp.dmr_id = int(self.dmr_id.text()) if self.dmr_id.text().strip() else None
        self.cp.zones = self.zones.rows()
        self.cp.contacts = self.contacts.rows()
        self.cp.talkgroups = self.talkgroups.rows()
        self.cp.scan_lists = self.scans.rows()

    def validate(self) -> list:
        try:
            self.read_table()
        except (ValueError, TypeError) as e:
            self.issues.setPlainText(f"error: cannot parse table: {e}")
            return [cps.Issue("error", "table", str(e))]
        iss = cps.validate(self.cp)
        self.issues.setPlainText("\n".join(f"{i.level.upper():7} {i.where}: {i.message}" for i in iss)
                                 or "No issues. (Validation only; nothing was written anywhere.)")
        return iss

    def _file(self, save, filt):
        f = (QtWidgets.QFileDialog.getSaveFileName if save else QtWidgets.QFileDialog.getOpenFileName)(self, "", "", filt)[0]
        return f or None

    def open_json(self, f=None):
        f = f or self._file(False, "Codeplug (*.json)")
        if f:
            self.cp = cps.Codeplug.from_json(open(f, encoding="utf-8").read())
            self.load_table()

    def save_json(self, f=None):
        self.read_table()
        f = f or self._file(True, "Codeplug (*.json)")
        if f:
            open(f, "w", encoding="utf-8").write(self.cp.to_json())

    def backup(self, f=None):
        self.read_table()
        f = f or self._file(True, "Codeplug backup (*.m17bak.json)")
        if f:
            pathlib.Path(f).write_text(cps.make_backup(self.cp, note="Studio backup"), encoding="utf-8")
            # read it back: a backup that does not verify is reported at once, not at restore time
            cps.read_backup(pathlib.Path(f).read_text(encoding="utf-8"))
            self.issues.setPlainText(f"Backup written and verified (sha256 {self.cp.digest()[:16]}…): {f}")

    def restore(self, f=None):
        f = f or self._file(False, "Codeplug backup (*.m17bak.json *.json)")
        if not f:
            return
        try:
            cp, meta = cps.read_backup(pathlib.Path(f).read_text(encoding="utf-8"))
        except (cps.BackupCorrupt, ValueError) as e:
            self.issues.setPlainText(f"error: backup NOT restored: {e}")
            return
        self.cp = cp
        self.load_table()
        self.issues.setPlainText(f"Restored backup from {meta['created']} (digest verified). Not written to any radio.")

    def import_csv(self, f=None):
        f = f or self._file(False, "CSV (*.csv)")
        if f:
            kind = {1: "contacts", 2: "talkgroups"}.get(self.sub.currentIndex() - 1)
            text = open(f, encoding="utf-8").read()
            errs = self.cp.list_from_csv(kind, text) if kind else self.cp.channels_from_csv(text)
            self.load_table()
            self.issues.setPlainText("\n".join(errs) or f"CSV imported ({kind or 'channels'})")

    def export_csv(self, f=None):
        self.read_table()
        f = f or self._file(True, "CSV (*.csv)")
        if f:
            kind = {1: "contacts", 2: "talkgroups"}.get(self.sub.currentIndex() - 1)
            open(f, "w", encoding="utf-8").write(self.cp.list_to_csv(kind) if kind else self.cp.channels_to_csv())

    def export_qdmr(self):
        self.read_table()
        f = self._file(True, "YAML (*.yaml)")
        if f:
            open(f, "w", encoding="utf-8").write(self.cp.to_qdmr_yaml())

    def write_radio(self):
        """Hardware write gate: validation, then an explicit typed approval. The write itself is not implemented."""
        iss = [i for i in self.validate() if i.level == "error"]
        if iss:
            QtWidgets.QMessageBox.warning(self, "Write refused", f"{len(iss)} validation errors. Nothing was written.")
            return
        text, ok = QtWidgets.QInputDialog.getText(
            self, "Approve hardware write",
            "Writing changes the radio's memory. Type WRITE and your callsign to approve this exact codeplug\n"
            f"(digest {self.cp.digest()[:16]}…):")
        if not ok or text.strip().upper() != f"WRITE {self.cp.callsign}":
            QtWidgets.QMessageBox.information(self, "Not approved", "Approval not given. Nothing was written.")
            return
        try:
            cps.write_to_radio(self.cp, port="", operator=self.cp.callsign,
                               token=cps.approval_token(self.cp, self.cp.callsign))
        except NotImplementedError as e:
            QtWidgets.QMessageBox.information(self, "Not available", str(e))
