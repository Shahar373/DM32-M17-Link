# SPDX-License-Identifier: MIT
"""System monitoring, read only: host metrics (the gateway's Monitor, reused), processes, network, systemd units.

Values that cannot be read are None, never guessed. Nothing here needs root: /proc, /sys and `systemctl show`
(which any user may run) only. Raspberry Pi 5: the SoC temperature is thermal_zone0; throttling flags come from
the firmware's sysfs node when the kernel provides it.
"""
from __future__ import annotations

import os
import shutil
import socket
import subprocess
import time
from typing import Callable

from m17link_gateway.monitor import Monitor  # reused: CPU, memory, disk, temperature, load, uptime


def _read(path: str) -> str | None:
    try:
        with open(path, encoding="ascii", errors="replace") as f:
            return f.read()
    except OSError:
        return None


def process_stats(pid: int | str = "self") -> dict | None:
    st = _read(f"/proc/{pid}/status")
    if st is None:
        return None
    out: dict = {"pid": os.getpid() if pid == "self" else int(pid)}
    for ln in st.splitlines():
        k, _, v = ln.partition(":")
        if k in ("VmRSS", "VmHWM", "VmSize"):
            out[k.lower() + "_kb"] = int(v.split()[0])
        elif k == "Threads":
            out["threads"] = int(v)
        elif k == "Name":
            out["name"] = v.strip()
    try:
        out["fds"] = len(os.listdir(f"/proc/{pid}/fd"))
    except OSError:
        out["fds"] = None
    stat = _read(f"/proc/{pid}/stat")
    if stat:
        f = stat.rsplit(")", 1)[1].split()
        tck = os.sysconf("SC_CLK_TCK")
        out["cpu_s"] = round((int(f[11]) + int(f[12])) / tck, 2)
    return out


def network() -> dict:
    ifs = []
    try:
        names = sorted(os.listdir("/sys/class/net"))
    except OSError:
        names = []
    for n in names:
        if n == "lo":
            continue
        state = (_read(f"/sys/class/net/{n}/operstate") or "unknown").strip()
        kind = "wireless" if os.path.isdir(f"/sys/class/net/{n}/wireless") else (
            "vpn" if n.startswith(("tailscale", "wg", "tun")) else "wired" if n.startswith(("eth", "en")) else "other")
        ifs.append({"name": n, "state": state, "kind": kind})
    route = _read("/proc/net/route") or ""
    default = any(ln.split()[1] == "00000000" for ln in route.splitlines()[1:] if len(ln.split()) > 2)
    up = [i for i in ifs if i["state"] == "up"]
    return {"interfaces": ifs, "default_route": default, "up": len(up),
            "status": "ok" if default and up else ("local_only" if up else "down"),
            "hostname": socket.gethostname(), "tailscale": any(i["name"].startswith("tailscale") for i in up)}


def throttled() -> dict | None:
    """Raspberry Pi firmware throttling flags (under-voltage, frequency capped, thermal), when exposed."""
    for p in ("/sys/devices/platform/soc/soc:firmware/get_throttled",
              "/sys/devices/platform/axi/axi:firmware/get_throttled"):
        v = _read(p)
        if v:
            try:
                x = int(v.strip(), 16)
            except ValueError:
                continue
            return {"raw": hex(x), "under_voltage_now": bool(x & 0x1), "freq_capped_now": bool(x & 0x2),
                    "throttled_now": bool(x & 0x4), "soft_temp_limit_now": bool(x & 0x8),
                    "under_voltage_since_boot": bool(x & 0x10000), "throttled_since_boot": bool(x & 0x40000)}
    return None


def systemd_units(units: list[str], enabled: bool = True) -> list[dict]:
    out = []
    if not units:
        return out
    exe = shutil.which("systemctl") if enabled else None
    for u in units:
        if not exe:
            out.append({"unit": u, "active": "unknown", "detail": "systemctl not available"})
            continue
        try:
            r = subprocess.run([exe, "show", "--no-pager", "-p", "ActiveState,SubState,NRestarts,MainPID,"
                                "ActiveEnterTimestamp,Result,LoadState", u], capture_output=True, text=True,
                               timeout=3, check=False)
            kv = dict(ln.split("=", 1) for ln in r.stdout.splitlines() if "=" in ln)
            d = {"unit": u, "active": kv.get("ActiveState", "unknown"), "sub": kv.get("SubState", ""),
                 "load": kv.get("LoadState", ""), "restarts": int(kv["NRestarts"]) if kv.get("NRestarts", "").isdigit()
                 else None, "result": kv.get("Result", ""), "since": kv.get("ActiveEnterTimestamp", "")}
            pid = kv.get("MainPID", "0")
            if pid.isdigit() and int(pid) > 0:
                d["process"] = process_stats(int(pid))
            out.append(d)
        except (OSError, subprocess.SubprocessError) as e:
            out.append({"unit": u, "active": "unknown", "detail": type(e).__name__})
    return out


class DiskGuard:
    """Graceful low-disk behaviour. warn: shown on the dashboard. critical (or under min_free_mb): non-essential
    writes stop (health samples, info events); messages are still stored. Under half of min_free_mb: the database
    refuses writes until space returns (the dashboard keeps working read only), instead of failing half-way."""

    def __init__(self, path: str, warn_pct: float, critical_pct: float, min_free_mb: int,
                 usage: Callable[[str], tuple[int, int, int]] = shutil.disk_usage):
        self.path, self.warn_pct, self.critical_pct, self.min_free_mb = path, warn_pct, critical_pct, min_free_mb
        self.usage = usage
        self.level = "ok"
        self.pct: float | None = None
        self.free_mb: int | None = None

    def check(self) -> str:
        try:
            total, used, free = self.usage(self.path)
        except OSError:
            self.level = "unknown"
            return self.level
        self.pct = round(100.0 * used / total, 1) if total else None
        self.free_mb = int(free // (1 << 20))
        if self.free_mb < self.min_free_mb / 2:
            self.level = "full"
        elif (self.pct or 0) >= self.critical_pct or self.free_mb < self.min_free_mb:
            self.level = "critical"
        elif (self.pct or 0) >= self.warn_pct:
            self.level = "warning"
        else:
            self.level = "ok"
        return self.level

    def snapshot(self) -> dict:
        return {"level": self.level, "pct": self.pct, "free_mb": self.free_mb, "warn_pct": self.warn_pct,
                "critical_pct": self.critical_pct, "min_free_mb": self.min_free_mb}


class Host:
    def __init__(self, data_dir: str):
        self.monitor = Monitor(data_dir)
        self.boot = time.time()

    def sample(self) -> dict:
        s = self.monitor.sample()
        s["throttled"] = throttled()
        return s
