# SPDX-License-Identifier: MIT
"""HOST, SYNTHETIC. Random failures against the FP3 laboratory's receive chain, compiled with ASan and UBSan."""
import re
import subprocess
import sys
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import pytest

HERE = Path(__file__).resolve().parent
GEN = """
import sys, random, numpy as np
from hdlab import pipe as P
from radio import signal
from m17link_hd import arq as A, objects as O, wire as W
q, parts = random.Random(3), []
for i in range(6):
    s = A.Sender(11, 22 if i != 4 else 33, (O.text("שלום " * (1 + 6 * i)) if i % 2 else O.position(32.0, 34.0 + i, fix_time=1700000000)).pack(), 100 + i, 1 + i % 3)
    parts.append(s.next(0.0))
parts.append(W.Control(11, 22, 100, W.QUERY, 0, 1))
np.concatenate([P.tap(signal(*parts, cn0=c)) for c in (60, 50, 46)]).astype('<i2').tofile(sys.argv[1])
"""


@pytest.fixture(scope="module")
def rig(tree, tmp_path_factory):
    t, d = tree("hdlab"), tmp_path_factory.mktemp("chain")
    fw, nat = t / "firmware/_work/pr", t / "research/m17link-hd-voice-data/native"
    if not (fw / "core/m17hd/m17hd_data.c").exists() or not (nat.parent / "_work/native/libhdlab.so").exists():
        pytest.skip("firmware tree not prepared or native library not built (setup.sh --firmware)")
    sh = (nat / "build.sh").read_text()
    body = sh[sh.index("cc -O2 -std=gnu11 -Wall -Werror -shared -fPIC"):sh.index("echo \"built $O/$o\"")]
    flags = " ".join(re.findall(r"-D\S+", body)) + " " + " ".join(re.findall(r"-D\S+", sh[sh.index("pipe libhdlab.so"):]))
    c = fw / "core"
    src = [nat / "hd_pipe.c", nat / "hd_tx.c", HERE / "chain_fuzz.c", c / "m17link/kiss.c", c / "air/air_framer.c", c / "air/air_softmodem.c"]
    src += [p for p in sorted((c / "m17hd").glob("m17hd_*.c")) if p.name != "m17hd_view.c"]
    src += [c / f"m17/m17_{n}.c" for n in ("air", "bert", "engine", "frame", "packet", "rx")]
    src += [*(c / "fec").glob("*.c"), *(c / "mbe").glob("imbe_*.c"), *(c / "mbe").glob("mbe_*.c")]
    subprocess.run(["cc", "-O1", "-g", "-std=gnu11", "-w", "-fsanitize=address,undefined", "-fno-sanitize-recover=all", *flags.replace('"', "").split(), "-include", "config.h",
                    *[f"-I{p}" for p in (nat, c, c / "m17hd", c / "m17", fw / "hal", fw / "third_party/c2fx/include")], *map(str, src), "-lm", "-o", str(d / "fuzz")], check=True)
    path = ":".join(str(t / p) for p in ("tests/fp3", "sdr", "hddata", "host/sdk/python", "research/m17link-hd-voice-data", "research/m17link-hd-voice-data/tests"))
    subprocess.run([sys.executable, "-c", GEN, str(d / "in.raw")], check=True, env={"PYTHONPATH": path, "PATH": "/usr/bin:/bin", "PYTHONDONTWRITEBYTECODE": "1"})
    return d


def test_random_failures(rig):
    def one(seed):
        return subprocess.run([str(rig / "fuzz"), str(rig / "in.raw"), str(seed), "5000"], capture_output=True, text=True)
    with ThreadPoolExecutor(3) as pool:
        out = list(pool.map(one, [0xF3000001 + 0x1111 * k for k in range(6)]))
    assert all(p.returncode == 0 for p in out), [p.stdout[-300:] + p.stderr[-3000:] for p in out if p.returncode][:1]
    n = [list(map(int, re.findall(r"\d+", p.stdout))) for p in out]
    print(n)
    assert sum(v[0] for v in n) > 20 and sum(v[1] for v in n) > 200, n      # the interesting code did run
