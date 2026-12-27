# SPDX-License-Identifier: MIT
"""Retention (Gateway.retention): old rows are removed per category, voice files are deleted with their rows, and
nothing still pending (QUEUED / DELIVERY_UNKNOWN messages) is removed.
"""
from __future__ import annotations

import os
import time

from vgw_fakes import FakeRadio, location_rx_frame, text_rx_frame

from m17link_vgw.audio import Codec, speech_like_pcm
from m17link_vgw.core.gateway import Gateway
from m17link_vgw.radio.base import RxFrame

DAY = 86400


def test_retention(make_cfg):
    gw = Gateway(make_cfg("ret", retention={"messages_days": 10, "positions_days": 5, "voice_days": 3,
                                            "events_days": 2}), backend=FakeRadio())
    gw.set_location_switch("store_history", True, "test")
    now = time.time()
    old_in = gw.messages.inbound(text_rx_frame("4X5DEF", "old", rx_time=now - 20 * DAY))
    new_in = gw.messages.inbound(text_rx_frame("4X5DEF", "new", rx_time=now - 1 * DAY))
    old_q = gw.messages.create("4X1ABC", "old but still queued", origin="web")
    gw.db.execute("UPDATE messages SET created_at=? WHERE id=?", (now - 20 * DAY, old_q["id"]))
    old_unknown = gw.messages.create("4X1ABC", "unknown delivery", origin="web")
    gw.db.execute("UPDATE messages SET created_at=?, state='DELIVERY_UNKNOWN' WHERE id=?",
                  (now - 20 * DAY, old_unknown["id"]))
    gw.location.ingest(location_rx_frame("4X1ABC", 31.9, 35.0, age=1))
    gw.db.execute("UPDATE positions SET rx_time=?", (now - 6 * DAY,))
    gw.location.ingest(location_rx_frame("4X1ABC", 31.91, 35.01, age=0.5))
    frames = Codec().encode(speech_like_pcm(1.0), 3200)
    v_old = gw.voice.inbound(RxFrame("voice", "4X5DEF", voice_frames=frames, voice_mode=3200, raw_id="v-old"))
    v_new = gw.voice.inbound(RxFrame("voice", "4X5DEF", voice_frames=frames, voice_mode=3200, raw_id="v-new"))
    gw.db.execute("UPDATE voice SET created_at=? WHERE id=?", (now - 4 * DAY, v_old["id"]))
    old_files = [os.path.join(gw.voice.dir, v_old["id"] + e) for e in (".c2", ".ogg")]
    assert all(os.path.exists(f) for f in old_files)
    gw.db.insert("events", {"at": now - 3 * DAY, "level": "info", "kind": "x", "message": "old"})
    gw.log("info", "x", "new")

    gw.db.kv_set("location.policy_since", 0)          # these rows count as stored under the switches, so they age out
    out = gw.retention()

    assert out["messages"] == 1 and out["positions"] == 1 and out["voice"] == 1 and out["events"] == 1
    ids = {m["id"] for m in gw.messages.list(limit=500)}
    assert old_in["id"] not in ids and new_in["id"] in ids
    assert old_q["id"] in ids and old_unknown["id"] in ids                 # never dropped while pending
    assert gw.messages.history(old_in["id"]) == []                         # its log went with it
    assert len(gw.location.track("4X1ABC")) == 1
    assert gw.voice.get(v_old["id"]) is None and not any(os.path.exists(f) for f in old_files)
    assert gw.voice.get(v_new["id"])["has_audio"] is True
    assert [e["message"] for e in gw.db.all("SELECT message FROM events WHERE kind='x'")] == ["new"]
    assert gw.retention()["messages"] == 0                                 # idempotent
    gw.db.close()
