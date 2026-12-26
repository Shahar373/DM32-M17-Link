# SPDX-License-Identifier: MIT
"""Studio: quick replies in the m17link.quick_replies v1 format (Q-3), with UTF-8 byte counts checked against the
radio's limits. Read from radio / Write to radio use QR_GET / QR_SET over the host link (Phase 9.5, capability
QUICK_REPLIES): Write validates against the limits the radio reports, sends the whole list, waits until the radio
applied it and compares the readback. Nothing goes on the air. The radio keeps the list in RAM, so a power cycle
brings its defaults back; save the file to keep a copy. "simulation" is a virtual radio (labelled SIMULATION)."""
from __future__ import annotations

import pathlib
import sys

from PySide6 import QtCore, QtGui, QtWidgets

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[2] / "host/sdk/python"))
from m17link import peer_sim as S
from m17link import quick_replies as Q
from m17link.client import ControlError, KissClient
from m17link.kiss import ERR_UNKNOWN_OPCODE
from m17link.ports import PortBusy
from m17link.transport import SerialTransport, TcpTransport

from . import shared_link
from .messenger_view import serial_ports
from .port_guard import REGISTRY

DEFAULTS = ["התקבל", "בדרך", "אחזור אליך", "OK", "73", "QRX 5 min"]


class QuickRepliesView(QtWidgets.QWidget):
    def __init__(self, parent=None):
        super().__init__(parent)
        v = QtWidgets.QVBoxLayout(self)
        top = QtWidgets.QHBoxLayout()
        top.addWidget(QtWidgets.QLabel("Radio limits:"))
        self.limits = QtWidgets.QComboBox()
        self.limits.addItem(f"Default firmware: {Q.FIRMWARE.max_bytes} bytes, {Q.FIRMWARE.max_replies} replies",
                            Q.FIRMWARE)
        self.limits.addItem(f"Long message store (msg-long, experimental): {Q.PROPOSED.max_bytes} bytes, "
                            f"{Q.PROPOSED.max_replies} replies", Q.PROPOSED)
        self.limits.currentIndexChanged.connect(self.refresh)
        top.addWidget(self.limits, 1)
        v.addLayout(top)
        note = QtWidgets.QLabel("Limits are UTF-8 bytes, not letters, so a Hebrew letter counts as 2 bytes. The radio "
                                "refuses a reply that does not fit and never cuts it. The radio keeps the list until "
                                "it is turned off, so save the file to keep a copy.")
        note.setWordWrap(True)
        v.addWidget(note)
        radio = QtWidgets.QHBoxLayout()
        radio.addWidget(QtWidgets.QLabel("Radio link:"))
        self.target = QtWidgets.QComboBox()
        self.target.setEditable(True)
        self.target.addItems(["simulation"] + serial_ports())
        self.target.setToolTip("simulation (a virtual radio), a serial port such as COM4, or tcp:HOST:PORT")
        radio.addWidget(self.target, 1)
        self.read_btn = QtWidgets.QPushButton("Read from radio")
        self.read_btn.clicked.connect(self.read_radio)
        self.write_btn = QtWidgets.QPushButton("Write to radio")
        self.write_btn.clicked.connect(self.write_radio)
        radio.addWidget(self.read_btn)
        radio.addWidget(self.write_btn)
        v.addLayout(radio)
        self._sim = None
        self.table = QtWidgets.QTableWidget(0, 3)
        self.table.setHorizontalHeaderLabels(["ID", "Text", "Bytes"])
        self.table.horizontalHeader().setSectionResizeMode(1, QtWidgets.QHeaderView.Stretch)
        self.table.itemChanged.connect(lambda *_: self.refresh())
        v.addWidget(self.table, 1)
        row = QtWidgets.QHBoxLayout()
        for label, fn in (("Add", self.add), ("Remove", self.remove), ("Up", lambda: self.move(-1)),
                          ("Down", lambda: self.move(1)), ("Load…", self.load), ("Save…", self.save)):
            b = QtWidgets.QPushButton(label)
            b.clicked.connect(fn)
            row.addWidget(b)
        row.addStretch(1)
        v.addLayout(row)
        self.status = QtWidgets.QLabel("")
        self.status.setWordWrap(True)
        v.addWidget(self.status)
        self.set_texts(DEFAULTS)

    # ---- model ---------------------------------------------------------------------------------------------------
    def texts(self) -> list[str]:
        return [(self.table.item(r, 1).text() if self.table.item(r, 1) else "") for r in range(self.table.rowCount())]

    def ids(self) -> list[int]:
        out = []
        for r in range(self.table.rowCount()):
            it = self.table.item(r, 0)
            try:
                out.append(int(it.text()) if it else 0)
            except ValueError:
                out.append(0)
        return out

    def document(self) -> dict:
        return Q.build(self.texts(), self.limits.currentData(), self.ids())

    def set_texts(self, texts: list[str], ids: list[int] | None = None) -> None:
        ids = ids or list(range(1, len(texts) + 1))
        self.table.blockSignals(True)
        self.table.setRowCount(0)
        for i, t in zip(ids, texts):
            self._append(i, t)
        self.table.blockSignals(False)
        self.refresh()

    def _append(self, i: int, t: str) -> None:
        r = self.table.rowCount()
        self.table.insertRow(r)
        self.table.setItem(r, 0, QtWidgets.QTableWidgetItem(str(i)))
        it = QtWidgets.QTableWidgetItem(t)
        it.setTextAlignment(QtCore.Qt.AlignRight | QtCore.Qt.AlignVCenter if any("֐" <= c <= "׿" for c in t)
                            else QtCore.Qt.AlignLeft | QtCore.Qt.AlignVCenter)
        self.table.setItem(r, 1, it)
        b = QtWidgets.QTableWidgetItem("")
        b.setFlags(b.flags() & ~QtCore.Qt.ItemIsEditable)
        self.table.setItem(r, 2, b)

    # ---- actions -------------------------------------------------------------------------------------------------
    def add(self) -> None:
        nxt = max([0] + self.ids()) + 1
        self.table.blockSignals(True)
        self._append(min(nxt, 99), "")
        self.table.blockSignals(False)
        self.refresh()

    def remove(self) -> None:
        r = self.table.currentRow()
        if r >= 0:
            self.table.removeRow(r)
            self.refresh()

    def move(self, d: int) -> None:
        r = self.table.currentRow()
        if r < 0 or not 0 <= r + d < self.table.rowCount():
            return
        texts, ids = self.texts(), self.ids()
        texts[r], texts[r + d] = texts[r + d], texts[r]
        ids[r], ids[r + d] = ids[r + d], ids[r]                 # an id keeps its reply
        self.set_texts(texts, ids)
        self.table.setCurrentCell(r + d, 1)

    def load(self, path: str | None = None) -> None:
        if path is None:
            path, _ = QtWidgets.QFileDialog.getOpenFileName(self, "Quick replies", "", "JSON (*.json)")
            if not path:
                return
        try:
            doc = Q.loads(pathlib.Path(path).read_bytes())
        except (OSError, ValueError) as e:
            self.status.setText(f"cannot read {path}: {e}")
            return
        errs = Q.validate(doc, self.limits.currentData())
        reps = doc.get("replies") if isinstance(doc, dict) else None
        if isinstance(reps, list):
            self.set_texts([str(r.get("text", "")) for r in reps if isinstance(r, dict)],
                           [int(r.get("id", 0)) if isinstance(r.get("id"), int) else 0 for r in reps
                            if isinstance(r, dict)])
        if errs:
            self.status.setText("Loaded with problems: " + "; ".join(errs))

    def save(self, path: str | None = None) -> bool:
        errs = Q.validate(self.document(), self.limits.currentData())
        if errs:
            self.status.setText("Not saved: " + "; ".join(errs))
            return False
        if path is None:
            path, _ = QtWidgets.QFileDialog.getSaveFileName(self, "Quick replies", "quick_replies.json",
                                                            "JSON (*.json)")
            if not path:
                return False
        pathlib.Path(path).write_text(Q.dumps(self.document()), encoding="utf-8")
        self.status.setText(f"Saved {path}")
        return True

    # ---- radio (QR_GET / QR_SET) ----------------------------------------------------------------------------------
    def _with_client(self, fn):
        """Run fn(client) on a short connection: the shared one when CR-007 sharing is on, else the port alone."""
        target = self.target.currentText().strip()
        if target.lower() == "simulation":
            if self._sim is None:
                _, self._sim, _ = S.pair("N0SIM", "N0PEER", quick_replies=True)
            cl = KissClient(S.PeerTransport(self._sim), reconnect_attempts=1).start()
            try:
                return fn(cl)
            finally:
                cl.close()
        hub = shared_link.hub_for(target)
        REGISTRY.claim(target, "Quick replies", shared=hub is not None)
        try:
            if target.startswith("tcp:"):
                _, host, port = target.split(":")
                factory = lambda: TcpTransport(host, int(port))  # noqa: E731
            else:
                factory = lambda: SerialTransport(target)  # noqa: E731
            cl = hub.acquire(target, "Quick replies", factory) if hub is not None else KissClient(factory()).start()
            try:
                return fn(cl)
            finally:
                cl.close()
        finally:
            REGISTRY.release(target, "Quick replies")

    def _radio_label(self) -> str:
        return "SIMULATION: " if self.target.currentText().strip().lower() == "simulation" else ""

    def _use_limits(self, lim: Q.Limits) -> None:
        label = f"Reported by the radio: {lim.max_bytes} bytes, {lim.max_replies} replies"
        i = self.limits.findText(label)
        if i < 0:
            self.limits.addItem(label, lim)
            i = self.limits.count() - 1
        self.limits.setCurrentIndex(i)

    def _radio_error(self, what: str, e: Exception) -> None:
        if isinstance(e, ControlError) and e.code == ERR_UNKNOWN_OPCODE:
            msg = "this radio's firmware cannot exchange quick replies over the host link"
        else:
            msg = str(e)
        self.status.setText(f"{self._radio_label()}{what} failed: {msg}")

    def read_radio(self) -> bool:
        try:
            st = self._with_client(lambda cl: cl.quick_replies_get())
        except (OSError, RuntimeError, ValueError, TimeoutError, PortBusy) as e:
            self._radio_error("Read", e)
            return False
        if st.pending or not st.record:
            self.status.setText(f"{self._radio_label()}The radio is still applying a change. Read again in a moment.")
            return False
        doc = st.document
        self._use_limits(Q.radio_limits(doc))
        self.set_texts([r["text"] for r in doc["replies"]], [r["id"] for r in doc["replies"]])
        self.status.setText(f"{self._radio_label()}Read {len(doc['replies'])} replies from the radio.")
        return True

    def write_radio(self) -> bool:
        doc = self.document()
        try:
            res = self._with_client(lambda cl: cl.quick_replies_set(doc))
        except (OSError, RuntimeError, ValueError, TimeoutError, PortBusy) as e:
            self._radio_error("Write", e)
            return False
        self._use_limits(res["limits"])
        keep = "" if res["persistent"] else " The radio keeps them until it is turned off."
        self.status.setText(f"{self._radio_label()}The radio stored {len(res['readback']['replies'])} replies and "
                            f"read them back unchanged.{keep}")
        return True

    # ---- view ----------------------------------------------------------------------------------------------------
    def refresh(self) -> None:
        lim = self.limits.currentData()
        self.table.blockSignals(True)
        for r, t in enumerate(self.texts()):
            n = Q.byte_count(t)
            probs = Q.text_problems(t, lim)
            it = self.table.item(r, 2)
            it.setText(f"{n}/{lim.max_bytes}")
            it.setForeground(QtGui.QColor("#ff6b6b" if probs else "#3ddc84"))
            it.setToolTip("; ".join(probs) or "fits")
        self.table.blockSignals(False)
        errs = Q.validate(self.document(), lim)
        self.status.setText("Every reply fits this radio." if not errs else "; ".join(errs))
