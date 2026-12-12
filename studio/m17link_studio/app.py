# SPDX-License-Identifier: MIT
"""M17Link Studio main window (PySide6).

Run:  python -m m17link_studio            (from studio/, with host/sdk/python on PYTHONPATH)
      python -m m17link_studio --demo     start the SYNTHETIC offline demo immediately
"""
from __future__ import annotations

import argparse
import json
import sys
import time

import numpy as np
from PySide6 import QtCore, QtGui, QtWidgets

from m17link import cps
from . import __version__
from . import engine as E

DARK = {"bg": "#14171c", "panel": "#1c2028", "fg": "#e1e6eb", "dim": "#7c8594", "acc": "#40aaff", "warn": "#ffbe28",
        "bad": "#f04646", "ok": "#50c878", "grid": "#2a303a"}
LIGHT = {"bg": "#f5f6f8", "panel": "#ffffff", "fg": "#14161a", "dim": "#6e7480", "acc": "#0064c8", "warn": "#b46e00",
         "bad": "#c81e1e", "ok": "#148c3c", "grid": "#d8dce2"}


def apply_theme(app: QtWidgets.QApplication, t: dict) -> None:
    pal = QtGui.QPalette()
    c = QtGui.QColor
    pal.setColor(QtGui.QPalette.Window, c(t["bg"]))
    pal.setColor(QtGui.QPalette.WindowText, c(t["fg"]))
    pal.setColor(QtGui.QPalette.Base, c(t["panel"]))
    pal.setColor(QtGui.QPalette.AlternateBase, c(t["bg"]))
    pal.setColor(QtGui.QPalette.Text, c(t["fg"]))
    pal.setColor(QtGui.QPalette.Button, c(t["panel"]))
    pal.setColor(QtGui.QPalette.ButtonText, c(t["fg"]))
    pal.setColor(QtGui.QPalette.Highlight, c(t["acc"]))
    pal.setColor(QtGui.QPalette.HighlightedText, c("#ffffff"))
    app.setStyle("Fusion")
    app.setPalette(pal)


class Plot(QtWidgets.QWidget):
    """Small QPainter canvas base (no third-party plotting dependency)."""

    def __init__(self, title: str, theme: dict):
        super().__init__()
        self.title, self.t = title, theme
        self.setMinimumSize(320, 200)

    def frame(self, p: QtGui.QPainter):
        r = self.rect()
        p.fillRect(r, QtGui.QColor(self.t["panel"]))
        p.setPen(QtGui.QColor(self.t["grid"]))
        for i in range(1, 8):
            x = r.width() * i // 8
            p.drawLine(x, 20, x, r.height())
            y = 20 + (r.height() - 20) * i // 8
            p.drawLine(0, y, r.width(), y)
        p.setPen(QtGui.QColor(self.t["dim"]))
        p.drawText(6, 14, self.title)


class SpectrumView(Plot):
    def __init__(self, theme):
        super().__init__("Spectrum / waterfall", theme)
        self.freqs = np.zeros(1)
        self.db = np.zeros(1)
        self.wf = QtGui.QImage(512, 120, QtGui.QImage.Format_RGB32)
        self.wf.fill(QtGui.QColor(theme["panel"]))

    def update_data(self, freqs, db):
        self.freqs, self.db = freqs, db
        # scroll the waterfall one line
        img = self.wf.copy(0, 0, 512, 119)
        self.wf.fill(QtGui.QColor(self.t["panel"]))
        p = QtGui.QPainter(self.wf)
        p.drawImage(0, 1, img)
        v = np.interp(np.linspace(0, len(db) - 1, 512), np.arange(len(db)), db)
        lv = np.clip((v - (np.max(v) - 70)) / 70, 0, 1)
        for x, a in enumerate(lv):
            p.setPen(QtGui.QColor.fromHsvF(0.66 * (1 - a), 0.9, 0.25 + 0.75 * a))
            p.drawPoint(x, 0)
        p.end()
        self.update()

    def paintEvent(self, _):
        p = QtGui.QPainter(self)
        self.frame(p)
        r = self.rect()
        h = (r.height() - 20) // 2
        if len(self.db) > 1:
            xs = np.linspace(0, r.width(), len(self.db))
            top = float(np.max(self.db)) + 3
            ys = 20 + h * (1 - np.clip((self.db - (top - 80)) / 80, 0, 1))
            p.setPen(QtGui.QPen(QtGui.QColor(self.t["acc"]), 1.2))
            p.drawPolyline(QtGui.QPolygonF([QtCore.QPointF(float(a), float(b)) for a, b in zip(xs, ys)]))
            p.setPen(QtGui.QColor(self.t["dim"]))
            p.drawText(6, 20 + h - 4, f"{self.freqs[0] / 1e3:.0f} kHz")
            p.drawText(r.width() - 60, 20 + h - 4, f"+{self.freqs[-1] / 1e3:.0f} kHz")
            p.drawText(r.width() // 2 - 60, 34, f"ref {top:.0f} dBFS, 10 dB/div")
        p.drawImage(QtCore.QRect(0, 20 + h, r.width(), r.height() - 20 - h), self.wf)
        p.end()


class EyeView(Plot):
    def __init__(self, theme):
        super().__init__("Eye diagram (matched filter, 2 symbols)", theme)
        self.traces = np.zeros((0, 21))

    def paintEvent(self, _):
        p = QtGui.QPainter(self)
        self.frame(p)
        r = self.rect()
        col = QtGui.QColor(self.t["ok"])
        col.setAlpha(40)
        p.setPen(QtGui.QPen(col, 1))
        lim = 3600.0
        for tr in self.traces:
            xs = np.linspace(0, r.width(), len(tr))
            ys = 20 + (r.height() - 20) * (0.5 - tr / (2 * lim))
            p.drawPolyline(QtGui.QPolygonF([QtCore.QPointF(float(a), float(b)) for a, b in zip(xs, ys)]))
        p.setPen(QtGui.QColor(self.t["dim"]))
        p.drawText(6, r.height() - 6, f"{len(self.traces)} traces")
        p.end()


class HistView(Plot):
    def __init__(self, theme):
        super().__init__("Symbol histogram (deviation at symbol instants)", theme)
        self.h = np.zeros(64)

    def paintEvent(self, _):
        p = QtGui.QPainter(self)
        self.frame(p)
        r = self.rect()
        if self.h.max() > 0:
            w = r.width() / len(self.h)
            for i, v in enumerate(self.h / self.h.max()):
                hh = (r.height() - 30) * v
                p.fillRect(QtCore.QRectF(i * w, r.height() - hh, w - 1, hh), QtGui.QColor(self.t["acc"]))
        p.setPen(QtGui.QColor(self.t["dim"]))
        for lab, x in (("-2400", 1 / 6), ("-800", 0.39), ("+800", 0.61), ("+2400", 5 / 6)):
            p.drawText(int(r.width() * x) - 16, 30, lab)
        p.end()


class CpsView(QtWidgets.QWidget):
    COLS = ["name", "rx_hz", "tx_hz", "mode", "power", "bandwidth_khz", "ctcss_tx", "color_code", "timeslot", "contact", "can"]

    def __init__(self, parent=None):
        super().__init__(parent)
        self.cp = cps.demo_codeplug()
        lay = QtWidgets.QVBoxLayout(self)
        top = QtWidgets.QHBoxLayout()
        self.callsign = QtWidgets.QLineEdit(self.cp.callsign)
        self.callsign.setMaximumWidth(140)
        top.addWidget(QtWidgets.QLabel("Callsign"))
        top.addWidget(self.callsign)
        for text, fn in (("Validate", self.validate), ("Open JSON…", self.open_json), ("Save JSON…", self.save_json),
                         ("Import CSV…", self.import_csv), ("Export CSV…", self.export_csv),
                         ("Export qdmr YAML (experimental)…", self.export_qdmr), ("Write to radio…", self.write_radio)):
            b = QtWidgets.QPushButton(text)
            b.clicked.connect(fn)
            top.addWidget(b)
        top.addStretch()
        lay.addLayout(top)
        self.table = QtWidgets.QTableWidget(0, len(self.COLS))
        self.table.setHorizontalHeaderLabels(self.COLS)
        self.table.horizontalHeader().setSectionResizeMode(QtWidgets.QHeaderView.ResizeToContents)
        lay.addWidget(self.table, 3)
        self.issues = QtWidgets.QPlainTextEdit()
        self.issues.setReadOnly(True)
        self.issues.setMaximumHeight(140)
        lay.addWidget(self.issues, 1)
        self.load_table()

    def load_table(self):
        self.table.setRowCount(len(self.cp.channels))
        for r, ch in enumerate(self.cp.channels):
            for c, k in enumerate(self.COLS):
                v = getattr(ch, k)
                self.table.setItem(r, c, QtWidgets.QTableWidgetItem("" if v is None else str(v)))

    def read_table(self):
        chans = []
        for r in range(self.table.rowCount()):
            row = {k: (self.table.item(r, c).text().strip() if self.table.item(r, c) else "") for c, k in enumerate(self.COLS)}
            conv = {"rx_hz": int, "tx_hz": int, "bandwidth_khz": float, "ctcss_tx": float, "color_code": int,
                    "timeslot": int, "can": int}
            kw = {k: (None if v == "" and k not in ("name", "mode", "power") else conv[k](v) if k in conv else v)
                  for k, v in row.items()}
            chans.append(cps.Channel(**kw))
        self.cp.channels = chans
        self.cp.callsign = self.callsign.text().strip().upper()

    def validate(self) -> list:
        try:
            self.read_table()
        except ValueError as e:
            self.issues.setPlainText(f"error: cannot parse table: {e}")
            return [cps.Issue("error", "table", str(e))]
        iss = cps.validate(self.cp)
        self.issues.setPlainText("\n".join(f"{i.level.upper():7} {i.where}: {i.message}" for i in iss)
                                 or "No issues. (Validation only; nothing was written anywhere.)")
        return iss

    def _file(self, save, filt):
        f = (QtWidgets.QFileDialog.getSaveFileName if save else QtWidgets.QFileDialog.getOpenFileName)(self, "", "", filt)[0]
        return f or None

    def open_json(self):
        f = self._file(False, "Codeplug (*.json)")
        if f:
            self.cp = cps.Codeplug.from_json(open(f, encoding="utf-8").read())
            self.callsign.setText(self.cp.callsign)
            self.load_table()

    def save_json(self):
        self.read_table()
        f = self._file(True, "Codeplug (*.json)")
        if f:
            open(f, "w", encoding="utf-8").write(self.cp.to_json())

    def import_csv(self):
        f = self._file(False, "CSV (*.csv)")
        if f:
            errs = self.cp.channels_from_csv(open(f, encoding="utf-8").read())
            self.load_table()
            self.issues.setPlainText("\n".join(errs) or "CSV imported")

    def export_csv(self):
        self.read_table()
        f = self._file(True, "CSV (*.csv)")
        if f:
            open(f, "w", encoding="utf-8").write(self.cp.channels_to_csv())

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


class MainWindow(QtWidgets.QMainWindow):
    def __init__(self, theme="dark"):
        super().__init__()
        self.t = DARK if theme == "dark" else LIGHT
        self.setWindowTitle(f"M17Link Studio {__version__}")
        self.resize(1280, 820)
        self.engine = E.Engine()
        self.packets = 0
        self.last_lsf = None

        tb = self.addToolBar("Source")
        tb.setMovable(False)
        self.act_demo = tb.addAction("Offline demo (SYNTHETIC)", self.start_demo)
        tb.addAction("Open recording…", self.open_file)
        tb.addAction("Stop", self.engine.stop)
        tb.addSeparator()
        tb.addAction("Dark / light", self.toggle_theme)

        self.banner = QtWidgets.QLabel()
        self.banner.setAlignment(QtCore.Qt.AlignCenter)
        self.banner.setVisible(False)

        self.tabs = QtWidgets.QTabWidget()
        self.tabs.addTab(self._dashboard(), "Dashboard")
        self.timeline = self._table(["time", "event", "frame", "detail"])
        self.tabs.addTab(self.timeline, "Timeline")
        self.packet_table = self._table(["time", "src", "dst", "type", "CRC", "content"])
        self.tabs.addTab(self.packet_table, "Packets")
        self.inspector = QtWidgets.QPlainTextEdit()
        self.inspector.setReadOnly(True)
        self.inspector.setFont(QtGui.QFontDatabase.systemFont(QtGui.QFontDatabase.FixedFont))
        self.tabs.addTab(self.inspector, "Frame inspector")
        sig = QtWidgets.QWidget()
        g = QtWidgets.QGridLayout(sig)
        self.spec, self.eye, self.hist = SpectrumView(self.t), EyeView(self.t), HistView(self.t)
        g.addWidget(self.spec, 0, 0, 1, 2)
        g.addWidget(self.eye, 1, 0)
        g.addWidget(self.hist, 1, 1)
        self.tabs.addTab(sig, "Signal")
        self.cps = CpsView()
        self.tabs.addTab(self.cps, "CPS")
        self.timeline.itemSelectionChanged.connect(self.inspect)
        self.packet_table.itemSelectionChanged.connect(self.inspect_packet)
        self.events_by_row: list[dict] = []
        self.packets_by_row: list[dict] = []

        central = QtWidgets.QWidget()
        v = QtWidgets.QVBoxLayout(central)
        v.setContentsMargins(4, 4, 4, 4)
        v.addWidget(self.banner)
        v.addWidget(self.tabs)
        self.setCentralWidget(central)
        self.status = self.statusBar()
        self.timer = QtCore.QTimer(self)
        self.timer.timeout.connect(self.tick)
        self.timer.start(100)

    # ---- construction helpers ----------------------------------------------------
    def _table(self, cols):
        t = QtWidgets.QTableWidget(0, len(cols))
        t.setHorizontalHeaderLabels(cols)
        t.horizontalHeader().setStretchLastSection(True)
        t.setEditTriggers(QtWidgets.QAbstractItemView.NoEditTriggers)
        t.setSelectionBehavior(QtWidgets.QAbstractItemView.SelectRows)
        return t

    def _dashboard(self):
        w = QtWidgets.QWidget()
        f = QtWidgets.QFormLayout(w)
        self.dash = {}
        for k in ("Source", "State", "Last station", "Last destination", "Mode", "Frames (LSF/stream/packet/BERT)",
                  "Packets OK / CRC fail", "Syncs / lost", "FEC corrected bits (estimated raw BER)",
                  "Untrusted frames", "Event queue dropped"):
            lab = QtWidgets.QLabel("–")
            lab.setTextInteractionFlags(QtCore.Qt.TextSelectableByMouse)
            f.addRow(k + ":", lab)
            self.dash[k] = lab
        note = QtWidgets.QLabel("BER values are FEC-based estimates unless a BERT run is active (then measured).")
        note.setStyleSheet(f"color: {self.t['dim']}")
        f.addRow(note)
        return w

    # ---- sources ---------------------------------------------------------------------
    def start_demo(self, realtime=True):
        self.engine.start(E.DemoSource(realtime=realtime))

    def open_file(self):
        f, _ = QtWidgets.QFileDialog.getOpenFileName(self, "Open recording", "", "Recordings (*.f32 *.cf32 *.sym)")
        if not f:
            return
        fmt = f.rsplit(".", 1)[-1]
        rate = 48000.0
        if fmt == "cf32":
            rate, ok = QtWidgets.QInputDialog.getDouble(self, "Sample rate", "IQ sample rate (S/s):", 240000, 48000, 20e6)
            if not ok:
                return
        self.engine.start(E.FileSource(f, fmt, rate))

    def toggle_theme(self):
        self.t = LIGHT if self.t is DARK else DARK
        apply_theme(QtWidgets.QApplication.instance(), self.t)
        for v in (self.spec, self.eye, self.hist):
            v.t = self.t
            v.update()

    # ---- periodic update ----------------------------------------------------------------
    def tick(self):
        src = self.engine.source
        synthetic = bool(src and src.synthetic)
        self.banner.setVisible(synthetic)
        if synthetic:
            self.banner.setText("SYNTHETIC DATA — generated by M17Link's own encoder. Not a recording, not a hardware result.")
            self.banner.setStyleSheet(f"background: {self.t['warn']}; color: black; padding: 4px; font-weight: bold;")
        for d in self.engine.drain():
            self.add_event(d)
        c = self.engine.counters
        if c:
            fr = c["frames"]
            self.dash["Frames (LSF/stream/packet/BERT)"].setText(f"{fr[0]} / {fr[1]} / {fr[2]} / {fr[3]}")
            self.dash["Packets OK / CRC fail"].setText(f"{c['packets_ok']} / {c['packets_crc_fail']}")
            self.dash["Syncs / lost"].setText(f"{c['syncs_acquired']} / {c['sync_lost']}")
            ber = c["fec_corrected_bits"] / c["fec_total_bits"] if c["fec_total_bits"] else 0
            self.dash["FEC corrected bits (estimated raw BER)"].setText(f"{c['fec_corrected_bits']} ({ber:.2%}, estimate)")
            self.dash["Untrusted frames"].setText(str(c["frames_untrusted"]))
        self.dash["Source"].setText(src.name if src else "none")
        self.dash["State"].setText(("running" if self.engine.running else "stopped") +
                                   (f" — error: {self.engine.error}" if self.engine.error else ""))
        self.dash["Event queue dropped"].setText(str(self.engine.dropped_events))
        scope, spec = self.engine.snapshot()
        if np.any(spec):
            fs = getattr(src, "rate", E.FS) if src and src.kind == "iq" else E.FS
            self.spec.update_data(*E.spectrum_db(spec, fs))
        if np.any(scope):
            self.eye.traces = E.eye_traces(scope[-24000:])
            self.hist.h = E.symbol_histogram(scope)[0]
            self.eye.update()
            self.hist.update()
        self.status.showMessage(f"{self.engine.samples} samples processed")

    def add_event(self, d: dict):
        if self.timeline.rowCount() >= 5000:       # bounded view
            self.timeline.removeRow(0)
            self.events_by_row.pop(0)
        r = self.timeline.rowCount()
        self.timeline.insertRow(r)
        detail = ""
        if d["event"] == "lsf":
            f = E.lsf_fields(d["lsf"])
            self.last_lsf = f
            detail = f"{f['src']} -> {f['dst']} {f['mode']} {f['data_type']} CAN {f['can']}" + ("" if d["crc_ok"] else " CRC FAIL")
            self.dash["Last station"].setText(f["src"])
            self.dash["Last destination"].setText(f["dst"])
            self.dash["Mode"].setText(f"{f['mode']} / {f['data_type']}")
        elif d["event"] == "stream":
            detail = f"FN {d['fn']}{' EOS' if d['eos'] else ''} {'trusted' if d['trusted'] else 'UNTRUSTED'}"
        elif d["event"] == "packet":
            detail = f"{len(d['data']) // 2} bytes CRC {'OK' if d['crc_ok'] else 'FAIL'}"
            self.add_packet(d)
        elif d["event"] == "bert":
            detail = f"bits {d['bert_bits']} errors {d['bert_errors']} (measured)"
        for c, v in enumerate((time.strftime("%H:%M:%S", time.localtime(d["t"])), d["event"], d.get("frame_type") or "", detail)):
            self.timeline.setItem(r, c, QtWidgets.QTableWidgetItem(str(v)))
        self.events_by_row.append(d)

    def add_packet(self, d):
        data = bytes.fromhex(d["data"])
        kind = {0x00: "RAW", 0x05: "SMS", 0x07: "TLE"}.get(data[0] if data else -1, f"0x{data[0]:02x}" if data else "?")
        content = data[1:].rstrip(b"\0").decode("utf-8", "replace") if kind == "SMS" else data[1:].hex()
        lsf = self.last_lsf or {"src": "?", "dst": "?"}
        r = self.packet_table.rowCount()
        self.packet_table.insertRow(r)
        for c, v in enumerate((time.strftime("%H:%M:%S", time.localtime(d["t"])), lsf["src"], lsf["dst"], kind,
                               "OK" if d["crc_ok"] else "FAIL", content)):
            self.packet_table.setItem(r, c, QtWidgets.QTableWidgetItem(v))
        self.packets_by_row.append(d)
        self.packets += 1

    def inspect(self):
        rows = self.timeline.selectionModel().selectedRows()
        if rows:
            self.show_detail(self.events_by_row[rows[0].row()])

    def inspect_packet(self):
        rows = self.packet_table.selectionModel().selectedRows()
        if rows:
            self.show_detail(self.packets_by_row[rows[0].row()])

    def show_detail(self, d):
        d = dict(d)
        if d.get("event") == "lsf":
            d["decoded"] = E.lsf_fields(d["lsf"])
        self.inspector.setPlainText(json.dumps(d, indent=2, default=str))
        self.tabs.setCurrentWidget(self.inspector)

    def closeEvent(self, e):
        self.engine.stop()
        super().closeEvent(e)


def main(argv=None):
    ap = argparse.ArgumentParser(prog="m17link-studio")
    ap.add_argument("--demo", action="store_true", help="start the SYNTHETIC offline demo")
    ap.add_argument("--light", action="store_true")
    a = ap.parse_args(argv)
    app = QtWidgets.QApplication(sys.argv[:1])
    theme = "light" if a.light else "dark"
    apply_theme(app, LIGHT if a.light else DARK)
    w = MainWindow(theme)
    w.show()
    if a.demo:
        w.start_demo()
    return app.exec()
