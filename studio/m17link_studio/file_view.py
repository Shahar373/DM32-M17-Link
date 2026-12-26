# SPDX-License-Identifier: MIT
"""Studio "Files" tab: fragmented file transfer with selective acknowledgements (m17link.apl) over DATA ONLY or
M17 packets. All radio I/O runs in m17link.file_session.FileTransferSession's threads; this view only reads
snapshots. DELIVERED appears only after the receiver confirmed the whole file and its CRC-32."""
from __future__ import annotations

import os
import pathlib

from PySide6 import QtCore, QtGui, QtWidgets

from m17link import bearer as B
from m17link.file_session import MAX_FILE, FileTransferSession, estimate
from m17link.ports import PortBusy

from . import shared_link
from .messenger_view import serial_ports
from .port_guard import REGISTRY
from .panels import _banner

COLS = ["#", "Dir", "Name", "Peer", "Bytes", "State", "Progress", "Confirmed", "Missing", "Sent / resent",
        "ACKs", "Estimate s", "Elapsed s", "bit/s", "Saved as / error"]
COLOURS = {"delivered": "#50c878", "received": "#50c878", "failed": "#f04646", "rejected": "#f04646",
           "cancelled": "#ffbe28", "sent-unconfirmed": "#ffbe28", "waiting-ack": "#40aaff", "sending": "#40aaff",
           "queued": "#7c8594"}


def _preview(data: bytes, n: int = 400) -> str:
    try:
        return data[:n].decode("utf-8") + ("…" if len(data) > n else "")
    except UnicodeDecodeError:
        h = data[:96].hex(" ")
        return f"(binary) {h}" + (" …" if len(data) > 96 else "")


class FileTransferView(QtWidgets.QWidget):
    event = QtCore.Signal(str, object)

    def __init__(self, parent=None, output_dir: str | None = None, timer_ms: int = 250):
        super().__init__(parent)
        self.output_dir = output_dir or os.path.join(os.path.expanduser("~"), ".m17link", "received")
        self.session = FileTransferSession(owner="FILES", registry=REGISTRY, output_dir=self.output_dir,
                                           on_event=lambda k, d: self.event.emit(k, d))
        self.event.connect(self._on_event)
        self._data: bytes = b""
        self._name = ""
        lay = QtWidgets.QVBoxLayout(self)
        self.banner = _banner("Not connected. Files are cut into fragments (APL); the receiver confirms what it holds "
                              "and only missing fragments are sent again. Nothing is sent until you press Send.",
                              "#7fb8ff")
        lay.addWidget(self.banner)
        top = QtWidgets.QHBoxLayout()
        top.addWidget(self._connection_box(), 1)
        top.addWidget(self._send_box(), 1)
        lay.addLayout(top)
        lay.addWidget(self._table_box(), 1)
        self.simbox = self._sim_box()
        lay.addWidget(self.simbox)
        self.simbox.setVisible(False)
        self.info = QtWidgets.QLabel("")
        self.info.setWordWrap(True)
        lay.addWidget(self.info)
        self.timer = QtCore.QTimer(self)
        self.timer.timeout.connect(self.refresh)
        if timer_ms:
            self.timer.start(timer_ms)
        self.refresh()

    # ---- layout -------------------------------------------------------------------------------------------------
    def _connection_box(self) -> QtWidgets.QGroupBox:
        box = QtWidgets.QGroupBox("Connection")
        f = QtWidgets.QFormLayout(box)
        self.port = QtWidgets.QComboBox()
        self.port.setEditable(True)
        self.port.addItems(["simulation"] + serial_ports() + ["tcp:127.0.0.1:8001"])
        f.addRow("Radio link:", self.port)
        row = QtWidgets.QHBoxLayout()
        self.own = QtWidgets.QLineEdit("N0CALL")
        self.own.setMaxLength(9)
        self.can = QtWidgets.QSpinBox()
        self.can.setRange(0, 15)
        row.addWidget(self.own)
        row.addWidget(QtWidgets.QLabel("CAN"))
        row.addWidget(self.can)
        f.addRow("Own callsign:", row)
        self.bearer = QtWidgets.QComboBox()
        self.bearer.addItem("DATA ONLY stream (up to 3836 B per fragment)", "stream")
        self.bearer.addItem("M17 packets (up to 822 B per fragment)", "packet")
        self.bearer.setToolTip("Chosen by you. Which one is faster depends on the radio's per-transmission overhead "
                               "and on frame loss (model: docs/development/ADAPTIVE_TRANSPORT.md).")
        f.addRow("Transport:", self.bearer)
        self.frag = QtWidgets.QComboBox()
        self.frag.addItem("Largest the transport allows", None)
        for n in (2048, 1024, 512, 256):
            self.frag.addItem(f"{n} B", n)
        self.frag.setToolTip("Smaller fragments survive frame loss better but cost one transmission each.")
        f.addRow("Fragment size:", self.frag)
        self.ack = QtWidgets.QComboBox()
        self.ack.addItem("Ask me before sending acknowledgements (radio default)", "manual")
        self.ack.addItem("Send acknowledgements automatically (transmits!)", "auto")
        self.ack.addItem("Never send acknowledgements (receive only)", "never")
        self.ack.setToolTip("Acknowledgements are transmissions from this radio. On a real radio they wait for you "
                            "unless you choose automatic. In simulation they are automatic.")
        f.addRow("Acknowledgements:", self.ack)
        self.share_cb = shared_link.checkbox()
        f.addRow(self.share_cb)
        r = QtWidgets.QHBoxLayout()
        self.connect_btn = QtWidgets.QPushButton("Connect")
        self.connect_btn.clicked.connect(self.toggle_connection)
        self.arm_btn = QtWidgets.QPushButton("Request Host TX")
        self.arm_btn.clicked.connect(self.session.request_arm)
        r.addWidget(self.connect_btn)
        r.addWidget(self.arm_btn)
        r.addStretch(1)
        f.addRow(r)
        self.status = QtWidgets.QLabel("disconnected")
        self.status.setWordWrap(True)
        f.addRow("Status:", self.status)
        return box

    def _send_box(self) -> QtWidgets.QGroupBox:
        box = QtWidgets.QGroupBox("Send a file")
        f = QtWidgets.QFormLayout(box)
        self.dest = QtWidgets.QLineEdit("N0PEER")
        f.addRow("To:", self.dest)
        r = QtWidgets.QHBoxLayout()
        self.file_label = QtWidgets.QLabel("no file")
        b = QtWidgets.QPushButton("Choose file…")
        b.clicked.connect(self.choose_file)
        r.addWidget(self.file_label, 1)
        r.addWidget(b)
        f.addRow("File:", r)
        self.estimate = QtWidgets.QLabel("-")
        self.estimate.setWordWrap(True)
        f.addRow("Size / estimate:", self.estimate)
        self.suggestion = QtWidgets.QLabel("")
        self.suggestion.setWordWrap(True)
        self.suggestion.setStyleSheet("color: #8a8a8a;")
        f.addRow("Suggestion:", self.suggestion)
        self.preview = QtWidgets.QPlainTextEdit()
        self.preview.setReadOnly(True)
        self.preview.setMaximumHeight(90)
        f.addRow("Preview:", self.preview)
        self.confirmed = QtWidgets.QCheckBox("Ask the receiver to confirm (needed for DELIVERED and resume)")
        self.confirmed.setChecked(True)
        f.addRow(self.confirmed)
        r2 = QtWidgets.QHBoxLayout()
        self.send_btn = QtWidgets.QPushButton("Send")
        self.send_btn.clicked.connect(self.send)
        self.cancel_btn = QtWidgets.QPushButton("Cancel")
        self.cancel_btn.clicked.connect(lambda: self._selected() and self.session.cancel(self._selected()))
        self.resume_btn = QtWidgets.QPushButton("Resume")
        self.resume_btn.setToolTip("Continue a failed transfer: asks the receiver what it has, sends only the rest")
        self.resume_btn.clicked.connect(lambda: self._selected() and self.session.resume(self._selected()))
        self.open_btn = QtWidgets.QPushButton("Open received folder")
        self.open_btn.clicked.connect(self.open_output_dir)
        for w in (self.send_btn, self.cancel_btn, self.resume_btn, self.open_btn):
            r2.addWidget(w)
        f.addRow(r2)
        r3 = QtWidgets.QHBoxLayout()
        self.acks_label = QtWidgets.QLabel("No acknowledgement waiting.")
        self.acks_send = QtWidgets.QPushButton("Send acknowledgements")
        self.acks_send.clicked.connect(self.session.send_pending_acks)
        self.acks_drop = QtWidgets.QPushButton("Discard")
        self.acks_drop.clicked.connect(self.session.discard_pending_acks)
        r3.addWidget(self.acks_label, 1)
        r3.addWidget(self.acks_send)
        r3.addWidget(self.acks_drop)
        f.addRow(r3)
        return box

    def _table_box(self) -> QtWidgets.QGroupBox:
        box = QtWidgets.QGroupBox("Transfers")
        v = QtWidgets.QVBoxLayout(box)
        self.table = QtWidgets.QTableWidget(0, len(COLS))
        self.table.setHorizontalHeaderLabels(COLS)
        self.table.setSelectionBehavior(QtWidgets.QAbstractItemView.SelectRows)
        self.table.setEditTriggers(QtWidgets.QAbstractItemView.NoEditTriggers)
        self.table.horizontalHeader().setStretchLastSection(True)
        v.addWidget(self.table)
        self.totals = QtWidgets.QLabel("")
        v.addWidget(self.totals)
        return box

    def _sim_box(self) -> QtWidgets.QGroupBox:
        box = QtWidgets.QGroupBox("SIMULATION controls (two virtual radios, no RF)")
        h = QtWidgets.QHBoxLayout(box)
        b = QtWidgets.QPushButton("Operator confirms Host TX")
        b.clicked.connect(self.session.sim_confirm)
        h.addWidget(b)
        b = QtWidgets.QPushButton("Peer sends a file")
        b.clicked.connect(lambda: self.session.sim_control(
            "peer_send", "peer-notes.txt", ("שלום מ-N0PEER, test 123\n" * 60).encode()))
        h.addWidget(b)
        h.addWidget(QtWidgets.QLabel("Frame loss %"))
        self.loss = QtWidgets.QDoubleSpinBox()
        self.loss.setRange(0, 20)
        self.loss.setSingleStep(0.5)
        self.loss.valueChanged.connect(lambda v: self.session.sim_control("loss", v / 100))
        h.addWidget(self.loss)
        self.unplug = QtWidgets.QPushButton("Unplug radio")
        self.unplug.setCheckable(True)
        self.unplug.toggled.connect(lambda on: self.session.sim_control("unplug", on))
        h.addWidget(self.unplug)
        h.addStretch(1)
        return box

    # ---- actions ------------------------------------------------------------------------------------------------
    def toggle_connection(self) -> None:
        snap = self.session.snapshot()
        if snap["connection"] in ("connected", "connecting"):
            self.session.disconnect()
            return
        target = self.port.currentText().strip()
        ack = self.ack.currentData()
        if target.lower() == "simulation":
            ack = None                                    # simulation: the session picks automatic
        try:
            self.session.hub = shared_link.hub_for(target)
            self.session.connect(target, self.own.text(), self.can.value(), bearer=self.bearer.currentData(),
                                 ack_mode=ack, loss=self.loss.value() / 100, fragment_mtu=self.frag.currentData())
        except (PortBusy, ValueError, RuntimeError) as e:
            self.info.setText(f"cannot connect: {e}")
        self.refresh()

    def choose_file(self) -> None:
        path, _ = QtWidgets.QFileDialog.getOpenFileName(self, "File to send")
        if path:
            self.set_file(path)

    def set_file(self, path: str) -> None:
        p = pathlib.Path(path)
        size = p.stat().st_size
        if size > MAX_FILE:
            self.info.setText(f"{p.name}: {size} B is over the {MAX_FILE // 1024} KiB limit")
            return
        self._data, self._name = p.read_bytes(), p.name
        self.file_label.setText(p.name)
        self.preview.setPlainText(_preview(self._data))
        self._update_estimate()

    def _update_estimate(self) -> None:
        if not self._data:
            self.estimate.setText("-")
            return
        kind = self.bearer.currentData()
        mtu = self.session.snapshot()["mtu"] or min(B.STREAM_MTU if kind == "stream" else B.K.BASIC_MAX,
                                                    self.frag.currentData() or 1 << 16)
        e = estimate(len(self._data), kind, mtu, self._name)
        self.estimate.setText(f"{len(self._data)} B, {e['fragments']} fragment(s), about {e['est_s']} s on a clean "
                              f"channel ({e['est_bps']} bit/s, estimated)")
        g = self.session.suggest(len(self._data))
        self.suggestion.setText(
            f"EXPERIMENTAL model: {g['bearer']} with {g['mtu']} B fragments, about {g['expected_s']:.0f} s "
            f"(current choice about {g['current_expected_s']:.0f} s) at an estimated frame loss of "
            f"{g['frame_loss']:.2%}, assuming {g['overhead_s']} s per transmission (not measured on the DM32). "
            "Nothing is changed for you.")

    def send(self) -> None:
        if not self._data:
            self.info.setText("choose a file first")
            return
        try:
            fid = self.session.send_file(self.dest.text(), self._data, self._name, confirmed=self.confirmed.isChecked())
        except (ValueError, RuntimeError) as e:
            self.info.setText(str(e))
            return
        self.info.setText(f"File #{fid} queued.")
        self.refresh()

    def _selected(self) -> int | None:
        r = self.table.currentRow()
        if r < 0:
            return None
        it = self.table.item(r, 0)
        return int(it.text()) if it else None

    def open_output_dir(self) -> None:
        os.makedirs(self.output_dir, exist_ok=True)
        QtGui.QDesktopServices.openUrl(QtCore.QUrl.fromLocalFile(self.output_dir))

    # ---- refresh ------------------------------------------------------------------------------------------------
    @QtCore.Slot(str, object)
    def _on_event(self, kind: str, data) -> None:
        if kind in ("log", "error"):
            self.info.setText(data.get("message", ""))
        elif kind == "received":
            self.info.setText(f"Received {data['name']} ({data['size']} B, CRC-32 good) from {data['peer']}: saved as "
                              f"{data['saved_as'] or '(not saved)'}")
        self.refresh()

    def refresh(self) -> None:
        s = self.session.snapshot()
        conn = s["connection"]
        self.connect_btn.setText("Disconnect" if conn in ("connected", "connecting") else "Connect")
        self.simbox.setVisible(conn == "connected" and s["simulated"])
        sim = " — SIMULATION" if s["simulated"] else ""
        self.status.setText(f"{conn}{sim}; {s['bearer']}; acknowledgements: {s['ack_mode']}"
                            + (f"; {s['last_error']}" if s["last_error"] else ""))
        if s["simulated"] and conn == "connected":
            self.banner.setText("SIMULATION: two virtual radios on one channel. Nothing is transmitted.")
            self.banner.setStyleSheet("background: #ffbe28; color: black; padding: 4px; font-weight: bold;")
        acks = s["pending_acks"]
        self.acks_label.setText(f"{len(acks)} acknowledgement(s) waiting for you: " +
                                ", ".join(f"#{a['id']:04x} to {a['to']} ({a['have']}/{a['count']})" for a in acks)
                                if acks else "No acknowledgement waiting.")
        self.acks_send.setEnabled(bool(acks))
        self.acks_drop.setEnabled(bool(acks))
        self.send_btn.setEnabled(conn == "connected" and bool(self._data))
        self._update_estimate()
        files = s["files"]
        self.table.setRowCount(len(files))
        for row, f in enumerate(reversed(files)):
            miss = f["missing"]
            vals = [f["id"], f["direction"], f["name"], f["peer"], f["size"], f["state"].upper(),
                    f"{f['progress']:.0%}", f"{f['confirmed_fragments']}/{f['fragments']}",
                    (",".join(map(str, miss[:8])) + ("…" if len(miss) > 8 else "")) if miss else "-",
                    f"{f['sent_fragments']} / {f['resent_fragments']}", f["ack_rounds"], f["est_s"] or "-",
                    f["elapsed_s"] or "-", f["measured_bps"] or "-", f["saved_as"] or f["error"]]
            for col, v in enumerate(vals):
                it = QtWidgets.QTableWidgetItem(str(v))
                if col == 5:
                    it.setForeground(QtGui.QColor(COLOURS.get(f["state"], "#e0e0e0")))
                self.table.setItem(row, col, it)
        st = s["stats"]
        if st:
            self.totals.setText(f"fragments sent {st.get('fragments_sent', 0)}, re-sent "
                                f"{st.get('fragments_resent', 0)}, ACKs sent {st.get('acks_sent', 0)}, held "
                                f"{st.get('acks_held', 0)}, CRC failures {st.get('crc_failures', 0)}, duplicates "
                                f"{st.get('duplicates_dropped', 0)}. Estimates are models; elapsed and bit/s are "
                                "measured" + (" in SIMULATION" if s["simulated"] else ""))

    def shutdown(self) -> bool:
        self.timer.stop()
        return self.session.shutdown()

    def closeEvent(self, ev):  # noqa: N802
        self.shutdown()
        super().closeEvent(ev)
