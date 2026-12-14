# SPDX-License-Identifier: MIT
"""Hardware discovery, READ ONLY (docs/home-station/HARDWARE_SUPPORT.md).

It reads /sys/bus/usb/devices, /dev, /proc and the library search path, and imports Python modules. It never opens a
receiver, never writes to a device, never loads or changes firmware, and never starts a service. Checks:

  usb          SDRplay RSPs (vendor 1df7), ADALM-Pluto (0456:b673), USB-serial adapters (a DM32 cable)
  libraries    libsdrplay_api.so.3 (proprietary, installed by the operator from sdrplay.com, never shipped here),
               libSoapySDR, SoapySDRPlay3 / SoapyPlutoSDR modules, libiio, libusb, libm17link (our decoder core)
  backends     the sdrplay service (systemd), SDRconnect / SDRconnect_headless processes, SoapySDR Python bindings
  permissions  read/write access to the USB device nodes and serial ports for the user running the check
  ownership    m17link lock files (receiver worker, gateway) and processes holding a serial port open
  python       interpreter version and the modules each profile needs

Every finding has a level (ok / info / warning / problem) and, where possible, the fix.
"""
from __future__ import annotations

import ctypes.util
import glob
import importlib.util
import os
import platform
import shutil
import subprocess
import sys

from . import locks

SDRPLAY = {"2500": "RSP1", "3000": "RSP1A", "3010": "RSP2/RSP2pro", "3020": "RSPduo", "3030": "RSPdx",
           "3050": "RSP1B", "3060": "RSPdxR2"}
PLUTO = {("0456", "b673"): "ADALM-Pluto", ("0456", "b674"): "ADALM-Pluto (DFU mode: firmware update mode)",
         ("2fa2", "5a02"): "ADALM-Pluto (alternate id)"}
SERIAL = {("1a86", "7523"): "CH340 USB-serial", ("1a86", "55d4"): "CH9102 USB-serial",
          ("10c4", "ea60"): "CP210x USB-serial", ("0403", "6001"): "FTDI USB-serial",
          ("0403", "6015"): "FTDI USB-serial", ("067b", "2303"): "PL2303 USB-serial"}


class Report:
    def __init__(self):
        self.items: list[dict] = []
        self.data: dict = {}

    def add(self, section: str, level: str, what: str, detail: str = "", fix: str = "") -> None:
        self.items.append({"section": section, "level": level, "what": what, "detail": detail, "fix": fix})

    @property
    def problems(self) -> int:
        return sum(1 for i in self.items if i["level"] == "problem")

    def to_dict(self) -> dict:
        return {"items": self.items, "data": self.data, "problems": self.problems,
                "warnings": sum(1 for i in self.items if i["level"] == "warning"), "read_only": True}

    def text(self) -> str:
        mark = {"ok": "[ OK ]", "info": "[INFO]", "warning": "[WARN]", "problem": "[FAIL]"}
        out, sec = [], None
        for i in self.items:
            if i["section"] != sec:
                sec = i["section"]
                out.append(f"\n== {sec} ==")
            out.append(f"{mark[i['level']]} {i['what']}" + (f": {i['detail']}" if i["detail"] else ""))
            if i["fix"]:
                out.append(f"       fix: {i['fix']}")
        out.append(f"\n{self.problems} problem(s). This check is read only: nothing was opened, changed or started.")
        return "\n".join(out)


def _read(p: str) -> str:
    try:
        with open(p, encoding="ascii", errors="replace") as f:
            return f.read().strip()
    except OSError:
        return ""


def usb_devices(root: str = "/sys/bus/usb/devices") -> list[dict]:
    out = []
    for d in sorted(glob.glob(os.path.join(root, "*"))):
        vid, pid = _read(os.path.join(d, "idVendor")).lower(), _read(os.path.join(d, "idProduct")).lower()
        if not vid:
            continue
        bus, dev = _read(os.path.join(d, "busnum")), _read(os.path.join(d, "devnum"))
        node = f"/dev/bus/usb/{int(bus):03d}/{int(dev):03d}" if bus.isdigit() and dev.isdigit() else ""
        kind, model = "other", ""
        if vid == "1df7":
            kind, model = "sdrplay", SDRPLAY.get(pid, f"SDRplay device {pid}")
        elif (vid, pid) in PLUTO:
            kind, model = "pluto", PLUTO[(vid, pid)]
        elif (vid, pid) in SERIAL:
            kind, model = "serial", SERIAL[(vid, pid)]
        out.append({"vid": vid, "pid": pid, "kind": kind, "model": model, "node": node,
                    "product": _read(os.path.join(d, "product")), "serial": _read(os.path.join(d, "serial")),
                    "speed_mbps": _read(os.path.join(d, "speed")), "max_power": _read(os.path.join(d, "bMaxPower")),
                    "sysfs": os.path.basename(d)})
    return out


def serial_ports(dev: str = "/dev") -> list[dict]:
    ports = []
    for p in sorted(glob.glob(os.path.join(dev, "ttyUSB*")) + glob.glob(os.path.join(dev, "ttyACM*"))):
        ports.append({"path": p, "readable": os.access(p, os.R_OK), "writable": os.access(p, os.W_OK)})
    for p in sorted(glob.glob(os.path.join(dev, "serial", "by-id", "*"))):
        ports.append({"path": p, "target": os.path.realpath(p), "readable": os.access(p, os.R_OK),
                      "writable": os.access(p, os.W_OK), "stable_name": True})
    return ports


def processes_holding(paths: list[str], proc: str = "/proc") -> dict[str, list[dict]]:
    """Which processes (that this user may inspect) hold the given device files open. Read only."""
    want = {os.path.realpath(p): p for p in paths}
    out: dict[str, list[dict]] = {p: [] for p in paths}
    if not want:
        return out
    for pid in os.listdir(proc):
        if not pid.isdigit():
            continue
        try:
            fds = os.listdir(os.path.join(proc, pid, "fd"))
        except OSError:
            continue
        for fd in fds:
            try:
                tgt = os.readlink(os.path.join(proc, pid, "fd", fd))
            except OSError:
                continue
            if tgt in want:
                out[want[tgt]].append({"pid": int(pid), "name": _read(os.path.join(proc, pid, "comm"))})
    return out


def processes_named(names: tuple[str, ...], proc: str = "/proc") -> list[dict]:
    out = []
    for pid in os.listdir(proc):
        if pid.isdigit():
            comm = _read(os.path.join(proc, pid, "comm"))
            if any(comm.startswith(n[:15]) for n in names):
                out.append({"pid": int(pid), "name": comm})
    return out


def find_lib(names: list[str], extra_dirs: tuple[str, ...] = ("/usr/local/lib", "/usr/lib", "/usr/lib/aarch64-linux-gnu",
                                                               "/usr/lib/x86_64-linux-gnu")) -> str | None:
    for n in names:
        for d in extra_dirs:
            hits = sorted(glob.glob(os.path.join(d, f"lib{n}.so*")))
            if hits:
                return hits[0]
        r = ctypes.util.find_library(n)
        if r:
            return r
    return None


def soapy_modules() -> list[str]:
    mods = []
    for pat in ("/usr/lib/*/SoapySDR/modules*/*.so", "/usr/local/lib/SoapySDR/modules*/*.so",
                "/usr/lib/SoapySDR/modules*/*.so", "/usr/local/lib/*/SoapySDR/modules*/*.so"):
        mods += [os.path.basename(p) for p in glob.glob(pat)]
    return sorted(set(mods))


def systemd_state(unit: str) -> str:
    exe = shutil.which("systemctl")
    if not exe:
        return "no-systemctl"
    try:
        r = subprocess.run([exe, "is-active", unit], capture_output=True, text=True, timeout=3, check=False)
        return r.stdout.strip() or "unknown"
    except (OSError, subprocess.SubprocessError):
        return "unknown"


def run(*, run_dirs: list[str] | None = None, usb_root: str = "/sys/bus/usb/devices", dev: str = "/dev",
        check_native: bool = True) -> Report:
    rep = Report()
    # ---- platform and Python
    rep.data["platform"] = {"machine": platform.machine(), "system": platform.system(),
                            "python": sys.version.split()[0], "model": _read("/proc/device-tree/model").strip("\x00"),
                            "os": _os_release()}
    py_ok = sys.version_info >= (3, 11)
    rep.add("platform", "ok" if py_ok else "problem", f"Python {sys.version.split()[0]}",
            "" if py_ok else "3.11 or newer is needed", "" if py_ok else "install python3 >= 3.11")
    rep.add("platform", "info", f"{rep.data['platform']['machine']} {rep.data['platform']['os']}",
            rep.data["platform"]["model"] or "not a Raspberry Pi (no device-tree model)")

    # ---- USB
    usb = usb_devices(usb_root)
    rep.data["usb"] = [u for u in usb if u["kind"] != "other"]
    sdrs = [u for u in usb if u["kind"] in ("sdrplay", "pluto")]
    if not sdrs:
        rep.add("usb", "warning", "no SDR receiver on USB", "SDRplay (1df7) or ADALM-Pluto (0456:b673) not found",
                "plug the receiver in; on a Pi 5 use a 5 V / 5 A supply or a powered hub (USB budget)")
    for u in usb:
        if u["kind"] == "other":
            continue
        node = u["node"]
        access = os.access(node, os.R_OK | os.W_OK) if node and os.path.exists(node) else None
        lvl = "ok" if access or u["kind"] == "serial" else "warning"
        det = f"{u['vid']}:{u['pid']} {u['product']}".strip() + (f", {u['speed_mbps']} Mb/s" if u["speed_mbps"] else "")
        fix = ""
        if u["kind"] in ("sdrplay", "pluto") and access is False:
            fix = ("SDRplay: the API installer's udev rule (66-sdrplay.rules) grants access" if u["kind"] == "sdrplay"
                   else "ADALM-Pluto: install ADI's 53-adi-plutosdr-usb.rules (plugdev group)")
        if "DFU" in u["model"]:
            lvl, fix = "warning", "the Pluto is in firmware-update mode; this station never updates firmware: " \
                                  "power-cycle it"
        rep.add("usb", lvl, u["model"], det + ("" if access is None else f"; access {'yes' if access else 'no'}"), fix)

    # ---- serial ports (Profile B)
    ports = serial_ports(dev)
    rep.data["serial_ports"] = ports
    for p in ports:
        if p.get("stable_name"):
            rep.add("serial", "info", p["path"], f"-> {p['target']}; use this stable name for [radio] port")
        elif not p["writable"]:
            rep.add("serial", "warning", p["path"], "no write access for this user",
                    "the gateway's service user is in the dialout group")
    holders = processes_holding([p["path"] for p in ports if not p.get("stable_name")])
    for path, procs in holders.items():
        if len(procs) > 1:
            rep.add("ownership", "problem", f"{path} is open in {len(procs)} processes",
                    ", ".join(f"{x['name']}({x['pid']})" for x in procs), "only the gateway may hold the DM32 port")
        elif procs:
            rep.add("ownership", "info", f"{path} is open", f"{procs[0]['name']}({procs[0]['pid']})")

    # ---- device locks
    dirs = run_dirs or []
    held = locks.held_locks(dirs)
    rep.data["locks"] = held
    for h in held:
        rep.add("ownership", "info", f"lock {h['key']}", f"held by pid {h['pid']} ({h['owner']})")

    # ---- SDR libraries and backends
    libs = {"sdrplay_api": find_lib(["sdrplay_api"]), "SoapySDR": find_lib(["SoapySDR"]),
            "iio": find_lib(["iio"]), "usb-1.0": find_lib(["usb-1.0"])}
    rep.data["libraries"] = libs
    rep.add("libraries", "ok" if libs["sdrplay_api"] else "info", "SDRplay API (libsdrplay_api.so.3)",
            libs["sdrplay_api"] or "not installed",
            "" if libs["sdrplay_api"] else "only needed for SoapySDRPlay3; download SDRplay_RSP_API-Linux-3.15.x.run "
                                           "from sdrplay.com and install it yourself (it may not be redistributed)")
    rep.add("libraries", "ok" if libs["SoapySDR"] else "info", "SoapySDR", libs["SoapySDR"] or "not installed",
            "" if libs["SoapySDR"] else "apt install soapysdr-tools python3-soapysdr (only for source = soapy/pluto)")
    mods = soapy_modules()
    rep.data["soapy_modules"] = mods
    has_sdrplay_mod = any("sdrPlay" in m or "sdrplay" in m.lower() for m in mods)
    has_pluto_mod = any("Pluto" in m or "pluto" in m.lower() for m in mods)
    if libs["SoapySDR"]:
        rep.add("libraries", "ok" if has_sdrplay_mod else "info", "SoapySDRPlay3 module",
                "installed" if has_sdrplay_mod else "not installed (build from github.com/pothosware/SoapySDRPlay3)")
        rep.add("libraries", "ok" if has_pluto_mod else "info", "SoapyPlutoSDR module",
                "installed" if has_pluto_mod else "not installed (build from github.com/pothosware/SoapyPlutoSDR)")
    rep.add("libraries", "ok" if libs["iio"] else "info", "libiio (ADALM-Pluto)", libs["iio"] or "not installed")
    svc = systemd_state("sdrplay.service")
    rep.data["sdrplay_service"] = svc
    if libs["sdrplay_api"]:
        rep.add("backends", "ok" if svc == "active" else "warning", "sdrplay.service (SDRplay API service)", svc,
                "" if svc == "active" else "sudo systemctl start sdrplay (installed by the API installer)")
    sdrconnect = processes_named(("SDRconnect", "SDRconnect_headless", "SDRconnect_head"))
    rep.data["sdrconnect_processes"] = sdrconnect
    rep.add("backends", "ok" if sdrconnect else "info", "SDRconnect",
            f"running ({', '.join(str(p['pid']) for p in sdrconnect)})" if sdrconnect else "not running")
    if sdrconnect and svc == "active" and sdrs:
        rep.add("ownership", "warning", "SDRconnect and the SDRplay API service both run",
                "both may try to own the same RSP", "use one backend per receiver (HARDWARE_SUPPORT.md)")
    pysoapy = importlib.util.find_spec("SoapySDR") is not None
    rep.add("python", "ok" if pysoapy else "info", "SoapySDR Python bindings", "importable" if pysoapy else
            "not importable (python3-soapysdr; a venv needs --system-site-packages)")

    # ---- Python modules and the native decoder
    for mod, need in (("numpy", "the SDR receiver"), ("fastapi", "the dashboard"), ("uvicorn", "the dashboard"),
                      ("serial", "the gateway (Profile B)"), ("m17link_sdr", "Profile A"),
                      ("m17link_gateway", "both profiles")):
        ok = importlib.util.find_spec(mod) is not None
        rep.add("python", "ok" if ok else "problem" if mod in ("fastapi", "uvicorn", "m17link_gateway") else
                "warning", f"module {mod}", f"needed by {need}" + ("" if ok else ": missing"))
    if check_native:
        native, detail = native_decoder()
        rep.data["native_decoder"] = {"available": native, "detail": detail}
        rep.add("python", "ok" if native else "warning", "M17Link core library (libm17link)", detail,
                "" if native else "build it: gateway/deploy/build-native.sh VENV (needs cmake and a C compiler)")
    return rep


def native_decoder() -> tuple[bool, str]:
    """Whether libm17link loads, in a child process (a broken library must not crash the caller)."""
    code = "import m17link.core as c; print(c._find_lib())"
    env = dict(os.environ)
    here = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))
    sdk = os.path.join(here, "host", "sdk", "python")
    if os.path.isdir(sdk):
        env["PYTHONPATH"] = sdk + os.pathsep + env.get("PYTHONPATH", "")
    try:
        r = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True, timeout=20, env=env,
                           check=False)
    except (OSError, subprocess.SubprocessError) as e:
        return False, type(e).__name__
    if r.returncode == 0:
        return True, r.stdout.strip()
    return False, (r.stderr.strip().splitlines() or ["not loadable"])[-1][:200]


def _os_release() -> str:
    kv = {}
    for ln in _read("/etc/os-release").splitlines():
        k, _, v = ln.partition("=")
        kv[k] = v.strip('"')
    return kv.get("PRETTY_NAME", platform.platform())
