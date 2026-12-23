#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
"""Golden vectors of the experimental HD wire format, version 1 -> vectors/hd_v1.json. A change of any value is a new protocol version."""
import hashlib, json, sys
from pathlib import Path
import numpy as np
HERE = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(HERE))
from hdlab import fec, hdproto as H  # noqa: E402

DST, SRC, SES = 0x00001E8C2D1A, 0x0000012F34AB, 0xBEEF          # not callsigns of anyone: arbitrary 48-bit values


def pack(sym):
    """Symbols -> dibit bytes, four symbols each, first symbol in the top bits."""
    d = {1: 0, 3: 1, -1: 2, -3: 3}
    return np.packbits(np.array([[d[int(s)] >> 1, d[int(s)] & 1] for s in sym], np.uint8).ravel()).tobytes().hex()


def unpack(h):
    return H.to_symbols(np.unpackbits(np.frombuffer(bytes.fromhex(h), np.uint8)))


def build():
    v = {"version": H.VERSION, "symbol_map": "dibit 00 +1, 01 +3, 10 -1, 11 -3", "sync": {k: f"{w:04X}" for k, w in H.SYNC.items()},
         "crc16_check": {"input": "123456789 (ASCII)", "crc": int(H.bint(fec.crc16(np.unpackbits(np.frombuffer(b"123456789", np.uint8)))[0]))},
         "whitening": np.packbits(H.WH).tobytes().hex(), "frames": [], "bursts": []}
    meta = bytes(range(1, 13))
    for name, h in {"voice header": H.Header(DST, SRC, H.KIND_VOICE, 1, SES), "data header": H.Header(DST, SRC, H.KIND_DATA, 2, SES, H.F_ACK_REQ, meta),
                    "ack header": H.Header(SRC, DST, H.KIND_ACK, 2, SES, 0, b"\x05" + b"\xF0" * 11)}.items():
        v["frames"].append({"name": name, "info": np.packbits(h.info()).tobytes().hex(), "symbols": pack(H.header_symbols(h)[:192])})
    rec = H.record(DST, SRC, 1)
    v["late_entry_record"] = np.packbits(rec).tobytes().hex()
    for c, n in ((1, 176), (2, 190), (3, 96)):
        b = np.array([(i * i + 3 * i + c) // 5 & 1 for i in range(n)], np.uint8)
        v["frames"].append({"name": f"voice frame, codec {c}, position 3", "voice_bits": np.packbits(b).tobytes().hex(),
                            "symbols": pack(H.voice_symbols(c, b, np.concatenate([H.ibits(3, 4), rec[36:48]])))})
    for m, n in H.MCS.items():
        p = bytes((7 * i + m) & 255 for i in range(n))
        v["frames"].append({"name": f"data frame, MCS {m}", "session": SES, "block": 5, "index": 17, "payload": p.hex(), "symbols": pack(H.data_symbols(m, SES, 5, 17, p))})
    for name, s in {"ack burst": H.ack_burst(SRC, DST, SES, 1, 0, set(range(0, 88, 3))),
                    "voice call, 12 frames": H.voice_burst(DST, SRC, 1, [np.full(176, i & 1, np.uint8) for i in range(12)], SES)}.items():
        v["bursts"].append({"name": name, "symbols": int(s.size), "sha256_of_dibits": hashlib.sha256(bytes.fromhex(pack(s))).hexdigest()})
    return v


if __name__ == "__main__":
    (HERE / "vectors").mkdir(exist_ok=True)
    (HERE / "vectors/hd_v1.json").write_text(json.dumps(build(), indent=1) + "\n")
