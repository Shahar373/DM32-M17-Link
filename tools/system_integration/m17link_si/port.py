# SPDX-License-Identifier: MIT
"""PATH B building blocks: the REAL firmware KISS host port (fwport.c) as a serial-cable transport for the Gateway's
Dm32SerialBackend, and a field peer made of the REAL firmware messenger (fw.Node).
REAL: firmware m17link_port.c + m17_tnc.c (host build), KISS codec, SDK client/adapter, Gateway Dm32SerialBackend.
STAND-IN (named): the radio below the port (fwport.c scripted air/operator/channel), the cable (this transport), the field peer's radio
(fwnode.c). SIMULATION. No serial device, no RF."""
from __future__ import annotations

import asyncio
import ctypes as C
import hashlib
import random
import os
import pathlib
import subprocess
import tempfile
import threading
import time

from . import fw
from .world import FW_CALL, GW_CALL, addr

HERE = pathlib.Path(__file__).resolve().parent
CAP_RX_STREAM, CAP_RX_PACKET, CAP_TX_PACKET, CAP_STATUS_EXT = 1, 2, 8, 1 << 8
CAP_GATEWAY_META, CAP_SESSION_HOLD, CAP_RELIABLE = 1 << 10, 1 << 11, 1 << 12
_libs: dict = {}


def load(reliable: bool, gw_meta: bool = True, role: bool = False, tree=None):
    """tree: another firmware source tree (an older composite) whose port/role code is compiled instead of SI_TREE's: used to get the
    69-byte and 74-byte GET_DEVICE records from the firmware that really produced them."""
    t = pathlib.Path(tree) if tree else fw.tree()
    key = (str(t), reliable, gw_meta, role)
    if key in _libs:
        return _libs[key]
    tag = hashlib.sha1(str(key).encode()).hexdigest()[:8]
    out = pathlib.Path(tempfile.gettempdir()) / f"fwport_{tag}.so"
    part = out.with_name(f"{out.name}.{os.getpid()}")      # built aside, then moved in one step: test processes run side by side
    defs = [f"-DM17L_RELIABLE={int(reliable)}", f"-DM17L_GW_META={int(gw_meta)}", f"-DM17L_ROLE={int(role)}"]
    extra = [str(t / "firmware/host_interface/m17link_role.c")] if role else []
    cmd = ["gcc", "-shared", "-fPIC", "-O1", "-std=gnu11", *defs, "-I", str(t / "firmware/host_interface"),
           "-I", str(t / "host/kiss/include"), "-I", str(t / "firmware/apps"), str(HERE / "fwport.c"),
           str(t / "firmware/host_interface/m17link_port.c"), str(t / "firmware/host_interface/m17_tnc.c"),
           str(t / "host/kiss/src/kiss.c"), *extra, "-o", str(part)]
    r = subprocess.run(cmd, capture_output=True, text=True)
    if r.returncode:
        raise RuntimeError("fwport build failed:\n" + r.stderr[-1500:])
    os.replace(part, out)
    lib = C.CDLL(str(out))
    lib.fp_new.restype = C.c_void_p
    lib.fp_new.argtypes = [C.c_uint64, C.c_uint8, C.c_uint32, C.c_int, C.c_int]
    for n, a in (("fp_free", [C.c_void_p]), ("fp_set_now", [C.c_void_p, C.c_uint32]), ("fp_set_refuse", [C.c_void_p, C.c_int]),
                 ("fp_set_chan", [C.c_void_p, C.c_int]), ("fp_bump_generation", [C.c_void_p]),
                 ("fp_feed", [C.c_void_p, C.c_char_p, C.c_size_t]), ("fp_poll", [C.c_void_p]),
                 ("fp_set_auto_confirm", [C.c_void_p, C.c_int]), ("fp_confirm", [C.c_void_p, C.c_int]), ("fp_disarm", [C.c_void_p]),
                 ("fp_air_packet", [C.c_void_p, C.c_uint64, C.c_uint64, C.c_char_p, C.c_size_t])):
        getattr(lib, n).argtypes = a
    lib.fp_read.restype = C.c_size_t
    lib.fp_read.argtypes = [C.c_void_p, C.c_char_p, C.c_size_t]
    for n in ("fp_confirm_pending", "fp_armed", "fp_session", "fp_host_role"):
        getattr(lib, n).restype = C.c_int
        getattr(lib, n).argtypes = [C.c_void_p]
    if role:
        lib.fp_set_role.argtypes = [C.c_void_p, C.c_int]
        lib.fp_set_role.restype = C.c_int
        lib.fp_role.argtypes = [C.c_void_p]
        lib.fp_role.restype = C.c_int
        lib.fp_role_counter.argtypes = [C.c_void_p, C.c_int]
        lib.fp_role_counter.restype = C.c_uint32
    if role:
        lib.fp_hear.argtypes = [C.c_void_p, C.c_uint64, C.c_uint64]
    lib.fp_caps.restype = C.c_uint32
    lib.fp_caps.argtypes = [C.c_void_p]
    lib.fp_pop_air.restype = C.c_int
    lib.fp_pop_air.argtypes = [C.c_void_p, C.POINTER(C.c_uint64), C.POINTER(C.c_uint8), C.c_char_p, C.c_size_t]
    lib.fp_counter.restype = C.c_uint32
    lib.fp_counter.argtypes = [C.c_void_p, C.c_int]
    _libs[key] = lib
    return lib


class FwPort:
    """One radio's KISS host port (real firmware code)."""

    def __init__(self, own_call: str = GW_CALL, *, reliable=True, gw_meta=True, chan_mode=1, caps=None, role=False, tree=None):
        self.lib = load(reliable, gw_meta, role, tree)
        self.has_role = role
        self.own = addr(own_call)
        c = caps if caps is not None else (CAP_RX_STREAM | CAP_RX_PACKET | CAP_TX_PACKET | CAP_STATUS_EXT |
                                           (CAP_GATEWAY_META if gw_meta else 0) | (CAP_RELIABLE if reliable else 0))
        self.h = self.lib.fp_new(self.own, 0, c, chan_mode, int(gw_meta))
        self.lock = threading.RLock()
        self.t0 = time.monotonic()
        self.skew_ms = 0

    def now(self) -> int:
        return 1000 + int((time.monotonic() - self.t0) * 1000) + self.skew_ms

    def advance(self, ms: int):
        """Jump this radio's clock forward (a long host silence, without waiting for it)."""
        self.skew_ms += ms

    def close(self):
        """Mark closed. The native handle is deliberately NOT freed: the Gateway's reader thread and the air ticker may still hold a call in
        flight on this port (a restart/reboot races with them) and a freed handle was a harness SEGFAULT (found by the 60-minute
        endurance runs, two crashes). The leak is one small struct per reboot; the process is short-lived."""
        self.closed = True

    def feed(self, b: bytes):
        with self.lock:
            self.lib.fp_set_now(self.h, self.now())
            self.lib.fp_feed(self.h, b, len(b))

    def read(self) -> bytes:
        out = b""
        buf = C.create_string_buffer(512)
        with self.lock:
            while (n := self.lib.fp_read(self.h, buf, 512)) > 0:
                out += buf.raw[:n]
        return out

    def poll(self):
        with self.lock:
            self.lib.fp_set_now(self.h, self.now())
            self.lib.fp_poll(self.h)

    def pop_air(self):
        buf, dst, typ = C.create_string_buffer(900), C.c_uint64(), C.c_uint8()
        with self.lock:
            n = self.lib.fp_pop_air(self.h, C.byref(dst), C.byref(typ), buf, 900)
        return None if n < 0 else (dst.value, typ.value, buf.raw[:n])

    def air_packet(self, src: int, dst: int, type_and_data: bytes):
        with self.lock:
            self.lib.fp_set_now(self.h, self.now())
            self.lib.fp_air_packet(self.h, src, dst, type_and_data, len(type_and_data))

    def operator_confirm(self, allow=True):
        with self.lock:
            self.lib.fp_confirm(self.h, int(allow))

    def set_auto_confirm(self, v: bool):
        with self.lock:
            self.lib.fp_set_auto_confirm(self.h, int(v))

    def confirm_pending(self) -> bool:
        with self.lock:
            return bool(self.lib.fp_confirm_pending(self.h))

    def armed(self) -> bool:
        with self.lock:
            return bool(self.lib.fp_armed(self.h))

    def session(self) -> bool:
        with self.lock:
            return bool(self.lib.fp_session(self.h))

    def host_role(self) -> int:
        with self.lock:
            return self.lib.fp_host_role(self.h)

    def caps(self) -> int:
        return self.lib.fp_caps(self.h)

    # ---- Device Roles (REAL firmware/host_interface/m17link_role.c, build with role=True) ----
    def set_role(self, role: int) -> bool:
        """The operator selects a role on the radio's own keys."""
        with self.lock:
            self.lib.fp_set_now(self.h, self.now())
            return bool(self.lib.fp_set_role(self.h, role))

    def role(self) -> int:
        return self.lib.fp_role(self.h)

    def role_counters(self) -> tuple[int, int]:
        return self.lib.fp_role_counter(self.h, 0), self.lib.fp_role_counter(self.h, 1)

    def hear(self, src: int, dst: int):
        with self.lock:
            self.lib.fp_set_now(self.h, self.now())
            self.lib.fp_hear(self.h, src, dst)

    def set_chan(self, mode: int):
        with self.lock:
            self.lib.fp_set_chan(self.h, mode)

    def set_refuse(self, v: bool):
        with self.lock:
            self.lib.fp_set_refuse(self.h, int(v))

    def counter(self, name: str) -> int:
        return self.lib.fp_counter(self.h, {"rx_packets": 0, "tx_submitted": 1, "no_session_drops": 2, "ring_drops": 3,
                                            "tx_refused_radio": 4, "protocol_violations": 5}[name])


class PortTransport:
    """m17link.transport.Transport onto a FwPort, with a cable that can be unplugged and a radio that can restart."""
    is_open = False

    def __init__(self, world: "PathB"):
        self.w = world

    def open(self):
        from m17link.transport import TransportError
        if not self.w.cable:
            raise TransportError("simulated cable unplugged")
        self.is_open = True

    def close(self):
        self.is_open = False

    def write(self, data: bytes):
        from m17link.transport import TransportError
        if not self.is_open or not self.w.cable:
            raise TransportError("not open")
        self.w.port.feed(data)

    def read(self, timeout: float) -> bytes:
        from m17link.transport import TransportError
        if not self.is_open or not self.w.cable:
            raise TransportError("not open")
        b = self.w.port.read()
        if not b and timeout > 0:
            time.sleep(min(timeout, 0.002))
        return b

    def describe(self) -> str:
        return "fwport-host-build"


class PathB:
    """Gateway (real) -> Dm32SerialBackend (real) -> KISS (real SDK + real firmware port) -> scripted radio -> field handheld (real
    firmware messenger). Reverse direction the same way."""

    def __init__(self, tmp, *, fw_reliable=True, port_reliable=True, gw_meta=True, chan_mode=1, field_reliable=True, K=4.0,
                 radio=None, caps=None, messaging=None, vehicle_messenger=True, telegram=None, role=False):
        from m17link_vgw.config import load as cfg_load
        self.cfg = cfg_load(None, {"gateway": {"data_dir": str(tmp), "callsign": GW_CALL, "latitude": 31.9, "longitude": 35.0},
                                   "radio": {"backend": "dm32", "tx_enabled": True, "min_tx_gap_s": 0.1} | (radio or {}),
                                   "messaging": {"retry_backoff_s": 1.0} | (messaging or {}),
                                   "simulation": {"time_scale": 100.0}, "telegram": telegram or {"enabled": False},
                                   "voice": {"engine": "dv", "codec_mode": 3200}})
        self.port_args = dict(reliable=port_reliable, gw_meta=gw_meta, chan_mode=chan_mode, caps=caps, role=role)
        self.port = FwPort(**self.port_args)
        self.cable = True
        self.K = K
        self.field = fw.Node(addr(FW_CALL), reliable=field_reliable)
        # the vehicle radio's OWN messenger (real firmware messenger, host build). Without a gateway role declared over KISS
        # (the Gateway never declares one, see docs) it acknowledges texts addressed to the vehicle, exactly as PR #40/#45 specify.
        self.vehicle = fw.Node(addr(GW_CALL), reliable=field_reliable) if vehicle_messenger else None
        self.vehicle_host_owner = False
        self.t0 = time.monotonic()
        self.gw = None
        self.tg = None                # the Gateway's REAL Telegram service on its in-memory MockTransport (no network, no token)
        self.air_out: list = []       # packets the vehicle radio aired
        self.host_tx_log: list = []   # (monotonic time, radio armed?) for every packet the HOST made the radio air through the KISS port
        self.air_in: list = []        # packets the field handheld aired
        self._tick = None
        self.drop_air: list = []      # "to_field" / "to_gw": the next such packet is lost on air
        self.loss = {"to_field": 0.0, "to_gw": 0.0}   # random loss probability per aired packet, each direction
        self.rng = random.Random(3)
        self.lost = {"to_field": 0, "to_gw": 0}
        self.hold_field_tx = False    # the handheld's transmissions stay in the handheld (a late ack test)
        self.vehicle_legacy = False

    def vnow(self) -> int:
        return 10_000 + int((time.monotonic() - self.t0) * 1000 * self.K)

    async def start(self, *, start_gateway=True):
        from m17link_vgw.core.gateway import Gateway
        from m17link_vgw.radio.dm32 import Dm32SerialBackend
        self.be = Dm32SerialBackend(self.cfg, transport_factory=lambda: PortTransport(self), describe="fwport", device_simulated=True)
        self.gw = Gateway(self.cfg, backend=self.be, **self._tg_kw())
        self._tick = asyncio.create_task(self._run())
        if start_gateway:
            await self.gw.start()

    async def restart_gateway(self):
        await self.gw.stop()
        from m17link_vgw.core.gateway import Gateway
        from m17link_vgw.radio.dm32 import Dm32SerialBackend
        self.be = Dm32SerialBackend(self.cfg, transport_factory=lambda: PortTransport(self), describe="fwport", device_simulated=True)
        self.gw = Gateway(self.cfg, backend=self.be, **self._tg_kw())
        await self.gw.start()

    def _tg_kw(self) -> dict:
        if not self.cfg.telegram.enabled:
            return {}
        if self.tg is None:
            from m17link_vgw.telegram.transport import MockTransport
            self.tg = MockTransport()
        return {"telegram_transport": self.tg}

    def restart_radio(self):
        """The vehicle radio reboots: a fresh port (no session, not armed) on the same cable."""
        self.port.close()
        self.port = FwPort(**self.port_args)

    async def stop(self):
        if self._tick:
            self._tick.cancel()
            try:
                await self._tick
            except asyncio.CancelledError:
                pass
        if self.gw:
            await self.gw.stop()
        self.port.close()
        self.field.close()
        if self.vehicle is not None:
            self.vehicle.close()

    async def _run(self):
        gw_a, f_a = addr(GW_CALL), addr(FW_CALL)
        while True:
            await asyncio.sleep(0.02)
            self.port.poll()
            while (p := self.port.pop_air()) is not None:           # the vehicle radio airs a packet
                dst, typ, data = p
                self.air_out.append((dst, typ, data))
                self.host_tx_log.append((time.monotonic(), bool(self.port.armed())))
                if self.drop_air[:1] == ["to_field"]:
                    self.drop_air.pop(0)
                    continue
                if self.loss["to_field"] and self.rng.random() < self.loss["to_field"]:
                    self.lost["to_field"] += 1
                    continue
                if dst in (f_a, 0xFFFFFFFFFFFF):
                    self.field.set_now(self.vnow())
                    if typ == 0:
                        self.field.rx_packet(gw_a, dst, data)
                    elif typ == 5:
                        self.field.rx_sms(gw_a, dst, data[:-1].decode("utf-8", "replace") if data.endswith(b"\x00") else data.decode("utf-8", "replace"))
            if self.vehicle is not None:
                self.vehicle.set_now(self.vnow())
                self.vehicle.poll()
                while (v := self.vehicle.pop_tx()) is not None:       # the vehicle radio's messenger airs an acknowledgement
                    dst, typ, data, tok = v
                    self.vehicle.tx_result(tok, True)
                    self.air_out.append((dst, typ, data))
                    if self.drop_air[:1] == ["to_field"]:
                        self.drop_air.pop(0)
                        continue
                    if self.loss["to_field"] and self.rng.random() < self.loss["to_field"]:
                        self.lost["to_field"] += 1
                        continue
                    if dst == f_a and typ == 0:
                        self.field.set_now(self.vnow())
                        self.field.rx_packet(gw_a, dst, data)
            self.field.set_now(self.vnow())
            self.field.poll()
            while not self.hold_field_tx and (q := self.field.pop_tx()) is not None:            # the field handheld airs a packet
                dst, typ, data, tok = q
                self.field.tx_result(tok, True)
                self.air_in.append((dst, typ, data))
                if self.drop_air[:1] == ["to_gw"]:
                    self.drop_air.pop(0)
                    continue
                if self.loss["to_gw"] and self.rng.random() < self.loss["to_gw"]:
                    self.lost["to_gw"] += 1
                    continue
                if self.vehicle is not None and typ == 0 and dst == gw_a:
                    self.vehicle.set_now(self.vnow())
                    self.vehicle.set_host_owner(self.vehicle_host_owner or self.port.host_role() == 1)   # m17l_apps: set_host_owner(host_gateway())
                    self.vehicle.rx_packet(f_a, dst, data)
                self.port.air_packet(f_a, dst, bytes([typ]) + data)
