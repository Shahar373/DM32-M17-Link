import asyncio, json, os, time
import pytest
from m17link_si.pathb_helpers import REL, bring_up, field_send, until
from test_g5 import up_rel

LABEL = os.environ.get("DIAG_LABEL", "A")
RADIO = json.loads(os.environ.get("DIAG_RADIO", "{}"))
OUT = os.environ["DIAG_OUT"]


async def test_diag(tmp_path, need_fw):
    r, op = await up_rel(tmp_path, radio=RADIO)
    ev = []
    t0 = time.monotonic()
    T = lambda: round(time.monotonic() - t0, 2)
    be, gw = r.be, r.gw
    rel = gw.reliable
    sched = gw.scheduler
    orig_check = sched.check
    def chk(channel=False):
        d = orig_check(channel=channel)
        if channel:
            cs = be.channel_state()
            ev.append((T(), "check", d.allowed, d.reason, None if cs.age_s is None else round(cs.age_s, 2)))
        return d
    sched.check = chk
    orig_send = rel.responder._send
    async def snd(key, result):
        ev.append((T(), "ack_task_start", key[1], result))
        try:
            return await orig_send(key, result)
        finally:
            ev.append((T(), "ack_task_end", key[1], dict(rel.responder.counters)))
    rel.responder._send = snd
    toks = []
    stop = False
    async def sampler():
        last = None
        while not stop:
            cs = be.channel_state()
            cur = (be.capabilities().reliable_owner, be.adapter.info.host_role, be.role_counters["declared"], be.role_counters["withdrawn"])
            if cur != last:
                ev.append((T(), "role", cur, be._role_why))
                last = cur
            await asyncio.sleep(0.1)
    st = asyncio.create_task(sampler())
    try:
        for i in range(7):
            ev.append((T(), "field_send", i))
            toks.append(field_send(r, f"diag {i}"))
            await asyncio.sleep(12)
        await asyncio.sleep(5)
        res = [[x for x in r.field.sent() if x["local"] == t][0] for t in toks]
        ev.append((T(), "result", [(x["state"], x["tries"]) for x in res]))
        ev.append((T(), "gw_in", [m["text"] for m in gw.messages.list(direction="in")]))
        ev.append((T(), "responder", dict(rel.responder.counters)))
        ev.append((T(), "line", be.line.to_dict() if hasattr(be.line, "to_dict") else None))
    finally:
        stop = True
        await st
        json.dump({"label": LABEL, "events": ev}, open(OUT, "w"), default=str, indent=0)
        op.stop()
        await r.stop()
