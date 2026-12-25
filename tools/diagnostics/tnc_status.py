#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
"""tnc_status: read-only decoder for the M17Link TNC status extension (CR-003..006).

  tnc_status.py --serial COM5            GET_INFO and GET_STATUS, decoded
  tnc_status.py --tcp 192.168.4.1:8001
  tnc_status.py --sim                    the simulator (no extension: prints v1 only)
  tnc_status.py --watch 10 --serial COM5 poll once a second for 10 s

It sends only GET_INFO and GET_STATUS: no arm request, no data frame, nothing that
can key a radio. The byte layout is docs/protocol/KISS_INTERFACE.md section 2.1.
"""
import argparse
import pathlib
import sys
import time

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[2] / "host/sdk/python"))

from m17link import kiss as K  # noqa: E402

CAP_STATUS_EXT = 1 << 8
STATUS_V1_LEN = 27
UNKNOWN32 = 0xFFFFFFFF

REFUSALS = ["none", "not armed", "TX inhibit", "busy channel", "source callsign mismatch",
            "not an M17 channel or no callsign", "encryption requested", "previous transmission still on air",
            "TX not in this profile", "maximum TX time", "the radio declined", "radio stream queue full"]
RESULTS = ["none", "SENT", "SENT with zero-filled frames", "aborted", "underrun", "maximum TX time", "refused",
           "the radio ended it before EOS", "packet handed to the radio", "stream handed off"]
VALID = [(0x01, "zero_fill"), (0x02, "on_air/end"), (0x04, "queue"), (0x08, "inhibit"), (0x10, "refusal"),
         (0x20, "channel activity")]


def _name(table, code):
    return table[code] if code < len(table) else f"unknown ({code})"


def decode_info_ext(b: bytes) -> dict:
    """The bytes GET_INFO appends after the profile string (empty dict if none)."""
    n = b[7] if len(b) > 7 else 0
    o = 8 + n
    o += 1 + (b[o] if o < len(b) else 0)
    ext = b[o:]
    if len(ext) < 8:
        return {}
    can = ext[1]
    return {"info_ext_version": ext[0], "channel_can": None if can == 0xFF else can,
            "own_address": int.from_bytes(ext[2:8], "big")}


def decode_status_ext(b: bytes) -> dict:
    """The bytes GET_STATUS appends after the 27 v1 bytes (empty dict if none)."""
    ext = b[STATUS_V1_LEN:]
    if len(ext) < 12:
        return {}
    flags = ext[1]
    zf = int.from_bytes(ext[2:6], "big")
    d = {"status_ext_version": ext[0], "on_air": bool(flags & 1), "tx_inhibit": bool(flags & 2),
         "zero_fill": None if zf == UNKNOWN32 else zf, "tx_completed": int.from_bytes(ext[6:10], "big"),
         "channel_can": ext[10], "last_refusal": ext[11], "last_refusal_text": _name(REFUSALS, ext[11])}
    if ext[0] >= 2 and len(ext) >= 17:
        valid = ext[16]
        d.update({"last_result": ext[12], "last_result_text": _name(RESULTS, ext[12]), "result_seq": ext[13],
                  "queued": None if ext[14] == 0xFF else ext[14], "capacity": None if ext[15] == 0xFF else ext[15],
                  "valid": valid, "valid_text": ",".join(n for bit, n in VALID if valid & bit) or "none"})
        if valid & 0x20:
            d["channel_busy"] = bool(flags & 4)
            d["rx_active"] = bool(flags & 8)
    if ext[0] >= 3 and len(ext) >= 24:          # v3 (Phase 9, S2-B): per-transaction results
        d.update({"stream_id": ext[17], "stream_result": ext[18], "stream_result_text": _name(RESULTS, ext[18]),
                  "stream_refusal": ext[19], "stream_refusal_text": _name(REFUSALS, ext[19]),
                  "stream_drops": ext[20], "packet_id": ext[21], "packet_result": ext[22],
                  "packet_result_text": _name(RESULTS, ext[22]), "packet_refusal": ext[23],
                  "packet_refusal_text": _name(REFUSALS, ext[23])})
    return d


def report(info_raw: bytes, status_raw: bytes) -> list[str]:
    info = K.TncInfo.unpack(info_raw)
    out = [f"firmware={info.firmware}", f"profile={info.profile}", f"capabilities={info.capabilities:#06x}"]
    if info.capabilities & K.CAP_SIMULATION:
        out.append("NOTE=the far end reports SIMULATION; nothing here is a hardware result")
    has_ext = bool(info.capabilities & CAP_STATUS_EXT)
    out.append(f"status_ext={'yes' if has_ext else 'no'}")
    out.append(f"armed={status_raw[0]} arm_pending={status_raw[1]} stream_active={status_raw[2]}")
    if has_ext:
        for k, v in {**decode_info_ext(info_raw), **decode_status_ext(status_raw)}.items():
            out.append(f"{k}={'unknown' if v is None else v}")
    elif len(status_raw) != STATUS_V1_LEN:
        out.append(f"WARNING=GET_STATUS is {len(status_raw)} bytes without capability bit 8")
    return out


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    g = ap.add_mutually_exclusive_group(required=True)
    g.add_argument("--serial")
    g.add_argument("--tcp")
    g.add_argument("--sim", action="store_true")
    ap.add_argument("--baud", type=int, default=115200)
    ap.add_argument("--watch", type=float, default=0, help="poll once a second for this many seconds")
    a = ap.parse_args(argv)

    from m17link.client import KissClient
    from m17link.transport import SimTransport, TcpTransport, TransportError
    if a.sim:
        from m17link.tnc_sim import SimConfig, SimulatedTNC
        t = SimTransport(SimulatedTNC(SimConfig()))
    elif a.serial:
        from port_lock import LockedSerial
        t = LockedSerial(a.serial, a.baud)
    else:
        h, p = a.tcp.rsplit(":", 1)
        t = TcpTransport(h, int(p))
    try:
        with KissClient(t) as c:
            try:
                info_raw = c.control(K.OP_GET_INFO)
            except TimeoutError as e:
                print(f"no M17Link control extension answered: {e}")
                return 2
            end = time.monotonic() + a.watch
            while True:
                print(" ".join(report(info_raw, c.control(K.OP_GET_STATUS))), flush=True)
                if time.monotonic() >= end:
                    return 0
                time.sleep(1.0)
    except TransportError as e:
        print(e, file=sys.stderr)
        return 3


if __name__ == "__main__":
    sys.exit(main())
