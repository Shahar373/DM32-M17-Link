# SPDX-License-Identifier: MIT
"""The firmware updater's own window on a made-up radio: SIMULATION, with SYNTHETIC images. For the FP3.1 preparation package.

    updater_demo.py [--fault] [--check]

It runs the updater of the frozen candidate unchanged. It cannot reach a radio: the simulated port is given to the engine
in place of the real one, the real opener is replaced by a refusal, and the packaged program has no serial library.
--fault   the "cable" is pulled out once while firmware is written, to practise the way back
--check   no window for a person: runs the same demonstration to the end by itself and says OK or FAILED
Its data lives in a temporary folder that is removed when the window closes."""
import argparse
import os
import shutil
import sys
import tempfile
import time

HERE = getattr(sys, "_MEIPASS", None) or os.path.dirname(os.path.abspath(__file__))
WRITE_OP = 0x0E
SLOWER = 1 / 12.0               # one second on the screen for 12 seconds that the bytes would take on the cable


class NoSerial:
    """Any attempt to load pyserial fails, packaged or not."""

    def find_spec(self, name, path=None, target=None):
        if name == "serial" or name.startswith("serial."):
            raise ImportError("SIMULATION: this demonstration has no serial port")
        return None


sys.meta_path.insert(0, NoSerial())


def bench(tmp, fault=False, slow=True):
    from m17link_updater import device, lease, service, sim, store, tool
    t = tool.FlashTool(os.environ.get("M17LINK_RF_TOOL") or os.path.join(HERE, "flasher"))
    st, _ = t.modules()

    def refuse(*a, **k):
        raise RuntimeError("SIMULATION: no real port")
    t.serial_port = refuse
    v1 = sim.fixture_app(st, size=700000)
    v2 = sim.fixture_app(st, seed=5, base=v1, changed_sectors=60)
    radio = sim.SimRadio(t, "A", app=v1)
    data = os.path.join(tmp, "data")
    kit = radio.kit_folder(os.path.join(tmp, "kit"))
    rec = device.Registry(data).import_kit(kit, "A", callsign="DEMO-A", codec_valid=t.codec_slot_valid)
    s = store.Store(data)
    sha1 = s.add(*sim.artifact(v1, 1))
    sha2 = s.add(*sim.artifact(v2, 2))
    s.authorize(sha1, rec["device_id"], sha1[-8:])          # the version it "runs"; the new one is left for the visitor
    if fault:
        def pulled(op, n):
            if op == WRITE_OP and n == 20:
                radio.on_request = None
                radio.fault = (op, n, "unplugged")
        radio.on_request = pulled
    port = radio.port
    # The candidate's Controller compares the data folder with its own program folder and fails on Windows when they are on two drives (S7-C4-1).
    # The candidate stays as it is: here the program is said to be beside the data
    service.__file__ = os.path.join(tmp, "program", "m17link_updater", "service.py")

    def open_again(path=None):
        radio.fault = None                                  # the cable is back
        return port(path)

    def wire(n, baud):
        radio.wire_time(n, baud)
        if slow:
            time.sleep(min(0.25, n * 10 / baud * SLOWER))

    def answer(_port):
        return {"capabilities": (1 << 64) - 1, "callsign": rec["callsign"], "firmware": "sim", "profile": "sim"}
    c = service.Controller(data, tool=t, port="SIM", port_factory=open_again, leases=lease.LocalLease(os.path.join(tmp, "run")),
                           post_check=answer, wire_time=wire, power_wait_s=60)
    return c, rec, sha1, sha2


def drive(c, kind, device_id, sha, confirm):
    """The visitor's part, for --check."""
    job = c.start(kind, device_id, sha, confirm)
    end = time.monotonic() + 120
    while c.busy() and time.monotonic() < end:
        j = c.current_job
        try:
            if j.user_action == "radio_off":
                c.radio_off(job)
            elif j.state == "WAIT_RESTART":
                c.restarted(job)
        except Exception:                                   # asked a moment too early or too late: ask again
            pass
        c.thread.join(0.02)
    return c.status()["job"]


def check(c, rec, sha1, sha2, fault):
    try:
        c._record(rec["device_id"])
        c.tool.serial_port("COM4")
        return "the real port was not refused"
    except RuntimeError:
        pass
    try:
        import serial                                       # noqa: F401
        return "a serial library is present"
    except ImportError:
        pass
    c.authorize(sha2, rec["device_id"], sha2[-8:])
    job = drive(c, "update", rec["device_id"], sha2, sha2[-8:])
    if fault:
        if job["state"] == "DONE" or not c.status()["needs_recovery"]:
            return "the interrupted write was taken for a good one: " + job["state"]
        job = drive(c, "recover", rec["device_id"], sha1, sha1[-8:])
        want = sha1
    else:
        want = sha2
    got = c.status()["device"]["current"]["sha256"]
    return None if job["state"] == "DONE" and got == want else f"{job['state']}, {job['error_code']}"


def window(c, seconds=None, shot=None):
    from PySide6.QtCore import Qt, QTimer
    from PySide6.QtWidgets import QApplication, QLabel, QScrollArea, QVBoxLayout, QWidget
    from m17link_updater.qtui import UpdatePanel
    app = QApplication.instance() or QApplication(sys.argv[:1])
    app.setLayoutDirection(Qt.RightToLeft)

    class Top(QWidget):
        pass
    top = Top()
    top.setWindowTitle("M17Link · הדגמה של עדכון קושחה · מכשיר מדומה")
    box = QVBoxLayout(top)
    banner = QLabel("<b>הדגמה.</b> המכשיר, הגרסאות והיציאה הטורית מדומים. שום מכשיר אמיתי לא מחובר, ואין בתוכנה הזו אפשרות לחבר אחד.<br>"
                    "סדר מומלץ: בוחרים את ‎SIM-2‎ בגרסת היעד, מאשרים אותה, לוחצים על עדכון ועונים על השאלות במסגרת הכתומה.")
    banner.setWordWrap(True)
    banner.setStyleSheet("background:#fff3cd;color:#3d2c00;border:2px solid #b38600;padding:10px;font-size:14px")
    box.addWidget(banner)
    panel = UpdatePanel(c)
    panel.port.setReadOnly(True)
    panel.port.setToolTip("יציאה מדומה")
    scroll = QScrollArea()
    scroll.setWidgetResizable(True)
    scroll.setWidget(panel)
    box.addWidget(scroll)
    top.resize(1040, 820)
    top.show()
    if seconds is not None:
        def end():
            if shot:
                top.grab().save(shot)
            app.quit()
        QTimer.singleShot(int(seconds * 1000), end)
    app.exec()
    return top


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--fault", action="store_true")
    ap.add_argument("--check", action="store_true")
    ap.add_argument("--result", help="with --check: also write the result into this file")
    ap.add_argument("--shot", help="with --check: a picture of the window")
    a = ap.parse_args(argv)
    tmp = tempfile.mkdtemp(prefix="m17link-updater-demo-")
    try:
        c, rec, sha1, sha2 = bench(tmp, a.fault, slow=not a.check)
        if not a.check:
            window(c)
            c.wait(130)
            return 0
        wrong = check(c, rec, sha1, sha2, a.fault)
        window(c, 1.0, a.shot)
        said = "OK" if wrong is None else "FAILED: " + wrong
        if a.result:
            with open(a.result, "w", encoding="utf-8") as f:
                f.write(said + "\n")
        if sys.stdout:
            print(said, flush=True)
        return 0 if wrong is None else 1
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


if __name__ == "__main__":
    sys.exit(main())
