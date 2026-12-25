# SPDX-License-Identifier: MIT
"""G16 autonomous session (core/autonomy.py, radio/txgate.py): approved for development, disabled by default,
SIMULATION only. Physical unattended transmission is not authorized, and these tests pin that.

Covers: the code constant; defaults off; resume_after_reboot refused; refusal on a physical backend (manager and
gate, also when the gate's session is forced); explicit activation (terms digest, typed callsign, duration cap,
radio connected); transmission without arming during a session and not without it; every end condition (expiry,
admin stop, disarm, inhibit, radio STOP SMS, radio down, stuck TX, consecutive failures, identity change, device
lock lost, temperature, disk, clock jump, internal error, service stop, restart); queue held at the end; session
airtime and voice limits hold traffic without dropping it; heartbeat; persisted session records; Telegram
/autonomy (two-step start) and /inhibit for any allowed user. HOST/SIMULATION: a FakeRadio and the mock Telegram.
"""
from __future__ import annotations

import sys
from pathlib import Path

import asyncio
import json

import pytest
from vgw_fakes import FakeRadio, text_rx_frame, wait_for

from m17link_vgw.config import AutonomyCfg, Config, load
from m17link_vgw.core.autonomy import HEARTBEAT_PREFIX, AutonomyError
from m17link_vgw.core.gateway import Gateway
from m17link_vgw.radio import txgate
from m17link_vgw.radio.base import Identity, TxFrame, TxResult
from m17link_vgw.radio.txgate import TxGate

ADMIN, USER = 1000, 1001


class Clock:
    def __init__(self):
        self.mono, self.wall = 1000.0, 1.8e9

    def step(self, s: float):
        self.mono += s
        self.wall += s


def auto_cfg(make_cfg, sub="a", autonomy=None, telegram=None, **kw):
    a = {"enabled": True, "check_interval_s": 0.05} | (autonomy or {})
    sections = {"radio": {"tx_enabled": True, "channel_clear_timeout_s": 0.2}, "simulation": {"enforce_arming": True},
                "autonomy": a} | kw
    if telegram:
        sections["telegram"] = telegram
    return make_cfg(sub, **sections)


def make_gw(cfg, *, physical=False, telegram_transport=None, clock: Clock | None = None):
    be = FakeRadio(physical=physical)
    gw = Gateway(cfg, backend=be, telegram_transport=telegram_transport)
    if clock:
        gw.gate._clock = lambda: clock.mono
        gw.autonomy.wall = lambda: clock.wall
    return gw, be


def start(gw, hours=2.0, by="admin"):
    t = gw.autonomy.terms()
    return gw.autonomy.start(hours=hours, by=by, terms_digest=t["digest"], confirm=gw.cfg.gateway.callsign)


# ---- the constant and the defaults -----------------------------------------------------------------------------------
def test_physical_unattended_transmission_is_not_authorized_in_code():
    assert txgate.PHYSICAL_AUTONOMY_AUTHORIZED is False


def test_autonomy_is_off_by_default_and_never_resumes_after_reboot():
    c = Config()
    assert c.autonomy.enabled is False and c.autonomy.resume_after_reboot is False
    assert c.simulation.enforce_arming is False
    with pytest.raises(ValueError, match="resume_after_reboot"):
        AutonomyCfg(resume_after_reboot=True)
    assert AutonomyCfg(stop_callsigns=[" 4x1abc ", ""]).stop_callsigns == ["4X1ABC"]
    example = load(__import__("os").path.join(__import__("m17link_vgw").__path__[0], "config", "example.toml"))
    assert example.autonomy.enabled is False


def test_disabled_by_default_refuses_a_session(make_cfg):
    gw, _ = make_gw(make_cfg("d", radio={"tx_enabled": True}, simulation={"enforce_arming": True}))
    try:
        assert gw.autonomy.available().reason == "autonomy_disabled"
        with pytest.raises(AutonomyError) as e:
            start(gw)
        assert e.value.code == "autonomy_disabled"
        assert gw.gate.autonomous is False
    finally:
        gw.db.close()


# ---- physical backends: refused, twice ------------------------------------------------------------------------------
def test_physical_backend_refused_by_manager_and_gate(make_cfg):
    gw, _ = make_gw(make_cfg("p", radio={"tx_enabled": True}, autonomy={"enabled": True}), physical=True)
    try:
        st = gw.autonomy.status()
        assert st["available"] is False and st["unavailable_reason"] == "physical_autonomy_not_authorized"
        assert st["physical_authorized"] is False
        with pytest.raises(AutonomyError) as e:
            start(gw)
        assert e.value.code == "physical_autonomy_not_authorized"
        d = gw.gate.start_autonomous(3600, "someone")
        assert not d.allowed and d.reason == "physical_autonomy_not_authorized"
        gw.gate._auto_until = gw.gate._clock() + 3600            # forced past every check: still never active
        assert gw.gate.autonomous is False
        assert gw.gate.check().reason == "not_armed"
        assert gw.autonomy.session is None
    finally:
        gw.db.close()


def test_gate_without_enforced_arming_does_not_need_a_session():
    g = TxGate(False, True, 600, 100)
    assert g.start_autonomous(60, "x").reason == "not_applicable"
    assert g.check().allowed


def test_simulator_without_enforce_arming_is_not_applicable(make_cfg):
    gw, _ = make_gw(make_cfg("n", radio={"tx_enabled": True}, autonomy={"enabled": True}))
    try:
        assert gw.autonomy.available().reason == "not_applicable"
    finally:
        gw.db.close()


# ---- explicit activation ---------------------------------------------------------------------------------------------
async def test_activation_needs_digest_callsign_and_a_bounded_duration(make_cfg):
    gw, be = make_gw(auto_cfg(make_cfg, "e", autonomy={"max_session_h": 6}))
    await gw.start()
    try:
        t = gw.autonomy.terms()
        assert t["simulated"] and not t["physical"] and t["resume_after_reboot"] is False
        cases = [({"terms_digest": "0" * 16, "confirm": "GW1TST", "hours": 1}, "terms_changed"),
                 ({"terms_digest": t["digest"], "confirm": "GW1XXX", "hours": 1}, "confirmation"),
                 ({"terms_digest": t["digest"], "confirm": "GW1TST", "hours": 7}, "bad_duration"),
                 ({"terms_digest": t["digest"], "confirm": "GW1TST", "hours": 0}, "bad_duration")]
        for kw, code in cases:
            with pytest.raises(AutonomyError) as e:
                gw.autonomy.start(by="admin", **kw)
            assert e.value.code == code
        be.state = "reconnecting"
        with pytest.raises(AutonomyError) as e:
            start(gw)
        assert e.value.code == "radio_not_connected"
        be.state = "connected"
        gw.set_inhibit(True, "op")
        with pytest.raises(AutonomyError) as e:
            start(gw)
        assert e.value.code == "inhibited"
        gw.set_inhibit(False, "op")
        assert gw.autonomy.counters["refused"] == 6 and gw.autonomy.session is None
        st = start(gw, hours=1.5)
        assert st["active"] and st["session"]["hours"] == 1.5
        with pytest.raises(AutonomyError) as e:
            start(gw)
        assert e.value.code == "already_running"
        row = gw.db.one("SELECT * FROM autonomy_sessions")
        assert row["by"] == "admin" and row["simulated"] == 1 and row["ended_at"] is None
        assert json.loads(row["terms"])["digest"] == t["digest"]
        assert gw.status()["autonomy"]["active"] is True
        assert any(a["code"] == "autonomy" for a in gw.alerts())
    finally:
        await gw.stop()


async def test_session_replaces_arming_and_nothing_else(make_cfg):
    gw, be = make_gw(auto_cfg(make_cfg, "t"))
    await gw.start()
    try:
        m = gw.messages.create("4X1ABC", "before the session", origin="web")
        await wait_for(lambda: gw.messages.get(m["id"])["error"] == "waiting: not_armed", what="not armed")
        assert be.transmissions == []
        start(gw)
        await wait_for(lambda: gw.messages.get(m["id"])["state"] == "TRANSMITTED", what="sent in session")
        assert gw.gate.armed is False and gw.gate.autonomous is True       # no arming was needed
        be.busy = None                                                     # G1 still applies
        m2 = gw.messages.create("4X1ABC", "unknown channel", origin="web")
        await wait_for(lambda: gw.messages.get(m2["id"])["error"] == "waiting: channel_unknown", what="G1 holds")
        assert len(be.transmissions) == 1
        assert gw.autonomy.session["tx"] == 1
    finally:
        await gw.stop()


# ---- end conditions ----------------------------------------------------------------------------------------------------
def _ended(gw) -> dict:
    return gw.db.one("SELECT * FROM autonomy_sessions ORDER BY started_at DESC LIMIT 1")


@pytest.mark.parametrize("cond", ["expired", "radio_down", "tx_stuck", "tx_failures", "radio_changed",
                                  "device_lock_lost", "temperature", "disk", "clock_jump", "internal_error",
                                  "disarmed", "inhibited", "stopped"])
async def test_every_end_condition_disarms_and_holds_the_queue(make_cfg, cond, monkeypatch):
    clk = Clock()
    gw, be = make_gw(auto_cfg(make_cfg, f"c-{cond}", autonomy={"check_interval_s": 30}), clock=clk)
    await gw.start()
    try:
        start(gw, hours=2)
        be.ready = (False, "held back so the queue stays queued")       # nothing goes out in this test
        m = gw.messages.create("4X1ABC", "still queued", origin="web")
        assert gw.autonomy.check() is None
        a = gw.cfg.autonomy
        if cond == "expired":
            clk.step(2 * 3600 + 1)
        elif cond == "radio_down":
            be.state = "reconnecting"
            assert gw.autonomy.check() is None
            clk.step(a.radio_down_s + 1)
        elif cond == "tx_stuck":
            gw.scheduler.stuck = {"ref": "x", "kind": "text", "since": 0}
        elif cond == "tx_failures":
            for _ in range(a.max_consecutive_tx_failures):
                gw.autonomy._on_tx(TxFrame("text", "GW1TST", "4X1ABC", text="x"),
                                   TxResult(False, 0, 0, 0.0, "failed"), 0.1)
        elif cond == "radio_changed":
            monkeypatch.setattr(be, "identity", lambda: Identity("fake", False, model="test double", serial="B2"))
        elif cond == "device_lock_lost":
            gw._claim_reported = True
        elif cond == "temperature":
            gw.last_metrics = {"temp_c": a.max_temp_c + 1}
        elif cond == "disk":
            gw.last_metrics = {"disk": {"free_mb": a.min_free_disk_mb - 1}}
        elif cond == "clock_jump":
            clk.wall += a.max_clock_jump_s + 60
        elif cond == "internal_error":
            monkeypatch.setattr(gw.autonomy, "_identity", lambda: 1 / 0)
        elif cond == "disarmed":
            gw.disarm_tx("admin")
        elif cond == "inhibited":
            gw.set_inhibit(True, "op")
        elif cond == "stopped":
            gw.autonomy.stop("stopped", by="op")
        if gw.autonomy.session is not None:
            assert gw.autonomy.check() == cond
        assert gw.autonomy.session is None
        assert gw.gate.autonomous is False and gw.gate.armed is False
        assert gw.scheduler.check().allowed is False
        row = _ended(gw)
        assert row["end_reason"] == cond and row["ended_at"] is not None
        assert gw.messages.get(m["id"])["held"] == 1                         # held, not dropped, not sent later
        assert gw.messages.get(m["id"])["state"] == "QUEUED"
        assert row["held"] >= 1
    finally:
        gw.scheduler.stuck = None
        await gw.stop()


async def test_gate_enforces_the_end_time_by_itself(make_cfg):
    clk = Clock()
    g = TxGate(False, True, 600, 100, clock=lambda: clk.mono, enforce_arming=True)
    assert g.start_autonomous(60, "a").allowed
    assert g.check().allowed and g.autonomous_remaining_s() == 60
    clk.step(60)
    assert g.autonomous is False and g.check().reason == "not_armed"


async def test_radio_stop_sms_inhibits_only_from_listed_callsigns(make_cfg):
    gw, be = make_gw(auto_cfg(make_cfg, "r", autonomy={"stop_callsigns": ["4X1ABC"]}))
    await gw.start()
    try:
        start(gw)
        for src, text in (("4X5DEF", "STOP"), ("4X1ABC", "STOP please"), ("4X1ABC", "go")):
            await be.deliver(text_rx_frame(src, text))
        await asyncio.sleep(0.1)
        assert gw.autonomy.session is not None and gw.gate.inhibited is False
        await be.deliver(text_rx_frame("4X1ABC", " stop "))
        await wait_for(lambda: gw.gate.inhibited, what="radio STOP")
        assert gw.autonomy.session is None and _ended(gw)["end_reason"] == "inhibited"
        assert gw.db.kv_get("tx.inhibited") is True                         # persisted: survives a restart
        await be.deliver(text_rx_frame("4X1ABC", "עצור"))                      # a radio message never resumes
        assert gw.gate.inhibited is True
        assert gw.autonomy.counters["radio_stops"] == 2
    finally:
        await gw.stop()


async def test_a_slow_shutdown_is_not_recorded_as_a_disarm(make_cfg, monkeypatch):
    """The watcher ticks while the service is still stopping: the session is already closed as gateway_stopping."""
    cfg = auto_cfg(make_cfg, "slow", autonomy={"check_interval_s": 0.01})
    gw, _ = make_gw(cfg)
    await gw.start()
    start(gw)
    sid, closed, told = gw.autonomy.session["id"], [], gw.gate.on_close
    gw.gate.on_close = lambda why: (closed.append((why, gw.autonomy.session is not None)), told(why))
    real_check, real_stop, ticks = gw.autonomy.check, gw.lease.stop, []
    monkeypatch.setattr(gw.autonomy, "check", lambda: (ticks.append(1), real_check())[1])

    async def slow_stop():
        n = len(ticks)
        while len(ticks) < n + 2:                        # until the watcher has looked, however long that takes
            await asyncio.sleep(0)
        await real_stop()
    monkeypatch.setattr(gw.lease, "stop", slow_stop)
    await gw.stop()
    assert closed[0] == ("gateway_stopping", True)       # the disarm comes first, with the session still open
    assert "autonomy_ended" not in [why for why, _ in closed]
    gw2, _ = make_gw(cfg)
    row = gw2.db.one("SELECT end_reason FROM autonomy_sessions WHERE id=?", (sid,))
    assert row["end_reason"] == "gateway_stopping"
    gw2.db.close()


async def test_an_operators_disarm_is_recorded_as_disarmed(make_cfg):
    gw, _ = make_gw(auto_cfg(make_cfg, "op"))
    await gw.start()
    try:
        start(gw)
        sid = gw.autonomy.session["id"]
        gw.disarm_tx("admin")
        row = gw.db.one("SELECT end_reason, ended_by FROM autonomy_sessions WHERE id=?", (sid,))
        assert (row["end_reason"], row["ended_by"]) == ("disarmed", "admin")
    finally:
        await gw.stop()


async def test_restart_ends_an_open_session_and_never_resumes(make_cfg):
    cfg = auto_cfg(make_cfg, "rs")
    gw, _ = make_gw(cfg)
    await gw.start()
    start(gw, hours=5)
    sid = gw.autonomy.session["id"]
    await gw.stop()                                  # a clean stop ends it too
    assert gw.db.closed
    gw2, _ = make_gw(cfg)
    row = gw2.db.one("SELECT end_reason FROM autonomy_sessions WHERE id=?", (sid,))
    assert row["end_reason"] == "gateway_stopping"
    gw2.db.execute("UPDATE autonomy_sessions SET ended_at=NULL, end_reason=NULL WHERE id=?", (sid,))   # a crash
    await gw2.start()
    try:
        assert gw2.recovery["autonomy_sessions_ended"] == 1
        assert gw2.autonomy.session is None and gw2.gate.autonomous is False
        assert gw2.db.one("SELECT end_reason FROM autonomy_sessions WHERE id=?", (sid,))["end_reason"] == "restart"
    finally:
        await gw2.stop()


# ---- limits: held, never dropped ------------------------------------------------------------------------------------
async def test_session_airtime_limit_holds_traffic(make_cfg):
    gw, be = make_gw(auto_cfg(make_cfg, "l", autonomy={"max_airtime_s_per_session": 1}))
    await gw.start()
    try:
        start(gw)
        gw.autonomy.session["airtime_s"] = 0.95
        m = gw.messages.create("4X1ABC", "over the session's airtime", origin="web")
        await wait_for(lambda: gw.messages.get(m["id"])["error"] == "waiting: session_airtime", what="held")
        assert gw.messages.get(m["id"])["state"] == "QUEUED" and be.transmissions == []
        assert gw.autonomy.session is not None                               # a limit is not an end condition
    finally:
        await gw.stop()


def test_voice_limits_during_a_session(make_cfg, monkeypatch):
    gw, _ = make_gw(auto_cfg(make_cfg, "v", autonomy={"max_voice_per_hour": 2},
                             telegram={"enabled": True, "mode": "mock", "admin_users": [ADMIN],
                                       "allowed_users": [USER]}))
    try:
        gw.autonomy.session = {"airtime_s": 0.0, "voice": 0, "tx": 0, "tx_failed": 0}
        rows = {"w": {"origin": "web"}, "ta": {"origin": "telegram", "tg_chat_id": ADMIN},
                "tu": {"origin": "telegram", "tg_chat_id": USER}}
        monkeypatch.setattr(gw.voice, "get", lambda ref: rows.get(ref))
        f = lambda ref: TxFrame("voice", "GW1TST", "4X1ABC", ref=ref, airtime_s=5)   # noqa: E731
        assert gw.autonomy.frame_check(f("tu")).reason == "session_voice_admin_only"
        assert gw.autonomy.frame_check(f("ta")).allowed and gw.autonomy.frame_check(f("w")).allowed
        for _ in range(2):
            gw.autonomy._on_tx(f("w"), TxResult(True, 0, 0, 5.0), 5.0)
        assert gw.autonomy.frame_check(f("w")).reason == "session_voice_limit"
        text = TxFrame("text", "GW1TST", "4X1ABC", text="x", airtime_s=0.5)
        assert gw.autonomy.frame_check(text).allowed
    finally:
        gw.autonomy.session = None
        gw.db.close()


# ---- heartbeat and Telegram --------------------------------------------------------------------------------------------
def tg(**extra):
    return {"enabled": True, "mode": "mock", "allowed_users": [USER], "admin_users": [ADMIN],
            "routes": [{"chat_id": 5001, "station": "4X1ABC"}]} | extra


async def test_heartbeat_reaches_the_admins(make_cfg):
    from m17link_vgw.telegram.transport import MockTransport
    clk = Clock()
    api = MockTransport()
    gw, _ = make_gw(auto_cfg(make_cfg, "h", autonomy={"report_every_min": 1, "check_interval_s": 30},
                             telegram=tg()), telegram_transport=api, clock=clk)
    await gw.start()
    try:
        start(gw)
        clk.step(30)
        gw.autonomy.check()
        assert gw.autonomy.counters["heartbeats"] == 0
        clk.step(31)
        gw.autonomy.check()
        assert gw.autonomy.counters["heartbeats"] == 1
        texts = [r["text"] for r in gw.db.all("SELECT body AS text FROM tg_outbox WHERE chat_id=?", (ADMIN,))]
        assert any("הסשן האוטונומי התחיל" in t for t in texts)
        beats = [t for t in texts if HEARTBEAT_PREFIX in t]           # the text the endurance harness counts
        assert len(beats) == 1 and "[סימולציה]" in beats[0]
        assert not any(HEARTBEAT_PREFIX in t for t in ("הסשן האוטונומי התחיל", "סשן אוטונומי פעיל [סימולציה]: נותרו 1.0 שעות"))
    finally:
        await gw.stop()


def test_the_endurance_run_counts_only_real_heartbeats():
    import importlib.util
    spec = importlib.util.spec_from_file_location("run_vehicle12h", Path(__file__).parents[1] / "endurance" / "run_vehicle12h.py")
    mod = importlib.util.module_from_spec(spec)
    sys.path.insert(0, str(Path(spec.origin).parent))
    try:
        spec.loader.exec_module(mod)
    finally:
        sys.path.pop(0)
    sessions = [{"id": "long", "started_at": 100.0, "ended_at": 400.0}, {"id": "short", "started_at": 500.0, "ended_at": 530.0}]
    row = lambda chat, text, at: {"chat_id": chat, "body": f"🛰 {text}", "created_at": at}
    others = [row(1, "השער הופעל מחדש בזמן סשן אוטונומי: הסשן הסתיים והשידור לא דרוך.", 200.0),
              row(1, "Gateway restarted during an autonomous session: session ended, TX disarmed.", 200.0),
              row(1, "הסשן האוטונומי התחיל", 100.0)]
    beat = f"{HEARTBEAT_PREFIX} 1.0 שעות"
    judge = lambda rows: mod.judge_heartbeats(rows, sessions, [1, 2], 60.0)
    none = judge(others)
    assert none["ok"] is False and none["heartbeats"] == 0 and len(none["missing"]) == 2
    one_chat = judge(others + [row(1, beat, 161.0)])
    assert one_chat["ok"] is False and one_chat["missing"] == ["session long chat 2"]
    good = [row(1, beat, 161.0), row(2, beat, 161.0)]
    assert judge(others + good)["ok"] is True and judge(others + good)["heartbeats"] == 2
    assert judge(good + [row(1, beat, 450.0)])["ok"] is False                       # outside every session
    assert mod.judge_heartbeats(others, sessions[1:], [1, 2], 60.0)["ok"] is None   # nothing lived long enough


async def test_telegram_two_step_start_and_inhibit_for_any_user(make_cfg):
    from test_telegram_service import flush_all, pump, replies

    from m17link_vgw.telegram.transport import MockTransport
    api = MockTransport()
    gw, be = make_gw(auto_cfg(make_cfg, "tg", telegram=tg()), telegram_transport=api)
    gw.api = api
    await gw.start()
    try:
        api.user_says(USER, "/autonomy start 2")                       # not an admin: usage only
        api.user_says(ADMIN, "/autonomy confirm 123456 GW1TST")        # no pending request
        api.user_says(ADMIN, "/autonomy start 2")
        await pump(gw)
        await flush_all(gw)
        assert gw.autonomy.session is None
        terms = replies(gw, ADMIN)[-1]
        assert "תנאי הסשן" in terms and "/autonomy confirm" in terms
        code = terms.split("/autonomy confirm ")[1].split()[0]
        api.user_says(ADMIN, f"/autonomy confirm {code} GW1XXX")       # wrong callsign: consumed, refused
        await pump(gw)
        assert gw.autonomy.session is None
        api.user_says(ADMIN, "/autonomy start 2")
        await pump(gw)
        await flush_all(gw)
        code = replies(gw, ADMIN)[-1].split("/autonomy confirm ")[1].split()[0]
        api.user_says(ADMIN, f"/autonomy confirm {code} gw1tst")
        await pump(gw)
        assert gw.autonomy.session is not None and gw.autonomy.session["source"] == "telegram"
        api.user_says(USER, "/autonomy status")
        api.user_says(USER, "/inhibit")                                 # any allowed user may stop
        api.user_says(USER, "/uninhibit")                               # ...but not resume
        await pump(gw)
        await flush_all(gw)
        assert gw.gate.inhibited is True and gw.autonomy.session is None
        assert _ended(gw)["end_reason"] == "inhibited"
        assert any("סשן אוטונומי פעיל" in r for r in replies(gw, USER))
        api.user_says(ADMIN, "/uninhibit")
        await pump(gw)
        assert gw.gate.inhibited is False and gw.gate.autonomous is False   # cleared, still disarmed
    finally:
        await gw.stop()
