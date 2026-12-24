# SPDX-License-Identifier: MIT
"""python -m s5lab [--check] [--no-browser] [--port N]"""
import argparse
import sys
import webbrowser

from . import build, codecs, home, server

a = argparse.ArgumentParser(prog="s5lab", description=__doc__)
a.add_argument("--check", action="store_true", help="build and self-test the codecs, then exit (1 when one is unavailable)")
a.add_argument("--no-browser", action="store_true")
a.add_argument("--port", type=int, default=8757)
a = a.parse_args()
sys.stdout.reconfigure(encoding="utf-8", errors="replace", line_buffering=True)
print("M17Link Audio Lab. Preparing the codecs (the first run downloads and compiles them, about a minute or two)...")
codecs.build_errors.update(build.ensure())
rows = codecs.status()
for r in rows:
    print(f"  {r['name']:13} {r['state']:12} {'bit-exact with the reference' if r['verified'] else r['reason']}")
print(f"Data folder: {home()}")
if a.check:
    sys.exit(any(r["state"] == "unavailable" for r in rows))
srv, _ = server.serve(a.port)
url = f"http://127.0.0.1:{srv.server_address[1]}/"
print(f"\nOpen in the browser: {url}\nKeep this window open. Close it, or press Ctrl+C, to stop.")
if not a.no_browser:
    webbrowser.open(url)
try:
    srv.serve_forever()
except KeyboardInterrupt:
    pass
