# SPDX-License-Identifier: MIT
"""Start M17Link Studio: `python -m m17link_studio.manager [--demo]`.

The window is, in this order: a Qt WebEngine window when PySide6 has one; Microsoft Edge (or Chrome) in app
mode with its own profile; the default browser. In the last case the program stops when the page is closed
for a few minutes or its "exit" button is pressed."""
from __future__ import annotations

import argparse
import json
import os
import pathlib
import secrets
import shutil
import socket
import subprocess
import sys
import threading
import time
import webbrowser

IDLE_EXIT_S = 180.0


def data_root() -> str:
    env = os.environ.get("M17LINK_DATA")
    if env:
        return env
    if sys.platform.startswith("win"):
        base = os.environ.get("LOCALAPPDATA") or os.path.join(os.path.expanduser("~"), "AppData", "Local")
        return os.path.join(base, "M17Link")
    return os.path.join(os.environ.get("XDG_DATA_HOME") or os.path.expanduser("~/.local/share"), "m17link")


def web_dir() -> str:
    """Packaged: beside the program. From a checkout: build/studio-web."""
    packaged = getattr(sys, "_MEIPASS", None)
    if packaged:
        return os.path.join(packaged, "studio-web")
    root = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "..", ".."))
    return os.path.join(root, "build", "studio-web")


def find_app_browser() -> str | None:
    if sys.platform.startswith("win"):
        for env in ("PROGRAMFILES(X86)", "PROGRAMFILES", "LOCALAPPDATA"):
            for exe in (r"Microsoft\Edge\Application\msedge.exe", r"Google\Chrome\Application\chrome.exe"):
                p = os.path.join(os.environ.get(env, ""), exe)
                if os.environ.get(env) and os.path.isfile(p):
                    return p
        return None
    return shutil.which("microsoft-edge") or shutil.which("google-chrome") or shutil.which("chromium")


def open_qt(url: str) -> bool:
    try:
        from PySide6 import QtCore, QtWidgets
        from PySide6.QtWebEngineWidgets import QWebEngineView
    except ImportError:
        return False
    app = QtWidgets.QApplication.instance() or QtWidgets.QApplication(sys.argv[:1])
    view = QWebEngineView()
    view.setWindowTitle("M17Link Studio")
    view.setLayoutDirection(QtCore.Qt.RightToLeft)

    def save(download):
        path, _ = QtWidgets.QFileDialog.getSaveFileName(view, "שמירת קובץ", download.downloadFileName())
        if path:
            download.setDownloadDirectory(os.path.dirname(path))
            download.setDownloadFileName(os.path.basename(path))
            download.accept()

    view.page().profile().downloadRequested.connect(save)
    view.load(QtCore.QUrl(url))
    view.resize(1280, 820)
    view.show()
    app.exec()
    return True


def running_marker() -> None:
    """A named mutex the installer and uninstaller look for (AppMutex), so they do not work over a running program.
    Windows frees it when the process ends."""
    if sys.platform.startswith("win"):
        import ctypes
        ctypes.windll.kernel32.CreateMutexW(None, False, "M17LinkStudio")


def open_app_window(browser: str, url: str, profile: str) -> subprocess.Popen | None:
    """Edge or Chrome as a plain window, or None when it cannot be started (the default browser is used then)."""
    try:
        return subprocess.Popen([browser, f"--app={url}", "--no-first-run", f"--user-data-dir={profile}"])
    except OSError:
        return None


def handoff(data: str, url: str) -> str:
    """A file only this user can read, which sends the browser on to `url`. A command line is visible to other
    users of the computer, and the address holds the token."""
    path = os.path.join(data, "open.html")
    fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(fd, "w", encoding="utf-8") as f:
        f.write('<!doctype html><meta charset="utf-8"><title>M17Link Studio</title>'
                f"<script>location.replace({json.dumps(url)})</script>")
    return pathlib.Path(path).resolve().as_uri()


def free_port() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(prog="M17Link Studio")
    ap.add_argument("--demo", action="store_true", help="simulated radios (SYNTHETIC), separate data folder")
    ap.add_argument("--data", help="data folder")
    ap.add_argument("--port", type=int, default=0)
    ap.add_argument("--window", choices=("auto", "browser", "none"), default="auto")
    ap.add_argument("--check", action="store_true", help="start, fetch the first page and the status, stop")
    a = ap.parse_args(argv)

    import uvicorn
    from m17link import devlock

    from .server import create_app

    data = a.data or os.path.join(data_root(), "StudioDemo" if a.demo else "Studio")
    os.makedirs(data, exist_ok=True)
    instance = os.path.join(data, "instance.json")
    lock = devlock.DeviceLock(data, "studio", "studio")
    try:
        lock.acquire()
    except devlock.DeviceBusy:
        try:
            with open(instance, encoding="utf-8") as f:
                webbrowser.open(handoff(data, json.load(f)["url"]))     # already running: show it
            return 0
        except (OSError, ValueError, KeyError):
            return 1
    web = web_dir()
    if not os.path.isfile(os.path.join(web, "index.html")):
        print(f"the screens were not built: {web}", file=sys.stderr)
        lock.release()
        return 2
    port, token = a.port or free_port(), secrets.token_urlsafe(32)
    stop = threading.Event()
    app = create_app(data, token=token, web_dir=web, simulated=a.demo, on_quit=stop.set)
    server = uvicorn.Server(uvicorn.Config(app, host="127.0.0.1", port=port, log_config=None))
    thread = threading.Thread(target=server.run, daemon=True)
    thread.start()
    try:
        deadline = time.monotonic() + 20
        while not server.started:
            if not thread.is_alive() or time.monotonic() > deadline:
                print("the local service did not start", file=sys.stderr)
                return 3
            time.sleep(0.05)
        base = f"http://127.0.0.1:{port}"
        url = f"{base}/#t={token}"
        if a.check:
            return check(base, token, demo=a.demo)
        running_marker()
        fd = os.open(instance, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)   # holds the token
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            json.dump({"url": url}, f)
        if a.window == "none":
            print(url, flush=True)
            stop.wait()
        elif a.window == "auto" and open_qt(url):
            pass
        else:
            browser = find_app_browser() if a.window == "auto" else None
            proc = open_app_window(browser, handoff(data, url), os.path.join(data, "window-profile")) if browser else None
            if proc:
                while proc.poll() is None and not stop.wait(0.5):
                    pass
                if proc.poll() is None:                    # "exit" was pressed: do not leave the window behind
                    proc.terminate()
            else:
                webbrowser.open(handoff(data, url))
                while not stop.wait(5):
                    seen = app.state.last_seen
                    if seen is not None and time.monotonic() - seen > IDLE_EXIT_S:
                        break
        return 0
    except KeyboardInterrupt:
        return 0
    finally:
        server.should_exit = True
        thread.join(5)
        for leftover in (instance, os.path.join(data, "open.html")):
            try:
                os.remove(leftover)
            except OSError:
                pass
        lock.release()


def check(base: str, token: str, *, demo: bool = False) -> int:
    import urllib.request
    with urllib.request.urlopen(base + "/", timeout=10) as r:
        page = r.read().decode("utf-8")
    req = urllib.request.Request(base + "/api/v1/cps/targets", headers={"X-M17-Token": token})
    with urllib.request.urlopen(req, timeout=10) as r:
        targets = json.load(r)
    ok = 'dir="rtl"' in page and [t["id"] for t in targets] == ["a", "b"]
    if ok and demo:                               # a whole read of synthetic memory, saved and verified
        url = base + "/api/v1/cps/targets/a/codeplug"
        post = urllib.request.Request(url + "/read", data=b"", method="POST", headers={"X-M17-Token": token,
                                                                                     "Content-Length": "0"})
        urllib.request.urlopen(post, timeout=10).close()
        deadline = time.monotonic() + 30
        state = "running"
        while state == "running" and time.monotonic() < deadline:
            time.sleep(0.2)
            with urllib.request.urlopen(urllib.request.Request(url, headers={"X-M17-Token": token}), timeout=10) as r:
                status = json.load(r)
            state = status["job"]["state"]
        ok = state == "done" and bool(status["snapshots"]) and status["snapshots"][0]["ok"]
    print("OK" if ok else "FAILED", flush=True)
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
