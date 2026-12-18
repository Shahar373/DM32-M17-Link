# SPDX-License-Identifier: MIT
"""Optional voice conversion engine from Session 4 (PR #39, ``m17link_dv``), used by ``VoiceService`` when
``[voice] engine = "dv"``. SIMULATION / offline fixtures only: nothing here keys a transmitter.

Both directions are pure conversions (no radio, no Telegram):
  Telegram voice (OGG/Opus) -> :meth:`DvEngine.to_radio`    -> M17 voice payloads  -> TxFrame("voice") -> scheduler/TX gate
  radio voice (M17 payloads) -> :meth:`DvEngine.to_telegram` -> OGG/Opus            -> Telegram (mock) / web UI

Rules kept (IR-S4-1): TX stays behind TxGate / RadioScheduler; a "played on the handheld" state is never produced (the
handheld sends no playback receipt); voice is not resent automatically; nothing is stored on the DM32 (the gateway's own
files under ``<data_dir>/voice`` are the gateway's, with the retention settings of the voice service).

PR #39 is not merged at the time of writing, so ``m17link_dv`` may be absent: :func:`load` then returns ``(None, why)``
and the service says so visibly and keeps the built-in conversion (no silent substitution).
"""
from __future__ import annotations

import dataclasses

import numpy as np

PAYLOAD_BYTES = 16


class EngineRejected(ValueError):
    """A voice message that must not be sent or shown; ``reason`` is a short machine word (too_long, silent, empty,
    undecodable, too_short)."""

    def __init__(self, reason: str, detail: str = ""):
        super().__init__(f"{reason}: {detail}" if detail else reason)
        self.reason = reason


@dataclasses.dataclass
class Outbound:
    frames: bytes                  # the payloads, concatenated (what goes on air)
    pcm: np.ndarray                # what the radio will play (decoded from the payloads)
    ogg: bytes | None              # the same, for the browser
    seconds: float
    report: dict                   # VoicePlan.report(): stored as evidence verbatim


@dataclasses.dataclass
class Inbound:
    ogg: bytes
    pcm: np.ndarray
    seconds: float
    stats: dict                    # duplicates / late / reordered / lost / concealed ...


class DvEngine:
    name = "dv"

    def __init__(self, bridge):
        self._b = bridge

    def to_radio(self, data: bytes, mode: int, max_seconds: float) -> Outbound:
        try:
            plan = self._b.to_radio(data, mode=mode, max_seconds=max_seconds)
        except self._b.VoiceRejected as e:
            raise EngineRejected(e.reason, str(e)) from e
        try:
            heard = self._b.to_telegram(list(plan.payloads), mode, min_seconds=0.0)
            pcm, ogg = heard.pcm, heard.ogg
        except self._b.VoiceRejected:
            pcm, ogg = np.zeros(0, "<i2"), None
        return Outbound(b"".join(plan.payloads), np.asarray(pcm, dtype=np.int16), ogg, plan.seconds, plan.report())

    def to_telegram(self, frames: bytes, mode: int, *, min_seconds: float = 0.3) -> Inbound:
        payloads = [frames[i:i + PAYLOAD_BYTES] for i in range(0, len(frames) - PAYLOAD_BYTES + 1, PAYLOAD_BYTES)]
        try:
            r = self._b.to_telegram(payloads, mode, min_seconds=min_seconds)
        except self._b.VoiceRejected as e:
            raise EngineRejected(e.reason, str(e)) from e
        return Inbound(r.ogg, np.asarray(r.pcm, dtype=np.int16), r.seconds, r.stats)


def load(name: str):
    """``(engine or None, note)``. ``builtin`` -> (None, ""); ``dv`` -> the engine, or (None, why it is unavailable)."""
    if name != "dv":
        return None, ""
    try:
        from m17link_dv import bridge
    except Exception as e:  # noqa: BLE001
        return None, (f"voice.engine = dv requested, but m17link_dv is not importable ({type(e).__name__}: {e}); "
                      "PR #39 is not merged or datavoice/ is not on PYTHONPATH. The built-in conversion is used.")
    return DvEngine(bridge), ""
