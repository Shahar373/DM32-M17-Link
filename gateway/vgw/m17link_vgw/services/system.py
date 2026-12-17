# SPDX-License-Identifier: MIT
"""Host monitoring, read-only: CPU, memory, temperature, disk, uptime, process RSS, network interfaces, Internet
reachability, cellular modem presence and Tailscale. Nothing here changes a host setting; commands are run only when
present, with a short timeout, and never with elevated rights.

On a development PC the values are the PC's; the web application labels them with the host name so a measurement is
never mistaken for the Raspberry Pi's.
"""
from __future__ import annotations

import asyncio
import json
import os
import platform
import shutil
import socket
import subprocess
import time


class SystemMonitor:
    def __init__(self, data_dir: str):
        self.data_dir = data_dir
        self._prev_cpu: tuple[int, int] | None = None
        self._prev_proc: tuple[float, float] | None = None
        self.host = socket.gethostname()
        self.machine = platform.machine()
        self.started = time.time()

    @staticmethod
    def _read(path: str) -> str | None:
        try:
            with open(path, encoding="utf-8") as f:
                return f.read()
        except OSError:
            return None

    def cpu_pct(self) -> float | None:
        s = self._read("/proc/stat")
        if not s:
            return None
        v = [int(x) for x in s.splitlines()[0].split()[1:]]
        idle, total = v[3] + (v[4] if len(v) > 4 else 0), sum(v)
        prev, self._prev_cpu = self._prev_cpu, (idle, total)
        if not prev or total == prev[1]:
            return None
        return round(100.0 * (1 - (idle - prev[0]) / (total - prev[1])), 1)

    def proc_cpu_pct(self) -> float | None:
        now, cpu = time.monotonic(), time.process_time()
        prev, self._prev_proc = self._prev_proc, (now, cpu)
        if not prev or now == prev[0]:
            return None
        return round(100.0 * (cpu - prev[1]) / (now - prev[0]), 1)

    def memory(self) -> dict:
        m = {}
        s = self._read("/proc/meminfo") or ""
        for line in s.splitlines():
            k, _, v = line.partition(":")
            if k in ("MemTotal", "MemAvailable"):
                m[k] = int(v.split()[0]) * 1024
        tot, av = m.get("MemTotal"), m.get("MemAvailable")
        rss = None
        st = self._read("/proc/self/status") or ""
        for line in st.splitlines():
            if line.startswith("VmRSS:"):
                rss = int(line.split()[1]) * 1024
        return {"total_mb": round(tot / 1e6) if tot else None,
                "used_pct": round(100 * (1 - av / tot), 1) if tot and av else None,
                "rss_mb": round(rss / 1e6, 1) if rss else None}

    def temperature_c(self) -> float | None:
        for p in ("/sys/class/thermal/thermal_zone0/temp",):
            s = self._read(p)
            if s:
                try:
                    return round(int(s.strip()) / 1000, 1)
                except ValueError:
                    pass
        return None

    def throttled(self) -> str | None:
        """Raspberry Pi under-voltage / throttling flags (vcgencmd), when available."""
        exe = shutil.which("vcgencmd")
        if not exe:
            return None
        try:
            r = subprocess.run([exe, "get_throttled"], capture_output=True, text=True, timeout=2)
            return r.stdout.strip().split("=")[-1] or None
        except (OSError, subprocess.SubprocessError):
            return None

    def disk(self) -> dict:
        try:
            u = shutil.disk_usage(self.data_dir)
            return {"free_mb": round(u.free / 1e6), "total_mb": round(u.total / 1e6),
                    "used_pct": round(100 * u.used / u.total, 1)}
        except OSError:
            return {}

    def uptime_s(self) -> float | None:
        s = self._read("/proc/uptime")
        return float(s.split()[0]) if s else None

    def load(self) -> list[float] | None:
        try:
            return [round(x, 2) for x in os.getloadavg()]
        except OSError:
            return None

    def sample(self) -> dict:
        mem = self.memory()
        return {"at": time.time(), "host": self.host, "machine": self.machine, "cpu_pct": self.cpu_pct(),
                "process_cpu_pct": self.proc_cpu_pct(), "mem_used_pct": mem["used_pct"], "mem_total_mb":
                mem["total_mb"], "rss_mb": mem["rss_mb"], "temp_c": self.temperature_c(), "disk": self.disk(),
                "uptime_s": self.uptime_s(), "service_uptime_s": round(time.time() - self.started), "load": self.load(),
                "throttled": self.throttled(), "is_raspberry_pi": _is_pi()}


def _is_pi() -> bool:
    try:
        with open("/proc/device-tree/model", encoding="utf-8", errors="replace") as f:
            return "Raspberry Pi" in f.read()
    except OSError:
        return False


# ---- network ----------------------------------------------------------------------------------------------------------
def interfaces() -> list[dict]:
    out = []
    base = "/sys/class/net"
    if not os.path.isdir(base):
        return out
    addrs = _ip_addrs()
    stats = _proc_net_dev()
    for name in sorted(os.listdir(base)):
        if name == "lo":
            continue

        def rd(f, name=name):
            try:
                with open(os.path.join(base, name, f), encoding="utf-8") as fh:
                    return fh.read().strip()
            except OSError:
                return None

        kind = "ethernet"
        if name.startswith(("wl", "wlan")):
            kind = "wifi"
        elif name.startswith(("wwan", "usb", "ppp")) or rd("device/driver") is not None and "cdc" in (
                os.path.basename(os.path.realpath(os.path.join(base, name, "device/driver"))) or ""):
            kind = "cellular"
        elif name.startswith("tailscale"):
            kind = "tailscale"
        elif name.startswith(("docker", "br-", "veth", "virbr")):
            kind = "virtual"
        drv = os.path.basename(os.path.realpath(os.path.join(base, name, "device/driver"))) \
            if os.path.exists(os.path.join(base, name, "device/driver")) else None
        if drv in ("rndis_host", "cdc_ether", "cdc_ncm", "qmi_wwan", "cdc_mbim", "huawei_cdc_ncm"):
            kind = "cellular"           # USB LTE modems such as the ZTE F30 Pro appear as RNDIS / CDC Ethernet
        out.append({"name": name, "kind": kind, "state": rd("operstate"), "mac": rd("address"), "driver": drv,
                    "addresses": addrs.get(name, []), "rx_bytes": stats.get(name, {}).get("rx"),
                    "tx_bytes": stats.get(name, {}).get("tx")})
    return out


def _proc_net_dev() -> dict:
    out = {}
    try:
        with open("/proc/net/dev", encoding="utf-8") as f:
            for line in f.readlines()[2:]:
                n, _, rest = line.partition(":")
                v = rest.split()
                out[n.strip()] = {"rx": int(v[0]), "tx": int(v[8])}
    except OSError:
        pass
    return out


def _ip_addrs() -> dict:
    exe = shutil.which("ip")
    if not exe:
        return {}
    try:
        r = subprocess.run([exe, "-j", "addr"], capture_output=True, text=True, timeout=3)
        data = json.loads(r.stdout or "[]")
    except (OSError, subprocess.SubprocessError, ValueError):
        return {}
    return {i["ifname"]: [f"{a['local']}/{a['prefixlen']}" for a in i.get("addr_info", [])] for i in data}


def tailscale_status() -> dict:
    exe = shutil.which("tailscale")
    if not exe:
        return {"installed": False}
    try:
        r = subprocess.run([exe, "status", "--json"], capture_output=True, text=True, timeout=4)
        d = json.loads(r.stdout or "{}")
    except (OSError, subprocess.SubprocessError, ValueError):
        return {"installed": True, "state": "unknown"}
    me = d.get("Self") or {}
    return {"installed": True, "state": d.get("BackendState"), "hostname": me.get("HostName"),
            "addresses": me.get("TailscaleIPs", []), "online": me.get("Online"),
            "peers": len(d.get("Peer") or {})}


async def tcp_probe(host: str, port: int, timeout: float = 3.0) -> tuple[bool, float | None, str]:
    t0 = time.perf_counter()
    try:
        _, w = await asyncio.wait_for(asyncio.open_connection(host, port), timeout)
        w.close()
        try:
            await w.wait_closed()
        except Exception:  # noqa: BLE001
            pass
        return True, round((time.perf_counter() - t0) * 1000, 1), ""
    except (OSError, asyncio.TimeoutError) as e:
        return False, None, type(e).__name__


class NetworkMonitor:
    """Internet reachability by TCP connects (no ICMP rights needed), every ``interval_s``.

    In the simulator the result comes from the simulated world (``sim_internet``) so outages can be demonstrated
    without touching the host; the real interfaces are still listed for information."""

    TARGETS = (("api.telegram.org", 443), ("1.1.1.1", 443))

    def __init__(self, db, bus, interval_s: float = 30.0, simulated_world=None):
        self.db, self.bus, self.interval_s = db, bus, interval_s
        self.world = simulated_world
        self.internet_ok: bool | None = None
        self.latency_ms: float | None = None
        self.last_check = 0.0
        self.changes: list[dict] = []
        self._task: asyncio.Task | None = None

    def start(self) -> None:
        if self._task is None:
            self._task = asyncio.create_task(self._run(), name="netmon")

    async def stop(self) -> None:
        t, self._task = self._task, None
        if t:
            t.cancel()
            try:
                await t
            except (asyncio.CancelledError, Exception):  # noqa: BLE001
                pass

    async def check(self) -> bool:
        if self.world is not None:
            ok, lat, detail = bool(self.world.internet), (42.0 if self.world.internet else None), "simulated"
            target = "simulated"
        else:
            ok, lat, detail, target = False, None, "", ""
            for h, p in self.TARGETS:
                ok, lat, detail = await tcp_probe(h, p)
                target = f"{h}:{p}"
                if ok:
                    break
        self.last_check = time.time()
        self.db.insert("connectivity", {"at": self.last_check, "target": target, "ok": int(ok), "latency_ms": lat,
                                        "detail": detail})
        if ok != self.internet_ok:
            self.changes.append({"at": self.last_check, "ok": ok})
            del self.changes[:-50]
            self.internet_ok = ok
            self.bus.publish("network.state", {"internet": ok, "latency_ms": lat, "at": self.last_check})
        self.latency_ms = lat
        return ok

    async def _run(self) -> None:
        while True:
            try:
                await self.check()
            except asyncio.CancelledError:
                raise
            except Exception:  # noqa: BLE001
                pass
            await asyncio.sleep(self.interval_s if self.world is None else 2.0)

    def history(self, since: float) -> list[dict]:
        return self.db.all("SELECT at, target, ok, latency_ms FROM connectivity WHERE at>=? ORDER BY at", (since,))

    def snapshot(self) -> dict:
        ifs = interfaces()
        return {"internet": self.internet_ok, "latency_ms": self.latency_ms, "last_check": self.last_check,
                "simulated": self.world is not None, "interfaces": ifs,
                "cellular": [i for i in ifs if i["kind"] == "cellular"], "tailscale": tailscale_status(),
                "changes": self.changes[-20:]}
