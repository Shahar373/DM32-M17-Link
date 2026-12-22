# SPDX-License-Identifier: MIT
"""Studio panels for the on-radio applications (Phase 6): Radio health, Messenger and Link test.

They use only the SDK (m17link.health, m17link.vdata). Nothing here transmits, arms a radio or writes to it:
  * Radio health reads GET /api/view?section=m17link (read only), or SIMULATION values that are labelled as such,
    shows a value the radio did not measure as "unavailable", and logs to CSV/JSONL;
  * Messenger builds and decodes voice+data (VD) messages and shows how many 1600 data slots one takes; sending is
    done on the radio (Messages) or through the KISS TNC, where the radio's own TX checks apply;
  * Link test shows a report from the radio's view or replays a saved dump/log offline, and exports it.
"""
from __future__ import annotations

import json
import time

from PySide6 import QtWidgets

from m17link import bearer as B
from m17link import health as H
from m17link import vdata as V

from .panels import _banner, _set_row, _table


class HealthView(QtWidgets.QWidget):
    def __init__(self, parent=None):
        super().__init__(parent)
        lay = QtWidgets.QVBoxLayout(self)
        row = QtWidgets.QHBoxLayout()
        self.url = QtWidgets.QLineEdit("http://192.168.17.1")
        row.addWidget(QtWidgets.QLabel("Radio URL"))
        row.addWidget(self.url, 1)
        for label, fn in (("Read", self.read_radio), ("Simulated values", self.read_sim),
                          ("Log CSV…", self.pick_csv), ("Log JSONL…", self.pick_jsonl)):
            b = QtWidgets.QPushButton(label)
            b.clicked.connect(fn)
            row.addWidget(b)
        lay.addLayout(row)
        self.banner = _banner("SIMULATION — made-up values, not read from a radio.")
        self.banner.setVisible(False)
        lay.addWidget(self.banner)
        self.note = QtWidgets.QLabel("Unavailable = the radio does not measure it, or did not answer. "
                                     "Nothing here is a hardware measurement unless the source says radio.")
        self.note.setWordWrap(True)
        lay.addWidget(self.note)
        self.table = _table(["value", "reading", "source"])
        lay.addWidget(self.table, 1)
        self.log = H.HealthLog()
        self._files: list = []
        self.last: H.Sample | None = None

    def show_sample(self, s: H.Sample) -> None:
        self.last = s
        self.banner.setVisible(s.source == "simulation")
        rows = H.describe(s)
        self.table.setRowCount(len(rows))
        for r, (label, text) in enumerate(rows):
            _set_row(self.table, r, (label, text, "" if text == H.UNAVAILABLE else s.source))
        self.log.write(s)

    def read_sim(self) -> None:
        self.show_sample(H.sample_from_view(H.sim_view(time.monotonic()), "simulation"))

    def read_radio(self) -> None:
        v = H.fetch_view(self.url.text())
        if v is None:
            self.table.setRowCount(1)
            _set_row(self.table, 0, ("radio", "no answer: every value unavailable", ""))
            return
        self.show_sample(H.sample_from_view(v, "radio"))

    def _open(self, kind: str, path: str | None = None) -> None:
        if path is None:
            path, _ = QtWidgets.QFileDialog.getSaveFileName(self, "Health log", f"health.{kind}")
        if not path:
            return
        f = open(path, "a", newline="" if kind == "csv" else None, encoding="utf-8")
        self._files.append(f)
        if kind == "csv":
            self.log.csv_file, self.log._w = f, None
        else:
            self.log.jsonl_file = f

    def pick_csv(self, path: str | None = None) -> None:
        self._open("csv", path)

    def pick_jsonl(self, path: str | None = None) -> None:
        self._open("jsonl", path)

    def close_logs(self) -> None:
        for f in self._files:
            f.close()
        self._files.clear()
        self.log = H.HealthLog()


class MessengerView(QtWidgets.QWidget):
    """Build / decode VD messages (docs/protocol/M17LINK_VD.md). No send button: it never transmits."""

    def __init__(self, parent=None):
        super().__init__(parent)
        lay = QtWidgets.QVBoxLayout(self)
        lay.addWidget(_banner("Builds and decodes messages only. To send, use the radio's Messages screen or the "
                              "Messenger tab (KISS TNC), where the radio's TX checks apply.", "#7fb8ff"))
        form = QtWidgets.QFormLayout()
        self.kind = QtWidgets.QComboBox()
        self.kind.addItems(["text", "status", "battery", "location"])
        self.text = QtWidgets.QLineEdit("Meet at the repeater at 6")
        self.dst = QtWidgets.QLineEdit("")
        self.dst.setPlaceholderText("destination callsign (empty: whoever the transmission addresses)")
        self.ack = QtWidgets.QCheckBox("ask for a receipt")
        form.addRow("Type", self.kind)
        form.addRow("Text / value", self.text)
        form.addRow("To", self.dst)
        form.addRow("", self.ack)
        lay.addLayout(form)
        b = QtWidgets.QPushButton("Encode")
        b.clicked.connect(self.encode)
        lay.addWidget(b)
        self.hex = QtWidgets.QLineEdit()
        self.hex.setPlaceholderText("message bytes (hex): paste one to decode")
        lay.addWidget(self.hex)
        d = QtWidgets.QPushButton("Decode")
        d.clicked.connect(self.decode)
        lay.addWidget(d)
        self.out = QtWidgets.QPlainTextEdit()
        self.out.setReadOnly(True)
        lay.addWidget(self.out, 1)

    def _dst(self) -> int:
        t = self.dst.text().strip()
        if not t:
            return 0
        return B.encode_callsign(t)

    def build(self) -> V.Message:
        k, t = self.kind.currentText(), self.text.text()
        if k == "text":
            return V.Message.text(t, id=1, dst=self._dst(), ack=self.ack.isChecked())
        if k == "status":
            return V.Message.status(255, t, id=1,
                                    dst=self._dst(), ack=self.ack.isChecked())
        if k == "battery":
            return V.Message.battery(int(float(t or 0) * 1000), id=1)
        lat, lon = (float(x) for x in t.split(","))
        return V.Message.location(lat, lon, id=1)

    def encode(self) -> None:
        try:
            raw = self.build().encode()
        except Exception as e:  # noqa: BLE001  (shown to the operator)
            self.out.setPlainText(f"not encodable: {e}")
            return
        self.hex.setText(raw.hex())
        n = len(V.slots_for(raw))
        self.out.setPlainText(f"{len(raw)} bytes; {n} voice+data slots (7 message bytes each) = {n * 40} ms of 1600 voice "
                              f"(once; the radio repeats short messages). As a packet: one M17 packet, type 0x00.")

    def decode(self) -> None:
        try:
            m = V.decode(bytes.fromhex(self.hex.text().strip()))
            self.out.setPlainText(json.dumps(m.to_dict(), indent=2))
        except Exception as e:  # noqa: BLE001
            self.out.setPlainText(f"not a valid VD message: {e}")


class LinkTestView(QtWidgets.QWidget):
    """The RF link tester's report: from the radio's view (read only) or replayed from a dump/log, exportable."""

    def __init__(self, parent=None):
        super().__init__(parent)
        lay = QtWidgets.QVBoxLayout(self)
        lay.addWidget(_banner("A test transmits only when started on the radio itself (local keys, a question that "
                              "defaults to No). Studio reads and replays results.", "#7fb8ff"))
        row = QtWidgets.QHBoxLayout()
        self.url = QtWidgets.QLineEdit("http://192.168.17.1")
        row.addWidget(QtWidgets.QLabel("Radio URL"))
        row.addWidget(self.url, 1)
        for label, fn in (("Read", self.read_radio), ("Replay file…", self.pick_replay), ("Export…", self.pick_export)):
            b = QtWidgets.QPushButton(label)
            b.clicked.connect(fn)
            row.addWidget(b)
        lay.addLayout(row)
        self.table = _table(["metric", "value"])
        lay.addWidget(self.table, 1)
        self.reports: list[dict] = []

    def show_reports(self, reps: list[dict]) -> None:
        self.reports = reps
        r = reps[-1] if reps else {}
        self.table.setRowCount(len(r))
        for i, (k, v) in enumerate(r.items()):
            _set_row(self.table, i, (k, H.UNAVAILABLE if v is None else str(v)))

    def read_radio(self) -> None:
        v = H.fetch_view(self.url.text())
        self.show_reports([H.linktest_report(v, "radio")] if v is not None else [])

    def replay(self, path: str) -> None:
        self.show_reports(H.replay(path))

    def pick_replay(self) -> None:
        p, _ = QtWidgets.QFileDialog.getOpenFileName(self, "Link test dump or JSONL log")
        if p:
            self.replay(p)

    def export(self, path: str) -> None:
        H._write_report(self.reports, path)

    def pick_export(self) -> None:
        p, _ = QtWidgets.QFileDialog.getSaveFileName(self, "Export report", "linktest.json")
        if p:
            self.export(p)
