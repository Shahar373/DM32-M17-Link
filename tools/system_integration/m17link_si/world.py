# SPDX-License-Identifier: MIT
"""System-integration world: REAL implementations wired together, with every remaining double named.

REAL            firmware messenger (m17l_msgr.c via fw.py), Gateway (`Gateway`, `Reliable`, `AckResponder`, `VoiceService`,
                `M17Modulator`/`M17Demodulator`), SDR modem receiver/assembler/synth/channel, M17Link core library (FM
                modulator, M17 framing/FEC), SDK vdata, datavoice bridge
DOUBLE (named)  1. the radio under the firmware messenger (packet slot, TX result, busy) = fwnode.c's scripted radio
                2. the Gateway's simulator backend (no physical backend can send a VD text or a VD ack yet) with a spy that
                   encodes `TxFrame(kind text|ack, vd_id)` into the VD packet the contract describes (SDK `vdata`)
                3. `SdrGlue`: the two interfaces that do NOT exist in the real SDR/Gateway path and are bridged here only when a
                   test says so: (a) RxFrame.ackreq/text_crc from the decoded VD payload, (b) a decoded VD ack (type 6)
                4. time: the firmware's clock is virtual (wall x K); the Gateway's own timers run in wall time
No RF, no radio, no Telegram, no flashing.
"""
from __future__ import annotations

import asyncio
import os
import sys
import time

import numpy as np

RATE, OFF = 250_000.0, 50_000.0
GW_CALL, FW_CALL = "GW1TST", "4X5DEF"


def setup_paths(tree: str) -> None:
    root = os.path.abspath(tree)
    for p in (root + "/host/sdk/python", root + "/sdr", root + "/gateway/vgw", root + "/gateway", root + "/datavoice"):
        if os.path.isdir(p) and p not in sys.path:
            sys.path.insert(0, p)
    os.environ.setdefault("M17LINK_LIB", root + "/build/core/libm17link.so")


def keep_positions(gw):
    """This scenario follows stored positions: switched on by name, as its user would (docs/fp31/LOCATION_POLICY.md). The harness also runs
    against older trees, which have no switch and always store."""
    if hasattr(gw, "set_location_switch"):
        gw.set_location_switch("store_history", True, "test")


class Air:
    """Packet or stream over synthetic IQ: real Gateway modulator, optional impairments, real Gateway demodulator."""

    def __init__(self, receiver: str = "modem", cnr_db: float | None = 25.0, seed: int = 1):
        self.receiver, self.cnr, self.seed = receiver, cnr_db, seed
        self.sent = 0
        self.lost = 0
        self.rx_frames = 0
        self.drop_next: list[str] = []           # test hook: "data" / "ack" -> the next such packet is lost on air

    def _channel(self, z, imp=None):
        from m17link_sdr import channel
        pad = np.zeros(20_000, np.complex64)
        z = np.concatenate([pad, z, pad])
        i = imp if imp is not None else (channel.Impairments(cnr_db=self.cnr) if self.cnr is not None else None)
        if i is not None:
            z = channel.apply(z, RATE, i, seed=self.seed, signal_power=0.09)
        return z

    def hear(self, z, imp=None):
        """-> (RxFrames the real Gateway demodulator produced, packet bodies the real SDR decoder validated).
        The bodies are tapped from the decoder's `_packet` (they passed the M17 packet CRC): what a receiver really got,
        including VD types the Gateway path drops (e.g. an acknowledgement)."""
        from m17link_sdr import channel
        from m17link_vgw.radio.modem import M17Demodulator
        got: list = []
        bodies: list = []
        dem = M17Demodulator(RATE, OFF, got.append, receiver=self.receiver, simulated=True)
        dec = dem.rx.decoder if getattr(dem, "rx", None) is not None else dem.dec
        orig = dec._packet

        def tap(body, sample):
            bodies.append(bytes(body))
            return orig(body, sample)
        dec._packet = tap
        for c in channel.chunks(self._channel(z, imp), "variable", seed=self.seed):
            dem.feed(c)
        dem.flush()
        self.rx_frames += len(got)
        return got, bodies

    def packet(self, src: str, dst: str, type_and_data: bytes, kind: str = "data", imp=None):
        from m17link_vgw.radio.modem import M17Modulator
        self.sent += 1
        if self.drop_next and self.drop_next[0] == kind:
            self.drop_next.pop(0)
            self.lost += 1
            return [], []
        m = M17Modulator(RATE, OFF)
        return self.hear(m.iq(m.packet_baseband(src, dst, type_and_data)), imp)


def _frame_air(self, frame, imp=None):
    """A Gateway TxFrame through the Gateway's REAL transmit adapter (M17Modulator.frame_baseband, interface R-TX-1) and the
    real demodulator. None when this Gateway tree has no such adapter (older than 0fa6d20)."""
    from m17link_vgw.radio.modem import M17Modulator
    m = M17Modulator(RATE, OFF)
    if not hasattr(m, "frame_baseband"):
        return None
    self.sent += 1
    return self.hear(m.iq(m.frame_baseband(frame)), imp)


Air.frame = _frame_air


def addr(cs: str) -> int:
    from m17link import core
    return 0xFFFFFFFFFFFF if cs.upper() in ("@ALL", "ALL") else core.addr_encode(cs)


class ReliableRig:
    """The real Gateway and the real firmware messenger exchanging packets over the real SDR modulator/demodulator."""

    def __init__(self, tmp, *, fw_reliable: bool = True, fw_receipts: bool = True, glue_rx_fields: bool = False,
                 glue_vd_ack: bool = False, K: float = 4.0, air: Air | None = None, gw_window_s: float = 0.35,
                 reliable_extra: dict | None = None, fw_ask_receipt: bool = True):
        from m17link_vgw.config import load
        from m17link_vgw.core.gateway import Gateway
        from . import fw
        rel = {"enabled": True, "ack_capable_stations": [FW_CALL], "send_acks": True} | (reliable_extra or {})
        cfg = load(None, {"gateway": {"data_dir": str(tmp), "callsign": GW_CALL, "latitude": 31.9, "longitude": 35.0},
                          "messaging": {"reliable": rel, "retry_backoff_s": 1.0},
                          "simulation": {"time_scale": 100.0, "ack_probability": 1.0, "message_interval_s": 1e6,
                                         "position_interval_s": 1e6, "stations": [{"callsign": "4X9ZZZ"}]},
                          "radio": {"min_tx_gap_s": 0.1}, "telegram": {"enabled": False}})
        self.gw = Gateway(cfg)
        self.gw.backend.auto_traffic = False
        self.gw.reliable.window_s = lambda tx: gw_window_s * max(1, tx)       # test scale of the Gateway's ack window
        self.air = air or Air()
        self.K = K
        self.fw_addr, self.gw_addr = addr(FW_CALL), addr(GW_CALL)
        self.fw = fw.Node(self.fw_addr, reliable=fw_reliable, receipts=fw_receipts, ask_receipt=fw_ask_receipt)
        self.glue_rx_fields, self.glue_vd_ack = glue_rx_fields, glue_vd_ack
        self.gw_tx: list = []                    # TxFrames the Gateway handed to the radio
        self.fw_tx: list = []                    # (dst, type, data) the firmware handed to its radio
        self.gw_rx: list = []                    # RxFrames the real demodulator produced for the Gateway
        self.fw_rx_ok = 0
        self.real_tx_adapter = False
        self.glued_rx = 0
        self.t0 = time.monotonic()
        self._pump: asyncio.Task | None = None
        self.busy_until_virtual: int | None = None

    # ---- clocks -------------------------------------------------------------------------------------------------
    def vnow(self) -> int:
        return 10_000 + int((time.monotonic() - self.t0) * 1000 * self.K)

    async def start(self):
        await self.gw.start()
        orig = self.gw.backend.transmit

        async def spy(frame):
            res = await orig(frame)
            self.gw_tx.append(frame)
            self._gw_to_fw(frame)
            return res
        self.gw.backend.transmit = spy
        self._pump = asyncio.create_task(self._run())

    async def stop(self):
        if self._pump:
            self._pump.cancel()
            try:
                await self._pump
            except asyncio.CancelledError:
                pass
        await self.gw.stop()
        self.fw.close()

    # ---- Gateway -> air -> firmware ---------------------------------------------------------------------------------
    def _gw_to_fw(self, f) -> None:
        from m17link import vdata
        bodies = None
        kind = "ack" if f.kind == "ack" else "data"
        if f.kind in ("text", "ack") and f.vd_id is not None and self.air.drop_next[:1] == [kind]:
            self.air.drop_next.pop(0)
            self.air.lost += 1
            return
        if f.kind in ("text", "ack") and f.vd_id is not None and (r := self.air.frame(f)) is not None:
            _frames, bodies = r
            self.real_tx_adapter = True                       # the Gateway's own R-TX-1 adapter encoded this frame
        if bodies is None:                                    # older Gateway tree: encode here (named double #2)
            if f.kind == "text" and f.vd_id is not None:
                data = b"\x00" + vdata.Message.text(f.text or "", id=f.vd_id, ack=f.ackreq).encode()
            elif f.kind == "ack" and f.vd_id is not None:
                data = b"\x00" + vdata.Message.ack(f.vd_id, (f.payload or b"\x00")[0], id=0x7000 | (f.vd_id & 0xFFF)).encode()
            elif f.kind == "text":
                from m17link_sdr.synth import sms_payload
                data = sms_payload(f.text or "")
            else:
                return
            _frames, bodies = self.air.packet(GW_CALL, f.dst, data, kind)
        for body in bodies:
            self.fw.set_now(self.vnow())
            src, dst = addr(GW_CALL), addr(f.dst)
            if body[:1] == b"\x00":
                self.fw_rx_ok += 1
                self.fw.rx_packet(src, dst, body[1:])
            elif body[:1] == b"\x05":
                self.fw_rx_ok += 1
                self.fw.rx_sms(src, dst, body[1:-1].decode("utf-8", "replace"))

    # ---- firmware -> air -> Gateway ------------------------------------------------------------------------------
    async def _run(self):
        from m17link import vdata
        from m17link_vgw.radio.base import RxFrame
        while True:
            await asyncio.sleep(0.02)
            self.fw.set_now(self.vnow())
            self.fw.poll()
            while (p := self.fw.pop_tx()) is not None:
                dst, typ, data, tok = p
                self.fw.tx_result(tok, True)
                self.fw_tx.append((dst, typ, data))
                dst_call = "@ALL" if dst == 0xFFFFFFFFFFFF else self._call(dst)
                is_ack = typ == 0 and len(data) > 2 and data[1] == vdata.ACK
                frames, bodies = self.air.packet(FW_CALL, dst_call, bytes([typ]) + data, "ack" if is_ack else "data")
                for fr in frames:
                    if self.glue_rx_fields and fr.vd_id is not None and fr.payload and not fr.ackreq:
                        self.glued_rx += 1
                        m = vdata.decode(fr.payload[1:])
                        fr.ackreq = bool(m.flags & vdata.F_ACKREQ)
                        fr.text_crc = int.from_bytes(fr.payload[-2:], "big")
                    self.gw_rx.append(fr)
                    await self.gw._dispatch(fr)
                if self.glue_vd_ack:
                    for body in bodies:
                        if body[:1] == b"\x00" and len(body) > 2 and body[2] == vdata.ACK:
                            a_id, res = vdata.decode(body[1:]).as_ack()
                            await self.gw._dispatch(RxFrame("ack", FW_CALL, dst_call, ack_for=a_id, ack_result=res,
                                                            vd_id=a_id, simulated=True))

    def _call(self, a: int) -> str:
        return GW_CALL if a == self.gw_addr else FW_CALL if a == self.fw_addr else "@ALL"
