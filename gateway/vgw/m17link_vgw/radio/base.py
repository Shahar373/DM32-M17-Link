# SPDX-License-Identifier: MIT
"""The radio backend interface shared by every hardware option.

Telegram, messaging, location, voice and the web application talk only to this interface (through the
:class:`~m17link_vgw.radio.scheduler.RadioScheduler`), so the gateway's radio can change from the simulator to an
ADALM-PLUTO, a split SDR pair or a second DM32 without touching them.

A backend reports what it *can* do in :class:`Capabilities`. A capability that is not implemented, or that the
connected device does not offer, is ``False``: the web application hides its controls, and the API refuses it.
Nothing is reported as operational because it is planned.

Frames are M17-level, not RF-level: a received text arrives as an :class:`RxFrame` with its source callsign, and a
voice message leaves as Codec 2 frames in a :class:`TxFrame`. How the backend turns them into IQ, KISS or anything
else is its own business.
"""
from __future__ import annotations

import abc
import asyncio
import time
from dataclasses import asdict, dataclass, field
from typing import Awaitable, Callable, Literal

FrameKind = Literal["text", "voice", "location", "ack", "raw", "rc23", "telemetry"]
# rc23: a received raw RC2.3 VD (rc23.py); telemetry: a return report to the field handheld, payload = the VD message


@dataclass
class Capabilities:
    rx_packet: bool = False          # receive M17 packet data (SMS, VD)
    tx_packet: bool = False          # transmit M17 packet data
    rx_voice: bool = False           # receive M17 voice streams (Codec 2)
    tx_voice: bool = False           # transmit M17 voice streams
    tx_telemetry: bool = False       # carry a "telemetry" frame (a raw VD message to one station, no ACK; RC2.3 C4B)
    voice_modes: tuple[int, ...] = ()  # Codec 2 bit rates the backend can carry (3200, 1600)
    rx_location: bool = False        # decode position reports (VD location, META GNSS)
    channel_occupancy: bool = False  # can tell whether the channel is busy
    signal_quality: bool = False     # reports RSSI / SNR / level per received frame
    frequency_control: bool = False  # the gateway can set the frequency
    gain_control: bool = False       # RX gain
    tx_power_control: bool = False   # TX attenuation / power
    frequency_correction: bool = False
    tx_inhibit: bool = False         # the device has its own TX inhibit that the gateway can read
    device_arming: bool = False      # the device needs its own operator arming (DM32 "Host TX?")
    pcm_audio: bool = False
    text_max: int | None = None      # bytes of UTF-8 in one text; None: only the configured limit
    # who may repeat an addressed text that got no acknowledgement (docs/protocol RELIABLE_MESSAGING.md, section 8):
    # "gateway" = this backend sends a VD text with a wire id the gateway chooses and the gateway owns the retries;
    # "radio" = the radio's firmware owns them (the gateway never repeats); "none" = no acknowledged exchange here
    # (plain SMS only). Only a backend that really supports it says anything but "none".
    reliable_owner: str = "none"
    reliable_reason: str = ""        # why it is "none" (shown by GET /api/v1/reliable)
    reconnect: bool = True
    simulated: bool = False
    live_voice: bool = False         # carries speech while it is spoken (live_open / live_frame / live_close)
    live_codecs: tuple[str, ...] = ()
    live_voice_reason: str = "live voice from a computer is not implemented for this radio"
    rx_only: bool = False            # no transmit path exists at all: the UI and the API refuse composing and arming

    def to_dict(self) -> dict:
        d = asdict(self)
        d["voice_modes"], d["live_codecs"] = list(self.voice_modes), list(self.live_codecs)
        return d


# ---- channel occupancy (listen before talk) -----------------------------------------------------------------------
# Unknown is never clear. A transmission may start only when a backend reports, from a measurement no older than
# ``max_age_s``, that the channel is idle, and nothing in the report contradicts that. Everything else blocks TX:
# no receiver, no measurement yet, a stale measurement, a disconnected device, a report that is not a plain bool, or
# a report that contradicts itself (the DM32 says "M17 call in progress" but "channel free").
CHANNEL_MAX_AGE_S = 2.0


@dataclass(frozen=True)
class ChannelState:
    busy: bool | None                 # True busy, False idle, None unknown
    source: str = "none"              # activity_detector | decoder_carrier | dm32_status | simulator | none
    age_s: float | None = None        # seconds since the measurement this rests on (None: no measurement)
    state: str = ""                   # the detector's own word (IDLE, M17_DETECTED, OTHER_ACTIVITY, ...)
    detail: str = ""
    rx_active: bool | None = None     # the device says it is receiving an M17 call now (DM32 F1)

    def to_dict(self) -> dict:
        d = asdict(self)
        clear, code, why = channel_verdict(self)
        d.update(clear=clear, verdict=code, verdict_detail=why)
        return d


def channel_verdict(cs: "ChannelState | None", max_age_s: float = CHANNEL_MAX_AGE_S) -> tuple[bool, str, str]:
    """(clear, code, detail). ``clear`` is True only for a fresh, consistent "idle". Codes:
    ``""`` (clear), ``channel_busy``, ``channel_unknown``, ``channel_stale``, ``channel_inconsistent``."""
    if not isinstance(cs, ChannelState):
        return False, "channel_unknown", "the backend gave no channel report"
    if cs.busy is None:
        return False, "channel_unknown", cs.detail or f"no channel measurement ({cs.source})"
    if not isinstance(cs.busy, bool) or (cs.rx_active is not None and not isinstance(cs.rx_active, bool)):
        return False, "channel_inconsistent", f"channel report is not a yes/no answer ({cs.busy!r}, {cs.rx_active!r})"
    if not cs.busy and cs.rx_active:
        return False, "channel_inconsistent", "the device reports an M17 call in progress on a free channel"
    if not cs.busy and cs.state and cs.state not in ("IDLE", "idle"):
        return False, "channel_inconsistent", f"'free' while the detector says {cs.state}"
    age = cs.age_s
    if age is None or not isinstance(age, (int, float)) or age != age or age < 0:
        return False, "channel_stale", f"the channel report has no usable age ({age!r})"
    if age > max_age_s:
        return False, "channel_stale", f"the last channel measurement is {age:.1f} s old (limit {max_age_s:g} s)"
    if cs.busy:
        return False, "channel_busy", cs.detail or f"channel busy ({cs.state or cs.source})"
    return True, "", ""


@dataclass
class Identity:
    backend: str                     # simulator | pluto | split_sdr | dm32
    physical: bool
    model: str = ""
    serial: str = ""
    firmware: str = ""
    driver: str = ""
    detail: dict = field(default_factory=dict)

    def to_dict(self) -> dict:
        return asdict(self)


@dataclass
class SignalReport:
    rssi_dbm: float | None = None    # absolute; how far to trust it is in rssi_basis
    rssi_basis: str | None = None    # "calibrated" | "estimated" (a fixed, uncalibrated conversion) | None: not stated
    measured_at: float | None = None # when, on this host's clock; None: at the reception time
    level_dbfs: float | None = None  # relative to the converter's full scale
    snr_db: float | None = None
    above_floor_db: float | None = None
    fec_corrected: int | None = None

    def to_dict(self) -> dict:
        return {k: v for k, v in asdict(self).items() if v is not None}

    def station(self) -> dict:
        """The arguments of ``StationService.touch`` that describe the link."""
        return {"rssi_dbm": self.rssi_dbm, "snr_db": self.snr_db, "rssi_basis": self.rssi_basis, "signal_at": self.measured_at}


@dataclass
class RxFrame:
    kind: FrameKind
    src: str
    dst: str = "@ALL"
    text: str | None = None
    payload: bytes = b""                     # raw packet payload / VD body
    voice_frames: bytes = b""                # Codec 2 frames, concatenated
    voice_mode: int | None = None
    voice_codec: str = "codec2"              # "imbe_4400" (HD LIVE): voice_mode is then 4400 and a lost frame is 11 zero bytes, see voice_rx["lost_at"]
    voice_rx: dict | None = None             # what the receiver observed of this stream: frames_ok / missing / untrusted, duplicates ...
    location: dict | None = None             # m17link.location fields (lat, lon, alt_m, ...)
    vd_id: int | None = None
    ack_for: int | None = None               # a VD ACK: the wire id it acknowledges
    ack_result: int | None = None            # VD ACK result: 0 ok, 1 duplicate, 2 rejected
    ackreq: bool = False                     # a VD text that asks for a receipt
    text_crc: int | None = None              # the VD message's own CRC-16 (duplicate key, contract section 4)
    vd_repeat: bool = False                  # a VD text heard before in an earlier transmission (vd_repeats="report")
    ack_duplicate: bool = False              # informational: the same ACK was heard before (it is still delivered)
    battery_pct: float | None = None
    signal: SignalReport = field(default_factory=SignalReport)
    rx_time: float = field(default_factory=time.time)
    can: int | None = None
    simulated: bool = False
    raw_id: str = ""                         # backend-level id for duplicate tracking
    path: str = ""                           # with two receivers: which one this copy came from (core/diversity.py)


@dataclass
class TxFrame:
    kind: FrameKind
    src: str
    dst: str
    text: str | None = None
    payload: bytes = b""
    voice_frames: bytes = b""
    voice_mode: int | None = None
    vd_id: int | None = None                 # VD wire id (text: chosen by the gateway; ack: the id acknowledged)
    ackreq: bool = False                     # VD text that asks the addressed station for a receipt
    attempt: int = 1                         # on-air transmission number of this wire id (1 = first)
    ref: str = ""                            # message / voice id
    airtime_s: float = 0.0                   # estimated by the scheduler before it keys up
    accepted_at: float = 0.0                 # wall time the message was accepted (timing only; 0 = unknown)
    timeline: object | None = field(default=None, compare=False, repr=False)   # radio.timing.TxTimeline
    stopped: bool = False                    # its cancellation was asked for while the backend had it
    # called by the scheduler right before the backend: fn(frame) -> GateDecision (may replace ``payload``)
    prepare: Callable | None = field(default=None, compare=False, repr=False)

    def mark(self, name: str) -> None:
        """Record a timing mark when the scheduler attached a timeline (measurement only; never raises)."""
        t = self.timeline
        if t is not None:
            try:
                t.mark(name)
            except Exception:  # noqa: BLE001
                pass


@dataclass
class TxResult:
    ok: bool
    started_at: float
    ended_at: float
    airtime_s: float
    detail: str = ""
    simulated: bool = False
    # what the result rests on: "iq_sent" (the SDR accepted all samples), "radio_reported" (the DM32's own TX
    # counters), "simulated"; never "delivered" - delivery needs an acknowledgement from the receiver
    evidence: str = ""
    ambiguous: bool = False     # the radio had the frame and the outcome is unknown: never repeat it automatically
    # the radio never put anything of it on air, and that is certain: "cancelled", "channel_busy", or why the gate was closed. Not an attempt
    withheld: str = ""
    filled: int = 0             # HD LIVE: 40 ms units the radio replaced with silence because they did not reach it in time


RxHandler = Callable[[RxFrame], Awaitable[None] | None]


class RadioError(RuntimeError):
    pass


class RadioBackend(abc.ABC):
    """Life cycle: ``start()`` connects (and keeps reconnecting in the background), ``stop()`` releases the device.

    State strings: ``stopped``, ``connecting``, ``connected`` (idle), ``rx``, ``tx``, ``reconnecting``,
    ``unavailable`` (hardware or driver missing; the gateway keeps running), ``error``.
    """

    kind: str = "base"
    physical: bool = True

    def __init__(self):
        self.state = "stopped"
        self.state_since = time.time()
        self.last_error = ""
        self.counters: dict[str, int] = {"rx_frames": 0, "rx_text": 0, "rx_voice": 0, "rx_location": 0,
                                         "rx_invalid": 0, "rx_duplicates": 0, "tx_frames": 0, "tx_failed": 0,
                                         "reconnects": 0}
        self._rx_handler: RxHandler | None = None
        self._state_listeners: list[Callable[[str, str], None]] = []
        self.config_values: dict = {}
        self.on_stop = lambda rec: None              # what the radio said to a stop request (event loop)
        self.on_permission_ended = lambda why: None  # (event loop) the radio ended a call and the permission to send with it
        self.live_wanted = lambda: False             # does anybody listen? (only the simulator asks)
        self.live_rx = lambda kind, **k: None        # audio while it is received (core/live.py): start, frame, end; any thread

    # ---- wiring ---------------------------------------------------------------------------------------------
    def on_rx(self, fn: RxHandler) -> None:
        self._rx_handler = fn

    def on_state(self, fn: Callable[[str, str], None]) -> None:
        self._state_listeners.append(fn)

    def set_state(self, state: str, detail: str = "") -> None:
        if state == self.state and not detail:
            return
        self.state, self.state_since = state, time.time()
        if detail:
            self.last_error = detail if state in ("error", "unavailable", "reconnecting") else self.last_error
        for fn in self._state_listeners:
            try:
                fn(state, detail)
            except Exception:  # noqa: BLE001
                pass

    async def deliver(self, frame: RxFrame) -> None:
        self.counters["rx_frames"] += 1
        key = {"text": "rx_text", "voice": "rx_voice", "location": "rx_location"}.get(frame.kind)
        if key:
            self.counters[key] += 1
        if self._rx_handler:
            r = self._rx_handler(frame)
            if r is not None:
                await r

    # ---- contract -------------------------------------------------------------------------------------------
    @abc.abstractmethod
    def identity(self) -> Identity: ...

    @abc.abstractmethod
    def capabilities(self) -> Capabilities: ...

    @abc.abstractmethod
    async def start(self) -> None: ...

    @abc.abstractmethod
    async def stop(self) -> None: ...

    @abc.abstractmethod
    async def transmit(self, frame: TxFrame) -> TxResult:
        """Key up, send one frame, key down. Only the scheduler calls this, after the TX gate allowed it."""

    def channel_state(self) -> ChannelState:
        """What the backend knows about the channel now. The default: nothing, which blocks transmission."""
        return ChannelState(None, "none", detail=f"the {self.kind} backend cannot measure the channel")

    def want_channel_report(self) -> None:
        """A transmission waits: a backend that polls its device (DM32) may fetch a fresh report sooner."""

    def channel_busy(self) -> bool:
        """True unless the channel is known to be clear (unknown, stale and inconsistent count as busy)."""
        try:
            return not channel_verdict(self.channel_state())[0]
        except Exception:  # noqa: BLE001  - a failing report is an unknown channel, never a clear one
            return True

    def live_status(self) -> dict | None:
        """What the radio says of the live call that runs: {"state", "reason", "units"}. None: this backend does not know."""
        return None

    def device_tx_ready(self) -> tuple[bool, str]:
        """Whether the device itself will transmit now (DM32: its operator armed Host TX). Default: yes."""
        return True, ""

    def device_inhibited(self) -> bool | None:
        return None

    # A radio that keeps a permission or a queue of its own must be told to stop; closing the gate is not enough (DM32, radio/dm32/stop.py).
    def request_stop(self, reason: str, *, kind: str = "disarm", by: str = "") -> dict | None:
        """Any thread; never blocks. None: this radio holds nothing that outlives the Gateway's gate."""
        return None

    def stop_status(self) -> dict | None:
        return None

    async def stop_settled(self, timeout: float = 2.0, *, confirmed: bool = False) -> dict | None:
        """The record of the last stop request, as soon as it says more than "pending" (with ``confirmed``: as soon as it is confirmed)."""
        end = time.monotonic() + timeout
        while (r := self.stop_status()) is not None and time.monotonic() < end and (r["state"] != "confirmed" if confirmed else r["state"] == "pending"):
            await asyncio.sleep(.02)
        return self.stop_status()

    def local_tx_active(self) -> bool:
        """The device is transmitting by itself (DM32: its operator holds PTT)."""
        return False

    async def reconnect(self) -> None:
        await self.stop()
        self.counters["reconnects"] += 1
        await self.start()

    async def configure(self, **values) -> dict:
        """Apply supported settings (frequency_hz, rx_gain_db, tx_attenuation_db, ...). Unsupported keys raise."""
        if values:
            raise RadioError(f"{self.kind} does not support configuring {', '.join(values)}")
        return {}

    def health(self) -> dict:
        return {"state": self.state, "since": self.state_since, "last_error": self.last_error,
                "counters": dict(self.counters), "channel_busy": self.channel_busy(),
                "channel": _safe_channel(self),
                "config": dict(self.config_values)}

    def identity_problem(self) -> str:
        """Why the connected radio is not the one this gateway expects; empty when nothing speaks against it."""
        return ""

    def data_path(self) -> dict:
        """Is data arriving from the radio now? ``basis`` says what was measured: "iq" (SDR samples), "kiss" (the radio
        answering on the cable) or "none" (this backend has nothing to measure: the link state is all there is).
        Neither says that a transmitter was heard."""
        return {"basis": "none", "ok": self.state in ("connected", "rx", "tx"), "age_s": None, "max_age_s": None}

    def describe(self) -> dict:
        return {"identity": self.identity().to_dict(), "capabilities": self.capabilities().to_dict(),
                "health": self.health(), "physical": self.physical, "kind": self.kind}


def _safe_channel(b: "RadioBackend") -> dict:
    try:
        return b.channel_state().to_dict()
    except Exception as e:  # noqa: BLE001
        return {"busy": None, "clear": False, "verdict": "channel_unknown", "verdict_detail": f"report failed: {e}"}
