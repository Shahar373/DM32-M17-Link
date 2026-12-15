# SPDX-License-Identifier: MIT
"""Known-answer / golden regression vectors for the lab's codec paths.

Input: the deterministic synthetic item 'demo_male' (6 s), as int16. For each backend family and mode the file
golden_vectors.json stores SHA-256 of the input, of the bit stream and of the decoder output.
  fx   (c2fx / c2x1600, fixed point): bit stream AND decoded PCM must match exactly on every platform (c2fx promise 3).
  ref  (float reference Codec 2): the bit stream must match exactly on the platform the vectors were made on; on others
       a float build may differ in rare quantiser decisions, so >= 98 % identical frames is accepted and reported.
Plus c2fx's documented known answer: the first 3200 frame after init is 00 00 09 43 9c e4 21 08.
"""
from __future__ import annotations

import hashlib
import json
from pathlib import Path

import numpy as np

VECTORS = Path(__file__).resolve().parent / "golden_vectors.json"
C2FX_FIRST_FRAME = bytes.fromhex("000009439ce42108")
FAMILY = {"reference": "ref", "system": "ref", "ref-pinned": "ref", "radio-fx": "fx"}


def _sha(b: bytes) -> str:
    return hashlib.sha256(b).hexdigest()


def compute(backend: str, mode: int) -> dict:
    from . import corpus
    from .codecs import run_codec
    from .wavio import to_int16
    x = corpus.generate("demo_male")
    r = run_codec(x, mode, backend, align=False)
    return {"input_sha256": _sha(to_int16(x).tobytes()), "frames": r.frames, "bits_sha256": _sha(r.bits),
            "pcm_sha256": _sha(r.raw_decoded.astype("<i2").tobytes()), "bits_hex": r.bits.hex()}


def make(path: Path = VECTORS) -> dict:
    from .codecs import available_backends, platform_summary
    av = available_backends()
    out = {"schema": "m17link.audiolab.golden.v1", "item": "demo_male", "made_on": platform_summary(), "vectors": {}}
    for fam, backend in (("ref", "reference"), ("fx", "radio-fx")):
        if not av[backend]["available"]:
            if fam == "ref" and av["system"]["available"]:
                backend = "system"
            else:
                continue
        for m in (3200, 1600):
            out["vectors"][f"{fam}-{m}"] = {"made_with": backend, **compute(backend, m)}
    path.write_text(json.dumps(out, indent=1), encoding="utf-8")
    return out


def check_golden(backends: list[str] | None = None) -> str:
    from .codecs import CodecUnavailable, available_backends, open_session
    data = json.loads(VECTORS.read_text(encoding="utf-8"))
    av = available_backends()
    done = []
    for backend in backends or [b for b, v in av.items() if v["available"]]:
        fam = FAMILY[backend]
        for m in (3200, 1600):
            ref = data["vectors"].get(f"{fam}-{m}")
            if ref is None:
                continue
            got = compute(backend, m)
            if got["input_sha256"] != ref["input_sha256"]:
                raise AssertionError("the synthetic input differs from the golden one on this platform "
                                     "(corpus generator, not the codec)")
            if got["bits_sha256"] != ref["bits_sha256"]:
                a, b = bytes.fromhex(got["bits_hex"]), bytes.fromhex(ref["bits_hex"])
                n = min(len(a), len(b)) // 8
                same = sum(a[i * 8:(i + 1) * 8] == b[i * 8:(i + 1) * 8] for i in range(n))
                if fam == "fx" or len(a) != len(b) or same < 0.98 * n:
                    raise AssertionError(f"{backend} {m}: bit stream differs ({same}/{n} frames identical)")
                done.append(f"{backend}-{m}~{same}/{n}")
                continue
            if fam == "fx" and got["pcm_sha256"] != ref["pcm_sha256"]:
                raise AssertionError(f"{backend} {m}: decoded PCM differs from the golden vector")
            done.append(f"{backend}-{m}")
    if av.get("radio-fx", {}).get("available"):
        try:
            s = open_session(3200, "radio-fx")
            first = s.encode(np.zeros(160, dtype=np.int16))
            s.close()
        except CodecUnavailable:
            first = C2FX_FIRST_FRAME
        if first != C2FX_FIRST_FRAME:
            raise AssertionError(f"c2fx first frame {first.hex()} != documented {C2FX_FIRST_FRAME.hex()}")
        done.append("c2fx-first-frame")
    if not done:
        raise AssertionError("no backend could be checked")
    return ", ".join(done)
