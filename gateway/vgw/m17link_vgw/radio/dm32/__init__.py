# SPDX-License-Identifier: MIT
"""Dm32SerialBackend: a second DM32 running M17Link firmware as the gateway's radio, over its serial link (the CH340
programming cable, UART0 115200 8N1, KISS + the M17Link control extension).
Status: IMPLEMENTED for text over the Phase 10 adapter; SIMULATION_VERIFIED against the Phase 10 virtual radios
(``m17link.peer_sim``); HARDWARE_UNVERIFIED (the host TNC has never run against a real radio, HW-D1).

It reuses the Phase 10 gateway's :class:`m17link_gateway.radio.RadioAdapter` unchanged: exclusive serial ownership
with the shared M17Link device lock, capability discovery at every connection, stale-status detection, reconnection,
the persisted VD wire id, and the rule that the gateway never arms the radio. The radio transmits only after its
own operator answers "Host TX?" on the keypad; ``device_tx_ready`` reports that, and the gateway asks the radio to
show the question (``request_arm``) at most every 30 s while traffic waits.

Channel occupancy comes from the radio's own report (firmware F1, PR #25: GET_STATUS valid bit 0x20, profile
``m17link-preview-next``). RC1 firmware does not report it, so the channel is unknown and **the gateway does not
transmit through an RC1 radio** (G1: unknown is never clear).

The serial line is also the radio's PTT line. ``line.py`` keeps the gateway silent while the radio sends on its own
(a forwarded call, an inbound message) and polls slowly otherwise (PR #26 VOICE_OVER_CABLE §5–6).

RSSI (RC2.3 C5): a radio with capability RX_EVENT names the packet each RX_META measured. Only then does a Location v1, D1 or
DT1 report carry a level, always as an uncalibrated estimate; with any other firmware it stays unknown.

What this backend still reports as unavailable rather than pretending (DM32_GATEWAY_CONTRACT.md): SNR,
frequency/channel control. Voice (both ways, off by default) is voice_rx.py / voice_tx.py,
DM32_DIRECT_VOICE.md.
"""
from __future__ import annotations

import asyncio
import contextlib
import os
import threading
import time

from ...aio import wait_within
from ...config import Config
from ..base import (Capabilities, ChannelState, Identity, RadioBackend, RadioError, RxFrame, SignalReport, TxFrame,
                    TxResult)
from . import devstatus
from .line import HD_CALL, IDLE, QUIET, LineConfig, LineDecision, LineState, LineWatch, decide
from .portguard import PortGuard, open_in_this_process
from .session import SessionPolicy, SessionTracker
from .stop import MAY_STILL_GO, TAKEN_BACK, RadioStop
from .voice_rx import Dm32VoiceRx

ARM_REQUEST_EVERY_S = 30.0
UNCLEAN_SETTLE_S = 35.0    # longer than the radio's longest call


def _signal(d: dict) -> SignalReport:
    """The level of one report as ``hostmsg`` found it, or nothing."""
    if d.get("rssi_dbm") is None:
        return SignalReport()
    return SignalReport(rssi_dbm=d["rssi_dbm"], rssi_basis=d.get("rssi_basis"), measured_at=d.get("rssi_at"))


class Dm32SerialBackend(RadioBackend):
    kind = "dm32"
    physical = True

    def __init__(self, cfg: Config, transport_factory=None, describe: str = "", device_simulated: bool = False):
        """``device_simulated``: the transport leads to a virtual radio (tests, m17link.peer_sim). The adapter then
        accepts a device that says it is a simulation; the TX gate still applies the physical-radio rules."""
        super().__init__()
        self.device_simulated = device_simulated
        self.cfg = cfg
        self._factory = transport_factory
        self._unclosed: set = set()              # transports whose port is not proven closed (portguard.py)
        self._describe = describe
        self.adapter = None
        self._loop: asyncio.AbstractEventLoop | None = None
        self._pump: threading.Thread | None = None
        self._stop = threading.Event()
        self._lock = threading.RLock()
        self._pending: dict[int, asyncio.Future] = {}
        self.wire_start = 1                      # the SDK's next wire id, restored and saved by the gateway core
        self._refs: dict[int, str] = {}
        self._last_arm_req = 0.0
        self.config_values = {"port": cfg.radio.dm32.port, "baudrate": cfg.radio.dm32.baudrate}
        d = cfg.radio.dm32
        self.line = LineState(LineConfig(idle_interval_s=d.idle_status_interval_s,
                                         pre_tx_interval_s=d.pre_tx_status_interval_s,
                                         rx_active_interval_s=d.rx_active_status_interval_s,
                                         quiet_resume_s=d.quiet_resume_s, guard_s=d.guard_s))
        self.watch: LineWatch | None = None
        # ---- G-5: the reliable path (docs/integration/DM32_HOST_PATH.md) ----------------------------------------------
        self.go_on = None                       # () -> (ok, why): is the gateway still armed and not inhibited
        self.ack_gate = None                    # set by core.reliable.Reliable: () -> (ok, why) from the scheduler / TX gate
        self._role_want = False                 # the loop side's verdict: may the Gateway be the acknowledger now?
        self._role_why = "not evaluated yet"
        self._role_next = 0.0
        self._role_err = ""
        self._role_soft_since: float | None = None
        self._rx_seen: dict[tuple[str, int], float] = {}      # receipts handed to the message table (live or recovered)
        self._to_all: dict[tuple[str, int], float] = {}
        self._in_crc: dict[tuple[str, int], int] = {}
        self._seen_in: dict[tuple[str, int], float] = {}      # (peer, wire id) of a text already presented: one route only
        self._role_task: asyncio.Task | None = None
        self.device = {"rec": None, "wall": 0.0, "error": "", "supported": None, "polls": 0, "errors": 0, "refused": 0, "next": 0.0}
        self.DEVICE_POLL_S = 5.0
        self._events_next, self._events_on = 0.0, False
        self.role_counters = {"declared": 0, "withdrawn": 0, "errors": 0, "vd_in": 0, "vd_ack": 0, "vd_ack_late": 0,
                              "loc_in": 0, "loc_bad": 0, "loc_dup": 0, "loc_other": 0, "debounced": 0, "dup_route": 0, "receipt_recovered": 0,
                              "loc_other_dst": 0, "rc23_in": 0}
        # Path A (docs/post-rc1/DM32_DIRECT_VOICE.md): forwarded M17 voice -> one voice message; read-only, off by default
        self.voice_rx = Dm32VoiceRx(self._voice_rx_deliver, idle_close_s=d.voice_idle_close_s, simulated=device_simulated)
        self.voice_rx.live = lambda kind, **k: self.live_rx(kind, **k)
        self.voice_rx_ignored = {"disabled": 0, "unsupported_firmware": 0}
        self.hdraw = None                        # [hddata] source = "dm32": HD DATA raw frames on the same line
        if cfg.hddata.enabled and cfg.hddata.source == "dm32":
            from .hdraw import HdLink
            self.hdraw = HdLink(device_simulated, cfg.hddata.transmit and cfg.radio.tx_enabled, cfg.hddata.real_transmit)
        self.hdlink, self.hdvoice = self.hdraw, None      # [hdlive]: HD LIVE calls as IMBE frames, on the same port
        if cfg.hdlive.enabled:
            from .hdraw import HdLink
            from .hdvoice import HdVoice
            self.hdlink = self.hdraw or HdLink(device_simulated)
            self.hdvoice = self.hdlink.voice = HdVoice(self._voice_rx_deliver, lambda kind, **k: self.live_rx(kind, **k), simulated=device_simulated,
                                                       transmit=cfg.hdlive.transmit and cfg.radio.tx_enabled, real=cfg.hdlive.real_transmit,
                                                       max_s=cfg.radio.max_voice_tx_seconds)
            self.hdvoice.on_late = self._audio_was_late
            self.hdvoice.on_unclean = self._hd_ended_unclean
        self.stops = RadioStop()                 # what the radio was told to stop, and whether it said so (stop.py)
        # (monotonic time, why, the status that was the newest then): a transmission of ours ended without a clean "sent".
        # "Newer" is another status, not a later stamp: the computer's clock may be set back in between
        self._unclean: tuple[float, str, dict | None] | None = None
        self._permission_gone = False            # the permission ended; the gateway has not disarmed yet
        self._hd_stops = 0                       # the stop count when the last HD LIVE call was opened
        self._closing = False                    # an orderly stop is under way
        self.on_taken_back = lambda ref, why: None      # (event loop) a message reported as handed over did not go out after all
        self.hd_sending = lambda: False          # set by core.hddata: one of our HD bursts is at the radio
        self.session = SessionTracker(SessionPolicy(session_s=self.line.cfg.session_s,
                                                    arm_status_max_age_s=max(15.0, min(25.0, 1.5 * d.idle_status_interval_s))))

    def port_problem(self) -> str:
        """"" when the serial port is certainly closed, else why that is not certain."""
        if self._pump and self._pump.is_alive():
            return "the thread that uses the port did not stop"
        held = open_in_this_process(self.cfg.radio.dm32.port)
        if held:
            return "the port is still open in the gateway"
        if held is None and self._unclosed:
            return "the port did not close cleanly"
        return ""

    # ---- wiring ---------------------------------------------------------------------------------------------
    def _make_adapter(self):
        try:
            from m17link_gateway.radio import ExclusiveSerialTransport, RadioAdapter
        except ImportError as e:
            raise RadioError(f"the Phase 10 gateway package is not available: {e}") from None
        d = self.cfg.radio.dm32
        factory = self._factory
        desc = self._describe or f"serial:{d.port}"
        if factory is None:
            from ..devlocks import shared_dir
            lock_dir = d.lock_dir or shared_dir(self.cfg)      # the directory every M17Link program locks in
            with contextlib.suppress(OSError):    # not now: taking the lock makes it again at each attempt (S8-38)
                os.makedirs(lock_dir, exist_ok=True)
            factory = lambda: ExclusiveSerialTransport(d.port, d.baudrate, lock_dir=lock_dir,  # noqa: E731
                                                       owner="m17link-vgw")
        inner = factory

        def watched():
            self.watch = LineWatch(PortGuard(inner(), self._unclosed), self.line.cfg)
            return self.hdlink.tap(self.watch) if self.hdlink else self.watch
        a = RadioAdapter(self.cfg.gateway.callsign, watched, simulated=self.device_simulated, describe=desc,
                         reconnect_backoff=self.cfg.radio.reconnect_backoff_s,
                         status_interval=self.line.cfg.idle_interval_s)
        a.on("message_in", self._on_in)
        a.on("message_state", self._on_state)
        a.on("connection", self._on_conn)
        a.on("vd_in", self._on_vd_in)
        a.on("vd_ack", self._on_vd_ack)
        a.on("position", self._on_position)
        a.on("rc23_vd", self._on_rc23_vd)
        a.on("stream_event", self._on_stream_event)
        return a

    def identity(self) -> Identity:
        i = self.adapter.info if self.adapter else None
        return Identity("dm32", True, model="Baofeng DM32-UV (M17Link firmware)",
                        firmware=(i.firmware + " / " + i.profile) if i and i.firmware else "",
                        driver="KISS + M17Link control extension (m17link SDK)",
                        detail=(i.to_dict() if i else {}) | {"port": self.cfg.radio.dm32.port})

    def capabilities(self) -> Capabilities:
        caps = self.adapter.info.capabilities if self.adapter else 0
        from m17link import kiss as K
        from m17link import vdata
        owner, why = self.reliable_owner_now()
        hd = self.hd_live_problem("tx")
        return Capabilities(live_voice=not hd, live_voice_reason=hd, live_codecs=() if hd else ("imbe_4400",),
                            rx_packet=bool(caps & K.CAP_RX_PACKET), tx_packet=bool(caps & K.CAP_TX_PACKET),
                            tx_telemetry=bool(caps & K.CAP_TX_PACKET),
                            rx_voice=self.voice_rx_ready()[0], tx_voice=bool(self._voice_tx_modes()),
                            voice_modes=tuple(sorted(set(self._voice_tx_modes()) | ({3200, 1600} if self.voice_rx_ready()[0] else set()),
                                                     reverse=True)), rx_location=bool(caps & K.CAP_RX_PACKET),
                            channel_occupancy=self._reports_channel(), signal_quality=False, frequency_control=False,
                            gain_control=False, tx_power_control=False, frequency_correction=False,
                            tx_inhibit=bool(caps & K.CAP_STATUS_EXT), device_arming=True,
                            reliable_owner=owner, reliable_reason=why, text_max=vdata.TEXT_MAX)

    def may_go_on(self) -> tuple[bool, str]:
        """The gateway's own gate, asked in the middle of a long transmission. Set by the gateway (``go_on``)."""
        return self.go_on() if self.go_on else (True, "")

    def voice_rx_ready(self) -> tuple[bool, str]:
        """May received voice streams become voice messages? Off unless configured; needs the radio to forward streams (capability
        bit RX_STREAM from GET_INFO) and the SDR helpers (frame placement) to be importable. Says why not, never guesses."""
        if not self.cfg.radio.dm32.voice_rx:
            return False, "radio.dm32.voice_rx is false"
        if not self.voice_rx.available:
            return False, self.voice_rx.unavailable
        from m17link import kiss as K
        caps = self.adapter.info.capabilities if self.adapter else 0
        if not caps & K.CAP_RX_STREAM:
            return False, "this firmware does not forward received M17 streams (capability RX_STREAM absent)"
        return True, ""

    # ---- HD LIVE ([hdlive]) ------------------------------------------------------------------------------------------------
    def hd_live_problem(self, way: str) -> str:
        """Why HD LIVE cannot be received ("rx") or sent ("tx") through this connection; "" when it can. A code, which the pages translate."""
        from m17link_hd import liveif
        v, a = self.hdvoice, self.adapter
        if v is None:
            return "hd_live_off"
        if a is None or not a.connected:
            return "radio_disconnected"
        if not a.info.capabilities & (liveif.CAP_RX if way == "rx" else liveif.CAP_TX):
            return "firmware_no_hd_live"
        return v.tx_problem() if way == "tx" else "" if v.host.info else "radio_not_ready"

    async def _hd_open(self, dst: str) -> None:
        """Ask the radio how it is, then begin. Raises CallRefused."""
        from .hdvoice import INFO_S, CallRefused
        v, why, stops = self.hdvoice, self.hd_live_problem("tx"), self.stops.count
        if why:
            raise CallRefused(why)
        asked = v.ask()
        while v.info_at < asked:
            if time.monotonic() - asked > INFO_S:
                raise CallRefused("radio_silent", "the radio did not answer V_HELLO")
            await asyncio.sleep(.01)
        if self.stops.count != stops:
            raise CallRefused("radio_not_armed", "TX was stopped")
        ok, why = self.armed_effective()
        if not ok:
            raise CallRefused("radio_not_armed", why)
        ok, why = self.may_go_on()                               # it may have closed while we asked
        if not ok:
            raise CallRefused("radio_not_armed", why)
        self._hd_stops = self.stops.count
        v.open(dst)

    async def _hd_close(self, abort: bool) -> dict:
        v = self.hdvoice
        v.close(abort)
        end = time.monotonic() + 4.0
        while v.sending and time.monotonic() < end:
            await asyncio.sleep(.02)
        if v.sending:
            v.closed("radio_silent")
        return v.result() or {"state": "refused", "reason": "link_lost", "units": 0, "filled": 0, "given": 0}

    async def live_open(self, src: str, dst: str, codec: str) -> None:
        from .hdvoice import CallRefused
        if codec != "imbe_4400":
            raise CallRefused("codec_not_supported")
        prev = self.state
        self.set_state("tx")                                     # nothing else is written from here on
        try:
            await self._hd_open(dst)
        except BaseException:
            self._tx_over(prev)
            raise

    async def live_frame(self, unit: bytes) -> None:
        self.hdvoice.unit(unit)

    async def live_close(self, why: str) -> dict:
        try:
            return await self._hd_close(abort=why.startswith("gate:"))
        finally:
            self._tx_over("connected")

    def live_status(self) -> dict | None:
        return self.hdvoice.result() if self.hdvoice else None

    def _tx_over(self, prev: str) -> None:
        if self.state == "tx":
            self.set_state(prev if prev != "tx" else "connected")

    async def _transmit_hd_live(self, frame: TxFrame) -> TxResult:
        """A recorded message as an HD LIVE call, at the pace of speech. Never sent again by itself, and never as another codec."""
        from .hdvoice import AHEAD, CallRefused
        t0, v = time.time(), self.hdvoice

        def no(why: str, ambiguous: bool = False, aired: float = 0.0, filled: int = 0) -> TxResult:
            return TxResult(False, t0, time.time(), aired, why, simulated=self.device_simulated, ambiguous=ambiguous, filled=filled)
        units = [frame.voice_frames[i:i + 22] for i in range(0, len(frame.voice_frames), 22)]
        if not units or len(units[-1]) != 22:
            return no("the recording is not whole IMBE units")
        if v is not None and len(units) * .04 > v.longest_s:
            return no(f"too_long: the radio takes calls of {v.longest_s:g} s")
        try:
            await self.live_open(frame.src, frame.dst, "imbe_4400")
        except CallRefused as e:
            return no(f"{e.code}: {e}")
        t, r = time.monotonic(), None
        why = "error"
        try:
            for i, u in enumerate(units):
                await asyncio.sleep(max(0.0, t + (i - AHEAD) * .04 - time.monotonic()))
                if not v.sending:
                    break
                ok, gate = self.may_go_on() if i % 25 == 24 else (True, "")
                if not ok:
                    why = f"gate:{gate}"
                    break
                await self.live_frame(u)
            else:
                why = "end"
        finally:
            r = await self.live_close(why if why == "end" else "gate:" + why)
        aired = r["units"] * .04
        if r["state"] == "done":
            return TxResult(True, t0, time.time(), aired, f"HD LIVE: {r['units']} units on air" + (f", {r['filled']} filled with silence" if r["filled"] else ""),
                            simulated=self.device_simulated, evidence="radio_reported", filled=r["filled"])
        return no(f"{r['reason'] or r['state']}: HD LIVE {r['state']} by the radio after {aired:.1f} s" + (f" ({why})" if why.startswith("gate:") else ""),
                  ambiguous=r["state"] == "aborted" and bool(r.get("on_air") or r["given"]) or r["reason"] == "audio_too_late", aired=aired, filled=r["filled"])

    def _voice_tx_modes(self) -> tuple[int, ...]:
        """Codec 2 modes this radio may be sent as a host stream: none unless ``radio.dm32.voice_tx`` and ``radio.tx_enabled`` are set
        and the firmware advertises TX_STREAM plus the voice mode (VOICE_3200 / VOICE_1600). Never guessed from a profile name."""
        d = self.cfg.radio
        if not (d.dm32.voice_tx and d.tx_enabled and self.adapter):
            return ()
        from m17link import kiss as K
        c = self.adapter.info.capabilities
        if not c & K.CAP_TX_STREAM:
            return ()
        return tuple(m for m, bit in ((3200, K.CAP_VOICE_3200), (1600, K.CAP_VOICE_1600)) if c & bit)

    def _send_segment(self, seg) -> tuple[int, str]:
        """One stream on the wire (pump thread excluded by the lock), paced by the SDK on 40 ms deadlines. -> (frames written, the radio's
        own result word for that stream, or why there is none). The radio's result is this stream's only when its stream_id moved by exactly one
        since the status asked right before the stream (S8-77): a radio that missed the LSF still says what became of the stream before."""
        from m17link import kiss as K
        with self._lock:
            c = self.adapter.client
            if c is None or not self.adapter.connected:
                return 0, "the DM32 is not connected"
            if self.stops.owed:
                return 0, "TX was stopped"
            try:
                base = c.get_status()                         # contract revision 4: a stream is taken only right after a request with the next number
            except Exception as e:  # noqa: BLE001
                return 0, f"the radio did not answer before the stream ({type(e).__name__})"
            n = c.send_stream(seg.lsf, seg.payloads)
            if n < len(seg.payloads) and self.stops.owed:
                self._stop_step(time.monotonic(), force=True)      # our own stream was all that used the line
            # the result stays NONE while the radio drains its ring (up to ~0.4 s after the last frame): ask a few times, slowly
            end, st, moved = time.monotonic() + 3.0, {}, 0
            while time.monotonic() < end:
                try:
                    st = c.get_status()
                except Exception as e:  # noqa: BLE001
                    return n, f"no stream result from the radio ({type(e).__name__})"
                if "stream_id" not in base or "stream_id" not in st:
                    break                                     # nothing says whose result it would be
                moved = K.seq_advanced(base["stream_id"], st["stream_id"])       # u8, wraps
                if moved > 1 or moved == 1 and st.get("stream_result_code", 1):
                    break
                time.sleep(0.3)
        if "stream_result" not in st or "stream_id" not in base or "stream_id" not in st:
            return n, "no stream result in the radio's status (firmware without the v3 status)"
        if moved != 1:                                        # not taken, or the radio is at somebody else's stream (or restarted)
            return n, "no stream result for this stream: the radio did not take it, or has taken another since"
        return n, str(st["stream_result"])

    async def _transmit_voice(self, frame: TxFrame) -> TxResult:
        from m17link import kiss as K

        from . import voice_tx as VT
        t0 = time.time()

        def no(why: str, ambiguous: bool = False) -> TxResult:
            return TxResult(False, t0, time.time(), 0.0, why, simulated=self.device_simulated, ambiguous=ambiguous)
        mode = frame.voice_mode or 3200
        if mode == 4400:
            return await self._transmit_hd_live(frame)
        if mode not in self._voice_tx_modes():
            return no(f"voice {mode} is not available on this radio (radio.dm32.voice_tx off, TX disabled, or the firmware does not "
                      f"advertise TX_STREAM and the mode)")
        try:
            segs = VT.plan(frame.voice_frames, mode, self.cfg.gateway.callsign, frame.dst, float(self.adapter.info.max_tx_seconds or 0))
        except (VT.VoiceTxError, Exception) as e:  # noqa: BLE001
            return no(f"voice not sent: {e}")
        prev, done, aired, words, stops = self.state, 0, 0.0, [], self.stops.count
        self.set_state("tx")
        try:
            for seg in segs:
                ok, why = self.armed_effective()          # strict: not during a received call, not after the rights lapsed
                if ok and done:                           # between segments: the gateway's own inhibit and disarm stop a long message too
                    ok, why = self.may_go_on()
                if self.stops.count != stops or frame.stopped:
                    ok, why = False, "TX was stopped"
                if not ok:
                    if done:
                        self._ended_unclean("the rest of a voice message was not sent")
                    r = no(f"segment {seg.index + 1}/{seg.count} not sent, {done} sent: {why} (never resent automatically)",
                           ambiguous=bool(done))
                    r.withheld = "" if done or why != "TX was stopped" else "cancelled" if frame.stopped else "not_armed"
                    return r
                try:
                    n, word = await self._stoppable(asyncio.to_thread(self._send_segment, seg), stops)
                except Exception as e:  # noqa: BLE001 - the link died while the stream was being written
                    self._no_result("a voice stream was interrupted", stops)
                    return no(f"segment {seg.index + 1}/{seg.count} interrupted ({type(e).__name__}); {done} segment(s) aired; "
                              f"the message is not resent automatically", ambiguous=True)
                words.append(word)
                if word.startswith("underrun"):               # the radio disarms itself on this (S8-01)
                    self.on_permission_ended("underrun")
                if n < len(seg.payloads) or not word.startswith("sent"):
                    ended = f"a voice stream ended as: {word}"
                    if (n or done) and not word.startswith(("sent", K.TX_RESULTS[K.RESULT_MAX_TIME], K.TX_RESULTS[K.RESULT_REFUSED],
                                                             K.TX_RESULTS[K.RESULT_UNDERRUN])):     # an underrun ended it above
                        said = word.startswith("code ") or word in [v for k, v in K.TX_RESULTS.items() if k != K.RESULT_NONE]
                        self._no_result(ended, stops, said=said)
                    else:
                        self._ended_unclean(ended)
                    return no(f"segment {seg.index + 1}/{seg.count} failed ({word}); {done} segment(s) aired; "
                              f"the message is not resent automatically", ambiguous=bool(n or done))
                done += 1
                aired += seg.seconds
            self._unclean = None                          # the radio sent it all: it was armed to the end
        finally:
            if self.state == "tx":
                self.set_state(prev if prev != "tx" else "connected")
        return TxResult(True, t0, time.time(), aired, f"{done} segment(s) aired: " + "; ".join(words), simulated=self.device_simulated,
                        evidence="radio_reported")

    async def _stoppable(self, work, stops: int):
        """A stream runs in its own thread and holds the line: a stop asked for meanwhile ends it at its next frame."""
        t = asyncio.ensure_future(work)
        while not (await asyncio.wait({t}, timeout=.02))[0]:
            if self.stops.count != stops and self.adapter and self.adapter.client:
                self.adapter.client.cancel()
        return t.result()

    def _on_stream_event(self, ev) -> None:
        from m17link import kiss as K
        ok, why = self.voice_rx_ready()
        if not ok:
            k = "disabled" if not self.cfg.radio.dm32.voice_rx else "unsupported_firmware"
            self.voice_rx_ignored[k] += 1
            return
        self.voice_rx.session_hold = bool(self.adapter.info.capabilities & K.CAP_SESSION_HOLD) if self.adapter else None
        self.voice_rx.feed(ev)

    def _voice_rx_deliver(self, f: RxFrame) -> None:
        if self._loop and not self._loop.is_closed():
            asyncio.run_coroutine_threadsafe(self.deliver(f), self._loop)

    # ---- G-5: who owns retries and receipts ---------------------------------------------------------------------------
    REL_CAPS_BITS = {"TX_PACKET": 3, "RX_PACKET": 1, "RELIABLE": 12, "GATEWAY_META": 10}

    def _rel_cfg(self):
        return self.cfg.messaging.reliable

    def reliable_requirements(self) -> list[dict]:
        """Every condition for Gateway ownership, each with its verdict and the reason: the management page shows this list."""
        a = self.adapter
        caps = int(a.info.capabilities) if a and a.connected else 0
        r = self._rel_cfg()
        from m17link_gateway.hostmsg import HostMessenger
        out = []

        def req(key, ok, why_not):
            out.append({"key": key, "ok": bool(ok), "reason": "" if ok else why_not})
        req("connected", a is not None and a.connected, "the DM32 is not connected")
        for name, bit in self.REL_CAPS_BITS.items():
            req(f"cap_{name.lower()}", bool(caps & (1 << bit)),
                f"the radio does not report capability bit {bit} ({name})" + (" (firmware without PR #45)" if bit == 12 else ""))
        req("sdk_hooks", HostMessenger.check_sdk(), "the SDK Messenger lacks the hooks the Gateway needs (R-SDK-1..3)")
        req("config_enabled", r.enabled, "reliable messaging is off (messaging.reliable.enabled = false, the default)")
        req("config_allow_physical", r.allow_physical, "messaging.reliable.allow_physical is false (the default for any radio)")
        req("config_send_acks", r.send_acks, "messaging.reliable.send_acks is false: the Gateway would not acknowledge")
        req("tx_enabled", self.cfg.radio.tx_enabled, "radio.tx_enabled is false: the Gateway could not send the acknowledgements")
        if self.ack_gate is not None:
            ok, why = self.ack_gate()
            req("tx_gate", ok, f"the TX gate would refuse an acknowledgement now: {why}")
        else:
            req("tx_gate", False, "the reliable engine is not attached yet")
        if a is not None and a.connected and caps & devstatus.CAP_DEVICE_STATUS:
            rec = self.device["rec"]
            req("device_status_fresh", self.device_fresh(), "the radio's device status record (GET_DEVICE) is missing or stale: "
                + (self.device["error"] or "not read yet"))
            if rec is not None and self.device_fresh():
                req("device_role_gateway", rec.role == 1, f"the radio is set to {devstatus.ROLES.get(rec.role, 'an unknown role')}, "
                    "not GATEWAY: the operator chooses the role on the radio's keys, the Gateway never does")
        # authorization, not the line: a call being received for a moment must not withdraw the role (G-5b)
        armed, why = self.armed_effective(ignore_call=True) if a else (False, "the DM32 is not connected")
        req("armed", armed, f"the radio is not armed for host TX: {why}")
        inh = self.device_inhibited() if a else None
        req("not_inhibited", inh is not True, "the radio's own TX inhibit is on")
        return out

    # requirements that can lapse for a moment without the Gateway having lost the ability to acknowledge (a budget window, a
    # device record that is one poll late). Losing the role costs a hand-over in both directions, so these must persist
    # ROLE_DEBOUNCE_S before the role is withdrawn. Everything else (disconnect, authorization, inhibit, role change) is immediate.
    SOFT_REQUIREMENTS = ("tx_gate", "device_status_fresh")
    ROLE_DEBOUNCE_S = 3.0

    def _evaluate_role(self) -> tuple[bool, str]:
        for r in self.reliable_requirements():
            if not r["ok"]:
                if r["key"] in self.SOFT_REQUIREMENTS and self._role_want:
                    now = time.monotonic()
                    if self._role_soft_since is None:
                        self._role_soft_since = now
                    if now - self._role_soft_since < self.ROLE_DEBOUNCE_S:
                        self.role_counters["debounced"] += 1
                        return True, ""
                else:
                    self._role_soft_since = None
                return False, r["reason"]
        self._role_soft_since = None
        return True, ""

    def reliable_owner_now(self) -> tuple[str, str]:
        """``gateway`` only while the radio ECHOED the gateway role and every requirement still holds: the radio has then stopped
        acknowledging, and the Gateway can acknowledge and repeat. Any lapse is ``none`` with the reason (honest fallback)."""
        a = self.adapter
        if a is None or not a.connected:
            return "none", "the DM32 is not connected"
        want, why = self._role_want, self._role_why
        echoed = a.info.host_role
        rec = self.device["rec"] if self.device_fresh() else None
        if want and echoed == 1 and rec is not None and rec.known(devstatus.V_OWNER) and rec.ack_owner != 1:
            return "none", "the radio's own status still says it acknowledges (ack_owner = radio): waiting for it to hand over"
        if want and echoed == 1:
            return "gateway", ("the radio reports RELIABLE and echoed the gateway role; the Gateway owns repeats (same wire id) "
                               "and receipts")
        if not want:
            return "none", why or "not eligible"
        return "none", ("waiting for the radio to confirm the gateway role" if echoed != 1 else "")

    # ---- GET_DEVICE (read only; capability bit 13, GATEWAY_SESSION_V1.md) -----------------------------------------------
    def _reset_device(self) -> None:
        self.device.update(rec=None, role=None, wall=0.0, error="", supported=None, next=0.0, unknown_opcode=False)

    def device_fresh(self) -> bool:
        d = self.device
        return d["rec"] is not None and time.time() - d["wall"] <= 3 * self.DEVICE_POLL_S

    def _read_role(self, a):  # noqa: ANN001, ANN202
        """The radio's role record (ROLE_GET, FP3.1 bit 21), read with the device record; None: it has none or did not say."""
        from m17link import kiss as K
        if not a.info.capabilities & K.CAP_ROLE_AUTO:
            return None
        try:
            return K.RoleRecord.unpack(a.client.control(K.OP_ROLE_GET, timeout=1.0))
        except Exception:  # noqa: BLE001 - refused, no answer or another version: unknown, never a guess
            return None

    def _device_step(self, now: float, may_write: bool) -> None:
        a = self.adapter
        d = self.device
        if a is None or not a.connected:
            return
        if not a.info.capabilities & devstatus.CAP_DEVICE_STATUS:
            d["supported"] = False
            return
        if d.get("unknown_opcode"):
            return                                           # it said UNKNOWN_OPCODE: never retry in a loop (contract section 2)
        if now < d["next"] or not may_write:
            return
        from m17link.client import ControlError
        d["polls"] += 1
        d["next"] = now + self.DEVICE_POLL_S
        try:
            raw = a.get_device_record(timeout=1.0)
            rec, why = devstatus.parse(raw)
            d["supported"] = True
            if rec is None:
                d.update(rec=None, error=why)
                d["refused"] += 1                            # an incomplete or unknown-version record: UNKNOWN, never a guess
            else:
                d.update(rec=rec, wall=time.time(), error="")
                self._recover_receipt(rec)
                d["role"] = self._read_role(a)
        except ControlError as e:
            code = getattr(e, "code", -1)
            d["errors"] += 1
            if code == 1:
                d.update(rec=None, supported=False, unknown_opcode=True, error="the radio answered UNKNOWN_OPCODE for GET_DEVICE although it reports the bit")
            elif code == 4:
                d["error"] = "the radio has nothing to report yet (BUSY)"
                d["next"] = now + 2.0
            else:
                d["error"] = f"GET_DEVICE error {code}"
        except Exception as e:  # noqa: BLE001
            d["errors"] += 1
            d["error"] = f"{type(e).__name__}: {e}"            # the last record stays but ages: it is shown as STALE, never as live

    RX_EVENTS_EVERY_S = 60.0

    def _events_step(self, now: float, may_write: bool) -> None:
        """Pump thread: keep the radio naming the packet each RX_META measured. Independent of the gateway role and of messaging:
        it changes nothing on the air. Asked again every minute, because a radio that restarted or lost its host forgets it."""
        a = self.adapter
        from m17link import kiss as K
        if a is None or not a.connected or not may_write or not a.info.capabilities & K.CAP_RX_EVENT:
            return
        lost = self._events_on and not a.info.rx_events      # a new connection, or the radio restarted
        if now < self._events_next and not lost:
            return
        self._events_on = False
        try:
            self._events_on = a.request_rx_events()
        except Exception as e:  # noqa: BLE001
            a.info.rx_events = False
            a.state.last_error = f"receive event ids: {type(e).__name__}: {e}"
        self._events_next = now + (self.RX_EVENTS_EVERY_S if self._events_on else 5.0)

    async def _role_watch(self) -> None:
        """Loop side: re-evaluate every 0.5 s whether the Gateway can really be the acknowledger. The pump thread applies it."""
        while True:
            try:
                self._role_want, self._role_why = self._evaluate_role()
            except Exception as e:  # noqa: BLE001
                self._role_want, self._role_why = False, f"evaluation failed: {type(e).__name__}"
            await asyncio.sleep(0.5)

    def _role_step(self, now: float, may_write: bool) -> None:
        """Pump thread, adapter lock held. Declare or withdraw the host role so that exactly one side acknowledges.

        * declare ROLE_GATEWAY only while ``_role_want`` (all requirements hold): the radio then stops acknowledging texts for
          us, and the Gateway's AckResponder takes over at the same moment (``send_receipts`` off for the SDK);
        * withdraw (ROLE_NONE) as soon as a requirement lapses, so the radio acknowledges again and the dangerous state
          'radio silent, Gateway unable' cannot persist (it is bounded by the 0.5 s evaluation plus one control exchange)."""
        a = self.adapter
        if a is None or not a.connected or not may_write:
            return
        echoed = a.info.host_role
        want, have = self._role_want, a.info.host_role == 1
        if have == want:
            if want:
                a.m.send_receipts = False
            return
        if not want and echoed is None:
            return                                           # never declared: nothing to withdraw
        if now < self._role_next:
            return
        from m17link import kiss as K
        try:
            if not want:
                # Hand the acknowledgements back BEFORE the radio hears the withdrawal: the SDK's responder is then already in place when
                # the radio resumes, and nothing (a test, the UI, a health read) can see 'radio acknowledges again, SDK still silenced'
                a.m.send_receipts = True
            got = a.declare_role(K.ROLE_GATEWAY if want else K.ROLE_NONE)
            self._role_err = ""
            self.device["next"] = 0.0                        # read the radio's own view of the hand-over right away
            if want:
                self.role_counters["declared"] += 1
                if got == 1:
                    a.m.send_receipts = False                # the radio is silent from now on: the Gateway's responder answers
                else:
                    self._role_err = f"the radio did not echo the gateway role (echo: {got}); the Gateway does not claim it"
                    self.role_counters["errors"] += 1
                    self._role_next = now + 5.0
            else:
                self.role_counters["withdrawn"] += 1         # (send_receipts was restored above: the SDK's old behaviour)
        except Exception as e:  # noqa: BLE001
            self._role_err = f"{type(e).__name__}: {e}"
            self.role_counters["errors"] += 1
            self._role_next = now + 3.0

    def _reports_channel(self) -> bool:
        st = self.adapter.state.status if self.adapter else {}
        return st.get("channel_busy") is not None

    async def start(self) -> None:
        self._loop = asyncio.get_running_loop()
        self._closing = False
        self.set_state("connecting")
        with self._lock:
            self.adapter = self._make_adapter()
            self.adapter.next_wire = self.wire_start
            self.adapter.start()
        self._stop.clear()
        self._pump = threading.Thread(target=self._run, name="dm32-pump", daemon=True)
        self._pump.start()
        self._role_task = asyncio.get_running_loop().create_task(self._role_watch(), name="dm32-role")

    STOP_WAIT_S = 4.0            # an orderly stop waits this long for the radio's word; the service has 20 s

    async def stop(self) -> None:
        if self._role_task:
            self._role_task.cancel()
            self._role_task = None
        self._closing = True
        if self._pump and self._pump.is_alive() and self.adapter:
            r = self.stop_status()
            if not (r and r["reason"] == "gateway_stopping" and r["state"] == "confirmed"):
                self.request_stop("connection_closed")     # the permission and what still waits in the radio end with this connection
            if self.adapter.connected:
                await self.stop_settled(self.STOP_WAIT_S, confirmed=True)
        self._stop.set()
        if self._pump:
            await asyncio.to_thread(self._pump.join, 3)
            if not self._pump.is_alive():
                self._pump = None
        with self._lock:
            if self.adapter:
                self.wire_start = self.adapter.next_wire
                self.adapter.stop()
        for f in self._pending.values():
            if not f.done():
                f.set_result(("failed", "backend stopped"))
        self._pending.clear()
        self.set_state("stopped")

    # Contract revision 4: after 12 s without a word from us the radio acknowledges for itself again. After one lost question the SDK opens the port anew,
    # which takes 3 s; that must fit in too.
    ROLE_POLL_S = 8.0

    def line_decision(self, now: float | None = None):
        now = time.monotonic() if now is None else now
        w = self.watch
        st = self.adapter.state.status if self.adapter else {}
        if self._permission_gone:                  # what was handed over during the call must not be written now (S4-22)
            return LineDecision(QUIET, False, float("inf"), "the permission to send has ended")
        if self.hdvoice and self.hdvoice.receiving:
            return LineDecision(QUIET, False, float("inf"), "an HD LIVE call is being handed over: nothing is written until its end")
        if self.hdvoice and self.hdvoice.sending:
            return LineDecision(HD_CALL, False, float("inf"), "an HD LIVE call is being sent: nothing else is written")
        d = decide(now, self.line.cfg, last_unsolicited=w.last_unsolicited if w else None,
                   want_fresh_until=self.line.want_fresh_until, rx_active=st.get("rx_active"),
                   last_write=w.last_write if w else None, keepalive_pending=self.session.keepalive_pending)
        if d.mode == IDLE and self.adapter and self.adapter.info.host_role == 1:
            d.interval_s = min(d.interval_s, self.ROLE_POLL_S)
        return d

    def _run(self) -> None:
        while not self._stop.is_set():
            try:
                with self._lock:
                    now = time.monotonic()
                    a = self.adapter
                    self._observe_session(now)
                    self.voice_rx.poll()
                    self.may_go_on()                        # asked all the time, so that an arming that lapses is noticed at once
                    if self.stops.owed:
                        self._stop_step(now)                # before anything else is written
                    if self._pending:
                        self.want_channel_report()          # what became of our packet is asked at the faster pace
                    d = self.line_decision(now)
                    self.line.note(d, now)
                    if d.may_write or not a.connected:
                        # the reader thread keeps reading either way; process() is where the SDK writes (status
                        # polls, our own messages), so it waits while the radio is sending to us
                        if a.m.status_interval != d.interval_s:
                            a.m.status_interval = d.interval_s
                        # the SDK schedules the next poll when it polls, so a shorter interval would only apply after
                        # the old (idle) one ran out: pull the next poll forward (a faster mode must really be faster)
                        nxt = getattr(a.m, "_next_status", None)
                        if nxt is not None and d.interval_s != float("inf") and nxt > time.monotonic() + d.interval_s:
                            a.m._next_status = time.monotonic() + d.interval_s
                        a.process()
                    elif a.connected and (self.cfg.radio.dm32.voice_rx or self.hdvoice):
                        a.m.process_rx(0.02)            # the radio is sending: read it (voice), write nothing
                    a.m.flush_positions()
                    self._events_step(now, d.may_write)
                    self._role_step(now, d.may_write)
                    self._device_step(now, d.may_write)
                    if self.hdvoice and a.connected:
                        self._hd_live_step(a, d.may_write)
                    if self.hdraw and a.connected and d.may_write and self.state != "tx" and not self._pending:
                        self.hdraw.step(a.client, not self.stops.owed and self.may_go_on()[0])
            except Exception as e:  # noqa: BLE001
                self._call(self.set_state, "error", f"{type(e).__name__}: {e}")
            self._stop.wait(0.02)

    # ---- telling the radio to stop (stop.py; GW-13) -------------------------------------------------------------------------
    def request_stop(self, reason: str, *, kind: str = "disarm", by: str = "") -> dict:
        a = self.adapter
        r = self.stops.ask(kind, reason, by, connected=bool(a is not None and a.connected))
        if r["state"] == "not_connected":
            self._stop_news()
        return r

    def stop_status(self) -> dict | None:
        return self.stops.snapshot()

    def _stop_news(self) -> None:
        self._call(lambda rec: self.on_stop(rec), self.stops.snapshot())

    def _stop_step(self, now: float, force: bool = False) -> None:
        """Pump thread, adapter lock held. ``force``: the line is ours (our own stream ended, or the connection was opened this moment)."""
        a, v, s = self.adapter, self.hdvoice, self.stops
        kind, reason = s.owed, (s.snapshot() or {}).get("reason", "")
        if self.hdraw and kind == "disarm":
            self.hdraw.drop()
        self._withhold_pending("cancelled" if kind == "abort" else "inhibited" if reason == "inhibited" else "not_armed")
        if v and v.sending:
            v.close(abort=True)                              # what was spoken and is still here is not sent
        if a is None or not a.connected:
            if s.set("not_connected", "not_connected", "the radio is not connected; it is told first, as soon as it is back"):
                self._stop_news()
            return
        if now < s.next and not force:
            return
        if not force and not (v and v.sending) and not self.line_decision(now).may_write:
            r = s.snapshot() or {}
            if s.set(r.get("state", "pending") if r.get("attempts") else "pending", "receiving",
                     "the radio is handing a reception to the Gateway; it is told as soon as the line is free"):
                self._stop_news()
            return
        from m17link import kiss as K
        from m17link.client import ControlError
        try:
            if v and v.sending:
                self._hd_live_step(a, True)                   # its own ABORT, then the one for everything
            a.client.control(K.OP_TX_DISARM if kind == "disarm" else K.OP_ABORT)
            st = a.client.get_status()
        except Exception as e:  # noqa: BLE001 - no answer, a refusal, or the cable went away
            why = "radio_refused" if isinstance(e, ControlError) else "no_answer"
            if s.set("unconfirmed", why, f"the radio did not confirm: {type(e).__name__}: {e}"[:200], tried=True):
                self._stop_news()
            return
        a.m.radio = st
        a._note_status(st)
        if kind == "disarm" and (st.get("armed") or st.get("arm_pending")):
            if s.set("unconfirmed", "still_armed", "the radio answered, and still says that it is armed", tried=True):
                self._stop_news()
            return
        if kind == "disarm":
            self._last_arm_req = -1e9                         # the next arming here asks the radio's operator at once
        s.confirm(kind, *self._packet_after_stop(a, st))
        try:
            a.m._pump(a.m.mono())                             # what the same status says of our packet
        except Exception as e:  # noqa: BLE001
            a.state.last_error = f"{type(e).__name__}: {e}"
        self._stop_news()

    def _packet_after_stop(self, a, st: dict) -> tuple[str, float | None]:
        """What the stop did to the last packet that the radio had taken over. Only an image that takes packets back says so; from an older one the
        packet may still leave, up to 5 s later, and nothing on the cable can prevent that."""
        from m17link_gateway.hostmsg import HostMessenger

        from .stop import WAITS_IN_RADIO_S
        m, h = a.m, a.m.handed_packet
        now, inflight = m.mono(), m._inflight
        if inflight is not None and (h is None or h["t0"] != m._inflight_t0):
            base = m._inflight_base
            unseen = st.get("packet_id") == base.get("packet_id") and (st.get("packet_id") is not None or st.get("tx_bursts", 0) <= base.get("tx_bursts", 0))
            if unseen or st.get("packet_result_code") == 6:
                return "none", None                           # refused, or never understood
            h = {"local": inflight.local, "id": st.get("packet_id"), "at": now, "air_s": m._inflight_air, "ended": False}
        if h is None or h["ended"]:
            return "none", None
        left = h["at"] + h["air_s"] + WAITS_IN_RADIO_S - now
        if left <= 0:
            return "none", None
        code, same = st.get("packet_result_code"), st.get("packet_id") == h["id"]
        if same and code == 3:
            if inflight is None or inflight.local != h["local"]:       # it counted as handed over already
                ref = self._refs.get(h["local"])
                if ref:
                    self._call(self.on_taken_back, ref, HostMessenger.TAKEN_BACK)
            h["ended"] = True
            return TAKEN_BACK, None
        if a.info.capabilities & (1 << 18 | 1 << 19) or same and code not in (None, 8):       # host contract revision 3: it takes back what it still has
            return "ended", None
        return MAY_STILL_GO, time.time() + left

    def _withhold_pending(self, why: str) -> None:
        """Messages that the radio does not have yet do not leave any more, and it is certain that they did not."""
        a = self.adapter
        for local, fut in list(self._pending.items()):
            msg = a.find(local) if a is not None else None
            if msg is None or getattr(msg, "handed", False):
                continue
            self._pending.pop(local, None)
            self._withdraw(local, msg)
            self._call(_resolve, fut, ("withheld", why))

    def _hd_live_step(self, a, may_write: bool) -> None:
        from m17link_hd import liveif
        try:
            self.hdvoice.step(a.client, bool(a.info.capabilities & (liveif.CAP_RX | liveif.CAP_TX)), may_write and not self._pending)
        except Exception as e:  # noqa: BLE001 - the cable went away under our call: the adapter finds out by itself
            self.hdvoice.closed()
            a.state.last_error = f"HD LIVE: {type(e).__name__}"

    def _ended_unclean(self, why: str) -> None:
        """A transmission of ours ended without a clean "sent". The radio may have taken the permission back without
        any word of it (a cable cut while on air holds its key, and our questions too): its next status decides (S8-01)."""
        self._unclean = (time.monotonic(), why, self.adapter.state.status if self.adapter else None)
        self.line.want_fresh_until = max(self.line.want_fresh_until, time.monotonic() + 3.0)

    def _judge_unclean(self) -> None:
        """Pump thread. A status newer than the unclean end: not armed, and not by our asking, is the permission ended."""
        a, u = self.adapter, self._unclean
        if u is None or a is None:
            return
        if self.stops.owed or not self.may_go_on()[0]:
            self._unclean = None                                       # we took it back ourselves
            return
        st = a.state.status
        if not a.connected or not st or st is u[2]:
            return
        if not st.get("armed"):
            self._unclean = None
            self._call(lambda why: self.on_permission_ended(why), u[1])
        elif time.monotonic() > u[0] + UNCLEAN_SETTLE_S:
            self._unclean = None                                       # longer than any call: the permission stood

    def _observe_session(self, now: float) -> None:
        a, w = self.adapter, self.watch
        if a is None or w is None:
            return
        st = a.state.status or {}
        from m17link import kiss as K
        if a.connected and a.info.capabilities:
            self.session.p.has_hold = bool(a.info.capabilities & getattr(K, "CAP_SESSION_HOLD", 1 << 11))
        self.session.observe(now, last_write=w.last_write, last_unsolicited=w.last_unsolicited,
                             quiet_s=self.line.cfg.quiet_resume_s + self.line.cfg.guard_s,
                             status_at=self._status_mono(now), status_armed=bool(st.get("armed")),
                             restarts_seen=a.state.restarts_seen)
        self._judge_unclean()

    def _status_mono(self, now: float) -> float:
        """The adapter stamps statuses with wall time; the tracker works in monotonic seconds."""
        at = self.adapter.state.last_status_at if self.adapter else 0.0
        mono = now - max(0.0, time.time() - at) if at else 0.0
        # during our own HD LIVE call no status is asked for; each answer to it says that the radio still goes on, which it does only while armed
        return max(mono, self.hdvoice.alive_at()) if mono and self.hdvoice and self.hdvoice.sending else mono

    def identity_problem(self) -> str:
        """The radio on the cable says it transmits under another callsign than the Gateway's (the wrong handheld, or one
        not yet set up): TX stays blocked. A radio that reports no callsign is not judged."""
        a = self.adapter
        own = str(getattr(a.info, "own_src", None) or "").strip().upper() if a is not None and a.connected else ""
        want = self.cfg.gateway.callsign.strip().upper()
        if own and own != want:
            return f"the connected DM32 is set to {own}, not the Gateway's callsign {want}: TX is blocked"
        return ""

    def armed_effective(self, now: float | None = None, *, ignore_call: bool = False) -> tuple[bool, str]:
        """The firmware's arming rules instead of the adapter's 3 s stale test (see session.py).

        ``ignore_call`` answers "is the radio AUTHORIZED for host TX", leaving out the line's momentary "a call is being received"
        (G-5b: that condition passes in well under a second, and it says when the Gateway may WRITE, not whether it has the
        right to). Writes keep the strict form: nothing is written over an incoming stream."""
        a = self.adapter
        now = time.monotonic() if now is None else now
        if a is None:
            return False, "the DM32 is not connected"
        if self._permission_gone:
            return False, "the permission to send has ended"
        if self.stops.owed == "disarm":
            return False, "the radio was told to stop and has not confirmed it yet"
        wrong = self.identity_problem()
        if wrong:
            return False, wrong
        w = self.watch
        u = self._unclean
        if u and not ignore_call and a.state.status is u[2]:        # nothing is written on an older word
            return False, "waiting for the radio's status after a transmission that did not end cleanly"
        quiet = self.line.cfg.quiet_resume_s + self.line.cfg.guard_s
        in_call = False if ignore_call else self.session.in_call(now, w.last_unsolicited if w else None, quiet)
        return self.session.armed(now, connected=a.connected, status_armed=bool((a.state.status or {}).get("armed")),
                                  status_at=self._status_mono(now), in_call=in_call)

    def _audio_was_late(self) -> None:
        """Pump thread, before the call is marked as over."""
        self._permission_over("audio_too_late")

    def _permission_over(self, why: str) -> None:
        """Any thread. From this moment nothing is written: the event loop disarms and holds what waits a little later,
        and on a slow computer what waited would go out in between (S4-22)."""
        self._permission_gone = True

        def tell() -> None:
            try:
                self.on_permission_ended(why)
            finally:
                self._permission_gone = False
        self._call(tell)

    def _radio_takes_it_back(self) -> bool:
        """Whether the radio itself ends the permission when its operator breaks into a computer's transmission: the
        firmware that does (S8-01) is the one that declares the role. Unknown counts as no."""
        from m17link import kiss as K
        return bool(self.adapter is not None and self.adapter.info.capabilities & K.CAP_ROLE_AUTO)

    def _no_result(self, why: str, stops: int, *, said: bool = False) -> None:
        """A transmission of ours did not end well: its operator's PTT may be the reason, and a key that is up again
        leaves no trace. With no result at all the Gateway ends the permission with every radio: one that takes it back
        itself does so only for a key that breaks a call on the air (S8-75). With a result (``said``) such a radio is
        believed, and only for one that does not take it back is it ended here (S8-62). ``stops``: the stop count when
        the transmission began; our own stop is not such an end."""
        self._ended_unclean(why)
        if not (said and self._radio_takes_it_back()) and self.stops.count == stops and not self.stops.owed and self.may_go_on()[0]:
            self._permission_over(why)

    def _hd_ended_unclean(self, why: str, unexplained: bool, said: bool = True) -> None:
        if unexplained:
            self._no_result(why, self._hd_stops, said=said)
        else:
            self._ended_unclean(why)

    def _call(self, fn, *a) -> None:
        if self._loop and not self._loop.is_closed():
            self._loop.call_soon_threadsafe(fn, *a)

    # ---- adapter events (pump thread) ----------------------------------------------------------------------------
    def _on_conn(self, conn: str, detail: str = "") -> None:
        if conn != "connected":
            self._reset_device()
            self.voice_rx.abort("disconnect")          # a stream cut by the cable is delivered as incomplete, never resumed
            self._withdraw_pending()
        elif not self._closing and (self.stops.owed or not self.may_go_on()[0]):
            # the first thing a radio hears on a new connection. Also after a crash: it may still be armed for the program that ended
            if not self.stops.owed:
                self.stops.ask("disarm", "connected")
            self._stop_step(time.monotonic(), force=True)
        m = {"connected": "connected", "connecting": "connecting", "reconnecting": "reconnecting",
             "disconnected": "reconnecting", "unsupported": "unavailable"}
        if not self._closing:                          # what a closing connection says must not overwrite "stopped"
            self._call(self.set_state, m.get(conn, "error"), detail or (self.adapter.info.problem if self.adapter else ""))

    def _withdraw_pending(self) -> None:
        """Link lost: what the radio never got is taken back now, so a reconnect cannot send it."""
        with self._lock:
            a = self.adapter
            for local, fut in list(self._pending.items()):
                msg = a.find(local) if a is not None else None
                if msg is None or getattr(msg, "handed", False):
                    continue
                self._pending.pop(local, None)
                self._withdraw(local, msg)
                self._call(_resolve, fut, ("failed", "the radio link was lost before the radio got it"))

    def _gateway_role(self) -> bool:
        a = self.adapter
        return bool(a is not None and a.connected and a.info.host_role == 1 and self._role_want)

    def _on_vd_in(self, d: dict) -> None:
        """Every VD text the SDK parsed (also a repeat its own filter dropped). With the gateway role this is the only inbound
        text path: the Gateway sees the ACKREQ flag, the sender's CRC and the repeat, so it can acknowledge and suppress."""
        self.role_counters["vd_in"] += 1
        if d.get("type") == 2:
            self._on_vd_location(d)                  # a position needs no host role: it is received like any broadcast
            return
        if d["broadcast"] and not d.get("dup"):                           # the SDK's message object, which follows, does not say whom it was sent to
            self._to_all[(str(d["peer"]).upper(), int(d["id"] or 0))] = time.monotonic()
        if d.get("type") == 1 and d.get("crc") is not None:
            # for the SDK's message object too (it carries no CRC): without the role it is the route that stores the text, and the
            # same text repeated later must give the same duplicate key
            if len(self._in_crc) >= 256:
                self._in_crc.pop(next(iter(self._in_crc)))
            self._in_crc[(str(d["peer"]).upper(), int(d["id"] or 0))] = d["crc"]
        if not self._gateway_role() or d.get("type") != 1 or not d.get("text"):     # V.TEXT == 1 (statuses are not delivered)
            return
        own = self.cfg.gateway.callsign
        if not (d["for_us"] or d["broadcast"]):
            return
        if d["ackreq"] and d["for_us"]:
            self.want_channel_report()               # C: a receipt will be sent: have a fresh channel report ready (line rules still apply)
        self._remember_in(d["peer"], d["id"])
        f = RxFrame("text", d["peer"], own if d["for_us"] else "@ALL", text=d["text"], vd_id=d["id"] or None,
                    ackreq=bool(d["ackreq"] and d["for_us"]), text_crc=d["crc"], vd_repeat=bool(d["dup"]),
                    signal=SignalReport(), rx_time=time.time(), raw_id=f"dm32vd:{d['peer']}:{d['id']}:{d['crc']}:{time.time_ns()}",
                    simulated=self.device_simulated)
        if self._loop and not self._loop.is_closed():
            asyncio.run_coroutine_threadsafe(self.deliver(f), self._loop)

    def _on_vd_location(self, d: dict) -> None:
        """F2: the field handheld's location VD packet, received through the DM32 KISS connection. Only the configured field
        station is a source (one field handheld). The body is decoded as VD location v1: latitude, longitude and an optional
        altitude. It carries no fix time, no accuracy and no source, so none is invented: the position's age counts from
        the moment of reception and the Gateway says so (``fix_known`` false). A bad body or a repeat is counted, not stored."""
        from m17link import location as L
        self.role_counters["loc_in"] += 1
        from ...rc23 import v1_source_verdict
        if v1_source_verdict(self.cfg, str(d["peer"]), "dm32_kiss") != "accept":      # the rule shared with the SDR path
            self.role_counters["loc_other"] += 1
            return
        if not (d.get("for_us", True) or d.get("broadcast", True)):
            # RC2.3 C3: a v1 report sent to ANOTHER station (LSF destination) is never this Gateway's field telemetry
            self.role_counters["loc_other_dst"] += 1
            return
        if d.get("dup"):
            self.role_counters["loc_dup"] += 1
            return
        try:
            loc = L.decode_vd_location(bytes.fromhex(d.get("body") or ""))
        except (L.LocationError, ValueError):
            self.role_counters["loc_bad"] += 1
            return
        f = RxFrame("location", d["peer"], "@ALL",
                    location={"lat": loc["latitude"], "lon": loc["longitude"], "alt_m": loc["altitude_m"], "fix_valid": True,
                              "fix_time": None, "protocol": "m17-vd-location-v1"},
                    signal=SignalReport(), rx_time=time.time(), raw_id=f"dm32loc:{d['peer']}:{d['id']}:{time.time_ns()}",
                    simulated=self.device_simulated)
        if self._loop and not self._loop.is_closed():
            asyncio.run_coroutine_threadsafe(self.deliver(f), self._loop)

    def _on_rc23_vd(self, d: dict) -> None:
        """RC2.3 C3: a raw Directed Location D1 or Directed Device Telemetry DT1 packet with its LSF source and destination
        (``hostmsg._rc23_packet``). Validated and stored by the Gateway's rc23 receiver (``m17link_vgw.rc23``), from ANY
        source (each sender is its own identity; only the configured field station becomes the field card). The level is there
        only when the radio named exactly this packet (``rx_assoc``)."""
        self.role_counters["rc23_in"] += 1
        f = RxFrame("rc23", d["src"], d["dst"] or "", payload=bytes.fromhex(d["raw"]), signal=_signal(d),
                    rx_time=d.get("at") or time.time(), raw_id=f"dm32rc23:{d['src']}:{d['raw']}:{time.time_ns()}",
                    simulated=self.device_simulated)
        if self._loop and not self._loop.is_closed():
            asyncio.run_coroutine_threadsafe(self.deliver(f), self._loop)

    def _recover_receipt(self, rec) -> None:
        """G-5c, receipt EVIDENCE (never retransmission): the radio's own record names the last receipt it heard (id, sender,
        result, age). If that receipt was not seen live (the cable was out, the Gateway restarted) it is handed to the message
        table like a late receipt, which matches only a message the Gateway sent to that station with that id. Heard live or
        recovered once, it is not handed over again."""
        if not rec.known(devstatus.V_RXACK) or not self._rel_cfg().enabled:
            return
        res, aid, srcc, age = rec.rxack
        peer = devstatus.b40(srcc)
        if res not in (0, 1, 2) or not peer or age == 0xFFFFFFFF:
            return
        now = time.time()
        key = (peer.upper(), int(aid))
        self._rx_seen = {k: t for k, t in self._rx_seen.items() if now - t < 600.0}
        if key in self._rx_seen:
            return
        self._rx_seen[key] = now
        self.role_counters["receipt_recovered"] += 1
        f = RxFrame("ack", peer, self.cfg.gateway.callsign, ack_for=int(aid), ack_result=int(res), ack_duplicate=False,
                    raw_id=f"dm32rec:{peer}:{aid}:{time.time_ns()}", simulated=self.device_simulated)
        if self._loop and not self._loop.is_closed():
            asyncio.run_coroutine_threadsafe(self.deliver(f), self._loop)

    def _on_position(self, d: dict) -> None:
        """PR #59's read-only receiver (``m17link.position_rx``): one record per received position with where each field came
        from. Only the configured field handheld is a source. Fields the radio did not carry stay None (no fix flag, no fix time and
        no accuracy for Location v1) and are never filled in here."""
        self.role_counters["loc_in"] += 1
        from ...rc23 import v1_source_verdict
        if v1_source_verdict(self.cfg, str(d.get("source", "")), "dm32_kiss") != "accept":
            self.role_counters["loc_other"] += 1
            return
        if d.get("fix_valid") is False:
            loc = {"fix_valid": False, "protocol": d.get("protocol")}              # a typed-in or invalid fix: no coordinates
        else:
            loc = {"lat": d["latitude"], "lon": d["longitude"], "alt_m": d.get("altitude_m"), "accuracy_m": d.get("accuracy_m"),
                   "speed_kmh": d.get("speed_kmh"), "heading_deg": d.get("heading_deg"), "protocol": d.get("protocol"),
                   "fix_valid": True if d.get("fix_valid") else None,
                   "fix_time": None}                                               # a sender-claimed time is not used as a fix time
        f = RxFrame("location", d["source"], "@ALL", location=loc, signal=_signal(d), rx_time=d.get("at") or time.time(),
                    raw_id=f"dm32pos:{d['source']}:{d.get('vd_id')}:{time.time_ns()}", simulated=self.device_simulated)
        if self._loop and not self._loop.is_closed():
            asyncio.run_coroutine_threadsafe(self.deliver(f), self._loop)

    def _on_vd_ack(self, d: dict) -> None:
        """A receipt heard on the radio, with its result, also one that matches nothing in the SDK's memory (a late receipt
        after a Gateway restart). The Gateway's own message table decides what it acknowledges (core.messages.acknowledged_wire)."""
        self.role_counters["vd_ack"] += 1
        if d["for_us"]:
            self._rx_seen[(str(d["peer"]).upper(), int(d["acked"]))] = time.time()
        if not d["for_us"] or not self._rel_cfg().enabled:
            return
        if not d["matched"]:
            self.role_counters["vd_ack_late"] += 1
        f = RxFrame("ack", d["peer"], self.cfg.gateway.callsign, ack_for=int(d["acked"]), ack_result=int(d["result"]),
                    ack_duplicate=bool(d["dup"]), raw_id=f"dm32ack:{d['peer']}:{d['acked']}:{time.time_ns()}",
                    simulated=self.device_simulated)
        if self._loop and not self._loop.is_closed():
            asyncio.run_coroutine_threadsafe(self.deliver(f), self._loop)

    def _remember_in(self, peer: str, wid) -> None:
        if not wid:
            return
        now = time.monotonic()
        self._seen_in = {k: t for k, t in self._seen_in.items() if now - t < 120.0}
        if len(self._seen_in) > 256:
            self._seen_in.pop(next(iter(self._seen_in)))
        self._seen_in[(str(peer).upper(), int(wid))] = now

    def _on_in(self, hm) -> None:
        if hm.kind not in ("text", "sms"):
            return
        if self._gateway_role() and hm.via != "sms":
            return                                   # delivered through _on_vd_in (with ACKREQ, CRC and the repeat flag)
        if hm.wire_id and hm.via != "sms" and (str(hm.peer).upper(), int(hm.wire_id)) in self._seen_in:
            self.role_counters["dup_route"] += 1     # G-5b: the role changed between the two routes; the text was presented already
            return
        now = time.monotonic()
        self._to_all = {k: t for k, t in self._to_all.items() if now - t < 30.0}
        to_all = bool(getattr(self.adapter.m, "text_to_all", False)) if hm.via == "sms" else \
            self._to_all.pop((str(hm.peer).upper(), int(hm.wire_id or 0)), None) is not None
        f = RxFrame("text", hm.peer, "@ALL" if to_all else self.cfg.gateway.callsign, text=hm.text, vd_id=hm.wire_id or None,
                    text_crc=self._in_crc.pop((str(hm.peer).upper(), int(hm.wire_id or 0)), None),
                    signal=SignalReport(), rx_time=hm.created or time.time(), raw_id=f"dm32:{hm.local}",
                    simulated=self.device_simulated)
        if self._loop and not self._loop.is_closed():
            asyncio.run_coroutine_threadsafe(self.deliver(f), self._loop)

    def _on_state(self, hm) -> None:
        st = str(getattr(hm.state, "value", hm.state))
        fut = self._pending.get(hm.local)
        if st in ("sent", "delivered", "failed", "cancelled") and fut is not None:
            self._pending.pop(hm.local, None)
            self._call(_resolve, fut, (st, hm.error))
        if st == "delivered":
            ref = self._refs.pop(hm.local, None)
            if ref:
                f = RxFrame("ack", hm.peer, payload=ref.encode(), ack_for=hm.wire_id, raw_id=f"ack:{hm.local}")
                if self._loop and not self._loop.is_closed():
                    asyncio.run_coroutine_threadsafe(self.deliver(f), self._loop)

    # ---- gate inputs ----------------------------------------------------------------------------------------------
    def device_tx_ready(self) -> tuple[bool, str]:
        a = self.adapter
        if a is None or not a.connected:
            return False, "the DM32 is not connected"
        if self.identity_problem():
            return False, self.identity_problem()         # no arm request: nothing is asked of the wrong radio
        ok, why = self.armed_effective()
        if ok:
            return True, ""
        now = time.monotonic()
        if self.stops.owed or not self.may_go_on()[0] or self._unclean or self._permission_gone:
            return False, why                              # the operator is asked only for a Gateway that may transmit
        # the arm request is a write like any other: it waits while the radio is sending to us (line rule 1)
        if now - self._last_arm_req > ARM_REQUEST_EVERY_S and self.line_decision(now).may_write:
            self._last_arm_req = now
            with self._lock:
                try:
                    a.request_arm()                 # only shows "Host TX?" on the radio; never arms it
                    self.line.want_fresh_until = max(self.line.want_fresh_until, now + 3.0)   # notice the answer soon
                except Exception:  # noqa: BLE001
                    pass
        return False, why if "lapsed" in why or "call" in why else \
            "waiting for the radio operator to allow Host TX on the DM32 keypad"

    def device_inhibited(self) -> bool | None:
        return self.adapter.tx_inhibit if self.adapter else None

    def want_channel_report(self) -> None:
        self.line.want_fresh_until = time.monotonic() + 3.0      # line rule 2: poll faster while TX waits

    def channel_state(self) -> ChannelState:
        """From the radio's own report (firmware F1: GET_STATUS ext v2+, valid bit 0x20). Without it the channel is
        unknown, and the gateway does not transmit through this radio (G1)."""
        a = self.adapter
        if a is None or not a.connected:
            return ChannelState(None, "dm32_status", detail="the DM32 is not connected")
        st = a.state.status or {}
        if "channel_busy" not in st or st.get("channel_busy") is None:
            return ChannelState(None, "dm32_status",
                                detail="this radio's firmware does not report channel activity (F1: GET_STATUS "
                                       "valid bit 0x20, M17Link preview-next with GW_META); TX stays blocked")
        age = max(0.0, time.time() - a.state.last_status_at) if a.state.last_status_at else None
        busy, active = st.get("channel_busy"), st.get("rx_active")
        word = "M17_CALL" if active is True else "BUSY" if busy is True else "IDLE" if busy is False else ""
        return ChannelState(busy, "dm32_status", age_s=age, state=word, rx_active=active)

    # ---- TX -------------------------------------------------------------------------------------------------------
    async def transmit(self, frame: TxFrame) -> TxResult:
        if not self.cfg.radio.tx_enabled:
            return TxResult(False, time.time(), time.time(), 0.0, "radio.tx_enabled is false")
        if frame.kind == "voice":
            return await self._transmit_voice(frame)
        if frame.kind not in ("text", "ack", "telemetry"):
            return TxResult(False, time.time(), time.time(), 0.0, f"this backend does not send {frame.kind!r}")
        t0, stops = time.time(), self.stops.count
        fut = self._loop.create_future()

        def withheld(why: str) -> TxResult:
            return TxResult(False, t0, time.time(), 0.0, "not transmitted: " + ("cancelled" if why == "cancelled" else "TX was stopped before the radio got it"),
                            simulated=self.device_simulated, withheld=why)
        if (frame.vd_id is not None or frame.kind == "ack") and not self._gateway_role():
            # never put a reliable frame on the air while the radio may still acknowledge by itself (or nobody may)
            return TxResult(False, t0, time.time(), 0.0, "the DM32 gateway role is not active: no reliable frame is sent",
                            withheld="role_withdrawn" if frame.kind == "ack" else "")
        try:
            with self._lock:
                if frame.stopped:
                    return withheld("cancelled")
                if self.stops.owed == "disarm" or self._permission_gone or not self.may_go_on()[0]:
                    return withheld("not_armed")
                if frame.kind == "telemetry":
                    from ..modem import telemetry_vd
                    local = self.adapter.compose_vd_and_submit(frame.dst, telemetry_vd(frame))
                elif frame.kind == "ack":
                    local = self.adapter.compose_ack_and_submit(frame.dst, int(frame.vd_id),
                                                                frame.payload[0] if frame.payload else 0)
                elif frame.vd_id is not None:
                    local = self.adapter.compose_host_and_submit(frame.dst, frame.text or "", bool(frame.ackreq), int(frame.vd_id))
                else:
                    local = self.adapter.compose_and_submit(frame.dst, frame.text or "", receipt=frame.dst != "@ALL")
                msg = self.adapter.find(local)
                self._pending[local] = fut          # under the lock: the pump cannot report before we listen
        except Exception as e:  # noqa: BLE001
            return TxResult(False, t0, time.time(), 0.0, f"refused by the SDK: {e}")
        if frame.ref:
            self._refs[local] = frame.ref
        prev = self.state
        self.set_state("tx")
        try:
            st, err = await wait_within(fut, frame.airtime_s + 20.0)
        except asyncio.TimeoutError:
            self._pending.pop(local, None)
            st, err = "failed", "no result from the radio in time (state unknown)"
        finally:
            if self.state == "tx":                  # a lost link has set its own state: never report "connected" over it
                self.set_state(prev if prev != "tx" else "connected")
            if frame.kind == "telemetry":
                self._forget_telemetry(local)
        if st == "withheld":
            return withheld(err)
        ok = st in ("sent", "delivered")
        ambiguous = False
        never = getattr(msg, "never_aired", "")       # the radio's final word: it never keyed
        if never:
            why = "channel_busy" if never == "busy" else "cancelled" if frame.stopped else "not_armed"
            return TxResult(False, t0, time.time(), 0.0, err, simulated=self.device_simulated, withheld=why)
        evidence = "radio_reported" if st == "delivered" else getattr(msg, "evidence", "") or "handed_over"
        if not ok:
            if getattr(msg, "handed", False):
                ambiguous = not err.startswith("refused by the radio")
            else:
                self._withdraw(local, msg)          # it must not leave later, behind the Gateway's back
                err = f"not transmitted: {err or st}"
        if not ok and not ambiguous and frame.kind == "ack" and self.adapter is not None and self.adapter.m.radio.get("packet_refusal_code") == 13:
            return TxResult(False, t0, time.time(), 0.0, err, simulated=self.device_simulated, withheld="local_ptt")
        if ambiguous:
            ended = "a packet was handed over and its end is not known"
            if "while the channel was busy" in err:      # not an end: the radio may still hold it, for a reason it told
                self._ended_unclean(ended)
            else:
                self._no_result(ended, stops)
        if ok and evidence == "handed_over":
            err = "the radio took it over on a clear channel; its firmware does not report the end of a packet"
        return TxResult(ok, t0, time.time(), frame.airtime_s if ok else 0.0, err or st,
                        simulated=self.device_simulated, evidence=evidence if ok else "", ambiguous=ambiguous)

    def _withdraw(self, local: int, msg) -> None:  # noqa: ANN001
        """Remove a message the radio never got from the SDK's outbox (a queued one would be sent after a reconnect)."""
        with self._lock:
            a = self.adapter
            try:
                if a is not None and msg is not None and a.find(local) is msg and not getattr(msg, "handed", False):
                    a.cancel(local)
                    a.m.delete(local)
            except Exception:  # noqa: BLE001 - already ended or removed
                pass

    def _forget_telemetry(self, local: int) -> None:
        """A return report never stays in the SDK: one the radio has not taken yet is cancelled (it must not go out late), and a
        finished one leaves the SDK's bounded message list, which receipts are matched against."""
        with self._lock:
            a = self.adapter
            try:
                if a is not None and a.find(local) is not None:
                    a.cancel(local)
                    a.m.delete(local)
            except Exception:  # noqa: BLE001 - still on air: the SDK ends it by itself
                pass

    def local_tx_active(self) -> bool:
        """The radio says it is on air while the Gateway sends nothing: its operator holds PTT."""
        a = self.adapter
        return bool(a is not None and a.connected and self.state != "tx" and not self.hd_sending() and (a.state.status or {}).get("on_air"))

    def hd_tx_ready(self) -> tuple[bool, str]:
        """Is the radio authorized for host TX, for an HD burst? Being received a moment ago does not matter here: an answer follows a reception at
        once, the pump writes only on a free line, and the radio looks at the channel itself before it keys (HDRAW, rule 3)."""
        a = self.adapter
        if a is None or not a.connected:
            return False, "the DM32 is not connected"
        if self.identity_problem():
            return False, self.identity_problem()
        ok, why = self.armed_effective(ignore_call=True)
        return (True, "") if ok else self.device_tx_ready()          # also asks the operator, as for M17

    def data_path(self) -> dict:
        a = self.adapter
        at = a.state.last_status_at if a is not None else None
        age = max(0.0, time.time() - at) if at else None
        limit = 2 * self.line.cfg.idle_interval_s + 5.0        # two missed status polls
        # while a call streams in, the gateway does not poll: the stream itself is the data
        busy = self.voice_rx.open() or bool(self.hdvoice and (self.hdvoice.receiving or self.hdvoice.sending))
        ok = bool(a is not None and a.connected and (busy or (age is not None and age <= limit)))
        return {"basis": "kiss", "ok": ok, "age_s": None if age is None else round(age, 2), "max_age_s": limit}

    def health(self) -> dict:
        h = super().health()
        if self.adapter:
            h["radio"] = self.adapter.snapshot()
        h["session"] = self.session.to_dict()
        h["stop"] = self.stops.snapshot()
        h["identity_problem"] = self.identity_problem()
        ok, why = self.voice_rx_ready()
        h["voice"] = {"rx": self.voice_rx.health() | {"ready": ok, "why_not": why, "ignored": dict(self.voice_rx_ignored)},
                      "tx": {"modes": list(self._voice_tx_modes()), "enabled_in_config": bool(self.cfg.radio.dm32.voice_tx)}}
        h["hd_live"] = {"rx": self.hd_live_problem("rx"), "tx": self.hd_live_problem("tx"), "now": self.hdvoice.state_problem() if self.hdvoice else ""} | (
            self.hdvoice.health() if self.hdvoice else {})
        h["line"] = self.line.to_dict() | ({"wire": self.watch.snapshot()} if self.watch else {})
        return h


def _resolve(fut: asyncio.Future, val) -> None:
    if not fut.done():
        fut.set_result(val)
