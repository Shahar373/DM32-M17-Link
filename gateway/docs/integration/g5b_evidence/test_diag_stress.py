import asyncio, json, os, random, time
from m17link_si.pathb_helpers import field_send, until
from test_g5 import up_rel

RADIO = json.loads(os.environ.get("DIAG_RADIO", "{}"))
OUT = os.environ["DIAG_OUT"]
N = int(os.environ.get("DIAG_N", "24"))
GAP = float(os.environ.get("DIAG_GAP", "4.0"))


async def test_stress(tmp_path, need_fw):
    r, op = await up_rel(tmp_path, radio=RADIO)
    be, gw = r.be, r.gw
    rng = random.Random(7)
    toks = []
    seen = {}
    stop = False
    async def sampler():
        while not stop:
            for x in r.field.sent():
                seen[x['local']] = (x['state'], x['tries'])
            await asyncio.sleep(0.5)
    st = asyncio.create_task(sampler())
    t0 = time.monotonic()
    try:
        for i in range(N):
            toks.append(field_send(r, f"st {i}"))
            await asyncio.sleep(GAP + rng.uniform(0, 1.3))     # phase drifts against every 0.5 s / 1 s / 10 s timer
        await asyncio.sleep(12)
        stop = True
        await st
        res = [{'state': seen[t][0], 'tries': seen[t][1]} for t in toks]
        texts = [m["text"] for m in gw.messages.list(direction="in")]
        out = {"n": N, "delivered": sum(1 for x in res if x["state"] == "DELIVERED"),
               "unknown": sum(1 for x in res if x["state"] == "UNKNOWN"),
               "first_try": sum(1 for x in res if x["state"] == "DELIVERED" and x["tries"] == 1),
               "tries": [x["tries"] for x in res], "presented": len(texts), "unique": len(set(texts)),
               "dup_presentations": len(texts) - len(set(texts)), "role": dict(be.role_counters),
               "responder": gw.reliable.responder.info(), "elapsed": round(time.monotonic() - t0, 1)}
        json.dump(out, open(OUT, "w"), default=str, indent=1)
    finally:
        op.stop()
        await r.stop()
