# SPDX-License-Identifier: MIT
"""Studio half of tools/phase16_2/gallery.py: real offscreen-Qt grabs of Studio's start page. The services Studio
starts are the offline SIMULATION. Usage: QT_QPA_PLATFORM=offscreen python studio_shots.py OUT_DIR BASE_DIR"""
import json
import os
import sys
import time

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))
sys.path[:0] = [os.path.join(ROOT, "host", "sdk", "python"), os.path.join(ROOT, "studio")]
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6 import QtWidgets  # noqa: E402

out, base = sys.argv[1], sys.argv[2]
os.environ["M17LINK_STUDIO_DATA"] = base
app = QtWidgets.QApplication.instance() or QtWidgets.QApplication([])
from m17link_studio import app as A  # noqa: E402

shots = []


def pump(seconds: float) -> None:
    end = time.time() + seconds
    while time.time() < end:
        app.processEvents()
        time.sleep(0.05)


def grab(w, name, en, he):
    pump(0.6)
    w.grab().save(os.path.join(out, name))
    shots.append([name, en, he])
    print("shot", name, file=sys.stderr)


w = A.MainWindow("dark", services_dir=base)
w.resize(1440, 900)
w.show()
hub = w.hub
grab(w, "01-studio-home-stopped-en.png", "Studio start page: services stopped (dark theme)",
     "דף הבית של Studio: השירותים עצורים (ערכת נושא כהה)")
hub.start_simulation()
end = time.time() + 120
while time.time() < end:
    pump(1)
    snap = hub.manager.poll_all()
    if all(s["state"] in ("running", "connected") for s in snap.values()):
        break
pump(3)
grab(w, "02-studio-home-simulation-en.png",
     "Studio start page: the integrated SIMULATION running (states from real health checks)",
     "דף הבית של Studio: ההדמיה המשולבת פועלת (המצבים מבדיקות בריאות אמיתיות)")
hub.check_components()
grab(w, "03-studio-diagnostics-en.png", "Studio diagnostics: component check", "אבחון ב-Studio: בדיקת רכיבים")
w.toggle_language()
grab(w, "04-studio-home-simulation-he.png", "Studio start page in Hebrew (right to left)",
     "דף הבית של Studio בעברית (מימין לשמאל)")
w.toggle_language()
w.toggle_theme() if hasattr(w, "toggle_theme") else None
grab(w, "05-studio-home-light-en.png", "Studio start page, light theme", "דף הבית של Studio, ערכת נושא בהירה")
print(json.dumps({"shots": shots, "urls": {k: s["url"] for k, s in hub.manager.snapshot().items()}}))
hub.shutdown()
w.close()
