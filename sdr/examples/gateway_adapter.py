# SPDX-License-Identifier: MIT
"""How the gateway's Pluto backend can use the SDR modem layer (an example; the gateway is not imported here).

ModemSession replaces ``Decoder`` in the RX path: it adds AFC, a narrower channel filter, voice assembly by frame
number, channel activity with an explicit "unknown/stale -> busy" rule, and telemetry. Every event is a plain dict
(schema m17link.sdr.event.v1); ``to_rx_frame_kwargs`` maps text, voice and location events onto the keyword
arguments of the gateway's RxFrame. This example feeds SYNTHETIC IQ; nothing is transmitted.

    PYTHONPATH=sdr:host/sdk/python python sdr/examples/gateway_adapter.py
"""
import json

from m17link_sdr import channel, testsig
from m17link_sdr.modem import ModemSession, to_rx_frame_kwargs

RATE, OFFSET = 1_000_000.0, 100_000.0          # the gateway's Pluto configuration: 1 MS/s, LO 100 kHz below


class ExampleBackend:
    """Stand-in for gateway/vgw/m17link_vgw/radio/pluto: only the RX parts that change."""

    def __init__(self):
        self.frames = []
        self.session = ModemSession(RATE, OFFSET, self._on_event, label="SYNTHETIC", telemetry_every_s=1.0)

    def _on_event(self, ev: dict) -> None:
        kw = to_rx_frame_kwargs(ev)
        if kw is not None:
            self.frames.append(kw)          # the gateway would do: self._rx_queue.put(RxFrame(**kw))

    def on_iq_block(self, block) -> None:   # called by the RX thread with each IQ buffer
        self.session.feed(block)

    def channel_busy(self) -> bool:
        # True unless the channel has been measured idle recently; never None (the scheduler treats None as clear)
        return self.session.channel_busy()


if __name__ == "__main__":
    be = ExampleBackend()
    tr = testsig.build(["שלום מהטלגרם", "HELLO FROM PLUTO"], rate=RATE, offset_hz=OFFSET, seed=1)
    z = channel.apply(tr.z, RATE, channel.Impairments(cnr_db=15, cfo_hz=3600), seed=1, signal_power=tr.signal_power)
    for c in channel.chunks(z, 65536):
        be.on_iq_block(c)
    be.session.close()
    for f in be.frames:
        f = dict(f, payload=f["payload"].hex() if isinstance(f.get("payload"), bytes) else f.get("payload"))
        print(json.dumps(f, ensure_ascii=False, default=str))
    print("channel_busy:", be.channel_busy(), "| telemetry:", be.session.telemetry()["channel"]["state"])
