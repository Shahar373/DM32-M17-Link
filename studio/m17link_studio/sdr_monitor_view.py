# SPDX-License-Identifier: MIT
# Copyright (c) 2026 The DM32-M17-Link Authors
"""Studio "SDR monitor" tab (Phase 12, B1-B3): the receive-only SDR receiver inside Studio.

Same engine as START_SDRPLAY_RX.bat (m17link_sdr.ReceiverRun): source -> M17 decoder -> session log, plus a live
spectrum and waterfall of the IQ around the channel, the stage counters and the decoded messages.

Receive only. Studio never forwards to Telegram (use START_SDRPLAY_RX.bat for that), never transmits and never touches a
radio. The SDR controls change only SDRconnect's receive path (LNA state, antenna), and only when the operator
presses Apply. Levels are uncalibrated dBFS."""
from __future__ import annotations

import datetime
import pathlib
import sys
import threading
import time

import numpy as np
from PySide6 import QtCore, QtGui, QtWidgets

from . import panels as P


def _sdr_pkg():
    """Import m17link_sdr from the package layout (studio/ beside sdr/) or a checkout (studio/ beside sdr/)."""
    import importlib.util
    if importlib.util.find_spec("m17link_sdr") is None:
        cand = pathlib.Path(__file__).resolve().parents[2] / "sdr"
        if (cand / "m17link_sdr" / "__init__.py").exists():
            sys.path.insert(0, str(cand))
    import m17link_sdr
    from m17link_sdr import config, runner, sources
    return m17link_sdr, config, runner, sources


STATUS_COLOURS = {"PACKET_VALID": "ok", "M17_DETECTED": "ok", "RECEIVING_IQ": "acc", "NO_M17_SYNC": "warn",
                  "IQ_STALLED": "warn", "STARTING": "dim", "STOPPED": "dim", "SOURCE ENDED": "dim", "NO_DEVICE": "bad",
                  "DEVICE_BUSY": "bad", "CONFIG_ERROR": "bad"}


class Spectrum:
    """Averaged power spectrum of the IQ (dBFS per bin, uncalibrated), fed from the receive thread."""

    def __init__(self, nfft: int = 2048, alpha: float = 0.3):
        self.nfft, self.alpha = nfft, alpha
        self.win = np.hanning(nfft).astype(np.float32)
        self.norm = float(np.sum(self.win)) ** 2
        self.lock = threading.Lock()
        self.avg: np.ndarray | None = None
        self.rows: list[np.ndarray] = []

    def push(self, z: np.ndarray) -> None:
        n = self.nfft
        if len(z) < n:
            return
        k = min(len(z) // n, 8)
        segs = z[-k * n:].reshape(k, n) * self.win
        p = (np.abs(np.fft.fftshift(np.fft.fft(segs, axis=1), axes=1)) ** 2).mean(axis=0) / self.norm
        with self.lock:
            self.avg = p if self.avg is None else (1 - self.alpha) * self.avg + self.alpha * p
            self.rows.append(10 * np.log10(p + 1e-20))
            del self.rows[:-50]

    def take(self) -> tuple[np.ndarray | None, list[np.ndarray]]:
        with self.lock:
            rows, self.rows = self.rows, []
            avg = None if self.avg is None else 10 * np.log10(self.avg + 1e-20)
        return avg, rows


class SpectrumPlot(QtWidgets.QWidget):
    def __init__(self, theme):
        super().__init__()
        self.t = theme
        self.db: np.ndarray | None = None
        self.rate = 250000.0
        self.offset = 50000.0
        self.lo, self.hi = -110.0, -10.0
        self.setMinimumHeight(170)

    def set(self, db, rate, offset):
        self.db, self.rate, self.offset = db, rate, offset
        self.update()

    def paintEvent(self, _):
        p = QtGui.QPainter(self)
        r = self.rect()
        p.fillRect(r, QtGui.QColor(self.t["panel"]))
        p.setPen(QtGui.QColor(self.t["grid"]))
        for d in range(int(self.lo), int(self.hi) + 1, 20):
            y = r.height() * (self.hi - d) / (self.hi - self.lo)
            p.drawLine(0, int(y), r.width(), int(y))
            p.drawText(4, int(y) - 2, f"{d} dBFS")
        # the M17 channel (12.5 kHz) around the tuned offset
        x0 = r.width() * (0.5 + (self.offset - 6250) / self.rate)
        x1 = r.width() * (0.5 + (self.offset + 6250) / self.rate)
        p.fillRect(QtCore.QRectF(x0, 0, max(2.0, x1 - x0), r.height()), QtGui.QColor(64, 170, 255, 50))
        if self.db is not None and len(self.db) > 1:
            n = len(self.db)
            xs = np.linspace(0, r.width(), n)
            ys = r.height() * (self.hi - np.clip(self.db, self.lo, self.hi)) / (self.hi - self.lo)
            path = QtGui.QPainterPath(QtCore.QPointF(xs[0], ys[0]))
            for x, y in zip(xs[1:], ys[1:]):
                path.lineTo(x, y)
            p.setPen(QtGui.QPen(QtGui.QColor(self.t["acc"]), 1.2))
            p.drawPath(path)
        p.setPen(QtGui.QColor(self.t["fg"]))
        p.drawText(6, r.height() - 6, f"Spectrum, {self.rate / 1000:.1f} kHz wide; shaded: M17 channel "
                                      f"({self.offset / 1000:+.1f} kHz). Uncalibrated dBFS.")
        p.end()


def _palette() -> np.ndarray:
    """256-entry dark-blue -> cyan -> yellow -> white ramp (RGB)."""
    k = np.array([0.0, 0.35, 0.65, 0.85, 1.0])
    rgb = np.array([[10, 12, 40], [20, 90, 170], [40, 200, 200], [240, 220, 60], [255, 255, 255]], float)
    x = np.linspace(0, 1, 256)
    return np.stack([np.interp(x, k, rgb[:, i]) for i in range(3)], axis=1).astype(np.uint8)


class Waterfall(P.WaterfallView):
    """The SDR research waterfall with an explicit RGB palette (noise dark, signals bright)."""
    PAL = _palette()

    def paintEvent(self, _):
        p = QtGui.QPainter(self)
        h, w = self.img.shape
        rgb = np.ascontiguousarray(self.PAL[self.img])
        q = QtGui.QImage(rgb.data, w, h, 3 * w, QtGui.QImage.Format_RGB888)
        p.drawImage(self.rect(), q)
        p.setPen(QtGui.QColor("#e1e6eb"))
        p.drawText(6, 14, "Waterfall (newest at top)")
        p.end()


class SdrMonitorView(QtWidgets.QWidget):
    """Receive-only SDR monitor. All decoding happens on a worker thread; the GUI polls a status snapshot."""

    def __init__(self, theme):
        super().__init__()
        self.t = theme
        self.run = None
        self.thread: threading.Thread | None = None
        self.spectrum = Spectrum()
        self.shown_msgs = 0
        self.error = ""
        self._build()
        self.timer = QtCore.QTimer(self)
        self.timer.timeout.connect(self.refresh)
        self.timer.start(200)

    # ---- layout -------------------------------------------------------------------------------------------------
    def _build(self):
        v = QtWidgets.QVBoxLayout(self)
        form = QtWidgets.QHBoxLayout()
        self.source = QtWidgets.QComboBox()
        self.source.addItems(["SYNTHETIC demo (no hardware)", "SDRplay RSP1A / RSP1B via SDRconnect", "Pluto via SoapySDR",
                              "Recording (SigMF / raw)…"])
        self.channel = QtWidgets.QDoubleSpinBox()
        self.channel.setDecimals(6)
        self.channel.setRange(1.0, 6000.0)
        self.channel.setValue(433.475)
        self.channel.setSuffix(" MHz")
        self.rate = QtWidgets.QComboBox()
        self.rate.addItems(["125000", "250000", "500000", "1000000", "2000000"])
        self.rate.setCurrentText("250000")
        self.btn_start = QtWidgets.QPushButton("Start (receive only)")
        self.btn_stop = QtWidgets.QPushButton("Stop")
        self.btn_stop.setEnabled(False)
        self.btn_start.clicked.connect(self.start)
        self.btn_stop.clicked.connect(self.stop)
        for w in (QtWidgets.QLabel("Source"), self.source, QtWidgets.QLabel("Channel"), self.channel,
                  QtWidgets.QLabel("IQ rate"), self.rate, self.btn_start, self.btn_stop):
            form.addWidget(w)
        form.addStretch(1)
        v.addLayout(form)

        ctl = QtWidgets.QHBoxLayout()
        self.lna = QtWidgets.QSpinBox()
        self.lna.setRange(0, 27)
        self.antenna = QtWidgets.QComboBox()
        self.btn_apply = QtWidgets.QPushButton("Apply SDR settings")
        self.btn_apply.setEnabled(False)
        self.btn_apply.clicked.connect(self.apply_sdr)
        self.rec_s = QtWidgets.QSpinBox()
        self.rec_s.setRange(1, 600)
        self.rec_s.setValue(30)
        self.rec_s.setSuffix(" s")
        self.btn_rec = QtWidgets.QPushButton("Record IQ")
        self.btn_rec.setEnabled(False)
        self.btn_rec.clicked.connect(self.record)
        for w in (QtWidgets.QLabel("SDRconnect LNA state (higher = less gain)"), self.lna,
                  QtWidgets.QLabel("Antenna"), self.antenna, self.btn_apply, QtWidgets.QLabel("   Bounded IQ recording"),
                  self.rec_s, self.btn_rec):
            ctl.addWidget(w)
        ctl.addStretch(1)
        v.addLayout(ctl)

        self.status = QtWidgets.QLabel("STOPPED")
        f = self.status.font()
        f.setPointSize(f.pointSize() + 6)
        f.setBold(True)
        self.status.setFont(f)
        self.label = QtWidgets.QLabel("")
        top = QtWidgets.QHBoxLayout()
        top.addWidget(self.status)
        top.addWidget(self.label)
        top.addStretch(1)
        v.addLayout(top)

        split = QtWidgets.QSplitter(QtCore.Qt.Horizontal)
        left = QtWidgets.QWidget()
        lv = QtWidgets.QVBoxLayout(left)
        lv.setContentsMargins(0, 0, 0, 0)
        self.plot = SpectrumPlot(self.t)
        self.wf = Waterfall(self.t, rows=160, bins=512)
        lv.addWidget(self.plot, 2)
        lv.addWidget(self.wf, 2)
        self.msgs = QtWidgets.QTableWidget(0, 7)
        self.msgs.setHorizontalHeaderLabels(["time", "label", "from", "to", "format", "dBFS (uncal.)", "text"])
        self.msgs.horizontalHeader().setStretchLastSection(True)
        self.msgs.verticalHeader().setVisible(False)
        self.msgs.setEditTriggers(QtWidgets.QAbstractItemView.NoEditTriggers)
        lv.addWidget(self.msgs, 2)
        split.addWidget(left)
        self.details = QtWidgets.QPlainTextEdit()
        self.details.setReadOnly(True)
        self.details.setFont(QtGui.QFontDatabase.systemFont(QtGui.QFontDatabase.FixedFont))
        self.details.setMinimumWidth(360)
        self.details.setLineWrapMode(QtWidgets.QPlainTextEdit.WidgetWidth)
        split.addWidget(self.details)
        split.setStretchFactor(0, 3)
        v.addWidget(split, 1)
        note = QtWidgets.QLabel("RECEIVE ONLY. Studio never forwards to Telegram (START_SDRPLAY_RX.bat does, for "
                                "allow-listed callsigns) and never transmits. Levels are uncalibrated dBFS.")
        note.setWordWrap(True)
        v.addWidget(note)
        self._paint_status("STOPPED")

    def _paint_status(self, st: str):
        self.status.setText(st)
        c = self.t.get(STATUS_COLOURS.get(st, "fg"), self.t["fg"])
        self.status.setStyleSheet(f"color: {c}")

    # ---- control --------------------------------------------------------------------------------------------------
    def _config(self):
        _, config, runner, sources = _sdr_pkg()
        cfg = config.Config()
        r = cfg.receiver
        r.channel_hz = round(self.channel.value() * 1e6)
        r.sample_rate = float(self.rate.currentText())
        r.lo_offset_hz = min(50_000.0, r.sample_rate / 2 - 15_000)
        r.receiver_name = "Studio SDR monitor"
        i = self.source.currentIndex()
        r.source = ["synthetic", "sdrconnect", "pluto", "file"][i]
        if r.source == "pluto":
            r.soapy_args = "driver=plutosdr"
            r.sample_rate = max(r.sample_rate, 1_000_000.0)     # the Pluto's lowest native rate is about 521 kS/s
        if r.source == "file":
            path, _ = QtWidgets.QFileDialog.getOpenFileName(self, "IQ recording", "",
                                                            "SigMF (*.sigmf-meta);;Raw IQ (*.cf32 *.ci16 *.cu8 *.raw)")
            if not path:
                return None
            r.file = path
        cfg.telegram.enabled = False                             # Studio never forwards
        return cfg

    def start(self, cfg=None, realtime: bool = True, label: str | None = None):
        if self.run is not None and self.thread is not None and not self.thread.is_alive():
            self.run, self.thread = None, None           # the previous source ended on its own
        if self.run is not None:
            return
        _, config, runner, sources = _sdr_pkg()
        cfg = cfg or self._config()
        if cfg is None:
            return
        try:
            src = runner.make_source(cfg, realtime=realtime, label=label)
        except (ValueError, OSError) as e:
            self._fail("CONFIG_ERROR", str(e))
            return
        self.spectrum = Spectrum()
        self.shown_msgs = 0
        self.msgs.setRowCount(0)
        self.error = ""
        run = runner.ReceiverRun(cfg, src, None, on_block=self._on_block)
        self._rec = None
        self._rec_lock = threading.Lock()

        def work():
            try:
                run.open()
            except sources.SourceError as e:
                self.error = f"{e.status}: {e}"
                run.state = e.status
                return
            except Exception as e:  # noqa: BLE001 - shown to the operator, never swallowed silently
                self.error = f"{type(e).__name__}: {e}"
                run.state = "CONFIG_ERROR"
                return
            while not run.stop_event.is_set():
                if not run.step(0.5):
                    break
            self._close_recording()
            run.close()

        i = ["synthetic", "sdrconnect", "pluto", "file"].index(cfg.receiver.source) \
            if cfg.receiver.source in ("synthetic", "sdrconnect", "pluto", "file") else -1
        if i >= 0:
            self.source.setCurrentIndex(i)
        self.run = run
        self.thread = threading.Thread(target=work, name="sdr-monitor", daemon=True)
        self.thread.start()
        self.btn_start.setEnabled(False)
        self.btn_stop.setEnabled(True)
        self.btn_rec.setEnabled(True)
        self.btn_apply.setEnabled(cfg.receiver.source == "sdrconnect")

    def stop(self):
        if self.run is None:
            return
        self.run.stop_event.set()
        if self.thread:
            self.thread.join(timeout=5)
        self.refresh()
        self.run = None
        self.thread = None
        self.btn_start.setEnabled(True)
        self.btn_stop.setEnabled(False)
        self.btn_rec.setEnabled(False)
        self.btn_apply.setEnabled(False)
        self._paint_status("STOPPED")

    def _fail(self, st, msg):
        self._paint_status(st)
        self.details.setPlainText(msg)

    def apply_sdr(self):
        src = self.run.src if self.run else None
        if src is None or not hasattr(src, "request"):
            return
        try:
            src.request("lna_state", str(self.lna.value()))
            if self.antenna.currentText():
                src.request("active_antenna", self.antenna.currentText())
        except ValueError as e:
            QtWidgets.QMessageBox.warning(self, "SDR setting refused", str(e))

    # ---- IQ tap: spectrum and the bounded recorder (receive thread) --------------------------------------------------
    def _on_block(self, z):
        self.spectrum.push(z)
        rec = getattr(self, "_rec", None)
        if rec is not None:
            with self._rec_lock:
                if self._rec is not None and not self._rec.write(z):
                    self._rec = None

    def record(self):
        if self.run is None or self.run.decoder is None:
            return
        from m17link_sdr.recorder import IqRecorder
        src = self.run.src
        d = self.run.cfg.log_dir().parent / "recordings"
        name = datetime.datetime.now().strftime("%Y%m%d-%H%M%S") + "-" + src.label.lower()
        with self._rec_lock:
            self._close_recording(locked=True)
            self._rec = IqRecorder(d / name, src.rate, src.centre_hz, label=src.label,
                                   max_seconds=self.rec_s.value(), channel_hz=self.run.channel_hz)
        self.rec_path = self._rec.meta_path

    def _close_recording(self, locked: bool = False):
        lock = getattr(self, "_rec_lock", None)
        if lock is None:
            return
        if not locked:
            lock.acquire()
        try:
            if self._rec is not None:
                self._rec.close()
                self._rec = None
        finally:
            if not locked:
                lock.release()

    # ---- display ----------------------------------------------------------------------------------------------------
    def refresh(self):
        run = self.run
        if run is None:
            return
        if run.decoder is None:
            st = run.state if self.error else "STARTING"
            self._paint_status(st)
            if self.error:
                self.details.setPlainText(self.error)
            return
        s = run.status()
        ended = self.thread is not None and not self.thread.is_alive()
        self._paint_status("SOURCE ENDED" if ended and s["status"] in ("IQ_STALLED", "PACKET_VALID", "M17_DETECTED",
                                                                       "RECEIVING_IQ", "NO_M17_SYNC")
                           else s["status"])
        self.label.setText(f"[{s['label']}]  {s['source']}: {s['device'] or '(no receiver)'}"
                           + (f"  serial {s['serial']}" if s.get("serial") else ""))
        src = run.src
        # the controls follow the receiver SDRconnect has active (RSP1A, RSP1B, ...): refilled when it changes
        if hasattr(src, "props") and (self.antenna.count() == 0 or s["device"] != getattr(self, "_ctl_device", None)):
            self._ctl_device = s["device"]
            ants = list((s.get("caps") or {}).get("antennas") or
                        [a.strip() for a in src.props.get("valid_antennas", "").split(",") if a.strip()])
            self.antenna.clear()
            self.antenna.addItems(ants)
            self.antenna.setEnabled(bool(ants))
            if src.props.get("active_antenna") in ants:
                self.antenna.setCurrentText(src.props["active_antenna"])
            try:
                self.lna.setRange(int(float(src.props.get("lna_state_min", 0))),
                                  int(float(src.props.get("lna_state_max", 27))))
                self.lna.setValue(int(float(src.props.get("lna_state", 0))))
            except ValueError:
                pass
        avg, rows = self.spectrum.take()
        off = (s["channel_hz"] or 0) - (s["centre_hz"] or 0)
        if avg is not None:
            self.plot.set(avg, s["rate"] or 1, off)
        for row in rows:
            self.wf.push(row, lo=-110.0, hi=-20.0)
        st = s["stages"]
        lines = [
            f"Channel      {(s['channel_hz'] or 0) / 1e6:.6f} MHz",
            f"SDR centre   {(s['centre_hz'] or 0) / 1e6:.6f} MHz",
            f"IQ rate      {s['rate'] or 0:.0f} set, {s['measured_rate'] or 0:.0f} measured",
            f"IQ samples   {s['iq_samples']:,}",
            f"Gaps         {s['gaps']}   overflows {s['overflows']}",
            f"Repeated buf {s['duplicate_buffers']}   overload {s['overload_reports']}",
            f"Level        {s['level_dbfs']} dBFS, {s['above_floor_db']} dB above band median",
            "",
            f"RF detected  {st.get('rf_detected', 0)}",
            "",
            "CANDIDATES (noise can make these)",
            f"  M17 sync locks   {st.get('m17_sync', 0)}",
            f"  Packet frames    {st.get('packet_received', 0)}",
            f"  1600 frames      {st.get('stream_frames', 0)}",
            "VALIDATED",
            f"  LSF CRC ok       {st.get('lsf_valid', 0)}",
            f"  Packet CRC ok    {st.get('crc_valid', 0)}",
            f"  with own LSF     {st.get('packet_validated', 0)}",
            f"  1600 trusted     {st.get('stream_trusted', 0)}",
            f"  MESSAGES         {st.get('message_decoded', 0)}",
            "NOT VALIDATED",
            f"  LSF CRC fail     {st.get('lsf_fail', 0)}",
            f"  Packet CRC fail  {st.get('crc_fail', 0)}",
            f"  no session LSF   {st.get('packet_no_session_lsf', 0)}",
            f"  Rejected msgs    {st.get('message_rejected', 0)}   unsupported {st.get('unsupported', 0)}",
            f"  Duplicates       {st.get('duplicates', 0)}   discontinuities {st.get('discontinuities', 0)}",
            "",
            "A failed CRC is a candidate that did not check",
            "out, often noise: not a lost message.",
            "",
            "Telegram     TELEGRAM_DISABLED (Studio never forwards)",
        ]
        sm = s.get("summary")
        if ended and sm:
            c, ok = sm["candidates"], sm["validated"]
            lines += ["", f"SESSION SUMMARY: {ok['messages']} message(s) validated from {c['sync_locks']} sync "
                          f"lock(s), {c['packets']} packet frame(s) and {c['stream_frames']} 1600 frame(s)."]
        if s["reject_reasons"]:
            lines += ["", "Rejected because:"] + [f"  {k}: {v}" for k, v in s["reject_reasons"].items()]
        rec = getattr(self, "_rec", None)
        if rec is not None:
            lines += ["", f"Recording    {rec.seconds:.1f} s -> {rec.meta_path.name}"]
        if s["error"] or self.error:
            lines += ["", "ERROR: " + (s["error"] or self.error)]
        self.details.setPlainText("\n".join(lines))
        new = run.messages[self.shown_msgs:] if len(run.messages) >= self.shown_msgs else run.messages
        for m in new:
            r = self.msgs.rowCount()
            self.msgs.insertRow(r)
            vals = [time.strftime("%H:%M:%S", time.localtime(m.t_wall)), m.label, m.src, m.dst, m.kind,
                    "" if m.level_dbfs is None else f"{m.level_dbfs:.1f}", m.text]
            for c, val in enumerate(vals):
                rtl = c == 6 and any("\u0590" <= ch <= "\u05ff" for ch in val)
                # Qt's item views lay text out in the widget's direction: embed Hebrew text right-to-left (RLE..PDF)
                it = QtWidgets.QTableWidgetItem("\u202b" + val + "\u202c" if rtl else val)
                if c == 6:
                    it.setTextAlignment(QtCore.Qt.AlignRight | QtCore.Qt.AlignVCenter
                                        if any("֐" <= ch <= "׿" for ch in val) else
                                        QtCore.Qt.AlignLeft | QtCore.Qt.AlignVCenter)
                self.msgs.setItem(r, c, it)
            self.msgs.scrollToBottom()
        self.shown_msgs = len(run.messages)
        if ended:
            self.btn_rec.setEnabled(False)
            self.btn_apply.setEnabled(False)
            self.btn_start.setEnabled(True)

    def shutdown(self):
        self.stop()
