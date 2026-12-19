# SPDX-License-Identifier: MIT
"""Which M17 mode carries which payload. Five channels kept apart on purpose:

  M17_PACKET      standard M17 packet (SMS 0x05, RAW 0x00 + VD or APL). Interoperable with any M17 radio for SMS.
  M17_VOICE       Codec 2 3200 stream (mode A). Live PTT voice and Gateway-to-radio voice messages.
  M17_VOICE_DATA  Codec 2 1600 + 8 data bytes per frame (mode B): small reports riding the operator's own voice.
  M17_DATA_ONLY   16 data bytes per stream frame (mode C), `m17link.bearer.stream_frame_payloads`.
  M17LINK_APP     the M17Link application layer (`m17link.apl`, VD) carried inside one of the above.

The router never sends anything; it answers "which channel, and why", from the existing transport model
(`m17link.transport_model`) and the limits in docs/protocol. The default for everything small is the packet.
"""
from __future__ import annotations

import dataclasses
import enum

from m17link import transport_model as TM
from m17link import vdata
from m17link.bearer import STREAM_MTU

PACKET_MAX = 822                    # M17 packet payload limit (KISS port 0)
VD_TEXT_MAX = 80                    # VD text body limit
SMS_TEXT_MAX = 821


class Channel(str, enum.Enum):
    M17_PACKET = "m17_packet"
    M17_VOICE = "m17_voice"
    M17_VOICE_DATA = "m17_voice_data"
    M17_DATA_ONLY = "m17_data_only"


class Kind(str, enum.Enum):
    SHORT_TEXT = "short_text"       # a normal chat line
    EXT_TEXT = "ext_text"           # longer text
    POSITION = "position"
    BATTERY = "battery"
    STATUS = "status"
    TELEMETRY = "telemetry"
    STRUCT = "struct"               # structured application message (envelope)
    SMALL_DATA = "small_data"
    FILE = "file"
    RECEIPT = "receipt"
    LIVE_VOICE = "live_voice"
    VOICE_MESSAGE = "voice_message"  # Telegram -> radio: still a live-format voice stream, nothing stored


@dataclasses.dataclass
class Route:
    channel: Channel
    wire: str                       # what is put on the channel
    reason: str
    air_s: float | None = None
    goodput_bps: float | None = None
    confirmed: bool = False
    fragments: int = 1
    notes: tuple[str, ...] = ()


def _packet_air(n: int) -> float:
    return TM.air("packet", n)


def route(kind: Kind, size: int, *, confirm: bool = False, frame_loss: float = 0.02, voice_active: bool = False,
          prefer_stream: bool = False) -> Route:
    """Pick the channel. `size` is the application payload in bytes (UTF-8 for text). `voice_active`: the operator's
    own PTT voice is being sent right now (only then can mode B data ride along)."""
    if kind in (Kind.LIVE_VOICE, Kind.VOICE_MESSAGE):
        return Route(Channel.M17_VOICE, "Codec 2 3200 stream", "voice is a stream; no storage, no retransmission",
                     notes=("never re-sent automatically after an uncertain delivery",))
    if kind in (Kind.POSITION, Kind.BATTERY, Kind.STATUS) and size <= 98:
        if voice_active:
            return Route(Channel.M17_VOICE_DATA, "VD slots in 1600 voice+data", "rides the operator's own transmission",
                         air_s=0.0, notes=("only while the operator holds PTT in 1600+data", "never keys the radio"))
        return Route(Channel.M17_PACKET, "VD packet (RAW 0x00)", "a report is far below one packet frame budget",
                     air_s=_packet_air(size + 12), confirmed=confirm)
    if kind == Kind.RECEIPT:
        return Route(Channel.M17_PACKET, "VD ack (type 6) packet", "receipts are tiny", air_s=_packet_air(14))
    if kind == Kind.TELEMETRY and size <= 98:
        return Route(Channel.M17_PACKET, "VD telemetry packet", "n x (channel, i32) fits one packet",
                     air_s=_packet_air(size + 12), confirmed=confirm)
    if kind == Kind.SHORT_TEXT and size <= SMS_TEXT_MAX and not confirm:
        return Route(Channel.M17_PACKET, "M17 SMS (type 0x05)", "standard M17, readable by any M17 radio",
                     air_s=_packet_air(size + 1), notes=("no receipt in plain SMS",))
    if size <= VD_TEXT_MAX and kind in (Kind.SHORT_TEXT, Kind.STATUS) and confirm:
        return Route(Channel.M17_PACKET, "VD text packet with ACKREQ", "short text that asks for a receipt",
                     air_s=_packet_air(size + 12), confirmed=True)
    if size <= PACKET_MAX - 20:
        wire = "APL (1 fragment) in a packet" if confirm else "RAW packet"
        return Route(Channel.M17_PACKET, wire, "fits one packet; a stream adds 80 ms and gains nothing",
                     air_s=_packet_air(size + (8 + 18 if confirm else 0)), confirmed=confirm,
                     goodput_bps=8 * size / (_packet_air(size + 26) + (0.30 if confirm else 0)))
    # large: the model decides between packet+APL and stream+APL (DATA ONLY), fragment size included
    c = TM.choose(size, frame_loss)
    ch = Channel.M17_DATA_ONLY if (c["bearer"] == "stream" or prefer_stream) else Channel.M17_PACKET
    if prefer_stream and c["bearer"] != "stream":
        c = {"bearer": "stream", "mtu": STREAM_MTU, "expected_s": TM.expected_time(size, "stream", STREAM_MTU, frame_loss),
             "expected_bps": 0}
        c["expected_bps"] = 8 * size / c["expected_s"]
    frs = len(TM.fragment_sizes(size, c["bearer"], c["mtu"]))
    return Route(ch, f"APL over {c['bearer']} (fragments of {c['mtu']} B)",
                 f"model: lowest expected time at {frame_loss:.1%} frame loss", air_s=c["expected_s"],
                 goodput_bps=c["expected_bps"], confirmed=True, fragments=frs,
                 notes=("EXPERIMENTAL model choice; manual selection stays the default",))


def crossover_table(sizes=(100, 400, 800, 1000, 2000, 3836, 10000), losses=(0.0, 0.005, 0.02, 0.05)) -> list[dict]:
    """Where DATA ONLY (stream) is, and is not, the right bearer, from the model. MODEL, not a radio measurement."""
    rows = []
    for n in sizes:
        for p in losses:
            c = TM.choose(n, p)
            ts = min(TM.expected_time(n, "stream", m, p) for m in TM.STREAM_MTUS)
            tp = min(TM.expected_time(n, "packet", m, p) for m in TM.PACKET_MTUS)
            rows.append({"bytes": n, "frame_loss": p, "best": c["bearer"], "best_mtu": c["mtu"],
                         "packet_s": round(tp, 2), "stream_s": round(ts, 2), "best_bps": round(c["expected_bps"])})
    return rows
