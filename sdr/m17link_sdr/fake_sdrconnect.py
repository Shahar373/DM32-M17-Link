# SPDX-License-Identifier: MIT
# Copyright (c) 2026 The DM32-M17-Link Authors
"""A stand-in for SDRconnect's WebSocket API, for offline tests only. SIMULATION: it listens on 127.0.0.1 only,
answers the API 1.0.3 JSON messages the receiver uses, and streams SYNTHETIC S16 IQ (type 2 binary messages) made by
the real M17 encoder at the rate and centre it was told. It is not SDRconnect and proves nothing about SDRconnect
itself: it checks our side of the documented protocol.

Receivers are SIMULATED entries ("RSP1A (SIMULATED)" by default); their LNA ranges, antennas and serials are made up
for the tests and are not SDRplay's real values. It can switch the active receiver, drop the connection and take a
new one, and keeps the IQ scene's position across connections.
"""
from __future__ import annotations

import base64
import hashlib
import json
import socket
import struct
import threading
import time

import numpy as np

from . import synth

GUID = "258EAFA5-E914-47DA-95CA-C5AB0DC85B11"
RATES = [62500, 125000, 250000, 500000, 1000000, 2000000, 6000000, 8000000, 10000000]


class FakeSdrConnect:
    def __init__(self, items: list[dict], *, channel_hz: float = 433_475_000.0, port: int = 0,
                 msgs_per_s: float = 20.0, realtime: bool = True, can_control: bool = True,
                 devices: str = "RSP1A (SIMULATED)", seed: int = 1, drop_after_s: float | None = None,
                 retune_after_s: float | None = None, chunk_ms: float | None = None, active: str | None = None,
                 caps: dict | None = None, switch_device_after_s: tuple[float, str] | None = None,
                 disconnect_after_s: float | None = None):
        self.items, self.channel = items, channel_hz
        self.msgs_per_s, self.realtime, self.seed = msgs_per_s, realtime, seed
        self.drop_after_s, self.retune_after_s = drop_after_s, retune_after_s
        self.switch_device_after_s, self.disconnect_after_s = switch_device_after_s, disconnect_after_s
        names = [d.strip() for d in devices.split(",") if d.strip()]
        # made-up capabilities per simulated receiver: {name: {"lna_max", "antennas", "serial"}}
        self.caps = caps or {n: {"lna_max": 9, "antennas": "Antenna A", "serial": f"SIM{i:04d}"}
                             for i, n in enumerate(names)}
        self.props = {"api_version": "1.0.3", "valid_devices": devices,
                      "active_device": (names[0] if names else "") if active is None else active,
                      "can_control": "true" if can_control else "false", "started": "false",
                      "device_sample_rate": "2000000", "device_center_frequency": "100000000",
                      "lna_state": "0", "lna_state_min": "0", "lna_state_max": "9",
                      "valid_antennas": "Antenna A", "active_antenna": "Antenna A", "overload": "false"}
        self._apply_caps()
        self.connections = 0
        self._scene = None             # (key, z, pos): the scene survives a dropped connection
        self.srv = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        self.srv.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        self.srv.bind(("127.0.0.1", port))
        self.srv.listen(2)
        self.port = self.srv.getsockname()[1]
        self.log: list[dict] = []
        self.sent_samples = 0
        self._stop = threading.Event()
        self._t = threading.Thread(target=self._serve, name="fake-sdrconnect", daemon=True)
        self._t.start()

    def _apply_caps(self):
        c = self.caps.get(self.props["active_device"], {})
        self.props["lna_state_max"] = str(c.get("lna_max", 9))
        self.props["valid_antennas"] = c.get("antennas", "")
        self.props["active_antenna"] = (c.get("antennas", "").split(",")[0]).strip()

    def _select(self, c, name: str):
        if name in self.caps and name != self.props["active_device"]:
            self.props["active_device"] = name
            self._apply_caps()
            self._push(c, "active_device")

    def close(self):
        self._stop.set()
        try:
            self.srv.close()
        except OSError:
            pass
        self._t.join(timeout=3)

    # ---- tiny server-side WebSocket --------------------------------------------------------------------------
    @staticmethod
    def _frame(op: int, payload: bytes) -> bytes:
        n = len(payload)
        if n < 126:
            h = struct.pack(">BB", 0x80 | op, n)
        elif n < 65536:
            h = struct.pack(">BBH", 0x80 | op, 126, n)
        else:
            h = struct.pack(">BBQ", 0x80 | op, 127, n)
        return h + payload

    def _recv_frames(self, c: socket.socket, buf: bytearray) -> list[tuple[int, bytes]]:
        out = []
        while len(buf) >= 2:
            n, at = buf[1] & 0x7F, 2
            if n == 126:
                if len(buf) < 4:
                    break
                n, at = struct.unpack(">H", bytes(buf[2:4]))[0], 4
            elif n == 127:
                if len(buf) < 10:
                    break
                n, at = struct.unpack(">Q", bytes(buf[2:10]))[0], 10
            if len(buf) < at + 4 + n:
                break
            key = bytes(buf[at:at + 4])
            data = bytes(b ^ key[i % 4] for i, b in enumerate(buf[at + 4:at + 4 + n]))
            out.append((buf[0] & 0x0F, data))
            del buf[:at + 4 + n]
        return out

    def _serve(self):
        self.srv.settimeout(0.2)
        while not self._stop.is_set():
            try:
                c, _ = self.srv.accept()
            except (TimeoutError, OSError):
                continue
            try:
                self._client(c)
            except OSError:
                pass
            finally:
                c.close()

    def _push(self, c, prop):
        # the client socket is non-blocking between reads: send in blocking mode, as the IQ path does, or a full
        # send buffer (smaller on Windows) raises BlockingIOError and ends the stream
        c.setblocking(True)
        try:
            c.sendall(self._frame(1, json.dumps({"event_type": "property_changed", "property": prop,
                                                 "device": "primary", "value": self.props[prop]}).encode()))
        finally:
            c.setblocking(False)

    def _client(self, c: socket.socket):
        self.connections += 1
        req = b""
        while b"\r\n\r\n" not in req:
            d = c.recv(4096)
            if not d:
                return                       # a plain TCP probe, or a client that gave up
            req += d
        key = [ln.split(":", 1)[1].strip() for ln in req.decode().split("\r\n") if ln.lower().startswith(
            "sec-websocket-key")][0]
        acc = base64.b64encode(hashlib.sha1((key + GUID).encode()).digest()).decode()
        c.sendall(("HTTP/1.1 101 Switching Protocols\r\nUpgrade: websocket\r\nConnection: Upgrade\r\n"
                   f"Sec-WebSocket-Accept: {acc}\r\n\r\n").encode())
        c.setblocking(False)
        buf = bytearray()
        streaming = False
        z = None
        pos = 0
        t0 = None
        retuned = False
        while not self._stop.is_set():
            try:
                d = c.recv(65536)
                if not d:
                    return
                buf += d
            except BlockingIOError:
                pass
            for op, data in self._recv_frames(c, buf):
                if op == 8:
                    return
                if op != 1:
                    continue
                m = json.loads(data)
                self.log.append(m)
                et, p, v = m.get("event_type"), m.get("property"), m.get("value")
                if et == "get_property" and p in self.props:
                    c.setblocking(True)
                    c.sendall(self._frame(1, json.dumps({"event_type": "get_property_response", "property": p,
                                                         "device": "primary", "value": self.props[p]}).encode()))
                    c.setblocking(False)
                elif et == "set_property" and p in self.props:
                    if p == "device_sample_rate" and int(float(v)) not in RATES:
                        continue                       # refused silently, as observed on real SDRconnect
                    if self.props[p] != v:
                        self.props[p] = v
                        self._push(c, p)
                elif et == "selected_device_name":
                    self._select(c, v)
                elif et == "selected_device_serial":
                    for n, cp in self.caps.items():
                        if cp.get("serial") == v:
                            self._select(c, n)
                elif et == "device_stream_enable":
                    self.props["started"] = v
                elif et == "iq_stream_enable":
                    streaming = v == "true"
                    if streaming:
                        rate = float(self.props["device_sample_rate"])
                        off = self.channel - float(self.props["device_center_frequency"])
                        key = (rate, off)
                        if self._scene and self._scene[0] == key:
                            z, pos = self._scene[1], self._scene[2]       # a new connection continues the scene
                        else:
                            z, pos = synth.scene(self.items, rate, off, seed=self.seed), 0
                        t0 = time.time() - pos / rate
            if streaming and z is not None and self.props["started"] == "true":
                rate = float(self.props["device_sample_rate"])
                per = int(rate / self.msgs_per_s)
                due = t0 + (pos + per) / rate if self.realtime else 0
                if time.time() >= due and pos < len(z):
                    if self.disconnect_after_s is not None and pos / rate >= self.disconnect_after_s:
                        self.disconnect_after_s = None
                        self._scene = ((rate, self.channel - float(self.props["device_center_frequency"])), z, pos)
                        return                                    # SDRconnect closed or crashed: socket goes
                    if self.switch_device_after_s is not None and pos / rate >= self.switch_device_after_s[0]:
                        name = self.switch_device_after_s[1]
                        self.switch_device_after_s = None
                        self._select(c, name)
                        continue
                    if self.drop_after_s is not None and pos / rate >= self.drop_after_s:
                        self.drop_after_s = None
                        pos += int(rate * 0.8)                  # 0.8 s never delivered: a server-side drop
                        t0 -= 0.8
                        time.sleep(0.8)
                        continue
                    if self.retune_after_s is not None and not retuned and pos / rate >= self.retune_after_s:
                        retuned = True
                        self.props["device_center_frequency"] = str(int(float(
                            self.props["device_center_frequency"]) + 10_000))
                        self._push(c, "device_center_frequency")
                        n = np.arange(len(z) - pos)
                        z = z.copy()
                        z[pos:] *= np.exp(-2j * np.pi * 10_000 * n / rate).astype(np.complex64)
                    chunk = z[pos:pos + per]
                    pos += len(chunk)
                    self._scene = ((rate, self.channel - float(self.props["device_center_frequency"])), z, pos)
                    q = synth.to_int16(chunk)
                    c.setblocking(True)
                    c.sendall(self._frame(2, struct.pack("<H", 2) + q.tobytes()))
                    c.setblocking(False)
                    self.sent_samples += len(chunk)
                    continue
            time.sleep(0.002)
