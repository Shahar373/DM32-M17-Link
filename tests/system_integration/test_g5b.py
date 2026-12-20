"""ROUND 5: G-5b, the 10-second status poll against the 2-second channel-freshness limit. HOST / SIMULATION; the Gateway is NOT modified.
Observation only: `RadioScheduler.check` is wrapped by a pass-through logger (same arguments, same answer) and the owner/role are sampled.
The strict reproduction `test_g5.py::test_handheld_texts_at_a_normal_pace...` is kept as it was. The one-second status poll is a
WORKAROUND measurement, never evidence that the default configuration is fixed (default = radio.dm32.idle_status_interval_s 10 s)."""
import asyncio
import json
import os
import time

import pytest

from m17link_si.pathb_helpers import REL, bring_up, field_send, until
from m17link_si.world import FW_CALL
from test_g5 import acks_on_air


class Probe:
    """Passive observers on a PathB rig."""

    def __init__(self, r):
        self.r, self.checks, self.owner_log, self._last = r, [], [], None
        sch = r.gw.scheduler
        orig = sch.check

        def logged(channel=False):
            d = orig(channel)
            self.checks.append((time.monotonic(), bool(channel), bool(d.allowed), d.reason or ""))
            return d
        sch.check = logged
        self.task = asyncio.get_running_loop().create_task(self._own())

    async def _own(self):
        while True:
            cur = (self.r.be.capabilities().reliable_owner, self.r.port.host_role(), (getattr(self.r.be, "_role_why", "") or "")[:70])
            if cur != self._last:
                self.owner_log.append((time.monotonic(), cur))
                self._last = cur
            await asyncio.sleep(0.1)

    def stop(self):
        self.task.cancel()

    def status_age(self):
        a = self.r.be.adapter
        return time.time() - a.state.last_status_at if a.state.last_status_at else None


async def rig(tmp, idle):
    kw = {"messaging": REL}
    if idle is not None:
        kw["radio"] = {"dm32": {"idle_status_interval_s": idle}}
    r, op = await bring_up(tmp, **kw)
    assert await until(lambda: r.be.capabilities().reliable_owner == "gateway", 25, 0.1), r.be.capabilities().reliable_reason
    return r, op, Probe(r)


async def test_poll_and_freshness_limit_interact_as_arithmetic_default_config(tmp_path, need_fw, matrix):
    """Characterisation (passes): with the shipped 10 s idle poll the channel report is usable for an acknowledgement (age <= 2.0 s) during
    about 20 % of the time; the verdict function is the Gateway's own (`channel_verdict`, limit CHANNEL_MAX_AGE_S)."""
    from m17link_vgw.radio.base import CHANNEL_MAX_AGE_S, channel_verdict
    r, op, p = await rig(tmp_path, None)
    try:
        assert CHANNEL_MAX_AGE_S == 2.0 and r.be.line.cfg.idle_interval_s == 10.0
        rows = []
        t_end = time.monotonic() + 32
        while time.monotonic() < t_end:                      # no handheld traffic: only the idle poll refreshes the report
            cs = r.be.channel_state()
            clear, code, _ = channel_verdict(cs)
            rows.append((cs.age_s, clear, code))
            await asyncio.sleep(0.1)
        assert all(clear == (age is not None and age <= 2.0) for age, clear, _ in rows)            # the verdict IS the 2 s limit
        frac = sum(1 for _, c, _ in rows if c) / len(rows)
        stale = sum(1 for _, _, code in rows if code == "channel_stale") / len(rows)
        assert 0.10 <= frac <= 0.35, frac                                                         # ~2 s of every ~10 s
        matrix("G5b", "10 s poll x 2 s freshness (default config, idle)", f"acknowledgement-capable {frac:.0%} of the time, channel_stale {stale:.0%} (no traffic)", "CHARACTERISATION (OPEN G-5b)", [("Gateway", "REAL"), ("firmware port", "FW-HOST")])
    finally:
        p.stop(); op.stop(); await r.stop()


async def _one_text_at_phase(tmp, idle, phase_s):
    """Send one handheld text `phase_s` after the radio's last status report; measure everything for 25 s."""
    r, op, p = await rig(tmp, idle)
    try:
        a = r.be.adapter
        t0 = a.state.last_status_at
        await until(lambda: a.state.last_status_at != t0, 30, 0.02)               # a fresh report just arrived: phase 0
        await asyncio.sleep(max(0.0, phase_s))
        age_at_send = p.status_age()
        n_checks = len(p.checks)
        before_in = len(r.gw.messages.list(direction="in"))
        tok = field_send(r, f"phase {phase_s}")
        await asyncio.sleep(25)
        mine = [c for c in p.checks[n_checks:] if c[1]]
        st = [x for x in r.field.sent() if x["local"] == tok][0]
        resp = r.gw.reliable.responder.counters
        return {"idle_s": idle or 10.0, "phase_s": phase_s, "age_at_send_s": round(age_at_send, 2),
                "incoming": len(r.gw.messages.list(direction="in")) - before_in,
                "presented": len({m["text"] for m in r.gw.messages.list(direction="in")}),
                "acks_requested": resp["scheduled"], "acks_deferred_checks": sum(1 for c in mine if not c[2]),
                "acks_refused_final": resp["refused"], "acks_gave_up": resp["gave_up"],
                "refusal_reasons": sorted({c[3] for c in mine if not c[2]}),
                "acks_transmitted": len(acks_on_air(r, "to_field")), "acks_sent_counter": resp["sent"],
                "handheld_state": st["state"], "handheld_tries": st["tries"],
                "owner_transitions": [(round(t - p.owner_log[0][0], 1), o) for t, o in p.owner_log][:12],
                "duplicate_presentations": len(r.gw.messages.list(direction="in")) - len({m["text"] for m in r.gw.messages.list(direction="in")})}
    finally:
        p.stop(); op.stop(); await r.stop()


@pytest.mark.parametrize("phase", [0.3, 4.0, 8.0])
async def test_one_handheld_text_by_phase_of_the_poll_default_config(tmp_path, need_fw, matrix, phase):
    """Same text, three phases of the 10 s poll. MEASUREMENT with safety asserts (presented once, a receipt is never faked). Finding of this test:
    the receipt is lost by the ROLE WITHDRAWAL while the radio reports 'a call is being received: no host TX' (owner log), not by the 2 s
    channel-freshness refusal (refusal_reasons stay empty). The acceptance for the default configuration is the strict xfail in test_g5.py."""
    m = await _one_text_at_phase(tmp_path, None, phase)
    assert m["incoming"] == 1 and m["duplicate_presentations"] == 0 and m["acks_transmitted"] <= m["handheld_tries"]
    out = os.environ.get("SI_G5B_OUT")
    if out:
        with open(out, "a", encoding="utf-8") as f:
            f.write(json.dumps(m, ensure_ascii=False) + "\n")
    ok = m["handheld_state"] == "DELIVERED" and m["handheld_tries"] == 1
    matrix("G5b", f"one text, {phase} s after the last status (default 10 s poll)", json.dumps({k: m[k] for k in ("age_at_send_s", "acks_requested", "acks_deferred_checks", "acks_refused_final", "refusal_reasons", "acks_transmitted", "handheld_state", "handheld_tries")}, ensure_ascii=False), "PASS" if ok else "FAIL", [("Gateway", "REAL"), ("firmware port", "FW-HOST")])
    assert ok, m          # G-5b fixed at Gateway 46f4cc5: delivered at the first try at every phase of the default 10 s poll


@pytest.mark.parametrize("idle", [None, 1.0])
async def test_ten_texts_every_12_s_measured_default_and_one_second_workaround(tmp_path, need_fw, matrix, idle):
    """Ten texts at a normal pace. idle=None is the SHIPPED default and the number that counts; idle=1.0 is a workaround measurement only."""
    r, op, p = await rig(tmp_path, idle)
    try:
        toks, last = [], {}
        for i in range(10):
            toks.append(field_send(r, f"measure {i}"))
            for _ in range(60):                                  # 12 s, sampling: the handheld's sent table keeps only the last 8 entries
                await asyncio.sleep(0.2)
                for x in r.field.sent():
                    last[x["local"]] = dict(x)
        for _ in range(40):
            await asyncio.sleep(0.2)
            for x in r.field.sent():
                last[x["local"]] = dict(x)
        st = [last[t] for t in toks]
        inbox = [m["text"] for m in r.gw.messages.list(direction="in")]
        resp = r.gw.reliable.responder.counters
        reasons = {}
        for c in p.checks:
            if c[1] and not c[2]:
                reasons[c[3]] = reasons.get(c[3], 0) + 1
        m = {"idle_s": idle or 10.0, "workaround": idle is not None, "texts": 10, "incoming": len(inbox), "presented_unique": len(set(inbox)),
             "duplicate_presentations": len(inbox) - len(set(inbox)), "acks_requested": resp["scheduled"], "acks_coalesced": resp["coalesced"],
             "acks_deferred_checks": sum(1 for c in p.checks if c[1] and not c[2]), "acks_refused_final": resp["refused"], "acks_gave_up": resp["gave_up"],
             "refusal_reasons": reasons, "acks_transmitted": len(acks_on_air(r, "to_field")), "acks_sent_counter": resp["sent"],
             "handheld_delivered": sum(1 for x in st if x["state"] == "DELIVERED"), "handheld_unknown": sum(1 for x in st if x["state"] == "UNKNOWN"),
             "handheld_first_try_delivered": sum(1 for x in st if x["state"] == "DELIVERED" and x["tries"] == 1),
             "owner_transitions": len(p.owner_log) - 1, "withdraw_reasons": sorted({o[2] for _, o in p.owner_log if o[0] == "none" and o[2]}), "owner_log": [(round(t - p.owner_log[0][0], 1), o) for t, o in p.owner_log][:20]}
        out = os.environ.get("SI_G5B_OUT")
        if out:
            with open(out, "a", encoding="utf-8") as f:
                f.write(json.dumps(m, ensure_ascii=False) + "\n")
        assert m["incoming"] == len(inbox) and m["duplicate_presentations"] == 0
        matrix("G5b", f"10 texts / 12 s ({'1 s poll WORKAROUND' if idle else 'DEFAULT 10 s poll'})", f"delivered {m['handheld_delivered']}/10, unknown {m['handheld_unknown']}, acks requested {m['acks_requested']}, transmitted {m['acks_transmitted']}, refusals {sum(reasons.values())} {reasons}, owner transitions {m['owner_transitions']}, duplicates {m['duplicate_presentations']}", "PASS" if m["handheld_delivered"] == 10 else "OPEN G-5b (measured)", [("Gateway", "REAL"), ("firmware port", "FW-HOST")])
    finally:
        p.stop(); op.stop(); await r.stop()
