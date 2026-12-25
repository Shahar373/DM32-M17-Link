#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
"""m17kiss: KISS link diagnostics for M17Link.

  m17kiss.py --sim selftest            synthetic end-to-end check (no radio)
  m17kiss.py --serial /dev/ttyUSB0 info
  m17kiss.py --serial COM5 monitor --seconds 30
  m17kiss.py --tcp 127.0.0.1:8001 monitor

Sending data to a real link needs --allow-tx. Even then the radio only
transmits after the operator has armed TX on the radio itself.
"""
import argparse
import pathlib
import sys
import time

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[2] / "host/sdk/python"))

from m17link import kiss as K  # noqa: E402
from m17link.client import KissClient, RxLoss, RxLsf, RxPacket, RxRaw, RxStream  # noqa: E402
from m17link.transport import SimTransport, TcpTransport, TransportError  # noqa: E402


def make_transport(a):
    if a.sim:
        from m17link.tnc_sim import SimConfig, SimulatedTNC
        return SimTransport(SimulatedTNC(SimConfig(underrun_seconds=0.5)))
    if a.serial:
        from port_lock import LockedSerial
        return LockedSerial(a.serial, a.baud)
    if a.tcp:
        h, p = a.tcp.rsplit(":", 1)
        return TcpTransport(h, int(p))
    sys.exit("choose --sim, --serial PORT or --tcp HOST:PORT")


def describe(ev):
    if isinstance(ev, RxLsf):
        from m17link import core
        dst = core.addr_decode(int.from_bytes(ev.lsf[0:6], "big"))[0]
        src = core.addr_decode(int.from_bytes(ev.lsf[6:12], "big"))[0]
        return f"LSF {src} -> {dst} type={ev.lsf[12:14].hex()}"
    if isinstance(ev, RxStream):
        f = ev.frame
        return f"STREAM fn={f.fn}{' EOS' if f.eos else ''} lich_cnt={f.lich_cnt} payload={f.payload.hex()}"
    if isinstance(ev, RxLoss):
        return "LOSS (0-byte frame: signal lost or TX underrun)"
    if isinstance(ev, RxPacket):
        return f"PACKET port={ev.port} crc_ok={ev.crc_ok} data={ev.data!r}"
    if isinstance(ev, RxRaw):
        return f"FRAME port={ev.frame.port} cmd={ev.frame.cmd} len={len(ev.frame.payload)}"
    return repr(ev)


def cmd_info(c, a):
    try:
        info = c.get_info()
    except TimeoutError as e:
        print(f"no M17Link control extension answered: {e}")
        return 2
    print(f"firmware: {info.firmware}\nprofile: {info.profile}\nprotocol: v{info.protocol_version}"
          f"\nmax TX seconds: {info.max_tx_seconds}\ncapabilities: {info.capabilities:#06x}")
    if info.capabilities & K.CAP_SIMULATION:
        print("NOTE: the far end reports SIMULATION. Nothing here is a hardware result.")
    print(c.get_status())
    return 0


def cmd_monitor(c, a):
    end = time.monotonic() + a.seconds
    while time.monotonic() < end:
        ev = c.get_event(timeout=0.2)
        if ev is not None:
            print(f"{time.strftime('%H:%M:%S')} {describe(ev)}", flush=True)
    print(f"stats: {c.stats}", file=sys.stderr)
    return 0


def cmd_send_packet(c, a):
    if not (a.sim or a.allow_tx):
        sys.exit("refusing to send data to a real link without --allow-tx")
    c.send_basic_packet(a.text.encode())
    print("queued; the radio transmits only if TX is armed on the radio")
    return 0


def cmd_selftest(c, a):
    if not a.sim:
        sys.exit("selftest runs only against --sim")
    tnc = c.t.tnc
    ok = c.ping(b"selftest")
    c.request_tx_arm()
    tnc.operator_confirm()  # simulated operator confirmation
    c.send_basic_packet(b"M17Link selftest")
    evs = list(c.events(timeout=2.0, max_events=2))
    ok &= any(isinstance(e, RxPacket) and e.data == b"M17Link selftest" for e in evs)
    from m17link import core
    lsf = core.lsf_bytes(core.addr_encode("@ALL"), core.addr_encode("N0CALL"), 1 | (2 << 1))
    c.send_stream(lsf, [bytes([i]) * 16 for i in range(10)], interval=0.01)
    evs = list(c.events(timeout=2.0, max_events=11))
    ok &= len(evs) == 11 and isinstance(evs[0], RxLsf) and evs[-1].frame.eos
    c.disarm_tx()
    print(f"SIMULATION selftest: {'PASS' if ok else 'FAIL'} (synthetic, no hardware involved)")
    return 0 if ok else 1


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    g = ap.add_mutually_exclusive_group()
    g.add_argument("--sim", action="store_true", help="simulated TNC (synthetic)")
    g.add_argument("--serial")
    g.add_argument("--tcp")
    ap.add_argument("--baud", type=int, default=115200)
    ap.add_argument("--allow-tx", action="store_true", help="permit sending data frames to a real link")
    sub = ap.add_subparsers(dest="cmd", required=True)
    sub.add_parser("info")
    m = sub.add_parser("monitor")
    m.add_argument("--seconds", type=float, default=10)
    s = sub.add_parser("send-packet")
    s.add_argument("text")
    sub.add_parser("selftest")
    a = ap.parse_args()
    try:
        with KissClient(make_transport(a)) as c:
            return {"info": cmd_info, "monitor": cmd_monitor, "send-packet": cmd_send_packet,
                    "selftest": cmd_selftest}[a.cmd](c, a)
    except TransportError as e:
        print(e, file=sys.stderr)
        return 3


if __name__ == "__main__":
    sys.exit(main())
