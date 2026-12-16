# Independent check of c2fx/c2x1600 encoder frames vs reference Codec 2 encoder frames, at several frame shifts. HOST.
import sys; sys.path.insert(0, sys.argv[1] + "/tools/audio-lab")
from audiolab import codecs, corpus
items = ["demo_male", "female", "fast", "low_volume", "high_volume", "office_10db"]
for m in (3200, 1600):
    for ref in ("ref-pinned", "reference"):
        res = {}
        for sh in (-1, 0, 1, 2):
            same = tot = 0
            for it in items:
                x = corpus.generate(it)
                fb = codecs.run_codec(x, m, "radio-fx", align=False).bits
                rb = codecs.run_codec(x, m, ref, align=False).bits
                F = [fb[i:i+8] for i in range(0, len(fb), 8)]; R = [rb[i:i+8] for i in range(0, len(rb), 8)]
                if sh >= 0: F = F[sh:]
                else: R = R[-sh:]
                k = min(len(F), len(R)); tot += k; same += sum(F[i] == R[i] for i in range(k))
            res[sh] = f"{same}/{tot} ({100*same/tot:.1f}%)"
        print(m, ref, res)
# Reference encoder vs itself (sanity) and whether c2fx's first frame vector passes
