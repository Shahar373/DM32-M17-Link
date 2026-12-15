# SPDX-License-Identifier: MIT
"""ctypes bindings to the M17Link Core C library (libm17link).

All protocol work happens in C; this module only marshals data.
Set M17LINK_LIB to the shared library path, otherwise the build tree is
searched (build/core/libm17link.so, .dylib or m17link.dll), after the package's own
directory (the Windows package puts libm17link.dll there).
"""
from __future__ import annotations

import ctypes as C
import os
import pathlib
import sys

_ROOT = pathlib.Path(__file__).resolve().parents[4]


def _find_lib() -> str:
    env = os.environ.get("M17LINK_LIB")
    if env:
        return env
    names = {"win32": ["m17link.dll", "libm17link.dll"], "darwin": ["libm17link.dylib"]}.get(
        sys.platform, ["libm17link.so"])
    here = pathlib.Path(__file__).resolve().parent     # a packaged SDK carries the library beside it
    for n in names:
        if (here / n).exists():
            return str(here / n)
    for b in ("build", "build-release", "build/Release", "out"):
        for n in names:
            for sub in ("core", "core/Release", ""):
                p = _ROOT / b / sub / n
                if p.exists():
                    return str(p)
    raise OSError("libm17link not found; build with cmake or set M17LINK_LIB")


lib = C.CDLL(_find_lib())
u8p = C.POINTER(C.c_uint8)
u16p = C.POINTER(C.c_uint16)
i8p = C.POINTER(C.c_int8)

PAYLOAD_BITS = 368
FRAME_BITS = 384


class Stages(C.Structure):
    _fields_ = [("type1", C.c_uint8 * 256), ("n_type1", C.c_size_t),
                ("type2", C.c_uint8 * 512), ("n_type2", C.c_size_t),
                ("type3", C.c_uint8 * 368), ("type4", C.c_uint8 * 368),
                ("randomized", C.c_uint8 * 368), ("lich_encoded", C.c_uint8 * 96)]


class FecStats(C.Structure):
    _fields_ = [("viterbi_metric", C.c_uint32), ("corrected_bits", C.c_int)]


class StreamFrame(C.Structure):
    _fields_ = [("lich", C.c_uint8 * 6), ("lich_ok", C.c_bool), ("lich_errors", C.c_int),
                ("lich_cnt", C.c_uint8), ("fn", C.c_uint16), ("payload", C.c_uint8 * 16),
                ("fec", FecStats)]


class PacketFrame(C.Structure):
    _fields_ = [("chunk", C.c_uint8 * 25), ("eof", C.c_bool), ("counter", C.c_uint8), ("fec", FecStats)]


class PacketRx(C.Structure):
    _fields_ = [("buf", C.c_uint8 * (33 * 25)), ("len", C.c_size_t), ("next", C.c_int),
                ("complete", C.c_bool), ("crc_ok", C.c_bool), ("error", C.c_bool)]


class BertRx(C.Structure):
    _fields_ = [("lfsr", C.c_uint16), ("good_run", C.c_int), ("synced", C.c_bool),
                ("window", C.c_uint8 * 128), ("win_pos", C.c_int), ("win_fill", C.c_int),
                ("win_errors", C.c_int), ("bits_counted", C.c_uint64), ("errors_counted", C.c_uint64),
                ("resyncs", C.c_uint32)]


class Prbs9(C.Structure):
    _fields_ = [("state", C.c_uint16)]


def _sig(name, res, *args):
    f = getattr(lib, name)
    f.restype = res
    f.argtypes = list(args)
    return f


_sig("m17_crc16", C.c_uint16, u8p, C.c_size_t)
_sig("m17_addr_encode", C.c_int, C.c_char_p, C.POINTER(C.c_uint64))
_sig("m17_addr_decode", C.c_int, C.c_uint64, C.c_char_p, C.c_size_t)
_sig("m17_addr_category_name", C.c_char_p, C.c_int)
_sig("m17_golay24_encode", C.c_uint32, C.c_uint16)
_sig("m17_golay24_decode", C.c_uint16, C.c_uint32, C.POINTER(C.c_int))
_sig("m17_conv_encode", None, u8p, C.c_size_t, u8p)
_sig("m17_puncture", C.c_size_t, u8p, C.c_size_t, C.c_int, u8p)
_sig("m17_depuncture_soft", C.c_size_t, u16p, C.c_size_t, C.c_int, u16p, C.c_size_t)
_sig("m17_viterbi_decode_soft", C.c_uint32, u16p, C.c_size_t, u8p)
_sig("m17_interleave", None, u8p, u8p)
_sig("m17_deinterleave", None, u8p, u8p)
_sig("m17_randomize", None, u8p)
_sig("m17_bits_to_symbols", None, u8p, C.c_size_t, i8p)
_sig("m17_symbols_to_bits", None, i8p, C.c_size_t, u8p)
_sig("m17_encode_lsf", None, u8p, u8p, C.POINTER(Stages))
_sig("m17_encode_stream", None, u8p, C.c_uint16, u8p, u8p, C.POINTER(Stages))
_sig("m17_lich_from_lsf", None, u8p, C.c_uint8, u8p)
_sig("m17_encode_packet_frame", None, u8p, C.c_bool, C.c_uint8, u8p, C.POINTER(Stages))
_sig("m17_encode_bert_frame", None, u8p, u8p, C.POINTER(Stages))
_sig("m17_preamble_symbols", None, C.c_bool, i8p)
_sig("m17_eot_symbols", None, i8p)
_sig("m17_frame_bits_to_soft", C.c_uint16, u8p, u16p)
_sig("m17_decode_lsf", C.c_bool, u16p, u8p, C.POINTER(FecStats))
_sig("m17_decode_stream", None, u16p, C.POINTER(StreamFrame))
_sig("m17_decode_packet_frame", None, u16p, C.POINTER(PacketFrame))
_sig("m17_decode_bert_frame", None, u16p, u8p, C.POINTER(FecStats))
_sig("m17_dts_encode", C.c_int, C.c_uint32, u8p)
_sig("m17_dts_decode", C.c_int, u8p, C.c_size_t, C.POINTER(C.c_uint32))
_sig("m17_packet_split", C.c_int, u8p, C.c_size_t, u8p, C.POINTER(C.c_bool), u8p)
_sig("m17_packet_rx_reset", None, C.POINTER(PacketRx))
_sig("m17_packet_rx_push", C.c_bool, C.POINTER(PacketRx), C.POINTER(PacketFrame))
_sig("m17_prbs9_init", None, C.POINTER(Prbs9))
_sig("m17_prbs9_next", C.c_uint8, C.POINTER(Prbs9))
_sig("m17_bert_rx_init", None, C.POINTER(BertRx))
_sig("m17_bert_rx_push", None, C.POINTER(BertRx), C.c_uint8)


# ---- helpers ---------------------------------------------------------------
def buf(data, ctype=C.c_uint8, n=None):
    n = len(data) if n is None else n
    a = (ctype * max(n, 1))()
    for i, v in enumerate(data):
        a[i] = v
    return a


def bytes_to_bits(b: bytes, nbits: int | None = None) -> list[int]:
    nbits = len(b) * 8 if nbits is None else nbits
    return [(b[i >> 3] >> (7 - (i & 7))) & 1 for i in range(nbits)]


def bits_to_bytes(bits) -> bytes:
    out = bytearray((len(bits) + 7) // 8)
    for i, v in enumerate(bits):
        if v:
            out[i >> 3] |= 0x80 >> (i & 7)
    return bytes(out)


def crc16(data: bytes) -> int:
    return lib.m17_crc16(buf(data), len(data))


def addr_encode(text: str) -> int | None:
    v = C.c_uint64()
    return v.value if lib.m17_addr_encode(text.encode(), C.byref(v)) == 0 else None


def addr_decode(addr: int) -> tuple[str, str]:
    s = C.create_string_buffer(16)
    cat = lib.m17_addr_decode(addr, s, 16)
    return s.value.decode(), lib.m17_addr_category_name(cat).decode()


def encode_lsf(lsf30: bytes):
    fr = (C.c_uint8 * 384)()
    st = Stages()
    lib.m17_encode_lsf(buf(lsf30), fr, C.byref(st))
    return list(fr), st


def lsf_bytes(dst: int, src: int, type_: int, meta: bytes = bytes(14)) -> bytes:
    body = dst.to_bytes(6, "big") + src.to_bytes(6, "big") + type_.to_bytes(2, "big") + meta
    return body + crc16(body).to_bytes(2, "big")


def frame_soft(frame_bits) -> tuple[int, object]:
    soft = (C.c_uint16 * 368)()
    sync = lib.m17_frame_bits_to_soft(buf(frame_bits, n=384), soft)
    return sync, soft


def symbols_to_bits(syms) -> list[int]:
    out = (C.c_uint8 * (2 * len(syms)))()
    lib.m17_symbols_to_bits(buf(syms, C.c_int8), len(syms), out)
    return list(out)


def bits_to_symbols(bits) -> list[int]:
    out = (C.c_int8 * (len(bits) // 2))()
    lib.m17_bits_to_symbols(buf(bits), len(bits), out)
    return list(out)


# ---- receiver (rx.h) --------------------------------------------------------
EV_SYNC, EV_LSF, EV_STREAM, EV_PACKET_FRAME, EV_PACKET, EV_BERT, EV_EOT, EV_LOST = range(1, 9)
FT_NAMES = {0: "none", 1: "lsf", 2: "stream", 3: "packet", 4: "bert", 5: "eot"}
EV_NAMES = {EV_SYNC: "sync", EV_LSF: "lsf", EV_STREAM: "stream", EV_PACKET_FRAME: "packet_frame",
            EV_PACKET: "packet", EV_BERT: "bert", EV_EOT: "eot", EV_LOST: "lost"}


class RxConfig(C.Structure):
    _fields_ = [("sample_rate", C.c_double), ("sps", C.c_int), ("matched_filter", C.c_bool),
                ("rrc_span", C.c_int), ("sync_threshold", C.c_float), ("track_threshold", C.c_float),
                ("invert", C.c_bool)]


class Event(C.Structure):
    _fields_ = [("type", C.c_int), ("frame_type", C.c_int), ("sample_index", C.c_uint64),
                ("sync_error", C.c_float), ("gain", C.c_float), ("offset", C.c_float),
                ("lsf", C.c_uint8 * 30), ("lsf_crc_ok", C.c_bool), ("lsf_from_lich", C.c_bool),
                ("lsf_complete_frame", C.c_int), ("stream", StreamFrame), ("stream_index", C.c_uint32), ("trusted", C.c_bool),
                ("packet_frame", PacketFrame), ("packet_data", u8p), ("packet_len", C.c_size_t),
                ("packet_crc_ok", C.c_bool), ("bert", C.c_uint8 * 197), ("bert_synced", C.c_bool),
                ("bert_bits", C.c_uint64), ("bert_errors", C.c_uint64), ("fec", FecStats),
                ("symbols", C.POINTER(C.c_float))]


class RxCounters(C.Structure):
    _fields_ = [("samples", C.c_uint64), ("syncs_acquired", C.c_uint64), ("sync_lost", C.c_uint64),
                ("frames", C.c_uint64 * 6), ("lsf_crc_fail", C.c_uint64), ("lich_fail", C.c_uint64),
                ("packets_ok", C.c_uint64), ("packets_crc_fail", C.c_uint64),
                ("packets_seq_error", C.c_uint64), ("packets_discarded", C.c_uint64), ("frames_untrusted", C.c_uint64), ("coasted_frames", C.c_uint64), ("fec_corrected_bits", C.c_uint64),
                ("fec_total_bits", C.c_uint64)]


EventCB = C.CFUNCTYPE(None, C.POINTER(Event), C.c_void_p)
_sig("m17_rx_default_config", None, C.POINTER(RxConfig), C.c_double)
_sig("m17_rx_new", C.c_void_p, C.POINTER(RxConfig), EventCB, C.c_void_p)
_sig("m17_rx_free", None, C.c_void_p)
_sig("m17_rx_reset", None, C.c_void_p)
_sig("m17_rx_feed", None, C.c_void_p, C.POINTER(C.c_float), C.c_size_t)
_sig("m17_rx_flush", None, C.c_void_p)
_sig("m17_rx_counters", C.POINTER(RxCounters), C.c_void_p)


def event_to_dict(e: Event) -> dict:
    d = {"event": EV_NAMES.get(e.type, str(e.type)), "frame_type": FT_NAMES.get(e.frame_type),
         "sample": e.sample_index, "sync_error": round(e.sync_error, 4), "offset": round(e.offset, 2)}
    if e.type == EV_LSF:
        d.update(lsf=bytes(e.lsf).hex(), crc_ok=e.lsf_crc_ok, from_lich=e.lsf_from_lich,
                 complete_frame=e.lsf_complete_frame)
    elif e.type == EV_STREAM:
        s = e.stream
        d.update(fn=s.fn & 0x7FFF, fn_raw=s.fn, eos=bool(s.fn & 0x8000), payload=bytes(s.payload).hex(),
                 lich_ok=s.lich_ok, lich_cnt=s.lich_cnt, lich=bytes(s.lich).hex(), index=e.stream_index, trusted=e.trusted)
    elif e.type == EV_PACKET_FRAME:
        p = e.packet_frame
        d.update(eof=p.eof, counter=p.counter, chunk=bytes(p.chunk).hex())
    elif e.type == EV_PACKET:
        d.update(data=C.string_at(e.packet_data, e.packet_len).hex(), crc_ok=e.packet_crc_ok,
                 # the LSF of this packet's own session (m17_rx.c clears it on every new lock): attribute by this,
                 # never by an LSF heard earlier
                 lsf=bytes(e.lsf).hex() if e.lsf_crc_ok else None, lsf_crc_ok=bool(e.lsf_crc_ok))
    elif e.type == EV_BERT:
        d.update(bits=bits_to_bytes(list(e.bert)).hex(), synced=e.bert_synced,
                 bert_bits=e.bert_bits, bert_errors=e.bert_errors)
    if e.type in (EV_LSF, EV_STREAM, EV_PACKET_FRAME, EV_BERT):
        d["fec_corrected"] = e.fec.corrected_bits
    return d


def _np_floats(x):
    """(float pointer, float count) for a C-contiguous numpy float32 or complex64 array, else (None, 0).

    Avoids the element-by-element copy into array.array, which is far too slow for live SDR rates."""
    dt = getattr(x, "dtype", None)
    if dt is None or getattr(x, "ctypes", None) is None:
        return None, 0
    import numpy as np
    if dt == np.complex64:
        x = np.ascontiguousarray(x).view(np.float32)
    elif dt != np.float32:
        x = np.ascontiguousarray(x, dtype=np.float32)
    else:
        x = np.ascontiguousarray(x)
    return x.ctypes.data_as(C.POINTER(C.c_float)), int(x.size)


class Receiver:
    """Push float samples (deviation in Hz, or symbol values with sps=1); collect events."""

    def __init__(self, sample_rate: float = 48000.0, sps: int | None = None, matched_filter=None,
                 invert=False, on_event=None, keep_events: bool = True):
        cfg = RxConfig()
        lib.m17_rx_default_config(C.byref(cfg), sample_rate)
        if sps is not None:
            cfg.sps = sps
        if matched_filter is not None:
            cfg.matched_filter = matched_filter
        cfg.invert = invert
        self.events: list[dict] = []
        self._user = on_event
        self._keep = keep_events      # False for long-running receivers: events go to on_event only

        def _cb(ev, _u):
            d = event_to_dict(ev.contents)
            if self._user:
                self._user(d, ev.contents)
            if self._keep:
                self.events.append(d)

        self._cb = EventCB(_cb)
        self._h = lib.m17_rx_new(C.byref(cfg), self._cb, None)
        if not self._h:
            raise ValueError("invalid receiver configuration")

    def feed(self, samples):
        p, n = _np_floats(samples)
        if p is not None:
            if n:
                lib.m17_rx_feed(self._h, p, n)
            return
        import array
        a = samples if isinstance(samples, array.array) else array.array("f", samples)
        p = (C.c_float * len(a)).from_buffer(a) if len(a) else None
        if p is not None:
            lib.m17_rx_feed(self._h, p, len(a))

    def flush(self):
        lib.m17_rx_flush(self._h)

    def counters(self) -> dict:
        c = lib.m17_rx_counters(self._h).contents
        return {k: (list(getattr(c, k)) if k == "frames" else getattr(c, k)) for k, _ in c._fields_}

    def close(self):
        if self._h:
            lib.m17_rx_free(self._h)
            self._h = None

    def __del__(self):
        try:
            self.close()
        except Exception:
            pass


# ---- transmit side (tx.h): produces samples only ---------------------------
_sig("m17_tx_stream_symbols", C.c_size_t, u8p, u8p, C.c_size_t, i8p, C.c_size_t)
_sig("m17_tx_packet_symbols", C.c_size_t, u8p, u8p, C.c_size_t, i8p, C.c_size_t)
_sig("m17_tx_bert_symbols", C.c_size_t, C.c_size_t, i8p, C.c_size_t)
_sig("m17_modulate_baseband", C.c_size_t, i8p, C.c_size_t, C.c_int, C.POINTER(C.c_float), C.c_size_t)
_sig("m17_fm_iq", None, C.POINTER(C.c_float), C.c_size_t, C.c_double, C.c_double,
     C.POINTER(C.c_double), C.POINTER(C.c_float))
_sig("m17_fm_discriminate", None, C.POINTER(C.c_float), C.c_size_t, C.c_double, C.POINTER(C.c_float),
     C.POINTER(C.c_float))


# ---- complex IQ front end (iq.h) ------------------------------------------------
class IqConfig(C.Structure):
    _fields_ = [("sample_rate", C.c_double), ("tune_offset_hz", C.c_double), ("channel_bw_hz", C.c_double)]


_sig("m17_iq_rx_new", C.c_void_p, C.POINTER(IqConfig), C.POINTER(RxConfig), EventCB, C.c_void_p)
_sig("m17_iq_rx_free", None, C.c_void_p)
_sig("m17_iq_rx_feed", None, C.c_void_p, C.POINTER(C.c_float), C.c_size_t)
_sig("m17_iq_rx_flush", None, C.c_void_p)
_sig("m17_iq_rx_inner", C.c_void_p, C.c_void_p)
_sig("m17_iq_rx_channel_power", C.c_double, C.c_void_p)


class IqReceiver(Receiver):
    """Complex IQ (interleaved float32) -> tune, filter, decimate, discriminate -> M17 receiver."""

    def __init__(self, sample_rate: float, tune_offset_hz: float = 0.0, channel_bw_hz: float = 0.0,
                 invert=False, on_event=None, keep_events: bool = True):
        qc = IqConfig(sample_rate, tune_offset_hz, channel_bw_hz)
        rc = RxConfig()
        lib.m17_rx_default_config(C.byref(rc), 48000.0)
        rc.invert = invert
        self.events = []
        self._user = on_event
        self._keep = keep_events

        def _cb(ev, _u):
            d = event_to_dict(ev.contents)
            if self._user:
                self._user(d, ev.contents)
            if self._keep:
                self.events.append(d)

        self._cb = EventCB(_cb)
        self._q = lib.m17_iq_rx_new(C.byref(qc), C.byref(rc), self._cb, None)
        if not self._q:
            raise ValueError("invalid IQ configuration")
        self._h = lib.m17_iq_rx_inner(self._q)

    def feed(self, iq):
        """iq: interleaved float32 I,Q values (length 2*n), or a numpy complex64 / float32 array (no copy)."""
        p, n = _np_floats(iq)
        if p is not None:
            if n >= 2:
                lib.m17_iq_rx_feed(self._q, p, n // 2)
            return
        import array
        a = iq if isinstance(iq, array.array) else array.array("f", iq)
        n = len(a) // 2
        if n:
            lib.m17_iq_rx_feed(self._q, (C.c_float * len(a)).from_buffer(a), n)

    def flush(self):
        lib.m17_iq_rx_flush(self._q)

    def channel_power(self) -> float:
        return lib.m17_iq_rx_channel_power(self._q)

    def close(self):
        if getattr(self, "_q", None):
            lib.m17_iq_rx_free(self._q)
            self._q = None
            self._h = None


# ---- synthetic signal helpers (used by Studio's offline demo and tests) ----------
def synth_packet_baseband(lsf: bytes, type_and_data: bytes, sps: int = 10) -> "array.array":
    import array
    n = ((len(type_and_data) + 2 + 24) // 25 + 3) * 192
    syms = (C.c_int8 * n)()
    k = lib.m17_tx_packet_symbols(buf(lsf), buf(type_and_data), len(type_and_data), syms, n)
    m = (k + 8) * sps
    out = (C.c_float * m)()
    lib.m17_modulate_baseband(syms, k, sps, out, m)
    return array.array("f", out)


def synth_stream_baseband(lsf: bytes, payloads: bytes, nframes: int, sps: int = 10) -> "array.array":
    import array
    n = (nframes + 3) * 192
    syms = (C.c_int8 * n)()
    k = lib.m17_tx_stream_symbols(buf(lsf), buf(payloads), nframes, syms, n)
    m = (k + 8) * sps
    out = (C.c_float * m)()
    lib.m17_modulate_baseband(syms, k, sps, out, m)
    return array.array("f", out)

_sig("m17_rrc_taps", C.c_int, C.c_int, C.c_int, C.POINTER(C.c_float), C.c_int)


def rrc_taps(sps: int = 10, span: int = 8) -> list[float]:
    n = span * sps + 1
    t = (C.c_float * n)()
    k = lib.m17_rrc_taps(sps, span, t, n)
    return list(t[:k])
