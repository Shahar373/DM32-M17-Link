# SPDX-License-Identifier: MIT
"""M17Link applications: one launcher for Windows (and Linux/macOS) operators.

    python tools/apps/m17link_apps.py verify            what is installed, what is missing (no changes)
    python tools/apps/m17link_apps.py install           isolated virtual environment, no administrator rights
    python tools/apps/m17link_apps.py studio            M17Link Studio (the start page manages the services)
    python tools/apps/m17link_apps.py radio-manager     the Hebrew radio manager and CPS (FP3.1; --demo = simulated)
    python tools/apps/m17link_apps.py update            the firmware updater window (optional: the updater/ folder)
    python tools/apps/m17link_apps.py simulation        Studio with the integrated offline simulation started
    python tools/apps/m17link_apps.py simulation --headless --check     start, check, stop (no window; CI)
    python tools/apps/m17link_apps.py map               the Station Map (real receivers only) in the browser
    python tools/apps/m17link_apps.py home              the Home Station (needs its configuration file)
    python tools/apps/m17link_apps.py diagnostics       verify + service states, written to a text file
    python tools/apps/m17link_apps.py test              the application test suites (one pytest process each)
    python tools/apps/m17link_apps.py data | logs       open the data / log folder
    python tools/apps/m17link_apps.py support-report    ZIP for a bug report (tokens removed, no databases)

Phase 16.2F. Nothing here opens a serial port, talks to an SDR or a radio, transmits, or reaches the internet
(except `install`, which runs pip, and only when no local "wheels" folder is given). Every service listens on
127.0.0.1. The Windows .bat files in windows/ call this script.
"""
from __future__ import annotations

import argparse
import json
import os
import platform
import shutil
import struct
import subprocess
import sys
import time

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))
APP_PATHS = ["gateway", "home_station", "sdr", "station_map", os.path.join("host", "sdk", "python"), "studio", "updater"]
for _p in reversed(APP_PATHS):
    _full = os.path.join(ROOT, _p)
    if _full not in sys.path:
        sys.path.insert(0, _full)

REQUIREMENTS = ["gateway/requirements.txt", "station_map/requirements.txt", "home_station/requirements.txt",
                "sdr/requirements.txt"]
STUDIO_PACKAGES = ["PySide6"]
UPDATER_PACKAGES = ["pyserial>=3.5"]                  # beside PySide6; the updater itself runs from the folder
UPDATER_TOOL_COMMIT = "a8941a69a2bf0f6846bae4a0739b6e55ff9772f4"      # RadioFoundry, updater/m17link_updater/tool_pin.json
RUNTIME_MODULES = ["fastapi", "uvicorn", "websockets"]
NEEDS_VENV = {"studio", "update", "radio-manager", "simulation", "map", "home", "diagnostics", "test", "support-report"}
OK, WARN, FAIL = "OK", "WARN", "FAIL"


def data_root() -> str:
    """%LOCALAPPDATA%\\M17Link (Windows) or ~/.local/share/m17link; M17LINK_DATA overrides."""
    env = os.environ.get("M17LINK_DATA")
    if env:
        return env
    if sys.platform.startswith("win"):
        return os.path.join(os.environ.get("LOCALAPPDATA") or os.path.join(os.path.expanduser("~"), "AppData",
                                                                           "Local"), "M17Link")
    return os.path.join(os.environ.get("XDG_DATA_HOME") or os.path.join(os.path.expanduser("~"), ".local",
                                                                        "share"), "m17link")


def studio_dir() -> str:
    return os.environ.get("M17LINK_STUDIO_DATA") or os.path.join(data_root(), "Studio")


def venv_dir() -> str:
    return os.environ.get("M17LINK_VENV") or os.path.join(data_root(), "venv-apps")


def venv_python(v: str | None = None) -> str:
    v = v or venv_dir()
    return os.path.join(v, "Scripts", "python.exe") if sys.platform.startswith("win") else os.path.join(v, "bin",
                                                                                                       "python")


def in_venv(v: str | None = None) -> bool:
    try:
        return os.path.samefile(sys.prefix, v or venv_dir())
    except OSError:
        return False


def child_env() -> dict:
    env = dict(os.environ)
    env["PYTHONPATH"] = os.pathsep.join([os.path.join(ROOT, p) for p in APP_PATHS] +
                                        ([env["PYTHONPATH"]] if env.get("PYTHONPATH") else []))
    env["PYTHONUTF8"] = "1"
    env["PYTHONIOENCODING"] = "utf-8"
    env.setdefault("M17LINK_STUDIO_DATA", studio_dir())
    return env


def importable(mod: str) -> bool:
    import importlib.util
    try:
        return importlib.util.find_spec(mod) is not None
    except (ImportError, ValueError):
        return False


def open_path(path: str) -> bool:
    os.makedirs(path, exist_ok=True)
    try:
        if sys.platform.startswith("win"):
            os.startfile(path)  # type: ignore[attr-defined]
            return True
        opener = shutil.which("xdg-open") or shutil.which("open")
        if opener:
            subprocess.Popen([opener, path], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
            return True
    except OSError:
        pass
    return False


# ---- verify ----------------------------------------------------------------------------------------------------
def checks(*, ports: bool = True) -> list[dict]:
    out: list[dict] = []

    def add(name, level, detail=""):
        out.append({"check": name, "level": level, "detail": detail})

    v = sys.version_info
    bits = struct.calcsize("P") * 8
    add("Python version", OK if v[:2] >= (3, 12) else WARN if v[:2] >= (3, 11) else FAIL,
        f"{platform.python_version()} ({'3.12 x64 is the tested version' if v[:2] != (3, 12) else 'tested'})")
    add("64-bit Python", OK if bits == 64 else FAIL, f"{bits}-bit, {platform.machine()}")
    add("Operating system", OK, platform.platform())
    add("Repository folder", OK if os.path.isdir(os.path.join(ROOT, "studio", "m17link_studio")) else FAIL, ROOT)
    try:
        ROOT.encode("ascii")
        add("Folder name", OK, "ASCII")
    except UnicodeEncodeError:
        add("Folder name", OK, "non-ASCII characters (supported; UTF-8 mode is on)")
    d = data_root()
    try:
        os.makedirs(d, exist_ok=True)
        probe = os.path.join(d, ".write-test")
        with open(probe, "w", encoding="utf-8") as f:
            f.write("ok")
        os.remove(probe)
        add("Data folder writable", OK, d)
    except OSError as e:
        add("Data folder writable", FAIL, f"{d}: {e}")
    vp = venv_python()
    if in_venv():
        add("Virtual environment", OK, f"running in {venv_dir()}")
    elif os.path.isfile(vp):
        add("Virtual environment", OK, venv_dir())
    else:
        add("Virtual environment", WARN, f"not created yet: run INSTALL ({venv_dir()})")
    py_for_mods = sys.executable if in_venv() or not os.path.isfile(vp) else vp
    mods = RUNTIME_MODULES + ["PySide6"]
    probe_code = ("import importlib.util,json,sys;print(json.dumps({m: importlib.util.find_spec(m) is not None "
                  "for m in sys.argv[1:]}))")
    try:
        r = subprocess.run([py_for_mods, "-c", probe_code, *mods], capture_output=True, text=True, timeout=60)
        found = json.loads(r.stdout or "{}")
    except (OSError, ValueError, subprocess.SubprocessError):
        found = {}
    missing = [m for m in RUNTIME_MODULES if not found.get(m)]
    add("Service packages (FastAPI, uvicorn, websockets)", OK if not missing else FAIL,
        "installed" if not missing else "missing: " + ", ".join(missing) + " (run INSTALL)")
    add("Studio (PySide6)", OK if found.get("PySide6") else WARN,
        "installed" if found.get("PySide6") else "missing: the services still run (run INSTALL)")
    try:
        from m17link import core  # noqa: F401
        add("Native M17 library", OK, getattr(core.lib, "_name", "") or "loaded")
    except Exception as e:  # noqa: BLE001 - reported, never fatal here
        add("Native M17 library", WARN, f"not found ({e}); the Gateway's voice/data paths need it")
    if ports:
        import socket
        for name, port in (("Station Map", 8417), ("Home Station", 8020), ("Gateway", 8017)):
            with socket.socket() as s:
                s.settimeout(0.3)
                busy = s.connect_ex(("127.0.0.1", port)) == 0
            add(f"Port {port} ({name})", OK if not busy else WARN,
                "free" if not busy else "in use: Studio checks whether it is ours; the simulation picks another port")
    add("Receive-only defaults", OK, "nothing here transmits; services listen on 127.0.0.1 only")
    return out


def print_checks(items: list[dict]) -> int:
    for c in items:
        print(f"[{c['level']:4}] {c['check']}: {c['detail']}")
    worst = FAIL if any(c["level"] == FAIL for c in items) else WARN if any(c["level"] == WARN for c in items) else OK
    print(f"RESULT: {worst}")
    return 1 if worst == FAIL else 0


def cmd_verify(a) -> int:
    items = checks(ports=not a.no_ports)
    if a.json:
        print(json.dumps(items, indent=1))
        return 1 if any(c["level"] == FAIL for c in items) else 0
    return print_checks(items)


# ---- install ---------------------------------------------------------------------------------------------------
def cmd_install(a) -> int:
    v = venv_dir()
    if sys.version_info[:2] < (3, 11) or struct.calcsize("P") * 8 != 64:
        print("Python 3.12 64-bit is needed (3.11 works too). Install it from python.org; no administrator "
              "rights are needed (\"Install for me only\").")
        return 1
    steps: list[list[str]] = []
    if not os.path.isfile(venv_python(v)):
        steps.append([sys.executable, "-m", "venv", v])
    pip = [venv_python(v), "-m", "pip", "install", "--disable-pip-version-check"]
    reqs: list[str] = []
    for r in REQUIREMENTS:
        reqs += ["-r", os.path.join(ROOT, r)]
    wheels = a.wheels or (os.path.join(ROOT, "wheels") if os.path.isdir(os.path.join(ROOT, "wheels")) else None)
    src = ["--no-index", "--find-links", wheels] if wheels else []
    steps.append(pip + src + reqs)
    if not a.no_studio:
        steps.append(pip + src + STUDIO_PACKAGES)
    if has_updater():
        steps.append(pip + src + UPDATER_PACKAGES)
    for s in steps:
        print("+ " + " ".join(f'"{x}"' if " " in x else x for x in s))
        if a.dry_run:
            continue
        r = subprocess.run(s)
        if r.returncode != 0:
            print("Installation failed. Nothing outside", v, "was changed.")
            return r.returncode or 1
    if a.dry_run:
        return 0
    print(f"Installed into {v} (only this folder; no administrator rights, nothing system-wide).")
    return subprocess.run([venv_python(v), os.path.abspath(__file__), "verify"], env=child_env()).returncode


# ---- run things -----------------------------------------------------------------------------------------------
def _settings() -> dict:
    try:
        with open(os.path.join(studio_dir(), "studio-settings.json"), encoding="utf-8") as f:
            d = json.load(f)
        return d if isinstance(d, dict) else {}
    except (OSError, ValueError):
        return {}


def cmd_studio(a, extra: list[str] | None = None) -> int:
    if not importable("PySide6"):
        print("PySide6 is not installed: run INSTALL (or use SIMULATION with --headless).")
        return 2
    args = [sys.executable, "-m", "m17link_studio"] + (["--language", a.language] if a.language else []) + \
        (extra or [])
    return subprocess.run(args, env=child_env()).returncode


def cmd_radio_manager(a) -> int:
    """FP3.1 Studio. It lists serial ports and never opens one; it keeps its data beside the other applications'."""
    missing = [m for m in ("fastapi", "uvicorn") if not importable(m)]
    if missing:
        print(f"not installed: {', '.join(missing)} (run INSTALL)")
        return 2
    args = [sys.executable, "-m", "m17link_studio.manager", "--window", a.window]
    args += (["--demo"] if a.demo else []) + (["--check"] if a.check else []) + (["--data", a.data] if a.data else [])
    return subprocess.run(args, env=child_env()).returncode


def has_updater() -> bool:
    return os.path.isfile(os.path.join(ROOT, "updater", "m17link_updater", "__main__.py"))


def cmd_update(a) -> int:
    """The firmware updater (optional part). This only opens its window: it identifies the radio, asks for approval
    and checks the flashing tool itself. Nothing is downloaded here."""
    if not has_updater():
        print("The firmware updater is not part of this copy (no updater folder).")
        return 2
    missing = [m for m in ("PySide6", "serial") if not importable(m)]
    if missing:
        print(f"not installed: {', '.join(missing)} (run INSTALL)")
        return 2
    env = child_env()
    if not env.get("M17LINK_RF_TOOL"):
        print(f"M17LINK_RF_TOOL is not set: the updater needs a RadioFoundry checkout at commit {UPDATER_TOOL_COMMIT[:8]}"
              " and will say so.")
    return subprocess.run([sys.executable, "-m", "m17link_updater", "gui"], env=env).returncode


def _manager(mode: str, language: str = "en"):
    from m17link_studio import services as SV
    return SV, SV.ServiceManager(studio_dir(), mode=mode, language=language, settings=_settings())


def _wait_forever(stop_check) -> None:
    try:
        while not stop_check():
            time.sleep(1)
    except KeyboardInterrupt:
        print("\nStopping ...")


def cmd_simulation(a) -> int:
    if not a.headless:
        return cmd_studio(a, ["--simulation", "--open-map"])
    SV, m = _manager("simulation", a.language or "en")
    print("Integrated offline SIMULATION: simulated receivers, radios and positions; nothing is transmitted.")
    try:
        m.start_simulation()
        ok = m.wait_until(list(SV.START_ORDER), timeout=a.timeout)
        for k, st in m.poll_all().items():
            print(f"  {st['name']:13} {st['state']:24} {st['url']}  {st['detail']}")
        if not ok:
            print("RESULT: FAIL (a service did not become healthy; see LOGS)")
            return 1
        print("RESULT: PASS")
        if a.check:
            return 0
        if not a.no_browser:
            m.services["map"].open_page()
        print("Press Ctrl+C to stop the simulation.")
        _wait_forever(lambda: False)
        return 0
    finally:
        m.shutdown()


def _run_one(key: str, a) -> int:
    SV, m = _manager("real", a.language or "en")
    s = m.services[key]
    st = s.start()
    if st.state in (SV.CONFIG_REQUIRED, SV.UNAVAILABLE, SV.ERROR):
        print(f"{st.name}: {st.state}: {st.detail}")
        if st.state == SV.CONFIG_REQUIRED:
            print("Set the configuration file in Studio (Home -> Addresses), or run SIMULATION for the offline demo.")
        return 1
    try:
        ok = m.wait_until([key], timeout=a.timeout)
        st = s.poll()
        print(f"{st.name}: {st.state} {st.url} {st.detail}")
        if not ok:
            return 1
        if a.check:
            return 0
        if not a.no_browser:
            s.open_page()
        if st.owned:
            print("Press Ctrl+C to stop it.")
            _wait_forever(lambda: s.poll().state not in SV.HEALTHY)
        return 0
    finally:
        m.shutdown()


def cmd_map(a) -> int:
    return _run_one("map", a)


def cmd_home(a) -> int:
    return _run_one("home", a)


def cmd_diagnostics(a) -> int:
    items = checks()
    lines = [f"M17Link diagnostics {time.strftime('%Y-%m-%d %H:%M:%S')}", f"root: {ROOT}",
             f"data: {data_root()}", f"venv: {venv_dir()}", ""]
    lines += [f"[{c['level']:4}] {c['check']}: {c['detail']}" for c in items]
    try:
        SV, m = _manager("real")
        lines.append("")
        for k, st in m.poll_all().items():
            lines.append(f"service {st['name']}: {st['state']} {st['url']} {st['detail']}")
    except Exception as e:  # noqa: BLE001
        lines.append(f"service states not available: {e}")
    text = "\n".join(lines) + "\n"
    out = a.output or os.path.join(data_root(), "diagnostics", time.strftime("diagnostics-%Y%m%d-%H%M%S.txt"))
    os.makedirs(os.path.dirname(out), exist_ok=True)
    with open(out, "w", encoding="utf-8") as f:
        f.write(text)
    print(text + f"\nWritten to {out}")
    return 1 if any(c["level"] == FAIL for c in items) else 0


SUITES = ["tests/station_map", "tests/home_station", "tests/gateway", "tests/system",
          "tests/sdk/test_devlock.py tests/sdk/test_devlock_portable.py"]


def cmd_test(a) -> int:
    if not importable("pytest"):
        print("pytest is not installed in this environment: pip install pytest httpx")
        return 2
    suites = a.suite or SUITES
    worst = 0
    for s in suites:
        print(f"== {s}")
        r = subprocess.run([sys.executable, "-m", "pytest", "-q", "-p", "no:cacheprovider", *s.split()], cwd=ROOT,
                           env=child_env())
        worst = worst or r.returncode
    print("RESULT:", "PASS" if worst == 0 else "FAIL")
    return worst


def cmd_data(a) -> int:
    p = data_root()
    print(p)
    return 0 if a.print_only or open_path(p) else 1


def cmd_logs(a) -> int:
    p = os.path.join(studio_dir(), "logs")
    print(p)
    return 0 if a.print_only or open_path(p) else 1


def cmd_support(a) -> int:
    _, m = _manager("real")
    m.poll_all()
    path = m.support_report(a.output)
    print(f"Support report: {path}\n(contains versions, service states and the last log lines with tokens removed; "
          "no databases, no configuration files)")
    return 0


def maybe_reexec(cmd: str) -> int | None:
    """Commands that run the applications use the isolated environment when it exists."""
    if cmd not in NEEDS_VENV or in_venv() or os.environ.get("M17LINK_NO_VENV") == "1":
        return None
    vp = venv_python()
    if not os.path.isfile(vp):
        return None
    return subprocess.run([vp, os.path.abspath(__file__), *sys.argv[1:]], env=child_env()).returncode


def main(argv: list[str] | None = None) -> int:
    for stream in (sys.stdout, sys.stderr):
        try:
            stream.reconfigure(encoding="utf-8", errors="replace")  # type: ignore[attr-defined]
        except (AttributeError, ValueError):
            pass
    ap = argparse.ArgumentParser(prog="m17link_apps", description=__doc__.split("\n\n")[0])
    sub = ap.add_subparsers(dest="cmd", required=True)
    p = sub.add_parser("verify")
    p.add_argument("--json", action="store_true")
    p.add_argument("--no-ports", action="store_true")
    p.set_defaults(fn=cmd_verify)
    p = sub.add_parser("install")
    p.add_argument("--wheels", help="install offline from this folder (made with pip download)")
    p.add_argument("--no-studio", action="store_true", help="skip PySide6 (services only)")
    p.add_argument("--dry-run", action="store_true")
    p.set_defaults(fn=cmd_install)
    for name, fn in (("studio", cmd_studio), ("simulation", cmd_simulation), ("map", cmd_map), ("home", cmd_home)):
        p = sub.add_parser(name)
        p.add_argument("--language", choices=["en", "he"])
        if name != "studio":
            p.add_argument("--check", action="store_true", help="start, check health, stop")
            p.add_argument("--no-browser", action="store_true")
            p.add_argument("--timeout", type=float, default=90.0)
        if name == "simulation":
            p.add_argument("--headless", action="store_true", help="no Studio window")
        p.set_defaults(fn=fn)
    sub.add_parser("update").set_defaults(fn=cmd_update)
    p = sub.add_parser("radio-manager")
    p.add_argument("--demo", action="store_true", help="simulated radios, separate data folder")
    p.add_argument("--check", action="store_true", help="start, check health, stop")
    p.add_argument("--data", help="data folder")
    p.add_argument("--window", choices=["auto", "browser", "none"], default="auto")
    p.set_defaults(fn=cmd_radio_manager)
    p = sub.add_parser("diagnostics")
    p.add_argument("--output")
    p.set_defaults(fn=cmd_diagnostics)
    p = sub.add_parser("test")
    p.add_argument("suite", nargs="*")
    p.set_defaults(fn=cmd_test)
    for name, fn in (("data", cmd_data), ("logs", cmd_logs)):
        p = sub.add_parser(name)
        p.add_argument("--print-only", action="store_true")
        p.set_defaults(fn=fn)
    p = sub.add_parser("support-report")
    p.add_argument("--output")
    p.set_defaults(fn=cmd_support)
    a = ap.parse_args(argv)
    if argv is None:
        rc = maybe_reexec(a.cmd)
        if rc is not None:
            return rc
    return a.fn(a)


if __name__ == "__main__":
    raise SystemExit(main())
