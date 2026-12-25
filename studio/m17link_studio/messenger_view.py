# SPDX-License-Identifier: MIT
"""Studio Messenger: a live desktop client over the radio's KISS link (m17link.messenger).

Connect to the radio's serial port (or to the offline SIMULATION), read incoming messages, keep a history and
contacts, compose into an outbox and send only what the operator submits. The radio transmits only after its own
operator has confirmed host TX on the radio; this view can ask the radio to show that question, never answer it.
"""
from __future__ import annotations

import time

from PySide6 import QtCore, QtGui, QtWidgets

from m17link import vdata as V
from m17link.messenger import Conn, Messenger, MessengerError, State
from m17link.ports import PortBusy

from . import shared_link
from m17link.transport import SerialTransport, TcpTransport

from .panels import _banner
from .port_guard import REGISTRY

COLS = ["Time", "", "Station", "Message", "State", "Via"]
ARROW = {"in": "←", "out": "→"}


def serial_ports() -> list[str]:
    try:
        from serial.tools import list_ports  # pyserial, optional
        return [p.device for p in list_ports.comports()]
    except Exception:  # noqa: BLE001
        return []


class MessengerClientView(QtWidgets.QWidget):
    def __init__(self, parent=None, history: str | None = None, own: str = "N0CALL", timer_ms: int = 100):
        super().__init__(parent)
        self.history = history
        self.m: Messenger | None = None
        self._own = own
        self._claimed = ""               # the port this view holds in the shared registry (exclusive with DATA ONLY)
        self._shown: list[int] = []
        lay = QtWidgets.QVBoxLayout(self)
        self.banner = _banner("Not connected. Messages are sent only when you press Send, and only after Host TX "
                              "is confirmed on the radio itself.", "#7fb8ff")
        lay.addWidget(self.banner)

        # connection
        bar = QtWidgets.QHBoxLayout()
        self.own = QtWidgets.QLineEdit(own)
        self.own.setMaximumWidth(110)
        self.own.setToolTip("Your callsign (the radio's M17 callsign)")
        self.port = QtWidgets.QComboBox()
        self.port.setEditable(True)
        self.port.addItems(["simulation"] + serial_ports() + ["tcp:127.0.0.1:8001"])
        self.port.setToolTip("Serial port of the programming cable (e.g. COM5), tcp:HOST:PORT, or simulation")
        self.connect_btn = QtWidgets.QPushButton("Connect")
        self.connect_btn.clicked.connect(self.toggle_connection)
        self.conn_label = QtWidgets.QLabel("disconnected")
        self.arm_btn = QtWidgets.QPushButton("Ask radio for host TX")
        self.arm_btn.setToolTip("The radio shows its Host TX question; only the answer on the radio arms it")
        self.arm_btn.clicked.connect(self.ask_arm)
        self.armed_label = QtWidgets.QLabel("host TX: -")
        for w in (QtWidgets.QLabel("Me"), self.own, QtWidgets.QLabel("Radio"), self.port, self.connect_btn,
                  self.conn_label, self.arm_btn, self.armed_label):
            bar.addWidget(w)
        bar.addStretch(1)
        lay.addLayout(bar)
        self.share_cb = shared_link.checkbox()
        lay.addWidget(self.share_cb)

        split = QtWidgets.QSplitter()
        # contacts
        left = QtWidgets.QWidget()
        ll = QtWidgets.QVBoxLayout(left)
        ll.setContentsMargins(0, 0, 0, 0)
        ll.addWidget(QtWidgets.QLabel("Stations"))
        self.contacts = QtWidgets.QListWidget()
        self.contacts.currentItemChanged.connect(lambda *_: self.refresh_messages())
        ll.addWidget(self.contacts, 1)
        cf = QtWidgets.QHBoxLayout()
        self.c_call = QtWidgets.QLineEdit()
        self.c_call.setPlaceholderText("callsign")
        self.c_name = QtWidgets.QLineEdit()
        self.c_name.setPlaceholderText("name")
        add = QtWidgets.QPushButton("Add")
        add.clicked.connect(self.add_contact)
        rm = QtWidgets.QPushButton("Remove")
        rm.clicked.connect(self.remove_contact)
        for w in (self.c_call, self.c_name, add, rm):
            cf.addWidget(w)
        ll.addLayout(cf)
        split.addWidget(left)

        # history and compose
        right = QtWidgets.QWidget()
        rl = QtWidgets.QVBoxLayout(right)
        rl.setContentsMargins(0, 0, 0, 0)
        self.table = QtWidgets.QTableWidget(0, len(COLS))
        self.table.setHorizontalHeaderLabels(COLS)
        self.table.setSelectionBehavior(QtWidgets.QAbstractItemView.SelectRows)
        self.table.setEditTriggers(QtWidgets.QAbstractItemView.NoEditTriggers)
        self.table.horizontalHeader().setSectionResizeMode(3, QtWidgets.QHeaderView.Stretch)
        self.table.itemSelectionChanged.connect(self.on_select)
        rl.addWidget(self.table, 1)
        acts = QtWidgets.QHBoxLayout()
        self.send_btn = QtWidgets.QPushButton("Send selected")
        self.send_btn.setToolTip("Transmit the selected outbox message(s) through the radio now")
        self.send_btn.clicked.connect(self.send_selected)
        self.cancel_btn = QtWidgets.QPushButton("Cancel")
        self.cancel_btn.clicked.connect(self.cancel_selected)
        self.resend_btn = QtWidgets.QPushButton("Back to outbox")
        self.resend_btn.clicked.connect(self.resend_selected)
        self.progress = QtWidgets.QProgressBar()
        self.progress.setRange(0, 100)
        self.progress.setFormat("%p% on air")
        for w in (self.send_btn, self.cancel_btn, self.resend_btn, self.progress):
            acts.addWidget(w)
        rl.addLayout(acts)
        form = QtWidgets.QHBoxLayout()
        self.to = QtWidgets.QLineEdit()
        self.to.setPlaceholderText("to (callsign or @ALL)")
        self.to.setMaximumWidth(150)
        self.text = QtWidgets.QLineEdit()
        self.text.setPlaceholderText(f"message, {V.TEXT_MAX} bytes at most")
        self.text.textChanged.connect(self._count)
        self.count = QtWidgets.QLabel(f"0/{V.TEXT_MAX}")
        self.receipt = QtWidgets.QCheckBox("receipt")
        self.receipt.setChecked(True)
        q = QtWidgets.QPushButton("Add to outbox")
        q.clicked.connect(self.queue_message)
        for w in (self.to, self.text, self.count, self.receipt, q):
            form.addWidget(w)
        rl.addLayout(form)
        self.info = QtWidgets.QLabel("")
        self.info.setWordWrap(True)
        rl.addWidget(self.info)
        # offline simulation controls
        self.simbox = QtWidgets.QGroupBox("SIMULATION controls (no radio, no RF)")
        sl = QtWidgets.QHBoxLayout(self.simbox)
        b1 = QtWidgets.QPushButton("Confirm host TX on the simulated radio")
        b1.clicked.connect(lambda: self.m and self.m.sim and self.m.sim.confirm())
        b2 = QtWidgets.QPushButton("Peer sends a message")
        b2.clicked.connect(lambda: self.m and self.m.sim and self.m.sim.say("Hello from the simulated peer",
                                                                          receipt=True))
        self.drop = QtWidgets.QPushButton("Drop link")
        self.drop.setCheckable(True)
        self.drop.toggled.connect(lambda on: self.m and self.m.sim and self.m.sim.lose_link(on))
        for w in (b1, b2, self.drop):
            sl.addWidget(w)
        self.simbox.setVisible(False)
        rl.addWidget(self.simbox)
        split.addWidget(right)
        split.setStretchFactor(1, 3)
        split.setSizes([260, 840])
        lay.addWidget(split, 1)

        self.timer = QtCore.QTimer(self)
        self.timer.timeout.connect(self.tick)
        if timer_ms:
            self.timer.start(timer_ms)

    # ---- connection ----
    def _messenger(self) -> Messenger:
        own = self.own.text().strip().upper() or "N0CALL"
        if self.m is None or self.m.own != own:
            if self.m is not None:
                self.m.disconnect()
            self.m = Messenger(own, history=self.history)
            self.m.on("message_in", self._on_in)
            self.m.on("connection", lambda c: self.refresh_status())
        return self.m

    def toggle_connection(self) -> None:
        m = self._messenger()
        if m.conn != Conn.DISCONNECTED:
            m.disconnect()
            self.release_port()
            self.simbox.setVisible(False)
            self.refresh_status()
            return
        target = self.port.currentText().strip()
        hub = shared_link.hub_for(target)
        try:
            REGISTRY.claim(target, "Conversations", shared=hub is not None)
        except PortBusy as e:
            self.info.setText(f"cannot connect: {e}")
            return
        self._claimed = target
        try:
            if target == "simulation":
                m.connect_simulation()
            else:
                if target.startswith("tcp:"):
                    _, host, port = target.split(":")
                    factory = lambda: TcpTransport(host, int(port))  # noqa: E731
                else:
                    factory = lambda: SerialTransport(target)  # noqa: E731
                cf = (lambda: hub.acquire(target, "Conversations", factory)) if hub is not None else None
                m.connect(factory, client_factory=cf)
        except Exception as e:  # noqa: BLE001  (shown to the operator)
            self.info.setText(f"cannot connect: {e}")
            if m.conn == Conn.DISCONNECTED:
                self.release_port()
        self.simbox.setVisible(m.simulated)
        self.refresh_status()
        self.refresh_contacts()
        self.refresh_messages()

    def release_port(self) -> None:
        if self._claimed:
            REGISTRY.release(self._claimed, "Conversations")
            self._claimed = ""

    def ask_arm(self) -> None:
        try:
            ok = self._messenger().request_arm()
            self.info.setText("Host TX is armed." if ok else "The radio shows its Host TX question: answer it on "
                              "the radio (default No).")
        except Exception as e:  # noqa: BLE001
            self.info.setText(str(e))

    # ---- actions ----
    def queue_message(self) -> None:
        try:
            local = self._messenger().compose(self.to.text(), self.text.text(), receipt=self.receipt.isChecked())
        except (MessengerError, ValueError) as e:
            self.info.setText(str(e))
            return
        self.text.clear()
        self.info.setText(f"#{local} is in the outbox. Select it and press Send selected to transmit.")
        self.refresh_messages()

    def _selected(self) -> list[int]:
        rows = sorted({i.row() for i in self.table.selectedIndexes()})
        return [self._shown[r] for r in rows if r < len(self._shown)]

    def send_selected(self) -> None:
        errs = []
        for local in self._selected():
            try:
                self._messenger().submit(local)
            except MessengerError as e:
                errs.append(f"#{local}: {e}")
        self.info.setText("; ".join(errs) if errs else "Submitted. The radio sends them one at a time.")
        self.refresh_messages()

    def cancel_selected(self) -> None:
        for local in self._selected():
            try:
                self._messenger().cancel(local)
            except MessengerError as e:
                self.info.setText(str(e))
        self.refresh_messages()

    def resend_selected(self) -> None:
        for local in self._selected():
            try:
                self._messenger().resend(local)
            except MessengerError as e:
                self.info.setText(str(e))
        self.refresh_messages()

    def add_contact(self) -> None:
        try:
            self._messenger().add_contact(self.c_call.text(), self.c_name.text())
        except ValueError as e:
            self.info.setText(str(e))
            return
        self.c_call.clear()
        self.c_name.clear()
        self.refresh_contacts()

    def remove_contact(self) -> None:
        it = self.contacts.currentItem()
        if it is not None:
            self._messenger().remove_contact(it.data(QtCore.Qt.UserRole))
            self.refresh_contacts()

    def on_select(self) -> None:
        sel = self._selected()
        if self.m is None or not sel:
            return
        msg = self.m.find(sel[0])
        if msg is not None:
            if msg.unread:
                self.m.mark_read(msg.local)
            self.info.setText(msg.error or "")
            if msg.direction == "in":
                self.to.setText(msg.peer)

    def _on_in(self, msg) -> None:
        self.info.setText(f"New message from {msg.peer}")

    def _count(self) -> None:
        n = len(self.text.text().encode("utf-8"))
        self.count.setText(f"{n}/{V.TEXT_MAX}")
        self.count.setStyleSheet("color: #ff6b6b" if n > V.TEXT_MAX else "")

    # ---- refresh ----
    def tick(self) -> None:
        if self.m is None:
            return
        before = (len(self.m.messages), tuple((x.state, x.unread) for x in self.m.messages[-20:]))
        self.m.process()
        after = (len(self.m.messages), tuple((x.state, x.unread) for x in self.m.messages[-20:]))
        if before != after:
            self.refresh_messages()
            self.refresh_contacts()
        sending = next((x for x in self.m.messages if x.state == State.SENDING), None)
        self.progress.setValue(int(100 * sending.progress) if sending else 0)
        self.refresh_status()

    def refresh_status(self) -> None:
        m = self.m
        if m is None:
            return
        st = m.status()
        self.conn_label.setText(st["connection"] + (" (SIMULATION)" if m.simulated else ""))
        self.connect_btn.setText("Disconnect" if m.conn != Conn.DISCONNECTED else "Connect")
        armed = st["radio"].get("armed")
        self.armed_label.setText("host TX: " + ("armed on the radio" if armed else "not armed" if st["radio"]
                                                else "-"))
        if m.simulated:
            self.banner.setText("SIMULATION: an offline stand-in for the radio and one peer. Nothing is "
                                "transmitted and nothing here says anything about RF.")
        elif m.conn == Conn.CONNECTED:
            self.banner.setText("Connected to the radio. Sending needs Host TX confirmed on the radio; each "
                                "message goes only when you press Send selected.")
        elif m.conn == Conn.RECONNECTING:
            self.banner.setText(f"Link lost, reconnecting: {m.last_error}")

    def refresh_contacts(self) -> None:
        if self.m is None:
            return
        cur = self.contacts.currentItem().data(QtCore.Qt.UserRole) if self.contacts.currentItem() else None
        self.contacts.blockSignals(True)
        self.contacts.clear()
        all_item = QtWidgets.QListWidgetItem(f"All messages ({self.m.unread()} unread)")
        all_item.setData(QtCore.Qt.UserRole, None)
        self.contacts.addItem(all_item)
        for c in sorted(self.m.contacts.values(), key=lambda c: (not c.saved, c.callsign)):
            extra = []
            if c.name:
                extra.append(c.name)
            if c.battery_mv:
                extra.append(f"{c.battery_mv / 1000:.2f} V")
            if c.last_heard:
                extra.append("heard " + time.strftime("%H:%M", time.localtime(c.last_heard)))
            it = QtWidgets.QListWidgetItem(c.callsign + (" — " + ", ".join(extra) if extra else ""))
            it.setData(QtCore.Qt.UserRole, c.callsign)
            if not c.saved:
                it.setForeground(QtGui.QColor("#9aa4ad"))
            self.contacts.addItem(it)
            if c.callsign == cur:
                self.contacts.setCurrentItem(it)
        self.contacts.blockSignals(False)

    def refresh_messages(self) -> None:
        if self.m is None:
            return
        it = self.contacts.currentItem()
        peer = it.data(QtCore.Qt.UserRole) if it is not None else None
        msgs = self.m.conversation(peer) if peer else list(self.m.messages)
        msgs = msgs[-300:]
        self._shown = [x.local for x in msgs]
        self.table.setRowCount(len(msgs))
        bold = QtGui.QFont()
        bold.setBold(True)
        for r, x in enumerate(msgs):
            vals = [time.strftime("%H:%M:%S", time.localtime(x.created)), ARROW.get(x.direction, ""), x.peer,
                    x.text, x.state + (" (receipt asked)" if x.receipt and x.direction == "out" else ""), x.via]
            for c, v in enumerate(vals):
                cell = QtWidgets.QTableWidgetItem(str(v))
                if x.unread:
                    cell.setFont(bold)
                if c == 4 and x.state == State.FAILED:
                    cell.setForeground(QtGui.QColor("#ff6b6b"))
                    cell.setToolTip(x.error)
                self.table.setItem(r, c, cell)
        for c in (0, 1, 2, 4, 5):
            self.table.resizeColumnToContents(c)
        self.table.scrollToBottom()

    def closeEvent(self, ev):  # noqa: N802
        if self.m is not None:
            self.m.disconnect()
        self.release_port()
        super().closeEvent(ev)
