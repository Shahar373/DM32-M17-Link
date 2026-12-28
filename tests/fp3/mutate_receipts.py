# SPDX-License-Identifier: MIT
"""Do the tests of test_role_radio.py and test_stream_end.py notice? SIMULATION. Each line takes one rule out of a copy of the prepared tree, builds the whole radio
and runs the test of that rule, which has to fail. By hand, about 15 s a line:

    M17LINK_FW_TREE=<tree> python tests/fp3/mutate_receipts.py
    RADIO_PROFILE=m17link-fp3-full ...      in that image: the four of a computer's stream, the only ones about code it has"""
import os
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
TREE = Path(os.environ.get("M17LINK_FW_TREE", ROOT / "firmware/_work/pr")).resolve()
MSGR, APPS, GLUE = "m17link_apps/m17l_msgr.c", "m17link_apps/m17l_apps.c", "m17link_apps/m17l_rf_glue.c"
PORT, SM, UI = "core/m17link/m17link_port.c", "core/radio/radio_sm.c", "core/m17link/m17link_role_ui.h"
LIVE, RF, TNC = "core/m17hd/m17hd_live.inc", "core/m17link/m17link_rf.c", "core/m17link/m17_tnc.c"
M17 = "core/radio/radio_m17.c"
ROLE, DEVROLE = "core/m17link/m17link_autorole.c", "core/m17link/m17link_role.c"
STREAM = ("a_complete_stream", "radio_refuses_after", "modem_that_stalls")
CASES = [
    ("no receipt while the key is held", SM, "if (!sending && (sm->ptt || sm->air_tx", "if (0 && (sm->ptt || sm->air_tx", "after_the_time_out"),
    ("a held PTT does not use up its tries", MSGR, "    if (deferrable(why)) {                  /*", "    if (0) {                  /*", "waits_for_the_operators_key and 4-1"),
    ("dropped when late", MSGR, "(uint32_t)(t - a->heard_ms) >= M17L_REL_ACK_HAND_MS", "0", "never_comes_later and late"),
    ("the radio owns them after a PTT", PORT, "if (p->ops.role_hold != NULL && p->ops.role_hold(p->ops.ctx)) return false;", "", "the_radio_answers_and_the_computer_cannot"),
    ("the computer is refused after a PTT", ROLE, "bool m17l_ar_hold(const m17l_autorole_t *a) { return a->hold; }",
     "bool m17l_ar_hold(const m17l_autorole_t *a) { (void)a; return false; }", "the_radio_answers_and_the_computer_cannot"),
    ("a new attach gives them back", ROLE, "    a->hold = false;\n    a->nonce", "    a->nonce", "a_new_attach_gives"),
    ("what is queued ends with the hand-over", MSGR, "        m->ackq[i].dst = 0;\n    }\n    m->ack_tok = 0;\n    return tok;", "    }\n    m->ack_tok = 0;\n    return tok;",
     "takes_over_ends and queued"),
    ("... and what the radio core has", GLUE, "		radio_m17_hd_tx_cancel(slot.serial);\n}\n#endif\n#endif", "		;\n}\n#endif\n#endif", "takes_over_ends and core"),
    ("... but not what is on the air", GLUE, " && !radio_m17_hd_tx_started(slot.serial))", ")", "takes_over_ends and air"),
    ("a silent computer loses them", PORT, "(uint32_t)(p->ops.now_ms(p->ops.ctx) - p->own_ms) <= M17L_OWNER_MS", "1", "computer_is_gone and cable"),
    ("TX inhibit ends a waiting receipt", MSGR, "    m->rel.ack_dropped++;                   /* TX inhibit, a receive-only channel ... : never later, in a call of the operator's */\n    a->dst = 0;",
     "    a->due_ms = t + M17L_REL_DEFER_MS;", "never_comes_later and inhibit"),
    ("a PTT takes back the computer's packet (three places do)", ROLE, "            a->hold = true;\n            m17l_port_disarm(port);", "            a->hold = true;",
     "does_not_come_back", (SM, "m17_msg_finish(sm, sm->m17_msg.request->hd != 0 ? RADIO_M17_MSG_TX_PTT : RADIO_M17_MSG_TX_GUARD);", ";"),
     (SM, "if (!sending && (sm->ptt || sm->air_tx", "if (0 && (sm->ptt || sm->air_tx"), (DEVROLE, "    m17l_port_disarm(port);", "    ;")),
    ("DATA ONLY: dropped when late", APPS, "(uint32_t)(now - d->ack_ms) >= M17L_REL_ACK_HAND_MS", "0", "data_only and queue and late"),
    ("DATA ONLY: ends with the hand-over", APPS, "    a->dataonly.ack_len = 0;\n    if (tok == 0u)", "    if (tok == 0u)", "data_only and queue and computer"),
    ("a program that never attached keeps both", ROLE, "    settle(a, r, port, env);\n}\n\nbool m17l_ar_policy", "    if (pressed != 0) a->hold = true;\n    settle(a, r, port, env);\n}\n\nbool m17l_ar_policy",
     "owns_the_receipts and False"),
    ("a starved HD LIVE call counts as a break-in", LIVE, "			if (starved)\n				m17hd_raw_starved();", "			(void)starved;", "break_in and HD"),
    ("... also at the time limit", LIVE, "now - v.heard >= V_TURN_MS)", "0)", "starved_at_its"),
    ("... but only if it starved", LIVE, "v.phase == V_RUNNING && v.end_state == 0 &&", "1 ||", "did_not_starve"),
    ("... at once", RF, "	live_starved++;\n	m17l_port_disarm(&port);", "	live_starved++;", "break_in and HD and False"),
    ("a starved M17 stream too", TNC, "if (t->hal.role_hold) m17_tnc_disarm(t);", "", "break_in and M17 and False"),
    ("and it ends the attach", ROLE, "|| env->ptt || starved) {", "|| env->ptt) { (void)starved;", "break_in and True"),
    ("an attach drops an older permission", ROLE, "    m17l_port_disarm(port);              /* a permission given before", "    ;              /* a permission given before", "older_permission"),
    ("a complete stream: the good end is kept", M17, "	return hs_good;", "	return hs_eos && !hs_cancel && hs_count() == 0;", "a_complete_stream"),
    ("... before the stream stops being busy", SM, "			radio_m17_host_stream_finish(keyed && !failed && sm->m17_msg.reason == 0);\n#endif\n		o->tx_clear();",
     "			;\n#endif\n		o->tx_clear();\n		radio_m17_host_stream_finish(keyed && !failed);", "a_complete_stream"),
    ("... and a new one clears it", M17, "#if CONFIG_M17LINK_STREAM_END\n	hs_good = false;", "#if CONFIG_M17LINK_STREAM_END", "radio_refuses_after"),
    ("a stream that ended badly is not good", M17, "hs_good = clean && ", "hs_good = ", "modem_that_stalls"),
    ("a message is shown once", MSGR, "    if (dup) {\n        m->c.rx_dup++;\n        return;", "    if (dup) {\n        m->c.rx_dup++;", "the_radio_answers_and_the_computer_cannot"),
    ("Standalone is not written", UI, ": M17L_DEVROLE_HANDHELD;\n}", ": policy == M17L_POLICY_STANDALONE ? M17L_DEVROLE_GATEWAY : M17L_DEVROLE_HANDHELD;\n}", "is_not_written"),
]


def main():
    env, cases = dict(os.environ), CASES
    if env.setdefault("RADIO_PROFILE", "m17link-dedicated") == "m17link-dedicated":
        env["RADIO_EXTRA"] = "CONFIG_SIG_TONES=y CONFIG_BCAST_FM=y CONFIG_M17LINK_AUDIO_TEST_POOL=8192"
    else:
        cases = [c for c in CASES if c[4] in STREAM]
    missed = 0
    with tempfile.TemporaryDirectory(dir=os.environ.get("M17LINK_MUTATE_DIR")) as d:
        tree = Path(d) / "pr"
        shutil.copytree(TREE, tree, symlinks=True, ignore=shutil.ignore_patterns(".git", "build"))
        env["M17LINK_FW_TREE"] = str(tree)
        for name, file, old, new, test, *more in [("(nothing taken out)", MSGR, "", "", "receipt or time_out or standalone or gone or takes_over or attach_gives or operators_ptt or data_only or owns_the or never_attached or break_in or starve or older_permission or stream_end")] + cases:
            for f, a, b in [(file, old, new), *more] if old else []:
                text = (tree / f).read_text(encoding="utf-8")
                assert text.count(a) == 1, (name, a, text.count(a))
                (tree / f).write_text(text.replace(a, b), encoding="utf-8")
            b = subprocess.run(["sh", str(ROOT / "tests/fp3/build_radio.sh"), d], cwd=ROOT, env=env, capture_output=True, text=True)
            assert b.returncode == 0 and "built" in b.stdout, b.stdout + b.stderr
            r = subprocess.run([sys.executable, "-m", "pytest", "-q", "-p", "no:cacheprovider", "tests/fp3/test_role_radio.py", "tests/fp3/test_stream_end.py", "-k", test], cwd=ROOT,
                               env=dict(env, M17LINK_RADIO_LIB=f"{d}/libradio.so"), capture_output=True, text=True)
            ok = r.returncode == (1 if old else 0)
            missed += not ok
            print("ok    " if ok else "MISSED", name, "|", r.stdout.strip().splitlines()[-1], flush=True)
            for f, *_ in [(file,), *more]:
                shutil.copy(TREE / f, tree / f)
    return missed != 0


if __name__ == "__main__":
    sys.exit(main())
