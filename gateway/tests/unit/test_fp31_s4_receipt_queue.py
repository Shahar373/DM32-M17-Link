# SPDX-License-Identifier: MIT
"""FP3.1 S3-3: a receipt that waits in the Gateway when the radio takes over (local PTT) must be dropped, not sent later.

HOST: the responder with a scripted gate and scheduler; no radio and no delays. This is the responder alone: a backend may still
refuse the frame (the DM32 refuses an acknowledgement once the gateway role is withdrawn)."""
from __future__ import annotations

from types import SimpleNamespace

import pytest

from m17link_vgw.core import reliable as R
from m17link_vgw.radio.scheduler import TxRefused

pytestmark = pytest.mark.asyncio


class Rel:
    """What AckResponder reads. ``gate`` and ``submit`` are scripted per call."""

    def __init__(self, gate, submit):
        self.cfg = SimpleNamespace(gateway=SimpleNamespace(callsign="4X9GW"))
        self.rcfg = SimpleNamespace(send_acks=True, ack_delay_s=0.0)
        self.enabled, self.holder, self.sent = True, "gateway", []
        self.gate, self.answer = gate, submit
        self.sched = SimpleNamespace(check=lambda channel=True: self.gate(self), submit=self._submit)

    def owner(self):
        return self.holder

    async def _submit(self, frame, prio):
        self.sent.append(frame)
        return self.answer(self)


OPEN = SimpleNamespace(allowed=True, reason="", detail="")
SHUT = SimpleNamespace(allowed=False, reason="channel_busy", detail="")


async def answer(monkeypatch, rel):
    monkeypatch.setattr(R, "ACK_POLL_S", 0.0)
    ack = R.AckResponder(rel)
    f = SimpleNamespace(ackreq=True, vd_id=4, dst="4X9GW", src="4X1ABC")
    assert ack.respond(f, False) == "scheduled"
    await ack._pending[("4X1ABC", 4)]
    return rel.sent


async def test_a_waiting_receipt_is_dropped_when_the_radio_takes_over(monkeypatch):
    looks = []

    def gate(rel):
        looks.append(1)
        if len(looks) == 1:                      # the operator's call is on the channel, and the radio now answers itself
            rel.holder = "none"
            return SHUT
        return OPEN
    ok = SimpleNamespace(ok=True, ambiguous=False, started_at=0.0, ended_at=0.0)
    assert await answer(monkeypatch, Rel(gate, lambda rel: ok)) == []


async def test_a_refused_receipt_is_not_tried_again(monkeypatch):
    def refuse(rel):
        raise TxRefused(SimpleNamespace(reason="local_ptt", detail="refusal 13", allowed=False))
    assert len(await answer(monkeypatch, Rel(lambda rel: OPEN, refuse))) == 1


async def test_a_receipt_refused_because_the_role_is_withdrawn_is_dropped_and_another_refusal_is_tried_again(monkeypatch):
    def refuse(reason):
        def submit(rel):
            raise TxRefused(SimpleNamespace(reason=reason, detail="", allowed=False))
        return submit
    assert len(await answer(monkeypatch, Rel(lambda rel: OPEN, refuse("role_withdrawn")))) == 1
    assert len(await answer(monkeypatch, Rel(lambda rel: OPEN, refuse("not_armed")))) == R.ACK_TRIES


async def test_an_uncertain_receipt_is_never_sent_again(monkeypatch):
    unknown = SimpleNamespace(ok=False, ambiguous=True, started_at=0.0, ended_at=0.0)
    assert len(await answer(monkeypatch, Rel(lambda rel: OPEN, lambda rel: unknown))) == 1
