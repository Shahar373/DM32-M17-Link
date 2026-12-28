# SPDX-License-Identifier: MIT
"""EXPERIMENT for item 4 of S1's phase 3 review, not a proposal of code: S2's receiver with its memory in two parts. The part that searches (and listens for an answer) is
always there; the part that receives and decodes is asked for when a front has been found, and given back afterwards.

  python split_workspace.py <copy of research/lrd/signal-lab, will be changed> [--stack-fft]

--stack-fft: the 512 B of the transform go to the caller's stack, out of the static part. Afterwards S2's own tests and trial.py run on the copy (new trial variants: k9-split, k9-inline)."""
import argparse
import re
from pathlib import Path


def edit(p, pairs):
    s = p.read_text()
    for a, b, *n in pairs:
        n = n[0] if n else 1
        assert s.count(a) == n, (p.name, a, s.count(a))
        s = s.replace(a, b)
    p.write_text(s)


def main():
    a = argparse.ArgumentParser()
    a.add_argument("lab")
    a.add_argument("--stack-fft", action="store_true")
    a = a.parse_args()
    nat, integ = Path(a.lab) / "phase3/native", Path(a.lab) / "phase3/integration"
    big = "\t\tstruct {\n\t\t\tint8_t soft[RATE * KMAX];\n\t\t\tunion { lrd_tracker_t t; lrd_decoder_t d; } u;\n\t\t} r;\n"
    edit(nat / "lrd50.h", [
        (big, ""),
        ("typedef struct {\n\tconst lrd_par_t *par;", "typedef struct {                        // DATA and DECODE: lent when a front is found\n\tint8_t soft[RATE * KMAX];\n\tunion { lrd_tracker_t t; lrd_decoder_t d; } u;\n} lrd_big_t;\n"
         "lrd_big_t *lrd_lend(void);              // the caller's: zeroed, or NULL when somebody else has it\nvoid lrd_unlend(lrd_big_t *r);\n\ntypedef struct {\n\tconst lrd_par_t *par;\n\tlrd_big_t *r;"),
        *([("\tc16_t x[FFT_N];                 // the transform, then the log powers in the same place\n", ""), ("\tuint8_t sum[PHASES][BINS];\n\tc16_t x[FFT_N];\n\tuint8_t tone", "\tuint8_t sum[PHASES][BINS];\n\tuint8_t tone")] if a.stack_fft else [])])
    f = nat / "lrd_rx.c"
    edit(f, [
        ("\tconst int dt = f->dt;\n", "\tconst int dt = f->dt;\n\tif (!d->r && !(d->r = lrd_lend())) {     // found, but nowhere to receive it\n\t\tf->best = 0;\n\t\treturn LRD_NOTHING;\n\t}\n"),
        ("\tmemset(&d->u.r, 0, sizeof d->u.r);\n", "\tmemset(d->r, 0, sizeof *d->r);\n"),
        ("static void fresh_start(lrd_t *d, uint8_t state)\n{\n", "static void fresh_start(lrd_t *d, uint8_t state)\n{\n\tif (d->r)\n\t\tlrd_unlend(d->r);\n\td->r = 0;\n"),
        ("void lrd_cancel(lrd_t *d) { lrd_open(", "void lrd_cancel(lrd_t *d) { fresh_start(d, LRD_OFF); lrd_open("),
        *([("\tc16_t *x = d->state == LRD_SEARCH ? d->u.f.x : d->u.a.x;\n", "\tc16_t x[FFT_N];\n")] if a.stack_fft else [])])
    f.write_text(f.read_text().replace("d->u.r.", "d->r->"))
    s = (nat / "harness.c").read_text().replace("d->u.r.", "d->r->").replace("d.u.r.soft", "d.r->soft")
    s = s.replace("\td.state = LRD_DECODE;\n", "\td.state = LRD_DECODE;\n\td.r = lrd_lend();\n")
    s = s.replace('#include <string.h>\n', '#include <string.h>\n#include <stdlib.h>\n\nlrd_big_t *lrd_lend(void) { return calloc(1, sizeof(lrd_big_t)); }\nvoid lrd_unlend(lrd_big_t *r) { free(r); }\n', 1)
    (nat / "harness.c").write_text(s)
    v = integ / "lrd_svc.c"
    edit(v, [
        ("#if !defined(LRD_STATIC) && !defined(LRD_HOST)\n#include \"../../m17link_apps/m17l_pool.h\"\n#endif\n",
         "#ifndef LRD_HOST\n#include \"../../m17link_apps/m17l_pool.h\"\n_Static_assert(sizeof(lrd_big_t) <= M17L_SHARED_POOL, \"the shared block holds what receives\");\n"
         "lrd_big_t *lrd_lend(void) { return m17l_pool_claim(M17L_POOL_LRD, sizeof(lrd_big_t)); }\nvoid lrd_unlend(lrd_big_t *r) { (void)r; m17l_pool_release(M17L_POOL_LRD); }\n"
         "#else\n#include <stdlib.h>\nlrd_big_t *lrd_lend(void) { return calloc(1, sizeof(lrd_big_t)); }\nvoid lrd_unlend(lrd_big_t *r) { free(r); }\n#endif\n"),
        ("#if defined(LRD_STATIC) || defined(LRD_HOST)\n\tmemset(m, 0, sizeof *m);\n", "#if defined(LRD_STATIC) || defined(LRD_HOST)\n\tlrd_cancel(&m->rx);\n\tmemset(m, 0, sizeof *m);\n")])
    edit(integ / "trial.py", [('    "k7-shared": (', '    "k9-split": ("k9", "static", []), "k9-inline": ("k9", "static", ["inline"]),\n    "k7-shared": ('),
                              ("            if VARIANTS[v]:\n                patch(tree)\n", "            if VARIANTS[v]:\n                patch(tree)\n                if 'inline' in VARIANTS[v][2]:\n"
                               "                    q = tree / 'drivers/modem/hrc7000/hrc7000_air.c'\n                    q.write_text(q.read_text().replace('static __attribute__((noinline)) void lrd_samples', 'static inline __attribute__((always_inline)) void lrd_samples'))\n")])
    left = [p.name for p in (nat / "lrd_rx.c", nat / "harness.c", v) if re.search(r"\bu\.r\b", p.read_text())]
    assert not left, left


if __name__ == "__main__":
    main()
