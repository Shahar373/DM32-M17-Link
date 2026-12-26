# SPDX-License-Identifier: MIT
"""The Windows update window (Hebrew, right to left). UpdatePanel is a plain QWidget over the Controller, so Studio can
embed it (docs/fp31/s1/requests). It chooses no sentence itself: they come from view.py and texts_he.py."""
import sys

from PySide6.QtCore import QEvent, Qt, QTimer
from PySide6.QtWidgets import (QApplication, QComboBox, QFileDialog, QFormLayout, QGroupBox, QHBoxLayout, QInputDialog,
                               QLabel, QLineEdit, QMessageBox, QProgressBar, QPushButton, QVBoxLayout, QWidget)

from . import texts_he as he
from .errors import UpdateError
from .service import Controller


def ltr(text):
    """A callsign, hash or port name inside a Hebrew line."""
    return "\u2066%s\u2069" % text


class UpdatePanel(QWidget):
    def __init__(self, controller, parent=None):
        super().__init__(parent)
        self.ctl = controller
        self.view = None
        self.setLayoutDirection(Qt.RightToLeft)
        root = QVBoxLayout(self)

        def group(title):
            g = QGroupBox(title)
            f = QFormLayout(g)
            root.addWidget(g)
            return f

        def label():
            x = QLabel()
            x.setWordWrap(True)
            x.setTextInteractionFlags(Qt.TextSelectableByMouse)
            return x

        f = group("המכשיר")
        self.radio = QComboBox()
        self.port = QLineEdit(controller.port or "")
        self.port.setPlaceholderText("COM4")
        self.port.setLayoutDirection(Qt.LeftToRight)
        self.current, self.backup, self.working = label(), label(), label()
        f.addRow("מכשיר", self.radio)
        f.addRow("יציאה טורית", self.port)
        f.addRow("גרסה נוכחית", self.current)
        f.addRow("עבדה לאחרונה", self.working)
        f.addRow("גיבוי", self.backup)

        f = group("גרסת יעד")
        self.target = QComboBox()
        self.compat, self.approval = label(), label()
        f.addRow("גרסה", self.target)
        f.addRow("תאימות", self.compat)
        f.addRow("אישור", self.approval)
        row = QHBoxLayout()
        self.add = QPushButton("הוספת חבילה…")
        self.approve = QPushButton("אישור הגרסה…")
        self.start = QPushButton("עדכון")
        for b in (self.add, self.approve, self.start):
            row.addWidget(b)
        f.addRow(row)

        f = group("התקדמות")
        self.state, self.action, self.error, self.final = label(), label(), label(), label()
        self.action.setStyleSheet("font-weight: bold; padding: 8px; border: 2px solid #c60;")
        self.bar = QProgressBar()
        f.addRow(self.state)
        f.addRow(self.bar)
        f.addRow(self.action)
        row = QHBoxLayout()
        self.is_off = QPushButton("המכשיר כבוי")
        self.restarted = QPushButton("עלה תקין")
        self.not_started = QPushButton("לא עלה")
        self.cancel = QPushButton("ביטול")
        row.addWidget(self.is_off)
        row.addWidget(self.restarted)
        row.addWidget(self.not_started)
        row.addWidget(self.cancel)
        f.addRow(row)
        f.addRow(self.error)
        f.addRow(self.final)
        row = QHBoxLayout()
        self.check = QPushButton("בדיקת ההתקנה")
        self.give_back = QPushButton("החזרת הכבל ל־Gateway")
        row.addWidget(self.check)
        row.addWidget(self.give_back)
        f.addRow(row)

        f = group("שחזור וגיבוי")
        self.recovery = label()
        f.addRow(self.recovery)
        row = QHBoxLayout()
        self.identify = QPushButton("זיהוי המכשיר")
        self.recover = QPushButton("שחזור לגרסה שנבחרה")
        self.previous = QPushButton("שחזור לגרסה האחרונה שעבדה")
        self.before = QPushButton("שחזור למה שהיה לפני הצריבה")
        self.saved = QPushButton("שחזור לתוכנה שהייתה במכשיר לפני העדכון")
        self.stock = QPushButton("חזרה לקושחת היצרן")
        self.save_data = QPushButton("גיבוי זיכרון הנתונים (ארוך)")
        for b in (self.identify, self.recover, self.previous, self.before, self.saved, self.stock, self.save_data):
            row.addWidget(b)
        f.addRow(row)
        root.addStretch(1)

        self.radio.currentIndexChanged.connect(lambda _: self.refresh())
        self.target.currentIndexChanged.connect(lambda _: self._target_changed())
        self.add.clicked.connect(self._add)
        self.approve.clicked.connect(self._approve)
        self.start.clicked.connect(lambda: self._start("update"))
        self.recover.clicked.connect(lambda: self._start("recover"))
        self.previous.clicked.connect(lambda: self._start("recover", saved=True))
        self.before.clicked.connect(lambda: self._start("recover", saved="before"))
        self.saved.clicked.connect(lambda: self._start("recover", saved="saved"))
        self.stock.clicked.connect(lambda: self._start("restore_stock"))
        self.identify.clicked.connect(lambda: self._start("identify"))
        self.save_data.clicked.connect(lambda: self._start("config_backup"))
        self.cancel.clicked.connect(lambda: self._guard(lambda: self.ctl.cancel(self.view["job"]["job_id"])))
        self.is_off.clicked.connect(lambda: self._guard(lambda: self.ctl.radio_off(self.view["job"]["job_id"])))
        self.restarted.clicked.connect(lambda: self._guard(lambda: self.ctl.restarted(self.view["job"]["job_id"])))
        self.not_started.clicked.connect(lambda: self._guard(lambda: self.ctl.restarted(self.view["job"]["job_id"], False)))
        self.check.clicked.connect(lambda: self._start("check"))
        self.give_back.clicked.connect(lambda: self._guard(lambda: self.ctl.give_back(self.view["device"]["device_id"])))
        self.timer = QTimer(self)
        self.timer.timeout.connect(self.refresh)
        self.timer.start(400)
        self.refresh()

    # ---- display ---------------------------------------------------------------------------------------
    def _fill(self, box, items):
        """(data, text) pairs, keeping the selection; no signal storm while polling."""
        if [(box.itemData(i), box.itemText(i)) for i in range(box.count())] == items:
            return
        keep = box.currentData()
        box.blockSignals(True)
        box.clear()
        for data, text in items:
            box.addItem(text, data)
        box.setCurrentIndex(max(0, box.findData(keep)))
        box.blockSignals(False)

    def refresh(self):
        v = self.view = self.ctl.status(self.radio.currentData())
        self._fill(self.radio, [(d["device_id"], f"{d['label']} · {ltr(d['callsign'])}") for d in v["devices"]])
        d = v["device"]
        self.current.setText("" if not d else ltr(d["current_he"]) if d["current"]["name"] else d["current_he"])
        if d and d["current"]["commit"]:
            # U+200F: the line starts with a Latin name, and must still read right to left
            self.current.setText(f"\u200f{ltr(d['current']['name'])} · קומיט {ltr(d['current']['commit'][:8])} · נקרא בתאריך {ltr(d['current']['seen'])}")
        self.backup.setText(d["backup_he"] if d else "לא רשום מכשיר במחשב הזה.")
        self._fill(self.target, [(a["sha256"], f"{ltr(a['name'])} · {a['label_he']}" + (" · הותקנה בעבר" if a["previous"] else ""))
                                 for a in v["artifacts"]])
        self._target_changed()
        job = v["job"]
        self.state.setText("" if not job else f"{job['kind_he']}: {job['state_he']}" + (f" · {job['step_he']}" if job["step_he"] else ""))
        self.bar.setVisible(bool(job and job["running"] and job["percent"] is not None))
        self.bar.setValue((job or {}).get("percent") or 0)
        action = (job or {}).get("action_he") or ""
        self.action.setText(action)
        self.action.setVisible(bool(action))
        self.is_off.setVisible(bool(job and job["waiting_off"]))
        self.restarted.setVisible(bool(job and job["waiting_restart"]))
        self.not_started.setVisible(bool(job and job["waiting_restart"]))
        self.working.setText("" if not d else d["working_he"])
        self.check.setVisible(bool(d and not v["busy"] and v["can_check"]))
        self.give_back.setVisible(bool(d and v["can_give_back"]))
        self.cancel.setVisible(bool(job and job["running"]))
        self.cancel.setEnabled(bool(job and job["can_cancel"]))
        said = f"{job['error_he']}  ({ltr(job['error_code'])})" if job and job["error_code"] else ""
        if said and job["error_code"] == "lock_folder_unusable" and job["error_detail"]:
            said += "\n" + ltr(job["error_detail"])          # which folder: the operator has to fix that one
        self.error.setText(said)
        self.final.setText("" if not job else "\n".join(x for x in (
            job["success_he"], job["installed_he"], job["warning_he"], *(f"{n['label_he']}: {n['text_he']}" for n in job["lines"]),
            job["gateway_next_he"]) if x))
        tool = v["tool"]["problem_he"]
        self.recovery.setText("\n".join(x for x in (tool, v["needs_recovery_he"], v["no_way_back_he"], (job or {}).get("recovery_he")) if x))
        idle = not v["busy"] and bool(d)
        ready = idle and v["tool"]["available"]
        a = self._artifact()
        self.start.setEnabled(bool(ready and a and a["compatible"] and a["authorized"] and not v["needs_recovery"]))
        self.approve.setEnabled(bool(idle and a and a["compatible"] and not a["authorized"]))
        self.recover.setEnabled(bool(ready and a and a["compatible"] and a["authorized"]))
        for b in (self.identify, self.save_data):
            b.setEnabled(ready)
        self.previous.setEnabled(bool(ready and d["recovery_confirm"]))
        self.before.setEnabled(bool(ready and d["before_confirm"]))
        self.saved.setEnabled(bool(ready and d["saved_confirm"]))
        self.stock.setEnabled(bool(ready and d["stock_confirm"]))
        for b in (self.recover, self.previous, self.before, self.stock):
            b.setVisible(v["offer_recovery"])
        self.saved.setVisible(bool(v["offer_recovery"] and d and d["saved_confirm"]))

    def _artifact(self):
        return next((a for a in (self.view or {}).get("artifacts", []) if a["sha256"] == self.target.currentData()), None)

    def _target_changed(self):
        a = self._artifact()
        self.compat.setText(" ".join(x for x in (a["compatibility_he"], a["no_answer_he"]) if x) if a else "")
        self.approval.setText("" if not a else (f"אושרה להתקנה · {ltr(a['confirm'])}" if a["authorized"] else "עדיין לא אושרה"))

    # ---- actions ---------------------------------------------------------------------------------------
    # ---- closing the window (S8-49) -------------------------------------------------------------------
    def showEvent(self, event):
        super().showEvent(event)
        self.window().installEventFilter(self)          # alone or embedded: the window that holds the panel

    def eventFilter(self, obj, event):
        if event.type() == QEvent.Close and obj is self.window() and self.ctl.busy():
            event.ignore()
            QMessageBox.warning(self, "פעולה בעיצומה", he.BUSY_DO_NOT_CLOSE)
            return True
        return super().eventFilter(obj, event)

    def _guard(self, fn):
        try:
            fn()
        except UpdateError as e:
            QMessageBox.warning(self, "לא בוצע", f"{he.error(e.code)}\n\n{ltr(e.code)}: {ltr(e.detail)}")
        self.refresh()

    def ask_digits(self, title, text):
        """The second confirmation: the radio and the digest are on the screen, the digits are typed."""
        value, ok = QInputDialog.getText(self, title, text)
        return value if ok else None

    def confirm_start(self, title, text, button):
        """An approved update: its own screen, and a button that names the radio. The digits were typed at approval."""
        box = QMessageBox(QMessageBox.Question, title, text, parent=self)
        yes = box.addButton(button, QMessageBox.AcceptRole)
        box.setDefaultButton(box.addButton("ביטול", QMessageBox.RejectRole))
        box.exec()
        return box.clickedButton() is yes

    def _add(self):
        path, _ = QFileDialog.getOpenFileName(self, "חבילת קושחה", "", "ZIP (*.zip)")
        if path:
            self._guard(lambda: self.ctl.add_package(path))

    def _approve(self):
        a, d = self._artifact(), self.view["device"]
        typed = self.ask_digits("אישור להתקנה", f"אתה מאשר להתקין את {ltr(a['name'])} במכשיר {d['label']} ({ltr(d['callsign'])})?\n"
                                f"SHA-256:\n{ltr(a['sha256'])}\n\nהקלד את 8 הספרות האחרונות:")
        if typed is not None:
            self._guard(lambda: self.ctl.authorize(a["sha256"], d["device_id"], typed))

    def _start(self, kind, saved=False):
        d, a = self.view["device"], self._artifact()
        sha, confirm = None, None
        if kind in ("update", "recover") and not saved:
            sha = a["sha256"]
        if kind == "update":
            name = f"מכשיר {d['label']} · {ltr(d['callsign'])}"
            if not self.confirm_start("התחלת עדכון", f"{name}\nגרסה מותקנת: {ltr(d['current_he'])}\nגרסה חדשה: {ltr(a['name'])}\n"
                                      f"SHA-256:\n{ltr(sha)}\n\nהמכשיר לא יעבוד בזמן העדכון."
                                      + (f"\n\n{d['first_update_he']}" if d["first_update_he"] else ""), f"עדכן את {name}"):
                return
            confirm = a["confirm"]
        elif kind in ("recover", "restore_stock"):
            what = ltr(a["name"]) if sha else "קושחת היצרן" if kind == "restore_stock" else "מה שהיה לפני העדכון"
            digits = d["stock_confirm"] if kind == "restore_stock" else sha[-8:] if sha else None
            if saved == "saved":
                sha, digits = "saved", d["saved_confirm"]
                what = f"{he.SAVED_PROGRAM}\n{d['saved_warning_he']}"
            elif saved == "before":
                sha, digits = "before", d["before_confirm"]
                what = "מה שהיה לפני הצריבה"
            elif saved:
                digits, what = d["recovery_confirm"], "הגרסה האחרונה שעבדה"
            confirm = self.ask_digits(he.KINDS[kind], f"{he.KINDS[kind]}: {what}\nמכשיר {d['label']} ({ltr(d['callsign'])})\n"
                                      f"סוף ה־SHA-256: {ltr(digits)}\n\nהקלד אותו כדי להמשיך:")
            if confirm is None:
                return
        self._guard(lambda: self.ctl.start(kind, d["device_id"], sha, confirm, port=self.port.text().strip() or None))


def run(data=None, tool=None, port=None):
    app = QApplication.instance() or QApplication(sys.argv)
    app.setLayoutDirection(Qt.RightToLeft)
    panel = UpdatePanel(Controller(data, tool, port=port))
    panel.setWindowTitle("M17Link · עדכון קושחה")
    panel.resize(760, 680)
    panel.show()
    return app.exec()
