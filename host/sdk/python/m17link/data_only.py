# SPDX-License-Identifier: MIT
"""M17 DATA ONLY. A point-to-point datagram over a type 1 stream."""
import argparse
import time
from pathlib import Path

from . import bearer as B, kiss as K
from .client import KissClient
from .transport import SerialTransport, SimTransport, TransportError


class DataOnly(B.M17StreamBearer):
    def __init__(self, client, own_call, can=None, **kw):
        """can: None (default) = the CAN the radio reports for its channel (GET_INFO extension), else 0. The radio's
        CAN is authoritative (Q-2; the firmware refuses another one with code 10): when the radio reports one that
        differs from `can`, it is used and can_note says so."""
        super().__init__(client, own_call, can=0 if can is None else can, data_type=1, **kw)
        self.can_source = "default 0" if can is None else "caller"
        self.can_note = ""

    def _adopt_radio_can(self) -> None:
        try:
            info = K.TncInfo.unpack(self.client.control(K.OP_GET_INFO, timeout=0.5))
        except Exception:  # noqa: BLE001  (no control extension, legacy firmware, link down: keep the given CAN)
            return
        if info.channel_can is None:
            return
        if self.can_source == "caller" and info.channel_can != self.can:
            self.can_note = f"CAN {self.can} replaced by the radio's channel CAN {info.channel_can}"
        self.can, self.can_source = info.channel_can, "radio"

    def open(self):
        if hasattr(self.client, "control"):
            self._adopt_radio_can()
        return super().open()

    def _on_event(self, ev):
        from .client import RxLsf, RxStream
        if isinstance(ev, RxLsf):
            self._rx_buf = None
            lsf = ev.lsf
            if not K.lsf_valid(lsf):
                return
            typ = int.from_bytes(lsf[12:14], "big")
            # Plain type 1, matching CAN, local or broadcast destination.
            if typ != (self.can << 7 | 3) or int.from_bytes(lsf[:6], "big") not in (
                    B.encode_callsign(self.own), B.ADDR_BROADCAST):
                return
            self._next_fn = 0
            self._last_frame = None
        elif isinstance(ev, RxStream) and self._rx_buf is not None:
            f = ev.frame
            if f.crc_ok and self._next_fn and f.fn == self._next_fn - 1 and f.payload == self._last_frame:
                self.stats.rx_duplicates += 1          # the same frame twice: keep the first, drop the copy
                return
            self._last_frame = f.payload
            if not f.crc_ok or f.fn != self._next_fn or self._next_fn >= B.STREAM_MAX_FRAMES:
                self._rx_buf = None
                self.stats.rx_rejected += 1
                return
            self._next_fn += 1
        super()._on_event(ev)


def main(argv=None):
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--port", default="simulation", help="KISS serial port, default offline simulation")
    p.add_argument("--own", required=True)
    p.add_argument("--can", type=int, choices=range(16), default=None,
                   help="default: the CAN the radio reports for its channel, else 0")
    sub = p.add_subparsers(dest="action", required=True)
    rx = sub.add_parser("receive")
    rx.add_argument("output", type=Path)
    tx = sub.add_parser("send")
    tx.add_argument("destination")
    group = tx.add_mutually_exclusive_group(required=True)
    group.add_argument("--file", type=Path)
    group.add_argument("--text")
    a = p.parse_args(argv)
    B.encode_callsign(a.own)
    if a.action == "send":
        B.encode_callsign(a.destination)
        if a.file:
            with a.file.open("rb") as src:
                data = src.read(B.STREAM_MTU + 1)
        else:
            data = a.text.encode("utf-8")
        if not 1 <= len(data) <= B.STREAM_MTU:
            p.error(f"expected 1..{B.STREAM_MTU} bytes")
    elif a.output.exists():
        p.error("output already exists")
    sim = None
    if a.port == "simulation":
        from .tnc_sim import SimConfig, SimulatedTNC
        # The simulator stores an entire burst until EOS. The radio drains a rolling queue.
        sim = SimulatedTNC(SimConfig(host_queue_frames=B.STREAM_MAX_FRAMES))
    if sim and a.action == "receive":
        p.error("use simulated send for an offline round trip")
    try:
        c = KissClient(SimTransport(sim) if sim else SerialTransport(a.port)).start()
    except TransportError as e:
        p.error(str(e))
    try:
        # The simulated peer echoes our frames addressed to the destination.
        with DataOnly(c, a.own, a.can) as link:
            if a.action == "receive":
                d = link.receive(60)
                if d is None:
                    p.error("no complete datagram in 60 s")
                with a.output.open("xb") as out:
                    out.write(d.payload)
                print(f"Received {len(d.payload)} bytes from {d.src}")
                return
            if not c.get_info().capabilities & K.CAP_TX_STREAM:
                p.error("stream TX unavailable")
            if sim and a.destination.upper() != a.own.upper():
                p.error("for offline loopback set destination equal to --own")
            if not c.request_tx_arm():
                if sim:
                    sim.operator_confirm()
                else:
                    print("Confirm Host TX on the radio within 15 seconds.")
                deadline = time.monotonic() + 15
                while not link.armed():
                    if time.monotonic() >= deadline:
                        p.error("not armed")
                    time.sleep(0.2)
            before = c.get_status()
            if not before["armed"] or before["stream_active"]:
                p.error("radio not armed or busy")
            t = link.submit(a.destination, data)
            if not t.wait(15) or t.state != B.TransferState.SENT:
                t.cancel()
                p.error(t.error or "transfer incomplete")
            if sim:
                d = link.receive(3)
                if not d or d.payload != data:
                    p.error("simulation round trip failed")
                print(f"SIMULATION verified {len(data)} bytes")
            else:
                after = c.get_status()
                if any(after[k] != before[k] for k in ("tx_refused", "underruns", "dropped_host_frames")):
                    p.error("radio reported a stream error")
                print(f"Submitted {len(data)} bytes. Delivery unconfirmed.")
    finally:
        c.close()


if __name__ == "__main__":
    main()
