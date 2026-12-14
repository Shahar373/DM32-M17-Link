# SPDX-License-Identifier: MIT
"""Host monitoring from /proc and /sys (Linux; values that cannot be read are None, never guessed).

On a Raspberry Pi 5 the SoC temperature is /sys/class/thermal/thermal_zone0/temp and throttling is reported by
`vcgencmd get_throttled` (not called here: it needs the video group; see RASPBERRY_PI_INSTALLATION.md).
"""
from __future__ import annotations

import os
import platform
import shutil
import time


def _read(path: str) -> str | None:
    try:
        with open(path, encoding="ascii", errors="replace") as f:
            return f.read()
    except OSError:
        return None


class Monitor:
    def __init__(self, data_dir: str):
        self.data_dir = data_dir
        self._cpu_prev = self._cpu_times()
        self._proc_prev = (self._proc_cpu(), time.monotonic())
        self.machine = platform.machine()
        self.model = (_read("/proc/device-tree/model") or "").strip("\x00\n ") or None
        self.peak_rss_kb = 0

    @staticmethod
    def _cpu_times():
        s = _read("/proc/stat")
        if not s:
            return None
        v = [int(x) for x in s.splitlines()[0].split()[1:]]
        idle = v[3] + (v[4] if len(v) > 4 else 0)
        return sum(v), idle

    @staticmethod
    def _proc_cpu() -> float | None:
        t = os.times()
        return t.user + t.system

    def sample(self) -> dict:
        out: dict = {"at": time.time(), "machine": self.machine, "model": self.model}
        cur = self._cpu_times()
        if cur and self._cpu_prev:
            dt, di = cur[0] - self._cpu_prev[0], cur[1] - self._cpu_prev[1]
            out["cpu_pct"] = round(100.0 * (dt - di) / dt, 1) if dt > 0 else None
        else:
            out["cpu_pct"] = None
        self._cpu_prev = cur
        pc, pt = self._proc_cpu(), time.monotonic()
        ppc, ppt = self._proc_prev
        out["proc_cpu_pct"] = round(100.0 * (pc - ppc) / (pt - ppt), 1) if pt > ppt else None
        self._proc_prev = (pc, pt)
        mem = _read("/proc/meminfo")
        if mem:
            kv = {ln.split(":")[0]: int(ln.split()[1]) for ln in mem.splitlines() if len(ln.split()) >= 2}
            tot, avail = kv.get("MemTotal"), kv.get("MemAvailable")
            out["mem_total_kb"] = tot
            out["mem_pct"] = round(100.0 * (tot - avail) / tot, 1) if tot and avail is not None else None
        else:
            out["mem_total_kb"] = out["mem_pct"] = None
        st = _read("/proc/self/status")
        rss = None
        if st:
            for ln in st.splitlines():
                if ln.startswith("VmRSS:"):
                    rss = int(ln.split()[1])
                elif ln.startswith("VmHWM:"):
                    self.peak_rss_kb = max(self.peak_rss_kb, int(ln.split()[1]))
        out["rss_kb"] = rss
        out["peak_rss_kb"] = self.peak_rss_kb or None
        try:
            du = shutil.disk_usage(self.data_dir)
            out["disk_pct"] = round(100.0 * du.used / du.total, 1)
            out["disk_free_mb"] = du.free // (1 << 20)
        except OSError:
            out["disk_pct"] = out["disk_free_mb"] = None
        t = _read("/sys/class/thermal/thermal_zone0/temp")
        try:
            out["temp_c"] = round(int(t) / 1000.0, 1) if t else None
        except ValueError:
            out["temp_c"] = None
        la = _read("/proc/loadavg")
        out["load1"] = float(la.split()[0]) if la else None
        up = _read("/proc/uptime")
        out["host_uptime_s"] = float(up.split()[0]) if up else None
        return out
