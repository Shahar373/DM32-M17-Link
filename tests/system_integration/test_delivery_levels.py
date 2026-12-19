"""queued / transmitted / received / delivered / played are five different facts. This file proves the composite never
claims more than it observed. Mapping used throughout:
  queued       Gateway record in QUEUED (accepted, not yet keyed up)
  transmitted  Gateway record in TRANSMITTED (the radio adapter reported the burst sent; NOT that anyone heard it)
  received     an inbound frame decoded by a receiver (Gateway RECEIVED), or a receiver-side stream (SDR)
  delivered    TEXT only: a verified VD ACK from the addressed handheld (Gateway ACKNOWLEDGED). The handheld's messenger stored it.
  played       NOT OBSERVABLE: no interface exists that reports playback on a handheld. It must never appear.
SIMULATION: simulator backend, no radio."""
import asyncio
import time

import pytest

from m17link_si.world import FW_CALL

import test_voice_chain as tv


def test_no_played_state_exists_anywhere_in_the_gateway_state_machines():
    from m17link_vgw.core import messages, voice
    names = {s.upper() for s in messages.STATES} | set(voice.TRANSITIONS) | {t for v in voice.TRANSITIONS.values() for t in v}
    assert not [n for n in names if "PLAY" in n.upper() or "HEARD" in n.upper() or "LISTEN" in n.upper()]
    assert not hasattr(voice, "PLAYED") and not hasattr(messages, "PLAYED")


def test_voice_has_no_delivered_state_only_transmitted(codec2, need_ffmpeg):
    from m17link_vgw.core import voice
    assert voice.TRANSMITTED in voice.TRANSITIONS and "ACKNOWLEDGED" not in voice.TRANSITIONS
    assert all("ACKNOWLEDGED" not in v for v in voice.TRANSITIONS.values())          # voice can never become "delivered"


async def test_outbound_voice_ends_transmitted_even_when_a_station_would_ack(tmp_path, codec2, need_ffmpeg):
    """Queued -> transmitted is as far as an outbound call can go. A receipt-like ack frame for the same station must not
    promote it (no playback inference from transmission, from reception or from an ack)."""
    from m17link_vgw.config import load
    from m17link_vgw.core.gateway import Gateway
    from m17link_vgw.radio.base import RxFrame
    cfg = load(None, {"gateway": {"data_dir": str(tmp_path), "callsign": "GW1TST"}, "radio": {"min_tx_gap_s": 0.1},
                      "simulation": {"time_scale": 100.0, "ack_probability": 1.0, "message_interval_s": 1e6,
                                     "position_interval_s": 1e6, "stations": [{"callsign": "4X1ABC"}]},
                      "telegram": {"enabled": False}, "voice": {"engine": "dv", "codec_mode": 3200}})
    g = Gateway(cfg)
    await g.start()
    try:
        g.backend.auto_traffic = False
        v = g.voice.create("4X1ABC", tv.wav(1.0), origin="telegram")
        assert v["state"] == "QUEUED"
        t = time.monotonic()
        while time.monotonic() - t < 15 and g.voice.get(v["id"])["state"] != "TRANSMITTED":
            await asyncio.sleep(0.05)
        assert g.voice.get(v["id"])["state"] == "TRANSMITTED"
        await g._dispatch(RxFrame("ack", "4X1ABC", "GW1TST", ack_for=1, ack_result=0, vd_id=1, simulated=True))
        await asyncio.sleep(0.3)
        r = g.voice.get(v["id"])
        assert r["state"] == "TRANSMITTED"
        flat = str(r).upper()
        assert "PLAYED" not in flat and "ACKNOWLEDGED" not in flat and "DELIVERED" not in flat
    finally:
        await g.stop()


async def test_text_delivered_means_acknowledged_by_the_addressed_handheld_only(tmp_path, need_fw):
    """transmitted is not delivered: with the ack lost on every try the text stays non-delivered although it WAS received by
    the handheld (received != delivered from the Gateway's point of view). With the ack it is delivered, not 'played'/'read'."""
    from m17link_si import world
    r = world.ReliableRig(tmp_path, glue_vd_ack=True)
    await r.start()
    try:
        r.air.drop_next = ["ack"] * 5
        m = r.gw.messages.create(FW_CALL, "received but not acknowledged", origin="web")
        t = time.monotonic()
        while time.monotonic() - t < 30 and r.gw.messages.get(m["id"])["evidence"].get("delivery") != "receipt_missing":
            await asyncio.sleep(0.05)
        st = r.gw.messages.get(m["id"])["state"]
        assert r.gw.messages.get(m["id"])["evidence"]["delivery"] == "receipt_missing"
        assert [t for t, _ in r.fw.inbox()] == ["received but not acknowledged"]     # the handheld DID receive it
        assert st == "TRANSMITTED"                                                      # transmitted AND received, not delivered
        assert "read" not in str(r.gw.messages.get(m["id"])).lower().replace("already", "")
    finally:
        await r.stop()


def test_datavoice_reliability_model_never_reaches_played():
    from m17link_dv.dataonly import reliability as rel
    assert not [n for n in dir(rel) if "PLAYED" in n.upper()]
    src = open(rel.__file__).read()
    assert "played" in src.lower()                                                  # the rule is documented where it is modelled
