# SPDX-License-Identifier: MIT
"""Studio DATA ONLY tab (Messenger > DATA ONLY): send and receive data over an M17 type 1 stream.

All radio I/O runs on m17link.data_session's worker thread; this view only issues commands, receives events through
a Qt signal (queued onto the GUI thread) and reads lock-protected snapshots. It never arms the radio, never sends or
retries by itself, and never shows DELIVERED without a receipt from the far end (DATA ONLY v1 has none: a good
transfer ends in SUBMITTED).
"""
from __future__ import annotations

import json
import os
import pathlib
import time

from PySide6 import QtCore, QtGui, QtWidgets

from m17link import bearer as B
from m17link import payloads as PL
from m17link.data_session import ACTIVE, DataOnlySession, SessionError, SimOptions, XState, estimate_air_s, frames_for
from m17link.ports import PortBusy

from . import shared_link
from .messenger_view import serial_ports
from .port_guard import REGISTRY
from .panels import _banner

STATE_COLOURS = {"SUBMITTED": "#50c878", "DELIVERED": "#50c878", "FAILED": "#f04646", "TIMEOUT": "#f04646",
                 "CANCELLED": "#ffbe28", "WAITING_FOR_AUTHORIZATION": "#ffbe28", "TRANSMITTING": "#40aaff",
                 "QUEUED": "#40aaff", "PREPARING": "#40aaff", "IDLE": "#7c8594"}
KIND_LABELS = [("text", "UTF-8 text"), ("hebrew", "Hebrew text"), ("text-file", "Plain text file"),
               ("binary-file", "Binary file"), ("hex", "HEX data"), ("json", "JSON"), ("csv", "CSV")]
HISTORY_COLS = ["#", "Time", "To", "Kind", "Bytes", "Frames", "State", "Elapsed", "Error"]
RX_COLS = ["#", "Time", "From", "Kind", "Bytes", "CRC", "Preview"]


def _default_settings() -> str:
    return os.path.join(os.path.expanduser("~"), ".m17link", "data_only.json")


def inhibit_text(s: dict) -> str:
    """S1-7: every value says where it comes from; "unknown" is never shown as "off"."""
    if s.get("status_ext") is None:
        return "not reported by this firmware (KISS control v1)"
    if s.get("tx_inhibit") is None:
        return "not reported by the radio (status v2, valid bit clear)"
    return "ON: the radio refuses every TX (radio reports)" if s["tx_inhibit"] else "off (radio reports)"


def result_text(s: dict) -> str:
    if s.get("status_ext") is None or s.get("status_ext", 0) < 2:
        return "not reported by this firmware (needs status extension v2)"
    return f"{s.get('last_result')} (radio reports, seq {s.get('result_seq')})"


class DataOnlyView(QtWidgets.QWidget):
    event = QtCore.Signal(str, object)

    def __init__(self, parent=None, own: str = "N0CALL", settings_path: str | None = None,
                 output_dir: str | None = None, timer_ms: int = 250, confirm=None):
        super().__init__(parent)
        self.settings_path = settings_path or _default_settings()
        self.output_dir = output_dir or os.path.join(os.path.expanduser("~"), ".m17link", "received")
        self.settings = self._load_settings()
        self._confirm = confirm or self._ask       # injectable for tests (broadcast / overwrite questions)
        self.session = DataOnlySession(owner="DATA ONLY", registry=REGISTRY, on_event=lambda k, d: self.event.emit(k, d))
        self.event.connect(self._on_event)
        self._loaded_file = ""
        self._rx_rows: list[dict] = []
        self._history_sig: tuple = ()

        outer = QtWidgets.QVBoxLayout(self)
        self.banner = _banner("Not connected. DATA ONLY sends one M17 type 1 stream per transfer, only when you press "
                              "Send, and only after Host TX is confirmed on the radio itself.", "#7fb8ff")
        outer.addWidget(self.banner)
        scroll = QtWidgets.QScrollArea()
        scroll.setWidgetResizable(True)
        body = QtWidgets.QWidget()
        scroll.setWidget(body)
        outer.addWidget(scroll, 1)
        grid = QtWidgets.QGridLayout(body)
        grid.setColumnStretch(0, 1)
        grid.setColumnStretch(1, 1)
        grid.addWidget(self._connection_box(), 0, 0)
        grid.addWidget(self._transfer_box(), 0, 1)
        grid.addWidget(self._compose_box(), 1, 0)
        grid.addWidget(self._receive_box(), 1, 1)
        grid.addWidget(self._history_box(), 2, 0, 1, 2)
        self.simbox = self._sim_box()
        grid.addWidget(self.simbox, 3, 0, 1, 2)
        self.simbox.setVisible(False)

        self.timer = QtCore.QTimer(self)
        self.timer.timeout.connect(self.refresh)
        if timer_ms:
            self.timer.start(timer_ms)
        self._update_capacity()
        self.refresh()

    # ================================================================================================================
    # layout
    # ================================================================================================================
    def _connection_box(self) -> QtWidgets.QGroupBox:
        box = QtWidgets.QGroupBox("Connection")
        f = QtWidgets.QFormLayout(box)
        row = QtWidgets.QHBoxLayout()
        self.port = QtWidgets.QComboBox()
        self.port.setEditable(True)
        self.port.setToolTip("simulation (offline, two virtual radios), a serial port such as COM4, or tcp:HOST:PORT")
        self.refresh_btn = QtWidgets.QPushButton("Refresh ports")
        self.refresh_btn.clicked.connect(self.refresh_ports)
        row.addWidget(self.port, 1)
        row.addWidget(self.refresh_btn)
        f.addRow("Radio link:", row)
        self.refresh_ports()
        r2 = QtWidgets.QHBoxLayout()
        self.own = QtWidgets.QLineEdit(self.settings.get("own", "N0CALL"))
        self.own.setMaxLength(9)
        self.own.setToolTip("Your callsign. On a real radio it must equal the radio's own M17 callsign, or the radio "
                            "refuses to transmit.")
        self.can = QtWidgets.QSpinBox()
        self.can.setRange(0, 15)
        self.can.setValue(int(self.settings.get("can", 0)))
        self.can.setToolTip("Channel Access Number used to filter what you receive. A radio that reports its channel "
                            "CAN (firmware with the GET_INFO extension) overrides this, and the log says so; with "
                            "older firmware set it to the radio channel's CAN.")
        self.sim_fw = QtWidgets.QComboBox()
        self.sim_fw.addItem("simulate: base firmware (status v1)", 0)
        self.sim_fw.addItem("simulate: TNC status v2 (Session 2)", 2)
        self.sim_fw.setToolTip("Only for the 'simulation' link: which firmware the virtual radios answer like")
        r2.addWidget(self.own)
        r2.addWidget(QtWidgets.QLabel("CAN"))
        r2.addWidget(self.can)
        r2.addWidget(self.sim_fw)
        f.addRow("Own callsign:", r2)
        r3 = QtWidgets.QHBoxLayout()
        self.connect_btn = QtWidgets.QPushButton("Connect")
        self.connect_btn.clicked.connect(self.toggle_connection)
        self.arm_btn = QtWidgets.QPushButton("Request Host TX")
        self.arm_btn.setToolTip("Asks the radio to show its Host TX question. Only the answer on the radio arms it.")
        self.arm_btn.clicked.connect(self.session.request_arm)
        r3.addWidget(self.connect_btn)
        r3.addWidget(self.arm_btn)
        r3.addStretch(1)
        f.addRow(r3)
        self.share_cb = shared_link.checkbox()
        f.addRow(self.share_cb)
        self.lab = {}
        for k in ("Status", "Firmware", "Capabilities", "TX armed", "TX inhibit", "Last TX result", "Link health",
                  "Connected for", "Last error"):
            lab = QtWidgets.QLabel("-")
            lab.setWordWrap(True)
            lab.setTextInteractionFlags(QtCore.Qt.TextSelectableByMouse)
            f.addRow(k + ":", lab)
            self.lab[k] = lab
        return box

    def _compose_box(self) -> QtWidgets.QGroupBox:
        box = QtWidgets.QGroupBox("Send")
        v = QtWidgets.QVBoxLayout(box)
        f = QtWidgets.QFormLayout()
        self.dest = QtWidgets.QComboBox()
        self.dest.setEditable(True)
        self.dest.addItems(self.settings.get("recent", []) + [c for c in self.settings.get("contacts", [])
                                                              if c not in self.settings.get("recent", [])])
        self.dest.setCurrentText(self.settings.get("recent", ["N0PEER"])[0] if self.settings.get("recent") else
                                 "N0PEER")
        self.dest.setToolTip("Destination callsign, or @ALL for a broadcast (asks for confirmation)")
        self.dest.editTextChanged.connect(self._validate_dest)
        self.dest_hint = QtWidgets.QLabel("")
        dr = QtWidgets.QHBoxLayout()
        dr.addWidget(self.dest, 1)
        self.add_contact_btn = QtWidgets.QPushButton("Save contact")
        self.add_contact_btn.clicked.connect(self.save_contact)
        dr.addWidget(self.add_contact_btn)
        f.addRow("Destination:", dr)
        f.addRow("", self.dest_hint)
        self.kind = QtWidgets.QComboBox()
        for k, lab in KIND_LABELS:
            self.kind.addItem(lab, k)
        self.kind.currentIndexChanged.connect(self._kind_changed)
        f.addRow("Payload type:", self.kind)
        v.addLayout(f)
        self.text = QtWidgets.QPlainTextEdit()
        self.text.setPlaceholderText("Type the text, HEX, JSON or CSV to send")
        self.text.textChanged.connect(self._update_capacity)
        v.addWidget(self.text, 1)
        fr = QtWidgets.QHBoxLayout()
        self.file_label = QtWidgets.QLabel("no file")
        self.load_btn = QtWidgets.QPushButton("Load file…")
        self.load_btn.clicked.connect(self.load_file)
        fr.addWidget(self.load_btn)
        fr.addWidget(self.file_label, 1)
        v.addLayout(fr)
        self.capacity = QtWidgets.QLabel()
        self.capacity.setWordWrap(True)
        v.addWidget(self.capacity)
        acts = QtWidgets.QHBoxLayout()
        self.send_btn = QtWidgets.QPushButton("Send")
        self.send_btn.setDefault(True)
        self.send_btn.clicked.connect(self.send)
        self.cancel_btn = QtWidgets.QPushButton("Cancel")
        self.cancel_btn.clicked.connect(self.session.cancel)
        self.clear_btn = QtWidgets.QPushButton("Clear")
        self.clear_btn.clicked.connect(self.clear)
        self.preview_btn = QtWidgets.QPushButton("Preview")
        self.preview_btn.clicked.connect(self.preview)
        for w in (self.send_btn, self.cancel_btn, self.clear_btn, self.preview_btn):
            acts.addWidget(w)
        v.addLayout(acts)
        self.info = QtWidgets.QLabel("")
        self.info.setWordWrap(True)
        v.addWidget(self.info)
        self._kind_changed()
        return box

    def _transfer_box(self) -> QtWidgets.QGroupBox:
        box = QtWidgets.QGroupBox("Current transfer")
        f = QtWidgets.QFormLayout(box)
        self.state = QtWidgets.QLabel("IDLE")
        self.state.setStyleSheet("font-weight: bold; font-size: 14px")
        f.addRow("State:", self.state)
        self.progress = QtWidgets.QProgressBar()
        self.progress.setRange(0, 100)
        self.progress.setFormat("%p% of bytes written to the radio")
        f.addRow(self.progress)
        self.xlab = {}
        for k in ("Transfer ID", "Payload / frames", "Bytes submitted", "Frames submitted", "Estimated air time",
                  "Measured elapsed", "Estimated throughput", "Measured throughput", "CRC-16", "Retries",
                  "Milestones", "Radio counters", "Error"):
            lab = QtWidgets.QLabel("-")
            lab.setWordWrap(True)
            lab.setTextInteractionFlags(QtCore.Qt.TextSelectableByMouse)
            f.addRow(k + ":", lab)
            self.xlab[k] = lab
        note = QtWidgets.QLabel("Estimated = computed from the frame count. Measured = timed on this PC from submit "
                                "to the radio reporting the burst over. SUBMITTED means the radio sent it; DATA ONLY "
                                "has no receipt, so delivery is not confirmed.")
        note.setWordWrap(True)
        note.setStyleSheet("color: #7c8594")
        f.addRow(note)
        r = QtWidgets.QHBoxLayout()
        self.retry_btn = QtWidgets.QPushButton("Retry manually")
        self.retry_btn.clicked.connect(self.retry)
        self.export_btn = QtWidgets.QPushButton("Export transfer log…")
        self.export_btn.clicked.connect(self.export_log)
        r.addWidget(self.retry_btn)
        r.addWidget(self.export_btn)
        f.addRow(r)
        return box

    def _receive_box(self) -> QtWidgets.QGroupBox:
        box = QtWidgets.QGroupBox("Received")
        v = QtWidgets.QVBoxLayout(box)
        self.rx_table = QtWidgets.QTableWidget(0, len(RX_COLS))
        self.rx_table.setHorizontalHeaderLabels(RX_COLS)
        self.rx_table.setEditTriggers(QtWidgets.QAbstractItemView.NoEditTriggers)
        self.rx_table.setSelectionBehavior(QtWidgets.QAbstractItemView.SelectRows)
        self.rx_table.horizontalHeader().setStretchLastSection(True)
        self.rx_table.itemSelectionChanged.connect(self._show_rx)
        v.addWidget(self.rx_table, 1)
        self.rx_view = QtWidgets.QPlainTextEdit()
        self.rx_view.setReadOnly(True)
        v.addWidget(self.rx_view, 1)
        r = QtWidgets.QHBoxLayout()
        self.save_btn = QtWidgets.QPushButton("Save received…")
        self.save_btn.clicked.connect(self.save_received)
        self.copy_btn = QtWidgets.QPushButton("Copy text")
        self.copy_btn.clicked.connect(self.copy_received)
        self.open_dir_btn = QtWidgets.QPushButton("Open output folder")
        self.open_dir_btn.clicked.connect(self.open_output_dir)
        for w in (self.save_btn, self.copy_btn, self.open_dir_btn):
            r.addWidget(w)
        v.addLayout(r)
        self.rx_stats = QtWidgets.QLabel("Rejected (CRC, framing, sequence): 0")
        v.addWidget(self.rx_stats)
        return box

    def _history_box(self) -> QtWidgets.QGroupBox:
        box = QtWidgets.QGroupBox("Transfers")
        v = QtWidgets.QVBoxLayout(box)
        self.history = QtWidgets.QTableWidget(0, len(HISTORY_COLS))
        self.history.setHorizontalHeaderLabels(HISTORY_COLS)
        self.history.setEditTriggers(QtWidgets.QAbstractItemView.NoEditTriggers)
        self.history.setSelectionBehavior(QtWidgets.QAbstractItemView.SelectRows)
        self.history.horizontalHeader().setStretchLastSection(True)
        self.history.setMinimumHeight(140)
        v.addWidget(self.history)
        return box

    def _sim_box(self) -> QtWidgets.QGroupBox:
        box = QtWidgets.QGroupBox("SIMULATION controls — two virtual radios, no RF, not a hardware result")
        g = QtWidgets.QGridLayout(box)
        b = QtWidgets.QPushButton("Confirm Host TX on the simulated radio")
        b.clicked.connect(self.session.sim_confirm)
        g.addWidget(b, 0, 0)
        b = QtWidgets.QPushButton("Simulated peer sends a message")
        b.clicked.connect(lambda: self.session.sim_control("peer_send", "שלום עולם — test from N0PEER 123".encode()))
        g.addWidget(b, 0, 1)
        self.busy_btn = QtWidgets.QPushButton("Busy channel 3 s")
        self.busy_btn.clicked.connect(lambda: self.session.sim_control("busy", 3.0))
        g.addWidget(self.busy_btn, 0, 2)
        self.unplug_btn = QtWidgets.QPushButton("Unplug cable")
        self.unplug_btn.setCheckable(True)
        self.unplug_btn.toggled.connect(lambda on: self.session.sim_control("unplug", on))
        g.addWidget(self.unplug_btn, 0, 3)
        self.inhibit_btn = QtWidgets.QPushButton("TX inhibit")
        self.inhibit_btn.setCheckable(True)
        self.inhibit_btn.toggled.connect(lambda on: self.session.sim_control("inhibit", on))
        g.addWidget(self.inhibit_btn, 0, 4)
        b = QtWidgets.QPushButton("Restart peer radio")
        b.clicked.connect(lambda: self.session.sim_control("restart_peer"))
        g.addWidget(b, 0, 5)
        self.sim_loss = QtWidgets.QDoubleSpinBox()
        self.sim_loss.setRange(0, 100)
        self.sim_loss.setSuffix(" % frame loss")
        self.sim_corrupt = QtWidgets.QDoubleSpinBox()
        self.sim_corrupt.setRange(0, 100)
        self.sim_corrupt.setSuffix(" % corrupt")
        self.sim_dup = QtWidgets.QDoubleSpinBox()
        self.sim_dup.setRange(0, 100)
        self.sim_dup.setSuffix(" % duplicate")
        self.sim_seed = QtWidgets.QSpinBox()
        self.sim_seed.setRange(0, 2 ** 31 - 1)
        self.sim_seed.setValue(1)
        self.sim_seed.setPrefix("seed ")
        apply = QtWidgets.QPushButton("Apply channel")
        apply.clicked.connect(self.apply_channel)
        for i, w in enumerate((self.sim_loss, self.sim_corrupt, self.sim_dup, self.sim_seed, apply)):
            g.addWidget(w, 1, i)
        self.peer_label = QtWidgets.QLabel("Simulated peer received: 0")
        g.addWidget(self.peer_label, 2, 0, 1, 6)
        return box

    # ================================================================================================================
    # settings, contacts, recent destinations
    # ================================================================================================================
    def _load_settings(self) -> dict:
        try:
            with open(self.settings_path, encoding="utf-8") as f:
                d = json.load(f)
            return d if isinstance(d, dict) else {}
        except (OSError, ValueError):
            return {}

    def _save_settings(self) -> None:
        try:
            pathlib.Path(self.settings_path).parent.mkdir(parents=True, exist_ok=True)
            tmp = self.settings_path + ".tmp"
            with open(tmp, "w", encoding="utf-8") as f:
                json.dump(self.settings, f, ensure_ascii=False, indent=1)
            os.replace(tmp, self.settings_path)
        except OSError as e:
            self.info.setText(f"settings not saved: {e}")

    def _remember_dest(self, dst: str) -> None:
        recent = [d for d in self.settings.get("recent", []) if d != dst]
        self.settings["recent"] = ([dst] + recent)[:10]
        self.settings["own"] = self.own.text().strip().upper()
        self.settings["can"] = self.can.value()
        self._save_settings()
        if self.dest.findText(dst) < 0:
            self.dest.insertItem(0, dst)

    def save_contact(self) -> None:
        dst = self.dest.currentText().strip().upper()
        try:
            B.encode_callsign(dst)
        except ValueError as e:
            self.info.setText(str(e))
            return
        contacts = self.settings.setdefault("contacts", [])
        if dst not in contacts:
            contacts.append(dst)
            self._save_settings()
        self.info.setText(f"{dst} saved to contacts")

    # ================================================================================================================
    # actions
    # ================================================================================================================
    def refresh_ports(self) -> None:
        cur = self.port.currentText() if self.port.count() else "simulation"
        self.port.clear()
        self.port.addItems(["simulation"] + serial_ports() + ["tcp:127.0.0.1:8001"])
        self.port.setCurrentText(cur)

    def toggle_connection(self) -> None:
        snap = self.session.snapshot()
        if snap["connection"] in ("connected", "connecting"):
            if self._active():
                if not self._confirm("Disconnect", "A transfer is active. Disconnect and cancel it?"):
                    return
            self.session.disconnect()
            return
        sim = SimOptions(loss=self.sim_loss.value() / 100, corrupt=self.sim_corrupt.value() / 100,
                         duplicate=self.sim_dup.value() / 100, seed=self.sim_seed.value(),
                         status_ext=self.sim_fw.currentData() or 0)
        try:
            self.session.hub = shared_link.hub_for(self.port.currentText())
            self.session.connect(self.port.currentText(), self.own.text(), self.can.value(), sim)
        except (SessionError, PortBusy, ValueError) as e:
            self.info.setText(f"cannot connect: {e}")
        self.refresh()

    def _active(self) -> bool:
        cur = self.session.snapshot()["current"]
        return bool(cur and XState(cur["state"]) in ACTIVE)

    def _kind(self) -> str:
        return self.kind.currentData()

    def _kind_changed(self) -> None:
        file_kind = self._kind() in ("text-file", "binary-file")
        self.text.setEnabled(not file_kind)
        self.load_btn.setEnabled(file_kind)
        if not file_kind:
            self._loaded_file = ""
            self.file_label.setText("no file")
        self._update_capacity()

    def _payload(self) -> PL.Payload:
        if self._kind() in ("text-file", "binary-file"):
            if not self._loaded_file:
                raise PL.PayloadError("load a file first")
            return PL.make(self._kind(), self._loaded_file, max_file=B.STREAM_MTU)
        return PL.make(self._kind(), self.text.toPlainText())

    def _update_capacity(self) -> None:
        txt = self.text.toPlainText()
        rtl = PL.is_rtl(txt)
        self.text.setLayoutDirection(QtCore.Qt.RightToLeft if rtl else QtCore.Qt.LeftToRight)
        opt = self.text.document().defaultTextOption()
        opt.setTextDirection(QtCore.Qt.RightToLeft if rtl else QtCore.Qt.LeftToRight)
        opt.setAlignment(QtCore.Qt.AlignRight if rtl else QtCore.Qt.AlignLeft)
        self.text.document().setDefaultTextOption(opt)
        mtu = B.STREAM_MTU
        try:
            p = self._payload()
            n, err = p.size, ""
        except (PL.PayloadError, OSError) as e:
            n, err = None, str(e)
        if n is None:
            self.capacity.setText(f"Maximum {mtu} bytes. {err}")
            self.capacity.setStyleSheet("color: #ffbe28")
            return
        over = n > mtu
        air = estimate_air_s(n)
        self.capacity.setText(
            f"Payload {n} B of {mtu} B maximum, {mtu - n} B remaining · {frames_for(n)} frames · "
            f"estimated air time {air:.2f} s · estimated throughput {8 * n / air:.0f} bit/s"
            + (f" · TOO LARGE by {n - mtu} B" if over else "") + (" · empty" if n == 0 else ""))
        self.capacity.setStyleSheet("color: #f04646" if over or n == 0 else "")

    def _validate_dest(self) -> bool:
        d = self.dest.currentText().strip()
        try:
            addr = B.encode_callsign(d)
        except ValueError:
            self.dest_hint.setText("not a valid M17 callsign (A-Z 0-9 - / . , 1-9 characters, or @ALL)")
            self.dest_hint.setStyleSheet("color: #f04646")
            return False
        self.dest_hint.setText("broadcast: every station on the channel" if addr == B.ADDR_BROADCAST else "")
        self.dest_hint.setStyleSheet("color: #ffbe28")
        return True

    def load_file(self) -> None:
        f, _ = QtWidgets.QFileDialog.getOpenFileName(self, "File to send")
        if f:
            self.set_file(f)

    def set_file(self, path: str) -> None:
        self._loaded_file = path
        self.file_label.setText(f"{os.path.basename(path)} ({os.path.getsize(path)} B)")
        self._update_capacity()

    def send(self) -> None:
        if not self.send_btn.isEnabled():
            return
        if not self._validate_dest():
            self.info.setText("fix the destination first")
            return
        try:
            payload = self._payload()
        except (PL.PayloadError, OSError) as e:
            self.info.setText(str(e))
            return
        dst = self.dest.currentText().strip().upper()
        bcast = B.encode_callsign(dst) == B.ADDR_BROADCAST
        if bcast and not self._confirm("Broadcast", f"Send {payload.size} bytes to every station on the channel "
                                       "(@ALL)?"):
            self.info.setText("broadcast not confirmed: nothing sent")
            return
        self.send_btn.setEnabled(False)          # no duplicate send while the request is in flight
        try:
            xid = self.session.send(dst, payload, confirm_broadcast=bcast)
        except SessionError as e:
            self.info.setText(str(e))
            self.send_btn.setEnabled(True)
            return
        self._remember_dest("@ALL" if bcast else dst)
        self.info.setText(f"Transfer #{xid} queued.")
        self.refresh()

    def retry(self) -> None:
        cur = self.session.snapshot()["current"]
        if not cur:
            return
        if cur["dst"] == "@ALL" and not self._confirm("Broadcast", "Retry the broadcast to every station?"):
            return
        try:
            xid = self.session.retry(cur["id"], confirm_broadcast=cur["dst"] == "@ALL")
            self.info.setText(f"Manual retry queued as transfer #{xid}.")
        except SessionError as e:
            self.info.setText(str(e))

    def clear(self) -> None:
        self.text.clear()
        self._loaded_file = ""
        self.file_label.setText("no file")
        self.info.clear()
        self._update_capacity()

    def preview(self) -> None:
        try:
            p = self._payload()
        except (PL.PayloadError, OSError) as e:
            self.info.setText(str(e))
            return
        c = PL.classify(p.data)
        body = c["text"] if c["text"] is not None else p.data[:512].hex(" ")
        QtWidgets.QMessageBox.information(self, "Preview", f"{p.size} bytes, {c['kind']}\n\n{body[:2000]}")

    def export_log(self, path: str | None = None) -> str | None:
        if path is None:
            path, _ = QtWidgets.QFileDialog.getSaveFileName(self, "Export transfer log",
                                                            f"data_only_log_{time.strftime('%Y%m%d_%H%M%S')}.json",
                                                            "JSON (*.json)")
            if not path:
                return None
        if os.path.exists(path) and not self._confirm("Overwrite", f"{path} exists. Replace it?"):
            return None
        with open(path, "w", encoding="utf-8") as f:
            f.write(self.session.export_log())
        self.info.setText(f"log written to {path}")
        return path

    def _selected_rx(self) -> dict | None:
        rows = self.rx_table.selectionModel().selectedRows()
        if rows and rows[0].row() < len(self._rx_rows):
            return self._rx_rows[rows[0].row()]
        return self._rx_rows[-1] if self._rx_rows else None

    def save_received(self, folder: str | None = None) -> pathlib.Path | None:
        r = self._selected_rx()
        if r is None:
            self.info.setText("nothing received yet")
            return None
        ext = {"text": ".txt", "hebrew": ".txt", "json": ".json"}.get(r["kind"], ".bin")
        name = f"from_{PL.safe_name(r['src'])}_{time.strftime('%Y%m%d_%H%M%S', time.localtime(r['time']))}{ext}"
        p = PL.write_new(folder or self.output_dir, name, r["payload"])
        self.info.setText(f"saved {r['size']} B to {p} (existing files are never overwritten)")
        return p

    def copy_received(self) -> None:
        r = self._selected_rx()
        if r and r["text"] is not None:
            QtWidgets.QApplication.clipboard().setText(r["text"])
            self.info.setText("copied")
        else:
            self.info.setText("the selected item is not text")

    def open_output_dir(self) -> None:
        pathlib.Path(self.output_dir).mkdir(parents=True, exist_ok=True)
        QtGui.QDesktopServices.openUrl(QtCore.QUrl.fromLocalFile(self.output_dir))

    def apply_channel(self) -> None:
        self.session.sim_control("channel", {"loss": self.sim_loss.value() / 100,
                                             "corrupt": self.sim_corrupt.value() / 100,
                                             "duplicate": self.sim_dup.value() / 100, "seed": self.sim_seed.value()})

    def _ask(self, title: str, text: str) -> bool:
        return QtWidgets.QMessageBox.question(self, title, text) == QtWidgets.QMessageBox.Yes

    # ================================================================================================================
    # events and refresh (GUI thread)
    # ================================================================================================================
    @QtCore.Slot(str, object)
    def _on_event(self, kind: str, data) -> None:
        if kind == "received":
            self._add_rx(data)
        elif kind in ("log", "error"):
            self.info.setText(data.get("message", ""))
        elif kind == "transfer":
            self._refresh_history()
        self.refresh()

    def _add_rx(self, r: dict) -> None:
        self._rx_rows.append(r)
        if len(self._rx_rows) > 500:
            self._rx_rows.pop(0)
            self.rx_table.removeRow(0)
        row = self.rx_table.rowCount()
        self.rx_table.insertRow(row)
        prev = (r["text"] or "")[:80] if r["text"] is not None else r["payload"][:24].hex(" ")
        for c, v in enumerate((r["id"], time.strftime("%H:%M:%S", time.localtime(r["time"])), r["src"], r["kind"],
                               r["size"], "OK", prev)):
            it = QtWidgets.QTableWidgetItem(str(v))
            if c == 6 and r["rtl"]:
                it.setTextAlignment(QtCore.Qt.AlignRight | QtCore.Qt.AlignVCenter)
            self.rx_table.setItem(row, c, it)
        self.rx_table.resizeColumnsToContents()
        self.rx_table.scrollToBottom()
        self.info.setText(f"Received {r['size']} B from {r['src']}")

    def _show_rx(self) -> None:
        r = self._selected_rx()
        if r is None:
            return
        if r["text"] is not None:
            self.rx_view.setPlainText(r["text"])
            opt = self.rx_view.document().defaultTextOption()
            opt.setTextDirection(QtCore.Qt.RightToLeft if r["rtl"] else QtCore.Qt.LeftToRight)
            opt.setAlignment(QtCore.Qt.AlignRight if r["rtl"] else QtCore.Qt.AlignLeft)
            self.rx_view.document().setDefaultTextOption(opt)
        else:
            self.rx_view.setPlainText(r["payload"][:4096].hex(" "))

    def _refresh_history(self) -> None:
        with self.session._lock:
            recs = [t.to_dict() for t in self.session.transfers[-200:]]
        sig = tuple((t["id"], t["state"], t["error"], t["frames"]) for t in recs)
        if sig == self._history_sig:
            return                      # nothing a row shows has changed
        self._history_sig = sig
        self.history.setRowCount(len(recs))
        for row, t in enumerate(recs):
            created = t["milestones"].get("accepted", 0)
            vals = (t["id"], time.strftime("%H:%M:%S", time.localtime(created)), t["dst"], t["kind"], t["size"],
                    t["frames"], t["state"], f"{t['elapsed_s']:.2f} s" if t["elapsed_s"] else "", t["error"])
            for c, v in enumerate(vals):
                it = self.history.item(row, c)
                if it is None:
                    it = QtWidgets.QTableWidgetItem()
                    self.history.setItem(row, c, it)
                it.setText(str(v))
                if c == 6:
                    it.setForeground(QtGui.QColor(STATE_COLOURS.get(v, "#e1e6eb")))
        self.history.scrollToBottom()

    def refresh(self) -> None:
        s = self.session.snapshot()
        conn = s["connection"]
        connected = conn == "connected"
        self.connect_btn.setText("Disconnect" if conn in ("connected", "connecting") else "Connect")
        for w in (self.port, self.own, self.can, self.sim_fw, self.refresh_btn):
            w.setEnabled(conn not in ("connected", "connecting"))
        self.arm_btn.setEnabled(connected)
        self.simbox.setVisible(s["simulated"] and connected)
        self.lab["Status"].setText(conn + (" (SIMULATION)" if s["simulated"] and connected else ""))
        self.lab["Firmware"].setText(f"{s['firmware']} · profile {s['profile']} · max TX {s['max_tx_seconds']} s"
                                     if s["firmware"] else "-")
        self.lab["Capabilities"].setText(", ".join(s["capabilities"]) or "-")
        armed = s["armed"]
        self.lab["TX armed"].setText("-" if armed is None else "ARMED on the radio" if armed else
                                     "question shown on the radio" if s["arm_pending"] else "not armed")
        self.lab["TX inhibit"].setText(inhibit_text(s) if connected else "-")
        self.lab["Last TX result"].setText(result_text(s) if connected else "-")
        self.lab["Link health"].setText(s["link_health"])
        self.lab["Connected for"].setText(f"{s['connected_for_s']:.0f} s" if connected else "-")
        self.lab["Last error"].setText(s["last_error"] or "-")
        if s["simulated"] and connected:
            self.banner.setText("SIMULATION: two virtual radios on a simulated channel. Nothing is transmitted and "
                                "nothing here is a hardware or RF result.")
            self.banner.setStyleSheet("background: #ffbe28; color: black; padding: 4px; font-weight: bold;")
            self.peer_label.setText(f"Simulated peer received: {len(self.session.peer_received)} datagram(s) "
                                    "(this is NOT a delivery receipt)")
        elif connected:
            self.banner.setText("Connected to the radio. Each transfer goes on air only when you press Send, and only "
                                "after Host TX is confirmed on the radio.")
            self.banner.setStyleSheet("background: #7fb8ff; color: black; padding: 4px; font-weight: bold;")
        self.rx_stats.setText(f"Rejected (CRC, framing, sequence, filter): {s['rx_rejected']}")
        cur = s["current"]
        active = bool(cur and XState(cur["state"]) in ACTIVE)
        self.send_btn.setEnabled(connected and not active)
        self.cancel_btn.setEnabled(active)
        self.retry_btn.setEnabled(bool(cur) and not active and connected)
        # The state label above is read from the session's snapshot on this timer; the history rows used to change
        # only on the session's "transfer" event, which arrives as a queued signal. A timer tick between the two
        # showed the new state in the label and the old one in the table. Both now come from the same session state.
        self._refresh_history()
        if not cur:
            return
        st = cur["state"]
        self.state.setText(st)
        self.state.setStyleSheet(f"font-weight: bold; font-size: 14px; color: {STATE_COLOURS.get(st, '#e1e6eb')}")
        self.progress.setValue(int(100 * cur["progress"]))
        x = self.xlab
        x["Transfer ID"].setText(f"#{cur['id']} → {cur['dst']} (CAN filter {cur['can']})"
                                 + (" SIMULATION" if cur["simulated"] else ""))
        x["Payload / frames"].setText(f"{cur['size']} B ({cur['kind']}{', ' + cur['name'] if cur['name'] else ''}) "
                                      f"/ {cur['frames']} frames")
        x["Bytes submitted"].setText(f"{cur['bytes_submitted']} / {cur['size']}")
        x["Frames submitted"].setText(f"{cur['frames_submitted']} / {cur['frames']}")
        x["Estimated air time"].setText(f"{cur['est_air_s']:.2f} s (estimate)")
        x["Measured elapsed"].setText(f"{cur['elapsed_s']:.2f} s (measured)" if cur["elapsed_s"] else "-")
        x["Estimated throughput"].setText(f"{cur['est_bps']:.0f} bit/s (estimate)")
        x["Measured throughput"].setText(f"{cur['measured_bps']:.0f} bit/s (measured)" if cur["measured_bps"] else "-")
        x["CRC-16"].setText(f"{cur['crc16']} (end-to-end, computed here)")
        x["Retries"].setText(f"{cur['retry_count']} (manual only)")
        x["Milestones"].setText(", ".join(f"{k} {time.strftime('%H:%M:%S', time.localtime(v))}"
                                          for k, v in cur["milestones"].items()))
        x["Radio counters"].setText(", ".join(f"{k} +{v}" for k, v in cur["radio_delta"].items()) or "-")
        x["Error"].setText("; ".join([cur["error"]] + cur["warnings"]) if cur["error"] or cur["warnings"] else "-")

    def shutdown(self) -> bool:
        self.timer.stop()
        return self.session.shutdown()

    def closeEvent(self, ev):  # noqa: N802
        self.shutdown()
        super().closeEvent(ev)
