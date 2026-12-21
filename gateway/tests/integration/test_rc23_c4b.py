# SPDX-License-Identifier: MIT
"""RC2.3 C4B: production return telemetry, Gateway -> field handheld (docs/rc2-3/PHASE_C4B.md). HOST / SIMULATION only.

The production code runs unchanged: ReturnTelemetry -> RadioScheduler -> TxGate -> backend.transmit. Only physical I/O is
replaced: a recording backend, a fake pyadi-iio device, a virtual DM32, or (where a RadioFoundry tree and a C compiler
exist) the radios' own firmware code as a host process (tools/rc23/fw_rx.py). Without the tree those tests are skipped and say so;
CI runs them in the messenger-ui job, which prepares one."""
from __future__ import annotations

import asyncio
import os
import random
import sys
import time
from pathlib import Path

import numpy as np
import pytest

from m17link import vdata
from m17link.telemetry import devtel, gws1, locv2d
from m17link_vgw.config import ReturnTelemetryCfg
from m17link_vgw.core.gateway import Gateway
from m17link_vgw.radio.base import SignalReport, TxFrame
from m17link_vgw.radio.modem import M17Modulator, telemetry_vd
from test_rc23_receive import FIELD, GOLD, GW, frame
from vgw_fakes import FakePluto, FakeRadio, fake_adi_module, wait_for

sys.path.append(str(Path(__file__).resolve().parents[3] / "tools" / "rc23"))
import fw_rx  # noqa: E402
import gws1_handheld  # noqa: E402

W0 = 1_800_000_000.0
KIND = {vdata.LOCATION: "d1", devtel.VD_TYPE_PROPOSED: "dt1", gws1.VD_TYPE_PROPOSED: "gws1"}
# M17LINK_REQUIRE_FW=1 (the CI job that has the tree): a missing tree fails these tests instead of skipping them
needs_tree = pytest.mark.skipif(bool(fw_rx.available()) and os.environ.get("M17LINK_REQUIRE_FW") != "1", reason=f"firmware code not run: {fw_rx.available()}")


class Clock:
    def __init__(self):
        self.t = 100_000.0

    def mono(self):
        return self.t

    def wall(self):
        return W0 + self.t


class RecordingRadio(FakeRadio):
    """The recording transport: production backends' interface, telemetry checked as they check it."""

    def __init__(self, clk, **kw):
        super().__init__(**kw)
        self.clk, self.ptt, self.telemetry = clk, False, True

    def capabilities(self):
        c = super().capabilities()
        c.tx_telemetry = self.telemetry
        return c

    def local_tx_active(self):
        return self.ptt

    async def transmit(self, f):
        raw = telemetry_vd(f) if f.kind == "telemetry" else b""
        r = await super().transmit(f)
        self.transmissions[-1].update(at=self.clk.t, raw=raw, what=KIND[raw[1]] if raw else f.kind)
        r.started_at = r.ended_at = self.clk.wall()
        return r

    @property
    def what(self):
        return [t["what"] for t in self.transmissions]


class Rig:
    """One Gateway on a controlled clock with a recording radio. ``restart()`` is a new process on the same database."""

    def __init__(self, make_cfg, sub, *, enabled=True, physical=False, ret=None, **kw):
        kw.setdefault("gateway", {"callsign": GW, "latitude": 32.08, "longitude": 34.78})
        kw["radio"] = {"tx_enabled": True, "channel_clear_timeout_s": 1.0} | kw.get("radio", {})
        self.cfg = make_cfg(sub, field={"station": FIELD}, telemetry={"return_tx": {"enabled": enabled} | (ret or {})}, **kw)
        self.clk, self.physical = Clock(), physical
        self.radio = RecordingRadio(self.clk, physical=physical)
        self.make()

    def make(self):
        self.gw = g = Gateway(self.cfg, backend=self.radio)
        g.started = self.clk.wall()
        g.gate._clock = self.clk.mono
        g.scheduler.min_gap_s = 0.0
        g.scheduler.channel_clear_timeout_s = 0.15
        self.rt = g.return_telemetry
        self.rt.mono, self.rt.wall = self.clk.mono, self.clk.wall
        rows = g.db.all("SELECT at, airtime_s FROM tx_log WHERE at > ?", (self.clk.wall() - 3600,))   # Gateway.start()
        g.gate.load_history([(self.clk.wall() - r["at"], r["airtime_s"]) for r in rows])
        g.scheduler.start()
        self.probe()
        self.rt.begin()

    def probe(self, ok=True):
        self.gw.network.internet_ok, self.gw.network.last_check = ok, self.clk.wall()

    async def close(self):
        await self.rt.stop()
        await self.gw.scheduler.stop()
        self.gw.db.close()

    async def restart(self):
        await self.close()
        self.make()

    async def run(self, seconds, dt=2.0, probe=True):
        end = self.clk.t + seconds
        while self.clk.t < end - 1e-6:
            self.clk.t += dt
            if probe and self.clk.wall() - self.gw.network.last_check >= 30:
                self.probe(self.gw.network.internet_ok)
            await self.rt.step()

    @property
    def n(self):
        return self.rt.counters


@pytest.fixture
async def rig(make_cfg):
    r = Rig(make_cfg, "rig")
    yield r
    await r.close()


@pytest.fixture(scope="module")
def hh_exe(tmp_path_factory):
    return gws1_handheld.build(tmp_path_factory.mktemp("hh4b"))


# ---- off by default, authorization ------------------------------------------------------------------------------------
async def test_default_off_hands_nothing_to_the_backend(make_cfg):
    r = Rig(make_cfg, "off", enabled=False)
    assert ReturnTelemetryCfg().enabled is False
    await r.run(4000)
    assert r.radio.transmissions == [] and set(r.n.values()) == {0} and r.gw.scheduler.stats["submitted"] == 0
    i = r.rt.info()
    assert i["enabled"] is False and i["why_not"] == "telemetry.return_tx.enabled is false"
    assert "return_dt1" not in r.gw.gwstatus.snapshot(r.clk.wall())[0].caps
    await r.close()


async def test_the_production_start_runs_it_only_when_enabled(make_cfg):
    for on in (False, True):
        c = make_cfg(f"start{on}", gateway={"callsign": GW}, field={"station": FIELD},
                     telemetry={"return_tx": {"enabled": on, "startup_delay_s": 5, "spacing_s": 1}})
        g = Gateway(c)                                            # the simulator backend, all services as in production
        await g.start()
        try:
            assert (g.return_telemetry._task is not None) is on
            if on:
                await wait_for(lambda: g.return_telemetry.counters["handed_off"] >= 1, timeout=20, what="a handoff")
                t = [x for x in g.backend.tx_log if x["kind"] == "telemetry"]
                assert t and {x["dst"] for x in t} == {FIELD} and bytes.fromhex(t[0]["payload"])[1] == gws1.VD_TYPE_PROPOSED
            else:
                await asyncio.sleep(0.3)
                assert not [x for x in g.backend.tx_log if x["kind"] == "telemetry"]
        finally:
            await g.stop()


async def test_a_physical_radio_needs_the_arming_and_reports_never_extend_it(make_cfg):
    r = Rig(make_cfg, "arm", physical=True)
    await r.run(400)
    assert r.radio.transmissions == [] and r.n["deferred_gate"] >= 1 and r.rt.last_deferral["reason"] == "not_armed"
    assert r.gw.arm_tx("admin").allowed
    t0 = r.clk.t
    await r.run(3600)
    sent = [t["at"] - t0 for t in r.radio.transmissions]
    assert sent and max(sent) <= r.cfg.radio.arm_timeout_s       # the arming lapsed on time although reports went out
    assert not r.gw.gate.armed
    r.gw.arm_tx("admin")
    r.gw.set_inhibit(True, "admin")
    n = len(r.radio.transmissions)
    await r.run(600)
    assert len(r.radio.transmissions) == n                       # the inhibit stops it
    await r.close()


async def test_tx_disabled_and_an_unready_radio_stay_silent(make_cfg):
    r = Rig(make_cfg, "txoff", physical=True, radio={"tx_enabled": False})
    assert not r.gw.arm_tx("admin").allowed
    await r.run(600)
    r2 = Rig(make_cfg, "notready", physical=True)
    r2.radio.ready = (False, "waiting for the radio operator to allow Host TX")
    r2.gw.arm_tx("admin")
    await r2.run(500)
    assert r2.rt.last_deferral["reason"] == "device_not_ready"
    assert r.radio.transmissions == r2.radio.transmissions == []
    await r.close()
    await r2.close()


# ---- what goes out ------------------------------------------------------------------------------------------------------
async def test_first_reports_and_the_periodic_plan(rig):
    await rig.run(60)
    assert rig.radio.what == ["gws1", "d1", "dt1"]
    for t in rig.radio.transmissions:
        f, raw = t["frame"], t["raw"]
        assert f.kind == "telemetry" and f.dst == FIELD and f.src == GW and raw[2] == 0       # directed, no ACK request
    ids = [int.from_bytes(t["raw"][3:5], "big") for t in rig.radio.transmissions]
    assert [(b - a) % 0xFFFF for a, b in zip(ids, ids[1:])] == [1, 1]                        # one sequence
    await rig.run(3600 - 60)
    w = rig.radio.what
    assert (w.count("gws1"), w.count("d1"), w.count("dt1")) == (30, 6, 6)                    # 42 of the 120 per hour
    assert rig.gw.gate.tx_last_hour() == 42 and rig.gw.gate.airtime_last_hour() < 0.03 * 360
    assert rig.n["handed_off"] == rig.n["queued"] == rig.n["generated"] == 42
    row = rig.gw.db.one("SELECT COUNT(*) n, MIN(ok) ok FROM tx_log WHERE kind='telemetry'")
    assert (row["n"], row["ok"]) == (42, 1)


@pytest.mark.parametrize("dst", ["@ALL", GW, ""])
async def test_only_a_field_handheld_is_a_destination(make_cfg, dst):
    r = Rig(make_cfg, "dst")
    r.cfg.field.station = dst
    await r.run(600)
    assert r.radio.transmissions == [] and r.rt.info()["why_not"]
    await r.close()


def test_backends_refuse_anything_but_a_directed_report():
    ok = bytes.fromhex(GOLD["d1"][0]["hex"])
    assert telemetry_vd(TxFrame("telemetry", GW, FIELD, payload=ok)) == ok
    flag = bytearray(ok)
    flag[2] = vdata.F_ACKREQ
    flag[-2:] = vdata.crc16(bytes(flag[:-2])).to_bytes(2, "big")
    text = vdata.Message.text("hi", id=4).encode()
    for dst, raw in ((FIELD, bytes(flag)), (FIELD, ok[:-1] + b"\0\0"), (FIELD, text), ("@ALL", ok), (GW, ok), ("", ok)):
        with pytest.raises(ValueError):
            telemetry_vd(TxFrame("telemetry", GW, dst, payload=raw))


async def test_missing_metrics_stay_unknown_and_no_position_sends_no_d1(make_cfg):
    r = Rig(make_cfg, "nopos", gateway={"callsign": GW, "latitude": None, "longitude": None})
    r.gw.network.internet_ok = None
    r.gw.network.last_check = 0.0
    await r.run(700, probe=False)
    assert "d1" not in r.radio.what and r.radio.what[:2] == ["gws1", "dt1"]
    g = gws1.decode(r.radio.transmissions[0]["raw"][6:-2])
    assert g.internet is None and g.bridge is None and "return_d1" not in g.caps and "return_dt1" in g.caps
    d = devtel.decode(r.radio.transmissions[1]["raw"][6:-2])
    assert (d.rssi_dbm, d.battery_mv, d.battery_pct, d.charging, d.tx_power) == (None,) * 5
    await r.close()


async def test_an_unsupported_backend_is_counted_and_gets_nothing(rig):
    rig.radio.telemetry = False
    await rig.run(1300)
    assert rig.radio.transmissions == [] and rig.n["unsupported"] >= 10 and rig.n["queued"] == 0


async def test_a_backend_failure_is_not_repeated(rig):
    rig.radio.result_ok = False
    await rig.run(100)
    assert rig.radio.what == ["gws1", "d1", "dt1"]               # one try each, then the normal interval
    assert rig.n["backend_failure"] == 3 and rig.n["handed_off"] == 0
    rig.radio.result_ok = True
    await rig.run(60)
    assert rig.radio.what[3:] == ["gws1"] and rig.n["handed_off"] == 1


# ---- priorities ---------------------------------------------------------------------------------------------------------
async def test_messages_voice_ptt_and_receipts_go_first(rig):
    g = rig.gw
    m = g.messages.create(FIELD, "user text", origin="web")      # queued; its service is not running here
    await rig.run(60)
    assert rig.radio.transmissions == [] and rig.n["deferred_busy"] == 1
    g.db.execute("UPDATE messages SET state='TRANSMITTED', evidence=? WHERE id=?",
                 ('{"reliable": {"awaiting": true, "due_at": %f}}' % (rig.clk.wall() + 40), m["id"]))
    await rig.run(30)
    assert rig.radio.transmissions == [] and rig.rt.last_deferral["detail"] == "a receipt is expected"
    rig.radio.ptt = True
    await rig.run(60)
    assert rig.radio.transmissions == [] and "operator" in rig.rt.last_deferral["detail"]
    rig.radio.ptt = False
    g.reliable.responder._pending[("X", 1)] = None               # a receipt we owe
    await rig.run(20)
    assert rig.radio.transmissions == [] and rig.rt.last_deferral["detail"] == "a receipt is owed"
    g.reliable.responder._pending.clear()
    rig.radio.tx_time = 0.2                                      # a voice transmission on air
    fut = g.scheduler.submit(TxFrame("voice", GW, FIELD, voice_frames=bytes(64), ref="v1"), prio=4)
    await wait_for(lambda: g.scheduler.tx_active is not None, what="voice on air")
    await rig.run(10)
    assert rig.radio.what == [] or rig.radio.what == ["voice"]
    await fut
    await rig.run(30)
    assert rig.radio.what == ["voice", "gws1", "d1", "dt1"]      # nothing was lost, nothing was stacked


async def test_a_report_waiting_for_the_channel_yields_to_a_receipt_that_arrives_later(rig):
    rig.radio.busy = True
    rig.clk.t += 30
    step = asyncio.create_task(rig.rt.step())
    await wait_for(lambda: rig.n["queued"] == 1, what="the report in the scheduler")
    ack = rig.gw.scheduler.submit(TxFrame("ack", GW, FIELD, payload=b"\0", vd_id=7, ref="ack"), prio=3)
    rig.radio.busy = False
    await step
    assert (await ack).ok and rig.radio.what == ["ack"] and rig.n["deferred_busy"] == 1
    await rig.run(30)
    assert rig.radio.what == ["ack", "gws1", "d1", "dt1"]


async def test_a_busy_channel_defers_without_a_backlog(rig):
    rig.radio.busy = True
    await rig.run(900, dt=20)
    assert rig.radio.transmissions == [] and len(rig.rt.pending) == 3 and rig.n["deferred_busy"] <= 3
    assert rig.gw.scheduler.depth == 0
    rig.radio.busy = False
    t0 = rig.clk.t
    await rig.run(60)
    at = [t["at"] - t0 for t in rig.radio.transmissions]
    assert rig.radio.what == ["gws1", "d1", "dt1"] and min(b - a for a, b in zip(at, at[1:])) >= 5


# ---- budget, storms, restart, configuration ------------------------------------------------------------------------------
async def test_reports_use_the_shared_budget_and_leave_the_reserve(rig):
    for _ in range(107):
        rig.gw.gate.note_tx(0.2)
    await rig.run(1200)
    assert len(rig.radio.transmissions) == 1 and rig.gw.gate.tx_last_hour() == 108      # normal traffic stops at 108
    assert rig.n["deferred_budget"] >= 1 and rig.rt.last_deferral["reason"] == "budget_reserved"
    assert rig.gw.gate.check().allowed                           # an urgent message still has the reserve
    await rig.run(2500)
    assert rig.radio.what.count("gws1") >= 2                     # the window slid: it goes on, one report per kind
    rig.gw.gate.note_tx(330.0)                                   # the airtime budget is shared too
    n = len(rig.radio.transmissions)
    await rig.run(600)
    assert len(rig.radio.transmissions) == n


async def test_a_state_change_storm_is_coalesced_and_never_starves_the_periodic_reports(rig):
    ok = True
    for _ in range(3600 // 4):                                   # the Internet flaps every 4 s for an hour
        ok = not ok
        rig.clk.t += 4
        rig.probe(ok)
        await rig.rt.step()
    at = [t["at"] for t in rig.radio.transmissions if t["what"] == "gws1"]
    assert min(b - a for a, b in zip(at, at[1:])) >= 28 and max(b - a for a, b in zip(at, at[1:])) <= 130
    assert len(rig.radio.transmissions) <= 60 and rig.n["generated"] < 80


async def test_a_change_is_sent_soon_and_one_that_reverted_is_not(rig):
    await rig.run(60)
    n = len(rig.radio.transmissions)
    rig.probe(False)
    await rig.run(6)
    assert rig.radio.what[n:] == ["gws1"]
    assert gws1.decode(rig.radio.transmissions[-1]["raw"][6:-2]).internet == "disconnected"
    rig.probe(True)
    await rig.run(4)                                             # within change_min_interval_s: nothing yet
    rig.probe(False)
    await rig.run(60)
    assert len(rig.radio.transmissions) == n + 1


async def test_restarts_do_not_burst_and_the_first_status_says_so(rig):
    await rig.run(60)
    ep = gws1.decode(rig.radio.transmissions[0]["raw"][6:-2]).boot_epoch
    for _ in range(10):                                          # a crash loop: a start every 25 s
        await rig.restart()
        await rig.run(25)
    n = rig.radio.what
    assert n.count("d1") == n.count("dt1") == 1 and n.count("gws1") <= 10
    await rig.run(60)
    last = [t["raw"] for t in rig.radio.transmissions if t["what"] == "gws1"][-1]
    assert (gws1.decode(last[6:-2]).boot_epoch - ep) % 16 == 10
    ids = [int.from_bytes(t["raw"][3:5], "big") for t in rig.radio.transmissions]
    assert all(0 < (b - a) % 0xFFFF < 50 for a, b in zip(ids, ids[1:]))                      # the sequence went on


async def test_a_new_destination_drops_what_was_pending_or_queued(rig):
    rig.radio.busy = True
    rig.clk.t += 30
    step = asyncio.create_task(rig.rt.step())
    await wait_for(lambda: rig.n["queued"] == 1, what="the report in the scheduler")
    rig.cfg.field.station = "4X9NEW"
    rig.radio.busy = False
    await step
    assert rig.radio.transmissions == [] and rig.n["dropped_reconfigured"] == 3
    await rig.run(60)
    assert {t["dst"] for t in rig.radio.transmissions} == {"4X9NEW"}
    n = len(rig.radio.transmissions)
    rig.cfg.field.station = ""
    await rig.run(300)
    assert len(rig.radio.transmissions) == n


async def test_a_measurement_that_went_stale_while_waiting_is_never_sent_as_current(make_cfg):
    r = Rig(make_cfg, "stale", gateway={"callsign": GW, "latitude": None, "longitude": None})
    r.gw.gwpos.gnss.feed(32.1, 34.8, True, at=r.clk.wall())
    r.clk.t += 25
    await r.rt.step()                                            # the status goes first
    assert r.radio.what == ["gws1"] and set(r.rt.pending) == {"d1", "dt1"}
    r.radio.busy = True                                          # then the channel is busy until the fix is too old
    r.clk.t += 4
    step = asyncio.create_task(r.rt.step())
    r.clk.t += 1
    step2 = await step
    assert step2 is None
    r.clk.t += 60
    r.radio.busy = False
    await r.run(30)
    assert "d1" not in r.radio.what and r.n["dropped_stale"] == 1
    r.probe()
    r.clk.t += 100                                               # an Internet probe older than 90 s: unknown, not "ok"
    assert r.gw.gwstatus.snapshot(r.clk.wall())[0].internet is None
    await r.close()


# ---- timing on the handheld -------------------------------------------------------------------------------------------------
def handheld_views(hh_exe, sent, at):
    """Internet as the handheld shows it at each time of ``at``, after the reports ``sent`` (time, raw)."""
    hh = gws1_handheld.Handheld(hh_exe, FIELD, GW)
    ev = sorted([(t, 0, raw) for t, raw in sent] + [(t, 1, None) for t in at], key=lambda x: x[:2])
    for t, k, raw in ev:
        hh.rx(GW, FIELD, int(t * 1000), raw) if k == 0 else hh.snap(int(t * 1000))
    return [x for x in hh.run() if isinstance(x, dict)]


async def test_the_300_second_boundary(make_cfg, hh_exe):
    """The defaults survive one lost report and 24 s of delay; a 300 s interval would go stale on a perfect link."""
    with pytest.raises(ValueError):
        ReturnTelemetryCfg(status_interval_s=300)
    r = Rig(make_cfg, "b120")
    await r.run(3600)
    await r.close()
    s = [(t["at"], t["raw"]) for t in r.radio.transmissions if t["what"] == "gws1"]
    span = [s[0][0] + 1 + i for i in range(int(s[-1][0] - s[0][0]))]
    assert {v["internet"] for v in handheld_views(hh_exe, s, span)} == {"connected"}
    one_lost = [x for i, x in enumerate(s) if i % 2 == 0]
    span = [t for t in span if t < one_lost[-1][0]]
    assert {v["internet"] for v in handheld_views(hh_exe, one_lost, span)} == {"connected"}
    r = Rig(make_cfg, "b300")
    object.__setattr__(r.rt, "cfg", r.rt.cfg.model_copy(update={"status_interval_s": 300.0}))
    await r.run(3600)
    await r.close()
    s = [(t["at"], t["raw"]) for t in r.radio.transmissions if t["what"] == "gws1"]
    span = [s[0][0] + 1 + i for i in range(int(s[-1][0] - s[0][0]))]
    v = [x["internet"] for x in handheld_views(hh_exe, s, span)]
    assert "stale" in v                                          # the predictable false transition the defaults avoid
    # the exact edge: 0 s old when built, received at t: current for 300 s, stale after
    raw = s[0][1]
    age = gws1.decode(raw[6:-2]).status_age_s
    e = handheld_views(hh_exe, [(1000, raw)], [1300 - age, 1301 - age])
    assert [x["internet"] for x in e] == ["connected", "stale"]


# ---- endurance --------------------------------------------------------------------------------------------------------------
async def test_a_day_of_return_telemetry_on_a_controlled_clock(make_cfg, hh_exe):
    """24 h, deterministic: user traffic, a busy channel, PTT, a budget shortage, an Internet storm, a radio outage, Gateway
    restarts with an epoch wrap, a lossy link with duplicates and delayed copies, a handheld out of range."""
    r, rnd = Rig(make_cfg, "day"), random.Random(23)
    H, t0 = 3600.0, r.clk.t
    events, tx = [], []                       # what the handheld receives; every transmission of the shared budget

    def hour():
        return (r.clk.t - t0) / H
    seen, nmsg, health = 0, 0, []
    counters = dict.fromkeys(r.n, 0)
    next_msg = next_check = 0.0
    restarts = [2.0 + 0.5 * i for i in range(18)]                # 18 starts: the 4-bit epoch wraps
    while hour() < 24:
        r.clk.t += 4
        h = hour()
        flap = 14 <= h < 15
        if r.clk.wall() - r.gw.network.last_check >= (6 if flap else 30):
            r.probe(not r.gw.network.internet_ok if flap else True)
        r.radio.busy = 5 <= h < 5.2 or (int(r.clk.t) % 600 < 12)             # a busy quarter of an hour; short calls
        r.radio.ptt = 7 <= h < 7.1
        r.radio.state = "reconnecting" if 9 <= h < 9.25 else "connected"
        rate = 100 if 12 <= h < 14 else 20                                   # messages per hour; two hours of heavy traffic
        if r.clk.t >= next_msg and not r.radio.busy and r.gw.scheduler.check().allowed \
                and r.gw.gate.headroom(0.1)[0]:
            next_msg = r.clk.t + H / rate
            nmsg += 1
            await r.gw.scheduler.submit(TxFrame("text", GW, FIELD, text="user message", ref=f"m{nmsg}"), prio=5)
        if restarts and h >= restarts[0]:
            restarts.pop(0)
            counters = {k: v + r.n[k] for k, v in counters.items()}
            await r.restart()
        await r.rt.step()
        for t in r.radio.transmissions[seen:]:
            tx.append((t["at"], t["what"]))
            if t["raw"] and not 18 <= h < 18.5:                               # 30 min out of range
                if rnd.random() >= 0.05:
                    events.append((t["at"], t["raw"]))
                if rnd.random() < 0.05:
                    events.append((t["at"] + 0.4, t["raw"]))                  # heard twice
                if rnd.random() < 0.03:
                    events.append((t["at"] + rnd.uniform(130, 1500), t["raw"]))   # a copy that arrives late
        seen = len(r.radio.transmissions)
        assert len(r.rt.pending) <= 3 and r.gw.scheduler.depth <= 1
        if r.clk.t >= next_check:
            next_check = r.clk.t + 60
            health.append((r.clk.t, h))
    counters = {k: v + r.n[k] for k, v in counters.items()}
    await r.close()
    tel = [t for t, w in tx if w in ("gws1", "d1", "dt1")]
    hourly = max(sum(1 for t, _ in tx if a - H < t <= a) for a, _ in tx)
    tel_h = max(sum(1 for t in tel if a - H < t <= a) for a in tel)
    assert counters["handed_off"] == len(tel) and counters["deferred_busy"] and counters["deferred_gate"] \
        and counters["deferred_budget"] and not counters["backend_failure"] and not counters["build_error"]
    assert hourly <= 108 and tel_h <= 60                         # never past the shared budget, reserve untouched
    assert min(b - a for a, b in zip(tel, tel[1:])) >= 4 and max(sum(1 for t in tel if a <= t < a + 60) for a in tel) <= 5
    v = handheld_views(hh_exe, [(t - t0, raw) for t, raw in events], [t - t0 for t, _ in health])
    assert len(v) == len(health)
    quiet = [(h, x) for (t, h), x in zip(health, v) if 0.1 < h < 5 or 5.6 < h < 7 or 7.4 < h < 9 or 9.6 < h < 12 or 15.2 < h < 18
             or 18.7 < h]
    bad = [(round(h, 2), x["internet"]) for h, x in quiet if x["internet"] != "connected"]
    out = [x["internet"] for (t, h), x in zip(health, v) if 18.12 < h < 18.5]
    assert set(out) == {"stale"}                                 # out of range: never shown as current
    print("endurance", {"transmissions": len(tx), "reports": len(tel), "messages": nmsg, "max_per_hour": hourly,
                        "max_reports_per_hour": tel_h, "checks": len(quiet), "not_connected": len(bad), **counters})
    assert len(bad) <= 0.005 * len(quiet), bad                   # two losses in a row are possible at 5 % loss


# ---- the real backends ---------------------------------------------------------------------------------------------------------
class Skew:
    """Real time, moved forward by the test: the intervals pass at once, the backends' own timing stays real."""

    def __init__(self, rt):
        self.s = 0.0
        rt.mono = lambda: time.monotonic() + self.s


def pluto_cfg(make_cfg, sub, **kw):
    return make_cfg(sub, gateway={"callsign": GW, "latitude": 32.08, "longitude": 34.78}, field={"station": FIELD},
                    radio={"backend": "pluto", "tx_enabled": True, "can": 0,
                           "pluto": {"sample_rate": 1_000_000, "lo_offset_hz": 100_000, "tx_attenuation_db": -30.0}},
                    telemetry={"return_tx": {"enabled": True, "spacing_s": 1}}, **kw)


async def pump(rt, skew, timeout=20.0):
    """Until every kind of report was handed off (a status that changed meanwhile may go twice)."""
    end = time.monotonic() + timeout
    while set(rt.last) != {"gws1", "d1", "dt1"}:
        assert time.monotonic() < end, (rt.counters, rt.last_deferral)
        await rt.step()
        skew.s += 6.0
        await asyncio.sleep(0.05)


async def pluto_gateway(make_cfg, monkeypatch, sub):
    from m17link_vgw.radio.pluto import PlutoBackend
    monkeypatch.setitem(sys.modules, "adi", fake_adi_module())
    cfg = pluto_cfg(make_cfg, sub)
    g = Gateway(cfg, backend=PlutoBackend(cfg))
    g.scheduler.start()
    await g.backend.start()
    await wait_for(lambda: g.backend.state == "connected", what="Pluto connected")
    await g.network.check()
    skew = Skew(g.return_telemetry)
    g.return_telemetry.begin()
    skew.s += 30
    return g, skew, FakePluto.instances[-1]


async def test_sdr_production_handoff_is_the_iq_buffer(make_cfg, monkeypatch):
    from m17link_vgw.radio.modem import M17Demodulator
    from m17link_vgw.radio.pluto import IDLE_ATTEN, TX_SCALE
    g, skew, dev = await pluto_gateway(make_cfg, monkeypatch, "pl")
    try:
        await g.return_telemetry.step()
        assert dev.tx_buffers == [] and g.return_telemetry.last_deferral["reason"] == "not_armed"
        assert g.arm_tx("admin").allowed
        skew.s += 60
        await pump(g.return_telemetry, skew)
        assert len(dev.tx_buffers) == 3 and dev.tx_hardwaregain_chan0 == IDLE_ATTEN
        got = []
        for iq, att in dev.tx_buffers:                           # the SDR's own receiver reads the buffers back
            assert att == -30.0
            dem = M17Demodulator(1_000_000, 0.0, got.append)
            dem.feed(np.concatenate([iq / np.float32(TX_SCALE) * np.float32(0.3), np.zeros(200_000, np.complex64)]).astype(np.complex64))
            dem.flush()
        assert [r["evidence"] for r in g.return_telemetry.last.values()] == ["iq_sent"] * 3
        assert not [f for f in got if f.kind == "text"]
    finally:
        await g.backend.stop()
        await g.scheduler.stop()
        g.db.close()


async def dm32_gateway(make_cfg, sub, transport, simulated=True):
    from m17link_vgw.radio.dm32 import Dm32SerialBackend
    cfg = make_cfg(sub, gateway={"callsign": GW, "latitude": 32.08, "longitude": 34.78}, field={"station": FIELD},
                   radio={"backend": "dm32", "tx_enabled": True}, telemetry={"return_tx": {"enabled": True, "spacing_s": 1}})
    g = Gateway(cfg, backend=Dm32SerialBackend(cfg, transport_factory=transport, describe="test", device_simulated=simulated))
    await g.start()
    await g.return_telemetry.stop()                              # stepped by the test
    await wait_for(lambda: g.backend.state == "connected", timeout=10, what="DM32 connected")
    skew = Skew(g.return_telemetry)
    g.return_telemetry.begin()
    skew.s += 30
    return g, skew


async def test_dm32_production_handoff_through_the_virtual_radio(make_cfg):
    from m17link.peer_sim import PeerTransport
    from m17link_gateway.simworld import SimWorld
    w = SimWorld(GW, [FIELD], seed=3, gateway_operator_auto=False, gateway_radio={"report_channel": True})

    async def ticker():
        while True:
            w.tick()
            await asyncio.sleep(0.02)
    tick = asyncio.create_task(ticker())
    g, skew = await dm32_gateway(make_cfg, "dmsim", lambda: PeerTransport(w.gateway_radio))
    try:
        rt = g.return_telemetry
        await rt.step()
        assert rt.last_deferral["reason"] == "not_armed" and not w.gateway_radio.arm_pending   # the radio is not even asked
        assert g.arm_tx("admin").allowed
        skew.s += 60
        for _ in range(20):
            await rt.step()
            skew.s += 40
            await asyncio.sleep(0.05)
        assert rt.counters["handed_off"] == 0 and rt.last_deferral["reason"] == "device_not_ready"
        await wait_for(lambda: w.gateway_radio.arm_pending and w.confirm_gateway_tx(), timeout=15, what="Host TX? on the radio")
        await pump(rt, skew, 40)
        assert {v["evidence"] for v in rt.last.values()} == {"radio_reported"} and rt.counters["backend_failure"] == 0
        assert g.backend.adapter.m._outbox_count() == 0 and not [m for m in g.backend.adapter.m.messages if m.kind == "vd_raw"]
    finally:
        tick.cancel()
        await g.stop()
        w.close()


# ---- through the firmware's own code ------------------------------------------------------------------------------------------
@pytest.fixture
def fw(tmp_path_factory):
    exe = tmp_path_factory.getbasetemp() / "fw_rx_build"
    if not (exe / "fw_rx").exists():
        exe.mkdir(exist_ok=True)
        fw_rx.build(exe)
    link = fw_rx.FwLink(exe / "fw_rx")
    link.now(1000)
    link.handheld(FIELD, GW)
    yield link
    link.close()


@needs_tree
async def test_round_trip_c2_c3_c4b_sdr_to_the_firmware_receiver(make_cfg, monkeypatch, fw):
    """C2 firmware packets -> IQ -> SDR backend receive -> C3 station model -> C4B reports -> scheduler -> SDR transmit buffer
    -> FM discriminator -> firmware soft modem, M17 decoder, app dispatch -> the state behind the Peer page."""
    from m17link_vgw.radio.pluto import RX_FULL_SCALE
    g, skew, dev = await pluto_gateway(make_cfg, monkeypatch, "rt")
    try:
        mod = M17Modulator(1_000_000, 100_000)
        for k in ("d1", "dt1"):
            e = GOLD[k][0]
            z = mod.iq(mod.vd_baseband(FIELD, GW, bytes.fromhex(e["hex"])))
            z = z / np.abs(z).max() * 0.3 * RX_FULL_SCALE
            dev.feed(np.concatenate([np.zeros(100_000, np.complex64), z.astype(np.complex64), np.zeros(200_000, np.complex64)]))
        await wait_for(lambda: g.rc23.latest(FIELD, "d1") and g.rc23.latest(FIELD, "dt1"), timeout=20, what="C3 reception")
        g.arm_tx("admin")
        await pump(g.return_telemetry, skew)
        for i, (iq, _) in enumerate(dev.tx_buffers):
            fw.on_air_iq(iq, 1_000_000, 0.0, noise=0.05)
            fw.now(1000 + i)                                      # the app task's poll between two receptions
        s = fw.snap()
        assert (s["crc_ok"], s["dispatched"], s["n_gws1"], s["n_d1"], s["n_dt1"]) == (3, 3, 1, 1, 1)
        assert s["host"] == s["internet"] == "connected" and s["telegram"] == "not_configured"
        assert s["fix"] == locv2d.FIX_OTHER and not s["d1_stale"] and abs(s["lat_e7"] - 320800000) < 100
        assert s["uptime"] >= 0 and s["rssi_ours"] == 0          # an SDR level is not dBm: unknown stays unknown
        assert s["sends"] == 0                                    # the handheld answered nothing
        fw.on_air_iq(dev.tx_buffers[0][0], 1_000_000, 0.0)       # the same packet again
        fw.now(1000 + 301_000)
        fw.on_air_iq(dev.tx_buffers[0][0], 1_000_000, 0.0)       # and much later
        s = fw.snap()
        assert s["n_dup"] == 2 and s["internet"] == "stale"      # a repeat never makes it current again
        fw.now(1000 + 902_000)
        assert fw.snap()["d1_stale"] == 1 and fw.snap()["dt1_stale"] == 1
        fw.handheld(FIELD, GW)                                    # a handheld restart: RAM only
        assert fw.snap()["have_gws1"] == 0
        for own, peer, can in (("4X9OTH", GW, 0), (FIELD, "4Z5GW", 0), (FIELD, GW, 3)):
            fw.handheld(own, peer, can)
            fw.on_air_iq(dev.tx_buffers[0][0], 1_000_000, 0.0)
            s = fw.snap()
            assert s["crc_ok"] == 1 and s["have_gws1"] == 0, (own, peer, can, s)
    finally:
        await g.backend.stop()
        await g.scheduler.stop()
        g.db.close()


@needs_tree
def test_a_report_whose_last_symbols_look_like_the_end_marker_is_received(fw):
    """Found by running the firmware receiver: about one DT1 in six was lost on a perfect channel (overlay 1699)."""
    mod = M17Modulator(200_000, 0)
    for i, h in enumerate(("d109006b0e0c2fffffffffffc000000c3bb2f7c5", "d10900f9ec0c2fffffffffffc000000c386c14f8")):
        fw.on_air_iq(mod.iq(mod.vd_baseband(GW, FIELD, bytes.fromhex(h))), 200_000, 0.0)
        fw.now(1001 + i)
        s = fw.snap()
        assert (s["crc_ok"], s["dispatched"], s["n_dt1"]) == (i + 1,) * 3


@needs_tree
@pytest.mark.parametrize("can", [0, 5])
async def test_dm32_kiss_through_the_firmware_port_encoder_and_receiver(make_cfg, fw, can):
    """The DM32 adapter's bytes -> the Gateway radio's m17link_port.c / m17_tnc.c -> m17_engine.c -> the handheld's receiver."""
    fw.handheld(FIELD, GW, can)
    fw.gateway_radio(GW, can)
    g, skew = await dm32_gateway(make_cfg, f"fw{can}", lambda: fw_rx.FwTransport(fw), simulated=False)
    t0 = time.monotonic()

    async def clock():
        while True:
            fw.now(1000 + int((time.monotonic() - t0) * 1000))
            await asyncio.sleep(0.02)
    tick = asyncio.create_task(clock())
    try:
        rt = g.return_telemetry
        g.rc23.ingest(frame(bytes.fromhex(GOLD["dt1"][0]["hex"]), GW, FIELD, sig=SignalReport(rssi_dbm=-97.0)))
        g.arm_tx("admin")
        await rt.step()
        s = fw.snap()
        assert s["gw_packets"] == 0 and s["crc_ok"] == 0         # the operator has not answered "Host TX?"
        for _ in range(200):
            g.backend.device_tx_ready()
            if fw.cmd("confirm") == "ok":
                break
            await asyncio.sleep(0.05)
        fw.cmd("ptt 1")                                          # the operator talks
        await wait_for(lambda: g.backend.local_tx_active(), timeout=10, what="PTT seen in the status")
        skew.s += 60
        await rt.step()
        assert "operator" in rt.last_deferral["detail"] and fw.snap()["gw_packets"] == 0
        fw.cmd("ptt 0")
        await wait_for(lambda: not g.backend.local_tx_active(), timeout=10, what="PTT released")
        await pump(rt, skew, 40)
        s = fw.snap()
        n = rt.counters["handed_off"]
        assert s["gw_packets"] == s["crc_ok"] == n and s["gw_rejected"] == 0 and rt.counters["backend_failure"] == 0
        assert (s["n_gws1"], s["n_d1"], s["n_dt1"], s["sends"]) == (n - 2, 1, 1, 0)
        assert s["rssi_ours"] == 1 and s["uptime"] >= 0          # the level this Gateway heard THIS handheld at
        assert s["host"] == "connected" and s["internet"] == "connected" and not s["d1_stale"]
    finally:
        tick.cancel()
        await g.stop()
