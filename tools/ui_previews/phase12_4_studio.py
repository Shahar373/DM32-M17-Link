# SPDX-License-Identifier: MIT
# Copyright (c) 2026 The DM32-M17-Link Authors
"""Phase 12.4 screenshots of the running Studio "SDR monitor (RX)" tab (offscreen Qt), fed SYNTHETIC IQ from the
decoder dataset. These are grabs of the real widget, not mockups; the IQ is synthetic, not a physical capture.
No hardware, no RF, no Telegram.

  python tools/ui_previews/phase12_4_studio.py OUT_DIR [PREFIX]
"""
import os
import pathlib
import sys
import tempfile
import time

ROOT = pathlib.Path(__file__).resolve().parents[2]
sys.path[:0] = [str(ROOT / "host/sdk/python"), str(ROOT / "studio"), str(ROOT / "sdr")]
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6 import QtWidgets  # noqa: E402

CASES = ["experiment_two_msgs_SYNTHETIC", "lost_lsf_not_attributed"]


def main() -> int:
    out = pathlib.Path(sys.argv[1])
    prefix = sys.argv[2] if len(sys.argv) > 2 else "after"
    out.mkdir(parents=True, exist_ok=True)
    app = QtWidgets.QApplication.instance() or QtWidgets.QApplication([])
    from m17link_sdr import config, dataset
    from m17link_studio.app import DARK, LIGHT
    from m17link_studio.sdr_monitor_view import SdrMonitorView
    tmp = pathlib.Path(tempfile.mkdtemp(prefix="m17shots-"))
    config.Config.log_dir = lambda self: tmp / "sessions"          # never the operator's folder
    ds = dataset.make(tmp / "ds", only=CASES)
    made = []
    for case in CASES:
        for tname, theme in (("dark", DARK), ("light", LIGHT)):
            v = SdrMonitorView(theme)
            v.resize(1300, 820)
            v.show()
            cfg = config.Config()
            cfg.receiver.source = "file"
            cfg.receiver.file = str(ds / f"{case}.sigmf-meta")
            cfg.receiver.channel_hz = 433_475_000.0
            cfg.telegram.enabled = False
            v.start(cfg, realtime=False, label="SYNTHETIC")
            end = time.monotonic() + 60
            while time.monotonic() < end and v.status.text() != "SOURCE ENDED":
                app.processEvents()
                time.sleep(0.01)
            v.refresh()
            app.processEvents()
            p = out / f"{prefix}_sdr_monitor_{case}_{tname}.png"
            v.grab().save(str(p))
            made.append(p.name)
            v.shutdown()
            v.close()
    print("\n".join(made))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
