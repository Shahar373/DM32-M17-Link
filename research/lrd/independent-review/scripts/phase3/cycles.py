"""Cycles an instruction, from the one figure upstream measured on this processor. usage: CSKY_BIN=... RF_TREE=<RadioFoundry checkout with history> cycles.py
docs/spec/air-interface.md 6.1, first in a3e9ee42: "Measured on the hrc7000 platform ... 8 kHz tap and the P25 profile, receiving noise: 8.5 % of the CPU (rx_load)".
Here: that version's air_softmodem.c, compiled as the firmware does, its instructions on noise counted with S2's emulator, plus one instruction it does not know (jsr)."""
import subprocess, re, importlib.util, sys
from review3 import *
import build as B
from sim import R, FORMATS
T = os.environ["RF_TREE"]; BLOCK = 168e6*.032; MEASURED = .085
src = (P3/"native/emulate.py").read_text(); a = '        elif op == "bsr":'; assert src.count(a) == 1
(WORK/"emulate_jsr.py").write_text(src.replace(a, '        elif op == "jsr": s, k = f"r[15] = {a + size}u; pc = {R(p[0])}; goto ret;", "call"\n'+a)); sys.path.insert(0, str(WORK)); import emulate_jsr as M
def between(s, key):
    i = j = s.index("{", s.index(key)); d = 0
    while True:
        d += (s[j] == "{")-(s[j] == "}"); j += 1
        if not d: return s[i:j]
def tree(rev, name):
    d = WORK/name; d.mkdir(exist_ok=True); show = lambda f: subprocess.run(["git", "-C", T, "show", f"{rev}:{f}"], capture_output=True, text=True, check=True).stdout
    subprocess.run(f"git -C '{T}' archive {rev} core/air core/dsp hal | tar x -C '{d}'", shell=True, check=True); now = name == "now"; (d/"all.elf").unlink(missing_ok=True)
    c = '#include "core/air/air_softmodem.h"\n#include "hal/hal_radio.h"\n#define P25_LDU_SYMS 864\nstatic const air_profile_t P = '+between(show("core/p25/p25_rx.c"), ".profile = {")+";\n"
    if now:
        m = show("core/m17/m17_air.c"); c += "#define M17_FRAME_SYMS 192\nenum { "+", ".join(sorted(set(re.findall(r"M17_SYNC_ID_\w+", m))))+" };\n"+"".join(l+"\n" for l in m.split("\n") if re.match(r"#define (\w+_WORD|SHORT_ERRS|START_ERRS)\b", l))+"static const air_profile_t Q = "+between(m, ".profile = {")+";\n"
    c += "static air_softmodem_t M; static unsigned n; static void out(const air_chunk_t *c, void *x) { (void)c; (void)x; n++; }\n"
    c += f"int cal_open(int w) {{ (void)w; return air_softmodem_rx_open(&M, {'w ? &Q : &P' if now else '&P'}, 8000, 0, {'0, ' if now else ''}out, 0); }}\nvoid cal_rx(const int16_t *x, uint32_t t) {{ air_softmodem_rx(&M, x, 256, t); }}\n"
    (d/"cal.c").write_text(c); return d
if __name__ == "__main__":
    r = rng(5); x = R.dm32(R.Channel(0.).apply(np.zeros(24000*20, complex), r, 0., 0.)).astype(np.int16); n = {}
    for rev, name, who in (("a3e9ee42", "measured", ("P25",)), ("56417e3e", "now", ("P25", "M17"))):
        q = M.Radio(FORMATS, "k9", 1, "-Os", extra=(tree(rev, name), ("core/air/air_softmodem.c", "cal.c")))
        for w, p in enumerate(who):
            assert q.call("cal_open", w) & 1; c = []
            for i in range(0, x.size-255, 256):
                q.m[q.x:q.x+512] = np.frombuffer(x[i:i+256].tobytes(), np.uint8); q.call("cal_rx", q.x, i*125); c.append(M.instructions(q.used))
            n[name, p] = float(np.mean(c[30:]))
    cpi = MEASURED*BLOCK/n["measured", "P25"]; modem = n["now", "M17"]; pct = lambda k: round(100*k*cpi/BLOCK, 1)
    s2 = dict(search=421972, decoding=496613, answer=367610, hd_data=477048)       # S2's worst blocks, results/detector_cost.csv and docs/REVIEW_QUESTIONS.md
    o = dict(instructions_a_block={" ".join(k): round(v) for k, v in n.items()}, cycles_an_instruction=round(cpi, 2), s2_assumed=[1.16, 1.93], ordinary_m17_modem_pct=pct(modem), **{k+"_pct": pct(v) for k, v in s2.items()},
             modem_and_search_pct=pct(modem+s2["search"]), modem_and_decoding_pct=pct(modem+s2["decoding"]), all_three_with_hd_data_pct=pct(modem+s2["decoding"]+s2["hd_data"]))
    print(o); save("cycles", o, "HOST count, scaled by one upstream HARDWARE figure")
