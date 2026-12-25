# SPDX-License-Identifier: MIT
"""ctypes wrapper of the REAL firmware messenger (see fwnode.c). Built on demand with gcc from the firmware sources of a
checkout (SI_TREE; default: this repository). Two builds: reliable (M17L_RELIABLE=1) and legacy (0)."""
from __future__ import annotations

import ctypes as C
import hashlib
import os
import pathlib
import subprocess
import tempfile

HERE = pathlib.Path(__file__).resolve().parent
STATE = {0: "QUEUED", 1: "SENDING", 2: "SENT", 3: "DELIVERED", 4: "FAILED", 5: "AWAITING", 6: "REJECTED", 7: "UNKNOWN",
         8: "EXPIRED"}
SRC = ["m17l_vd.c", "m17l_msgr.c", "m17l_quick.c", "m17l_lq.c"]
_libs: dict = {}


def tree() -> pathlib.Path:
    return pathlib.Path(os.environ.get("SI_TREE") or HERE.parents[2])


def available() -> bool:
    return (tree() / "firmware/apps/m17l_msgr.c").exists()


def has_reliable_source() -> bool:
    h = tree() / "firmware/apps/m17l_msgr.h"
    return h.exists() and "M17L_REL_MAX_TRIES" in h.read_text()


def load(reliable: bool):
    key = (str(tree()), reliable)
    if key in _libs:
        return _libs[key]
    apps = tree() / "firmware/apps"
    tag = hashlib.sha1(f"{key}".encode()).hexdigest()[:8]
    out = pathlib.Path(tempfile.gettempdir()) / f"fwnode_{tag}.so"
    part = out.with_name(f"{out.name}.{os.getpid()}")      # built aside, then moved in one step: test processes run side by side
    hdr = (apps / "m17l_msgr.h").read_text()
    host_owner = ["-DSI_HOST_OWNER=1"] if "ack_host_owned" in hdr and "host_owner" in hdr else []
    cmd = ["gcc", "-shared", "-fPIC", "-O1", "-std=gnu11", f"-DM17L_RELIABLE={int(reliable)}", *host_owner, "-I", str(apps),
           str(HERE / "fwnode.c"), *[str(apps / s) for s in SRC], "-o", str(part)]
    r = subprocess.run(cmd, capture_output=True, text=True)
    if r.returncode:
        raise RuntimeError("fwnode build failed:\n" + r.stderr[-1500:])
    os.replace(part, out)
    lib = C.CDLL(str(out))
    lib.fw_new.restype = C.c_void_p
    lib.fw_new.argtypes = [C.c_uint64, C.c_int, C.c_int]
    for n, a in (("fw_free", [C.c_void_p]), ("fw_set_now", [C.c_void_p, C.c_uint32]), ("fw_set_busy", [C.c_void_p, C.c_int]),
                 ("fw_poll", [C.c_void_p]), ("fw_tx_result", [C.c_void_p, C.c_uint32, C.c_int]),
                 ("fw_rx_sms", [C.c_void_p, C.c_uint64, C.c_uint64, C.c_char_p])):
        getattr(lib, n).argtypes = a
    lib.fw_send_text.restype = C.c_uint32
    lib.fw_send_text.argtypes = [C.c_void_p, C.c_uint64, C.c_char_p]
    lib.fw_pop_tx.restype = C.c_int
    lib.fw_pop_tx.argtypes = [C.c_void_p, C.POINTER(C.c_uint64), C.POINTER(C.c_uint8), C.c_char_p, C.POINTER(C.c_uint32)]
    lib.fw_rx_packet.restype = C.c_int
    lib.fw_rx_packet.argtypes = [C.c_void_p, C.c_uint64, C.c_uint64, C.c_char_p, C.c_size_t]
    lib.fw_sent_count.restype = C.c_int
    lib.fw_sent_count.argtypes = [C.c_void_p]
    lib.fw_sent_at.restype = C.c_int
    lib.fw_sent_at.argtypes = [C.c_void_p, C.c_uint, C.POINTER(C.c_uint32)] + [C.POINTER(C.c_int)] * 4
    lib.fw_inbox_count.restype = C.c_int
    lib.fw_inbox_count.argtypes = [C.c_void_p]
    lib.fw_inbox_text.restype = C.c_int
    lib.fw_inbox_text.argtypes = [C.c_void_p, C.c_uint, C.c_char_p, C.c_size_t, C.POINTER(C.c_uint64)]
    lib.fw_busy.restype = C.c_int
    lib.fw_busy.argtypes = [C.c_void_p]
    lib.fw_set_host_owner.restype = C.c_int
    lib.fw_set_host_owner.argtypes = [C.c_void_p, C.c_int]
    lib.fw_counter.restype = C.c_uint32
    lib.fw_counter.argtypes = [C.c_void_p, C.c_int]
    _libs[key] = lib
    return lib


COUNTERS = {"rx_dup": 0, "tx_packets": 1, "rx_acks": 2, "rx_vd": 3, "tx_refused": 4, "retries": 5, "acks_tx": 6,
            "late_acks": 7, "dup_reacked": 8, "deferred": 9, "unknown": 10, "stray_acks": 11, "ack_fallback": 12,
            "ack_host_owned": 13}


class Node:
    """One handheld's messenger (the firmware's code). `now_ms` is the radio's clock (virtual)."""

    def __init__(self, addr: int, *, reliable: bool = True, receipts: bool = True, ask_receipt: bool = True):
        self.lib = load(reliable)
        self.addr, self.reliable = addr, reliable
        self.h = self.lib.fw_new(addr, int(receipts), int(ask_receipt))

    def close(self):
        if self.h:
            self.lib.fw_free(self.h)
            self.h = None

    def set_now(self, ms: int):
        self.lib.fw_set_now(self.h, ms & 0xFFFFFFFF)

    def set_busy(self, b: bool):
        self.lib.fw_set_busy(self.h, int(b))

    def poll(self):
        self.lib.fw_poll(self.h)

    def send_text(self, dst: int, text: str) -> int:
        return self.lib.fw_send_text(self.h, dst, text.encode("utf-8"))

    def pop_tx(self):
        """-> (dst, m17_type, data, token) or None. The messenger handed it to the radio."""
        dst, typ, tok = C.c_uint64(), C.c_uint8(), C.c_uint32()
        buf = C.create_string_buffer(300)
        n = self.lib.fw_pop_tx(self.h, C.byref(dst), C.byref(typ), buf, C.byref(tok))
        return None if n < 0 else (dst.value, typ.value, buf.raw[:n], tok.value)

    def tx_result(self, tok: int, sent: bool = True):
        self.lib.fw_tx_result(self.h, tok, int(sent))

    def rx_packet(self, src: int, dst: int, data: bytes) -> bool:
        return bool(self.lib.fw_rx_packet(self.h, src, dst, data, len(data)))

    def rx_sms(self, src: int, dst: int, text: str):
        self.lib.fw_rx_sms(self.h, src, dst, text.encode("utf-8"))

    def sent(self):
        out = []
        loc, st, tr, wi, de = C.c_uint32(), C.c_int(), C.c_int(), C.c_int(), C.c_int()
        for i in range(self.lib.fw_sent_count(self.h)):
            self.lib.fw_sent_at(self.h, i, C.byref(loc), C.byref(st), C.byref(tr), C.byref(wi), C.byref(de))
            out.append({"local": loc.value, "state": STATE.get(st.value, st.value), "tries": tr.value, "wire": wi.value,
                        "defers": de.value})
        return out

    def last_sent(self):
        s = self.sent()
        return s[0] if s else None

    def inbox(self):
        out = []
        buf, peer = C.create_string_buffer(300), C.c_uint64()
        for i in range(self.lib.fw_inbox_count(self.h)):
            self.lib.fw_inbox_text(self.h, i, buf, 300, C.byref(peer))
            out.append((buf.value.decode("utf-8", "replace"), peer.value))
        return out

    def set_host_owner(self, on: bool) -> bool:
        """A Gateway-role host is attached to this radio (PR #45): the radio must not acknowledge. False on older firmware."""
        return bool(self.lib.fw_set_host_owner(self.h, int(on)))

    def busy(self) -> bool:
        return bool(self.lib.fw_busy(self.h))

    def counter(self, name: str) -> int:
        return self.lib.fw_counter(self.h, COUNTERS[name])
