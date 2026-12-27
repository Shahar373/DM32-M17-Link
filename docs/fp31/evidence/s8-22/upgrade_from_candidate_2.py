# SPDX-License-Identifier: MIT
"""S8-22: a database that candidate 2 itself wrote, opened by the current gateway. SIMULATION, HOST.

    python docs/fp31/evidence/s8-22/upgrade_from_candidate_2.py <worktree of candidate 2>

Expected: the same points, byte for byte, after the first start, after a retention run that would remove them by age, after all 16
combinations and after a restart; candidate 2 can open the database again (a rollback)."""
import itertools
import json
import os
import sqlite3
import subprocess
import sys
import tempfile
import time

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.abspath(os.path.join(HERE, *[".."] * 4))
sys.path.insert(0, os.path.join(REPO, "tools", "fp31"))
import location_run as L  # noqa: E402


def under(tree):
    os.environ["PYTHONPATH"] = os.pathsep.join(os.path.join(tree, *p) for p in (("host", "sdk", "python"), ("gateway", "vgw"), ("sdr",), ("hddata",)))


def main(c2):
    gw = L.Gateway(tempfile.mkdtemp(prefix="fp31-upgrade-"))
    out, ok = {"label": "SIMULATION, HOST", "candidate_2": subprocess.check_output(["git", "-C", c2, "rev-parse", "HEAD"], text=True).strip(),
               "now": subprocess.check_output(["git", "-C", REPO, "rev-parse", "HEAD"], text=True).strip()}, True

    def check(what, value):
        nonlocal ok
        out[what] = value
        ok &= bool(value)
    under(c2)
    gw.start()
    check("candidate_2_has_no_switches", gw.ask("GET", "/api/v1/settings/location")[0] == 404)
    end = time.monotonic() + 40
    while len(gw.rows()) < 12 and time.monotonic() < end:
        time.sleep(0.5)
    gw.stop()
    with sqlite3.connect(f"{gw.data}/gateway.sqlite3") as con:                       # older than any retention
        con.execute("UPDATE positions SET rx_time = rx_time - 34560000, fix_time = fix_time - 34560000")
    con.close()
    old = gw.rows()
    out["points_of_candidate_2"] = len(old)
    under(REPO)
    gw.start()
    st = gw.json("/api/v1/settings/location")
    check("only_display_is_on_and_it_is_said", st["local_display"] and not st["store_history"] and not st["export_coordinates"] and st["notice"] and st["kept_points"] == len(old))
    check("same_after_start", gw.rows() == old)
    for combo in itertools.product((True, False), repeat=4):
        for k, v in zip(L.USES, combo):
            assert gw.ask("POST", "/api/v1/settings/location", {"switch": k, "value": v, "confirm": True})[0] == 200
        ids = {r[0] for r in old}
        if [r for r in gw.rows() if r[0] in ids] != old:
            check("same_in_every_combination", False)
    check("same_after_all_combinations", gw.rows()[:len(old)] == old)
    gw.stop()
    r = subprocess.run([sys.executable, "-c", "import sys\nfrom m17link_vgw.config import Config\nfrom m17link_vgw.core.gateway import Gateway\n"
                        "c = Config.model_validate({'gateway': {'data_dir': sys.argv[1]}, 'radio': {'backend': 'simulator'}})\n"
                        "g = Gateway(c); g.retention(); g.db.close()", gw.data], capture_output=True, text=True)
    check("retention_ran", r.returncode == 0)
    if r.returncode:
        print(r.stderr[-2000:], file=sys.stderr)
    check("same_after_retention", r.returncode == 0 and gw.rows()[:len(old)] == old)
    gw.start()
    check("same_after_restart", gw.rows()[:len(old)] == old)
    gw.stop()
    under(c2)
    gw.start()
    check("candidate_2_opens_it_again", len(gw.json("/api/v1/tracks/" + old[0][1] + "?limit=50000")) >= sum(r[1] == old[0][1] for r in old))
    gw.stop()
    print(json.dumps({**out, "ok": ok}, indent=1))
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main(os.path.abspath(sys.argv[1])))
