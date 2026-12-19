# SPDX-License-Identifier: MIT
"""ctypes access to the bounded C application layer (`datavoice/c/m17l_aplmin.c`), built on demand with gcc.
Used by the tests and the throughput simulation so that the code intended for the handheld, not a Python model of it,
is what gets exercised."""
from __future__ import annotations

import ctypes as C
import hashlib
import pathlib
import shutil
import subprocess
import tempfile

CDIR = pathlib.Path(__file__).resolve().parents[1] / "c"
_LIBS: dict = {}


class BuildError(RuntimeError):
    pass


def build(max_msg: int = 1024, max_frags: int = 64, opt: str = "-O2") -> C.CDLL:
    key = (max_msg, max_frags, opt)
    if key in _LIBS:
        return _LIBS[key]
    cc = shutil.which("gcc") or shutil.which("cc")
    if not cc:
        raise BuildError("no C compiler")
    src = [CDIR / "m17l_aplmin.c", CDIR / "aplmin_shim.c"]
    h = hashlib.sha1(b"".join(s.read_bytes() for s in src) + repr(key).encode()).hexdigest()[:10]
    out = pathlib.Path(tempfile.gettempdir()) / f"m17dv_aplmin_{h}.so"
    if not out.exists():
        r = subprocess.run([cc, "-shared", "-fPIC", opt, "-std=c99", f"-DAPLM_MAX_MSG={max_msg}u",
                            f"-DAPLM_MAX_FRAGS={max_frags}u", "-I", str(CDIR), *map(str, src), "-o", str(out)],
                           capture_output=True, text=True)
        if r.returncode:
            raise BuildError(r.stderr[-400:])
    L = C.CDLL(str(out))
    P = C.c_void_p
    L.shim_rx_new.restype, L.shim_rx_new.argtypes = P, [C.c_uint32, C.c_uint32]
    L.shim_rx_free.argtypes = [P]
    L.shim_rx_buf.restype, L.shim_rx_buf.argtypes = C.POINTER(C.c_uint8), [P]
    for n in ("len", "kind", "have", "count"):
        getattr(L, f"shim_rx_{n}").restype = C.c_uint32
        getattr(L, f"shim_rx_{n}").argtypes = [P]
    L.shim_rx_stat.restype, L.shim_rx_stat.argtypes = C.c_uint32, [P, C.c_int]
    L.shim_tx_new.restype = P
    L.shim_tx_free.argtypes = [P]
    L.shim_tx_done.argtypes = [P]
    L.aplm_rx_packet.argtypes = [P, C.c_uint32, C.c_uint32, C.c_char_p, C.c_size_t, C.c_char_p, C.POINTER(C.c_size_t)]
    L.aplm_rx_expire.argtypes = [P, C.c_uint32]
    L.aplm_rx_cancel.argtypes = [P]
    L.aplm_tx_begin.argtypes = [P, C.c_uint16, C.c_uint8, C.c_char_p, C.c_uint32, C.c_char_p, C.c_uint8, C.c_uint16]
    L.aplm_tx_fragment.argtypes = [P, C.c_uint16, C.c_uint8, C.c_char_p, C.c_size_t]
    L.aplm_tx_missing.argtypes = [P, C.POINTER(C.c_uint16), C.c_int]
    L.aplm_tx_on_ack.argtypes = [P, C.c_char_p, C.c_size_t]
    L.aplm_tx_cancel_packet.argtypes = [P, C.c_char_p]
    L.aplm_tx_query_packet.argtypes = [P, C.c_char_p]
    L.shim_do_new.restype, L.shim_do_free.argtypes = P, [P]
    L.shim_do_data.restype, L.shim_do_data.argtypes = C.POINTER(C.c_uint8), [P]
    L.shim_do_len.restype, L.shim_do_len.argtypes = C.c_uint32, [P]
    L.aplm_do_rx_start.argtypes = [P]
    L.aplm_do_rx_frame.argtypes = [P, C.c_uint16, C.c_char_p, C.c_int]
    L.aplm_do_frames.restype, L.aplm_do_frames.argtypes = C.c_uint32, [C.c_uint32]
    L.aplm_do_frame.argtypes = [C.c_char_p, C.c_uint32, C.c_uint32, C.c_char_p]
    L.aplm_crc16.restype, L.aplm_crc16.argtypes = C.c_uint16, [C.c_char_p, C.c_size_t]
    L.aplm_crc32.restype, L.aplm_crc32.argtypes = C.c_uint32, [C.c_char_p, C.c_size_t]
    _LIBS[key] = L
    return L


RX_RESULT = {0: "ignored", 1: "partial", 2: "complete", 3: "duplicate", 4: "rejected", 5: "cancelled"}
STAT_FIELDS = ("malformed", "rejected", "crc_fail", "dup", "stray", "completed", "evicted")
ACK_MODE, ACK_REQ = 1, 2


class CRx:
    def __init__(self, kind_mask: int = 0, ttl_ms: int = 600000, **build_kw):
        self.L = build(**build_kw)
        self.h = self.L.shim_rx_new(kind_mask, ttl_ms)
        self._ack = C.create_string_buffer(6 + 64)

    def close(self):
        if self.h:
            self.L.shim_rx_free(self.h)
            self.h = None

    def __del__(self):
        self.close()

    def packet(self, src: int, now_ms: int, p: bytes) -> tuple[str, bytes | None, bytes | None]:
        n = C.c_size_t(0)
        r = self.L.aplm_rx_packet(self.h, src, now_ms, p, len(p), self._ack, C.byref(n))
        msg = None
        if r == 2:
            msg = C.string_at(self.L.shim_rx_buf(self.h), self.L.shim_rx_len(self.h))
        return RX_RESULT[r], self._ack.raw[:n.value] if n.value else None, msg

    @property
    def kind(self) -> int:
        return self.L.shim_rx_kind(self.h)

    @property
    def stats(self) -> dict:
        return {k: self.L.shim_rx_stat(self.h, i) for i, k in enumerate(STAT_FIELDS)}

    def expire(self, now_ms: int) -> bool:
        return bool(self.L.aplm_rx_expire(self.h, now_ms))

    def cancel(self) -> None:
        self.L.aplm_rx_cancel(self.h)


class CTx:
    def __init__(self, **build_kw):
        self.L = build(**build_kw)
        self.h = self.L.shim_tx_new()
        self._keep = None
        self.count = 0

    def close(self):
        if self.h:
            self.L.shim_tx_free(self.h)
            self.h = None

    def __del__(self):
        self.close()

    def begin(self, mid: int, kind: int, data: bytes, frag_payload: int, name: bytes = b"") -> int:
        self._keep = (data, name)
        r = self.L.aplm_tx_begin(self.h, mid, kind, data, len(data), name or None, len(name), frag_payload)
        if r < 0:
            raise ValueError({-1: "too many fragments", -2: "fragment payload too small"}[r])
        self.count = r
        return r

    def fragment(self, idx: int, flags: int = 0) -> bytes:
        buf = C.create_string_buffer(4096)
        n = self.L.aplm_tx_fragment(self.h, idx, flags, buf, 4096)
        if n < 0:
            raise ValueError("fragment")
        return buf.raw[:n]

    def missing(self) -> list[int]:
        a = (C.c_uint16 * 64)()
        n = self.L.aplm_tx_missing(self.h, a, 64)
        return list(a[:n])

    def on_ack(self, p: bytes) -> int:
        return self.L.aplm_tx_on_ack(self.h, p, len(p))

    @property
    def done(self) -> bool:
        return bool(self.L.shim_tx_done(self.h))

    def cancel_packet(self) -> bytes:
        b = C.create_string_buffer(4)
        self.L.aplm_tx_cancel_packet(self.h, b)
        return b.raw

    def query_packet(self) -> bytes:
        b = C.create_string_buffer(4)
        self.L.aplm_tx_query_packet(self.h, b)
        return b.raw


def do_frames(data: bytes) -> list[bytes]:
    """DATA ONLY datagram -> 16-byte stream payloads, by the C code intended for the handheld."""
    L = build()
    n = L.aplm_do_frames(len(data))
    out = []
    for i in range(n):
        b = C.create_string_buffer(16)
        L.aplm_do_frame(data, len(data), i, b)
        out.append(b.raw)
    return out


class CDoRx:
    def __init__(self, **kw):
        self.L = build(**kw)
        self.h = self.L.shim_do_new()
        self.L.aplm_do_rx_start(self.h)

    def close(self):
        if self.h:
            self.L.shim_do_free(self.h)
            self.h = None

    def __del__(self):
        self.close()

    def start(self):
        self.L.aplm_do_rx_start(self.h)

    def frame(self, fn: int, payload: bytes, eos: bool = False):
        """-> None (more), bytes (datagram complete) or False (rejected)."""
        r = self.L.aplm_do_rx_frame(self.h, fn, payload, int(eos))
        if r == 1:
            return C.string_at(self.L.shim_do_data(self.h), self.L.shim_do_len(self.h))
        return False if r < 0 else None
