#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
"""m17-conformance adapter for M17Link Core.

Protocol (m17-conformance README, "Writing an adapter"): one JSON request on
stdin, one JSON response on stdout. Every output comes from libm17link via
ctypes; this file only converts formats. Ops without a library function
answer "unsupported".
"""
import ctypes as C
import json
import os
import pathlib
import struct
import sys

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[2] / "host" / "sdk" / "python"))
from m17link import core as m  # noqa: E402

L = m.lib
VECTORS = pathlib.Path(os.environ.get("M17_VECTORS", pathlib.Path(__file__).resolve().parents[2] /
                                      "upstream" / "m17-conformance" / "vectors"))


def hx(bits_list):
    return {"hex": m.bits_to_bytes(bits_list).hex(), "bits": len(bits_list)}


def hb(b: bytes, nbits=None):
    return {"hex": b.hex(), "bits": len(b) * 8 if nbits is None else nbits}


def inbits(v):
    return m.bytes_to_bits(bytes.fromhex(v["hex"]), v["bits"])


def inbytes(v):
    return bytes.fromhex(v["hex"])


def stages_out(st, n_type1=True, lich=False):
    o = {}
    if n_type1:
        o["type1"] = hx(list(st.type1)[:st.n_type1])
        o["type2"] = hx(list(st.type2)[:st.n_type2])
    o["type3"] = hx(list(st.type3))
    o["type4"] = hx(list(st.type4))
    o["randomized"] = hx(list(st.randomized))
    if lich:
        o["lich_encoded"] = hx(list(st.lich_encoded))
    return o


def frame_out(fr):
    return {"frame": hx(fr), "symbols": m.bits_to_symbols(fr)}


def soft_of(frame_bits):
    return m.frame_soft(frame_bits)[1]


PUN = {"P1": 1, "P2": 2, "P3": 3}


def rx_symbols(symbols, sample_rate=None, samples=None):
    if samples is None:
        rx = m.Receiver(4800.0, sps=1, matched_filter=False)
        rx.feed([float(s) for s in symbols])
    else:
        rx = m.Receiver(float(sample_rate))
        rx.feed(samples)
    rx.flush()
    return rx.events


def session_outputs(events, with_lsf_frame=True):
    o = {}
    fns, payloads, eos, bert = [], [], False, []
    for e in events:
        if e["event"] == "lsf" and "lsf" not in o:
            o["lsf"] = hb(bytes.fromhex(e["lsf"]))
            o["lsf_crc_ok"] = e["crc_ok"]
            if e["from_lich"]:
                o["lsf_complete_frame"] = e["complete_frame"]
        elif e["event"] == "stream" and e["trusted"]:
            fns.append(e["fn_raw"])
            payloads.append(hb(bytes.fromhex(e["payload"])))
            eos = eos or e["eos"]
        elif e["event"] == "packet":
            o["packet_complete"] = True
            o["packet_crc_ok"] = e["crc_ok"]
            o["packet_data"] = hb(bytes.fromhex(e["data"]))
        elif e["event"] == "bert":
            bert.append({"hex": e["bits"], "bits": 197})
    if fns:
        o.update(fns=fns, payloads=payloads, eos=eos)
    if bert:
        o["bert_contents"] = bert
    if any(e["event"] == "packet_frame" for e in events) and "packet_complete" not in o:
        o["packet_complete"] = False
        o["packet_crc_ok"] = False
    return o


def run(req):
    op, i = req["op"], req["inputs"]
    if op == "crc16":
        d = inbytes(i["data"])
        return {"crc": hb(m.crc16(d).to_bytes(2, "big"))}
    if op == "callsign_encode":
        a = m.addr_encode(i["callsign"])
        if a is None:
            return {"rejected": "not encodable"}
        return {"address": hb(a.to_bytes(6, "big"))}
    if op == "callsign_decode":
        s, cat = m.addr_decode(int(i["address"]["hex"], 16))
        return {"callsign": s, "category": cat}
    if op == "golay24_encode":
        d = int(i["data"]["hex"], 16) >> 4
        return {"codeword": hb(L.m17_golay24_encode(d).to_bytes(3, "big"))}
    if op == "golay24_decode":
        e = C.c_int()
        d = L.m17_golay24_decode(int(i["codeword"]["hex"], 16), C.byref(e))
        return {"data": hb((d << 4).to_bytes(2, "big"), 12), "uncorrectable": e.value < 0}
    if op == "conv_encode":
        b = inbits(i["type1"])
        out = (C.c_uint8 * (2 * (len(b) + 4)))()
        L.m17_conv_encode(m.buf(b), len(b), out)
        return {"type2": hx(list(out))}
    if op == "puncture":
        b = inbits(i["type2"])
        out = (C.c_uint8 * len(b))()
        n = L.m17_puncture(m.buf(b), len(b), PUN[i["pattern"]], out)
        bits = list(out)[:n]
        return {"type3": hx(bits)}
    if op == "viterbi_decode":
        t3 = inbits(i["type3"])
        n1 = i["type1_bits"]
        n2 = 2 * (n1 + 4)
        soft = m.buf([0xFFFF if x else 0 for x in t3] + ([0x7FFF] if n1 == 197 else []), C.c_uint16)
        t2 = (C.c_uint16 * n2)()
        L.m17_depuncture_soft(soft, len(t3) + (1 if n1 == 197 else 0), PUN[i["pattern"]], t2, n2)
        out = (C.c_uint8 * n1)()
        L.m17_viterbi_decode_soft(t2, n1, out)
        return {"type1": hx(list(out))}
    if op in ("interleave", "deinterleave"):
        b = inbits(i["bits"])
        out = (C.c_uint8 * 368)()
        (L.m17_interleave if op == "interleave" else L.m17_deinterleave)(m.buf(b), out)
        return {"interleaved" if op == "interleave" else "deinterleaved": hx(list(out))}
    if op in ("randomize", "derandomize"):
        b = m.buf(inbits(i["bits"]))
        L.m17_randomize(b)
        return {"randomized" if op == "randomize" else "derandomized": hx(list(b))}
    if op == "bits_to_symbols":
        return {"symbols": m.bits_to_symbols(inbits(i["bits"]))}
    if op == "symbols_to_bits":
        return {"bits": hx(m.symbols_to_bits(i["symbols"]))}
    if op == "data_type_specifier":
        out = (C.c_uint8 * 4)()
        n = L.m17_dts_encode(i["value"], out)
        if n < 0:
            return {"rejected": "out of range"}
        return {"bytes": hb(bytes(out)[:n])}
    if op == "data_type_specifier_decode":
        b = inbytes(i["bytes"])
        v = C.c_uint32()
        n = L.m17_dts_decode(m.buf(b), len(b), C.byref(v))
        if n < 0:
            return {"rejected": "invalid data type specifier"}
        return {"value": v.value, "length": n}
    if op == "prbs9":
        p = m.Prbs9()
        L.m17_prbs9_init(C.byref(p))
        return {"bits": hx([L.m17_prbs9_next(C.byref(p)) for _ in range(i["count"])])}
    if op == "preamble":
        out = (C.c_int8 * 192)()
        L.m17_preamble_symbols(i.get("next_sync") == "bert", out)
        return {"symbols": list(out)}
    if op == "eot":
        out = (C.c_int8 * 192)()
        L.m17_eot_symbols(out)
        return {"symbols": list(out), "bits": hx(m.symbols_to_bits(list(out)))}
    if op == "lsf_encode":
        lsf = m.lsf_bytes(int(i["dst"]["hex"], 16), int(i["src"]["hex"], 16), int(i["type"]["hex"], 16),
                          inbytes(i["meta"]))
        fr, st = m.encode_lsf(lsf)
        o = {"crc": hb(lsf[28:]), **stages_out(st), **frame_out(fr)}
        return o
    if op == "lsf_decode":
        fr = inbits(i["frame"])
        soft = soft_of(fr)
        lsf = (C.c_uint8 * 30)()
        ok = L.m17_decode_lsf(soft, lsf, None)
        b = bytes(lsf)
        return {"dst": hb(b[0:6]), "src": hb(b[6:12]), "type": hb(b[12:14]), "meta": hb(b[14:28]),
                "crc": hb(b[28:30]), "crc_ok": bool(ok), "type1": hb(b)}
    if op == "stream_encode":
        lsf = inbytes(i["lsf"])
        lich = (C.c_uint8 * 6)()
        L.m17_lich_from_lsf(m.buf(lsf), i["lich_cnt"], lich)
        fr = (C.c_uint8 * 384)()
        st = m.Stages()
        L.m17_encode_stream(lich, int(i["fn"]["hex"], 16), m.buf(inbytes(i["payload"])), fr, C.byref(st))
        o = stages_out(st, lich=True)
        o["combined"] = o.pop("type3")
        o["type3"] = hx(list(st.type3)[96:])
        o["lich"] = hb(bytes(lich))
        o.update(frame_out(list(fr)))
        return o
    if op == "stream_decode":
        soft = soft_of(inbits(i["frame"]))
        f = m.StreamFrame()
        L.m17_decode_stream(soft, C.byref(f))
        return {"lich_ok": bool(f.lich_ok), "lich_cnt": f.lich_cnt, "lich_chunk": hb(bytes(f.lich)[:5]),
                "lich": hb(bytes(f.lich)), "fn": hb(f.fn.to_bytes(2, "big")), "payload": hb(bytes(f.payload))}
    if op == "packet_frame_encode":
        fr = (C.c_uint8 * 384)()
        st = m.Stages()
        L.m17_encode_packet_frame(m.buf(inbytes(i["chunk"])), i["eof"], i["counter"], fr, C.byref(st))
        return {**stages_out(st), **frame_out(list(fr))}
    if op == "packet_frame_decode":
        f = m.PacketFrame()
        L.m17_decode_packet_frame(soft_of(inbits(i["frame"])), C.byref(f))
        b = bytes(f.chunk) + bytes([(0x80 if f.eof else 0) | (f.counter << 2)])
        return {"chunk": hb(bytes(f.chunk)), "eof": bool(f.eof), "counter": f.counter,
                "type1": hb(b, 206)}
    if op in ("packet_encode", "sms_encode"):
        if op == "sms_encode":
            data = b"\x05" + i["text"].encode("utf-8") + b"\x00"
            return {"data": hb(data)}
        data = inbytes(i["data"])
        chunks = (C.c_uint8 * (33 * 25))()
        eof = (C.c_bool * 33)()
        cnt = (C.c_uint8 * 33)()
        nf = L.m17_packet_split(m.buf(data), len(data), chunks, eof, cnt)
        if nf < 0:
            return {"rejected": "packet too long"}
        frames, contents = [], []
        for k in range(nf):
            ch = bytes(chunks)[25 * k:25 * k + 25]
            fr = (C.c_uint8 * 384)()
            L.m17_encode_packet_frame(m.buf(ch), eof[k], cnt[k], fr, None)
            frames.append(hx(list(fr)))
            contents.append(hb(ch + bytes([(0x80 if eof[k] else 0) | (cnt[k] << 2)]), 206))
        return {"frames": frames, "contents": contents, "crc": hb(m.crc16(data).to_bytes(2, "big"))}
    if op == "packet_decode":
        rx = m.PacketRx()
        L.m17_packet_rx_reset(C.byref(rx))
        for fv in i["frames"]:
            f = m.PacketFrame()
            L.m17_decode_packet_frame(soft_of(inbits(fv)), C.byref(f))
            L.m17_packet_rx_push(C.byref(rx), C.byref(f))
        n = max(rx.len - 2, 0)
        return {"complete": bool(rx.complete), "crc_ok": bool(rx.crc_ok), "data": hb(bytes(rx.buf)[:n])}
    if op == "bert_encode":
        p = m.Prbs9()
        L.m17_prbs9_init(C.byref(p))
        contents, frames = [], []
        for _ in range(i["frames"]):
            t1 = [L.m17_prbs9_next(C.byref(p)) for _ in range(197)]
            fr = (C.c_uint8 * 384)()
            L.m17_encode_bert_frame(m.buf(t1), fr, None)
            contents.append(hx(t1))
            frames.append(hx(list(fr)))
        return {"contents": contents, "frames": frames}
    if op == "bert_frame_encode":
        fr = (C.c_uint8 * 384)()
        st = m.Stages()
        L.m17_encode_bert_frame(m.buf(inbits(i["type1"])), fr, C.byref(st))
        return {**stages_out(st), **frame_out(list(fr))}
    if op == "bert_frame_decode":
        out = (C.c_uint8 * 197)()
        L.m17_decode_bert_frame(soft_of(inbits(i["frame"])), out, None)
        return {"type1": hx(list(out))}
    if op == "bert_receive":
        b = m.BertRx()
        L.m17_bert_rx_init(C.byref(b))
        for x in inbits(i["bits"]):
            L.m17_bert_rx_push(C.byref(b), x)
        return {"synced": bool(b.synced), "errors": b.errors_counted, "bits_counted": b.bits_counted}
    if op == "tx_encode":
        mode = i["mode"]
        out = (C.c_int8 * (40 * 192))()
        if mode == "stream":
            pl = b"".join(inbytes(p) for p in i["payloads"])
            n = L.m17_tx_stream_symbols(m.buf(inbytes(i["lsf"])), m.buf(pl), len(i["payloads"]), out, len(out))
        elif mode == "packet":
            d = inbytes(i["data"])
            n = L.m17_tx_packet_symbols(m.buf(inbytes(i["lsf"])), m.buf(d), len(d), out, len(out))
        elif mode == "bert":
            n = L.m17_tx_bert_symbols(i["frames"], out, len(out))
        else:
            return {"unsupported": mode}
        return {"symbols": list(out)[:n]}
    if op == "tx_decode":
        return session_outputs(rx_symbols(i["symbols"]))
    if op == "baseband_decode":
        raw = (VECTORS / i["samples_file"]).read_bytes()
        samples = struct.unpack("<%df" % (len(raw) // 4), raw)
        return session_outputs(rx_symbols(None, i["sample_rate"], samples))
    if op == "baseband_encode":
        rate = int(i["sample_rate"])
        sps = rate // 4800
        out = (C.c_int8 * (40 * 192))()
        mode = i["mode"]
        if mode == "bert":
            n = L.m17_tx_bert_symbols(i["frames"], out, len(out))
        elif mode == "stream":
            pl = b"".join(inbytes(p) for p in i["payloads"])
            n = L.m17_tx_stream_symbols(m.buf(inbytes(i["lsf"])), m.buf(pl), len(i["payloads"]), out, len(out))
        elif mode == "packet":
            d = inbytes(i["data"])
            n = L.m17_tx_packet_symbols(m.buf(inbytes(i["lsf"])), m.buf(d), len(d), out, len(out))
        else:
            return {"unsupported": mode}
        y = (C.c_float * ((n + 8) * sps))()
        L.m17_modulate_baseband(out, n, sps, y, len(y))
        pathlib.Path(i["output_file"]).write_bytes(struct.pack("<%df" % len(y), *y))
        return {"sample_rate": rate, "samples": len(y), "unit": "hz"}
    return {"unsupported": "op %s not implemented" % op}


def main():
    if "-info" in sys.argv:
        print(json.dumps({"implementation": "M17Link Core", "version": "0.1.0"}))
        return
    req = json.load(sys.stdin)
    try:
        resp = run(req)
        if "unsupported" not in resp and "error" not in resp:
            resp = {"outputs": resp}
    except Exception as e:  # report, never invent output
        resp = {"error": "%s: %s" % (type(e).__name__, e)}
    print(json.dumps(resp))


if __name__ == "__main__":
    main()
