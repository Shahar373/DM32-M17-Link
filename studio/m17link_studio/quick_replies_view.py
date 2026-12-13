# SPDX-License-Identifier: MIT
"""Studio: quick replies in the m17link.quick_replies v1 format (Q-3), with UTF-8 byte counts checked against the
radio's real limits (m17link.quick_replies.FIRMWARE). This tab only edits and saves the document: sending it to the
radio needs the host-link transport Session 2 owns (S2-3), so there is no Send button and nothing is transmitted."""
from __future__ import annotations

import pathlib
import sys

from PySide6 import QtCore, QtGui, QtWidgets

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[2] / "host/sdk/python"))
from m17link import quick_replies as Q

DEFAULTS = ["התקבל", "בדרך", "אחזור אליך", "OK", "73", "QRX 5 min"]


class QuickRepliesView(QtWidgets.QWidget):
    def __init__(self, parent=None):
        super().__init__(parent)
        v = QtWidgets.QVBoxLayout(self)
        top = QtWidgets.QHBoxLayout()
        top.addWidget(QtWidgets.QLabel("Radio limits:"))
        self.limits = QtWidgets.QComboBox()
        self.limits.addItem(f"Today's firmware: {Q.FIRMWARE.max_bytes} bytes, {Q.FIRMWARE.max_replies} replies",
                            Q.FIRMWARE)
        self.limits.addItem(f"Proposed (S2-2, not in firmware): {Q.PROPOSED.max_bytes} bytes, "
                            f"{Q.PROPOSED.max_replies} replies", Q.PROPOSED)
        self.limits.currentIndexChanged.connect(self.refresh)
        top.addWidget(self.limits, 1)
        v.addLayout(top)
        note = QtWidgets.QLabel("Limits are UTF-8 bytes, not letters: a Hebrew letter is 2 bytes. The radio refuses a "
                                "reply that does not fit, whole; it never cuts it. Sending the list to the radio needs "
                                "the host-link transport (Session 2, S2-3): for now, save the file.")
        note.setWordWrap(True)
        v.addWidget(note)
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
