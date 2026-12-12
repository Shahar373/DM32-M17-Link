#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
"""Screenshots of every M17Link Studio tab with SYNTHETIC / SIMULATION content (offscreen Qt).

  studio_gallery.py OUT_DIR [--capture FILE.sigmf-meta]
"""
import os
import pathlib
import sys
import tempfile
import time

ROOT = pathlib.Path(__file__).resolve().parents[2]
sys.path[:0] = [str(ROOT / "host/sdk/python"), str(ROOT / "studio")]
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
from PySide6 import QtWidgets  # noqa: E402

from m17link_studio import app as A  # noqa: E402
from m17link_studio import engine as E  # noqa: E402


def main(argv=None) -> int:
    argv = argv or sys.argv[1:]
    out = pathlib.Path(argv[0])
    cap = argv[argv.index("--capture") + 1] if "--capture" in argv else \
        str(ROOT / "captures/synthetic/m17_packet_sms_240k.sigmf-meta")
    out.mkdir(parents=True, exist_ok=True)
    qapp = QtWidgets.QApplication.instance() or QtWidgets.QApplication([])
    A.apply_theme(qapp, A.DARK)
    w = A.MainWindow()
    w.resize(1280, 820)
    w.show()
    w.engine.start(E.DemoSource(realtime=False, bursts=4))
    t0 = time.time()
    while (w.engine.running or w.engine.events) and time.time() - t0 < 30:
        qapp.processEvents()
        w.tick()
        time.sleep(0.01)
    for _ in range(30):                     # a few waterfall lines
        w.engine.start(E.DemoSource(realtime=False, bursts=1, seed=_))
        while w.engine.running:
            time.sleep(0.01)
        w.tick()
    w.packet_table.selectRow(0)
    w.research.run(cap)
    w.research.txt.selectRow(0)
    w.comm.text.setText("shalom 73 de N0CALL")
    w.comm.send_text()
    f = pathlib.Path(tempfile.mkdtemp()) / "logbook.adi"
    f.write_bytes(os.urandom(6000))
    w.comm.send_file(str(f))
    t0 = time.time()
    while time.time() - t0 < 10 and (not all(m.done for m in w.comm.out) or w.comm.history.rowCount() < 3):
        qapp.processEvents()
        w.tick()
        time.sleep(0.05)
    w.net.read_sim()
    w.net.run_ip_sim()
    w.cps.validate()
    for i in range(w.tabs.count()):
        w.tabs.setCurrentIndex(i)
        qapp.processEvents()
        name = w.tabs.tabText(i).replace(" ", "_").lower()
        w.grab().save(str(out / f"studio_{i}_{name}.png"))
    w.close()
    print(f"{w.tabs.count()} screenshots in {out}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
