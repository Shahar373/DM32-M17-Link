# SPDX-License-Identifier: MIT
# Copyright (c) 2026 The DM32-M17-Link Authors
"""A minimal RFC 6455 WebSocket client (standard library only), enough for SDRconnect's local API.

Client side only: text and binary messages, fragmentation, ping/pong, close. No TLS (SDRconnect's API is plain
ws:// on a trusted network), no extensions, no subprotocols. Frames from the client are masked as the RFC
requires; frames from the server must not be.
"""
from __future__ import annotations

import base64
import hashlib
import os
import socket
import struct

GUID = "258EAFA5-E914-47DA-95CA-C5AB0DC85B11"
OP_CONT, OP_TEXT, OP_BIN, OP_CLOSE, OP_PING, OP_PONG = 0x0, 0x1, 0x2, 0x8, 0x9, 0xA
MAX_MESSAGE = 64 * 1024 * 1024        # 2 MS/s IQ arrives in ~400 kB messages; anything near this is a fault


class WsError(OSError):
    pass


class WsClosed(WsError):
    pass


def _mask(data: bytes, key: bytes) -> bytes:
    if not data:
        return data
    n = len(data)
    k = (key * (n // 4 + 1))[:n]
    return (int.from_bytes(data, "little") ^ int.from_bytes(k, "little")).to_bytes(n, "little")


class WebSocket:
    def __init__(self, host: str, port: int, path: str = "/", timeout: float = 5.0):
        self.host, self.port, self.path = host, port, path or "/"
        self.sock = socket.create_connection((host, port), timeout=timeout)
        self.sock.settimeout(timeout)
        self._buf = bytearray()
        self._partial: tuple[list, str | None, int] = ([], None, 0)
        self.closed = False
        try:
            self._handshake()
        except BaseException:
            self.sock.close()
            raise

    # ---- connection -------------------------------------------------------------------------------------------
    def _handshake(self) -> None:
        key = base64.b64encode(os.urandom(16)).decode()
        req = (f"GET {self.path} HTTP/1.1\r\nHost: {self.host}:{self.port}\r\nUpgrade: websocket\r\n"
               f"Connection: Upgrade\r\nSec-WebSocket-Key: {key}\r\nSec-WebSocket-Version: 13\r\n\r\n")
        self.sock.sendall(req.encode())
        while b"\r\n\r\n" not in self._buf:
            chunk = self.sock.recv(4096)
            if not chunk:
                raise WsError("connection closed during the WebSocket handshake")
            self._buf += chunk
            if len(self._buf) > 65536:
                raise WsError("WebSocket handshake response too long")
        head, _, rest = bytes(self._buf).partition(b"\r\n\r\n")
        self._buf = bytearray(rest)
        lines = head.decode("latin-1").split("\r\n")
        if len(lines[0].split()) < 2 or lines[0].split()[1] != "101":
            raise WsError(f"not a WebSocket server (answer: {lines[0][:80]!r})")
        hdr = {}
        for ln in lines[1:]:
            k, _, v = ln.partition(":")
            hdr[k.strip().lower()] = v.strip()
        if "upgrade" not in hdr.get("connection", "").lower() or hdr.get("upgrade", "").lower() != "websocket":
            raise WsError("WebSocket handshake: missing Upgrade/Connection headers")
        want = base64.b64encode(hashlib.sha1((key + GUID).encode()).digest()).decode()
        if hdr.get("sec-websocket-accept") != want:
            raise WsError("WebSocket handshake: wrong Sec-WebSocket-Accept")

    def settimeout(self, t: float | None) -> None:
        self.sock.settimeout(t)

    def _lost(self) -> None:
        """The connection is gone: release the socket (no close frame can be sent)."""
        self.closed = True
        try:
            self.sock.close()
        except OSError:
            pass

    def close(self) -> None:
        if self.closed:
            try:
                self.sock.close()
            except OSError:
                pass
            return
        try:
            self._send(OP_CLOSE, struct.pack(">H", 1000))
        except OSError:
            pass
        self.closed = True
        try:
            self.sock.close()
        except OSError:
            pass

    # ---- sending ----------------------------------------------------------------------------------------------
    def _send(self, op: int, payload: bytes) -> None:
        n = len(payload)
        b0 = 0x80 | op
        if n < 126:
            head = struct.pack(">BB", b0, 0x80 | n)
        elif n < 65536:
            head = struct.pack(">BBH", b0, 0x80 | 126, n)
        else:
            head = struct.pack(">BBQ", b0, 0x80 | 127, n)
        key = os.urandom(4)
        self.sock.sendall(head + key + _mask(payload, key))

    def send_text(self, text: str) -> None:
        self._send(OP_TEXT, text.encode("utf-8"))

    # ---- receiving --------------------------------------------------------------------------------------------
    def _fill(self, n: int) -> None:
        """Make sure n bytes are buffered (a timeout leaves the buffer intact: nothing is consumed)."""
        while len(self._buf) < n:
            try:
                chunk = self.sock.recv(max(65536, n - len(self._buf)))
            except (ConnectionResetError, ConnectionAbortedError, BrokenPipeError) as e:
                self._lost()
                raise WsClosed(f"the WebSocket connection was lost ({e.__class__.__name__})") from None
            if not chunk:
                self._lost()
                raise WsClosed("the WebSocket server closed the connection")
            self._buf += chunk

    def _frame(self) -> tuple[bool, int, bytes]:
        self._fill(2)
        b0, b1 = self._buf[0], self._buf[1]
        fin, op, masked, n = bool(b0 & 0x80), b0 & 0x0F, bool(b1 & 0x80), b1 & 0x7F
        if b0 & 0x70:
            raise WsError("WebSocket frame with reserved bits set (no extension was negotiated)")
        at = 2
        if n == 126:
            self._fill(4)
            n = struct.unpack(">H", bytes(self._buf[2:4]))[0]
            at = 4
        elif n == 127:
            self._fill(10)
            n = struct.unpack(">Q", bytes(self._buf[2:10]))[0]
            at = 10
        if n > MAX_MESSAGE:
            raise WsError(f"WebSocket frame of {n} bytes refused")
        key = b""
        if masked:
            self._fill(at + 4)
            key = bytes(self._buf[at:at + 4])
            at += 4
        self._fill(at + n)
        data = bytes(self._buf[at:at + n])
        del self._buf[:at + n]
        return fin, op, (_mask(data, key) if masked else data)

    def recv(self) -> tuple[str, bytes]:
        """Next whole message: ("text", bytes) or ("binary", bytes). Answers pings; raises WsClosed on close."""
        parts, kind, size = self._partial
        while True:
            fin, op, data = self._frame()
            if op == OP_PING:
                self._send(OP_PONG, data)
                continue
            if op == OP_PONG:
                continue
            if op == OP_CLOSE:
                try:
                    self._send(OP_CLOSE, data[:2])
                except OSError:
                    pass
                self._lost()
                raise WsClosed("the WebSocket server closed the connection")
            if op in (OP_TEXT, OP_BIN):
                if kind is not None:
                    raise WsError("WebSocket: new message inside a fragmented one")
                kind = "text" if op == OP_TEXT else "binary"
            elif op == OP_CONT:
                if kind is None:
                    raise WsError("WebSocket: continuation without a message")
            else:
                raise WsError(f"WebSocket: unknown opcode {op}")
            parts.append(data)
            size += len(data)
            if size > MAX_MESSAGE:
                raise WsError("WebSocket message too large")
            if fin:
                self._partial = ([], None, 0)
                return kind, b"".join(parts)
            self._partial = (parts, kind, size)
