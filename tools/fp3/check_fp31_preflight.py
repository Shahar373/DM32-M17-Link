#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
"""The offline preflight of an FP3.1 image (m17link-dedicated, m17link-engineering) against m17link-lean's.

The same rule as tools/phase27a/check_preview_preflight.py, which stays as it is for every other image and refuses these two: they
leave out broadcast FM by design (docs/fp31/s3/OPTIMIZATION.md). Here the missing features must be exactly Lean's network services and BCAST_FM.
Every other firmware and profile item of the preflight must pass, as there. Anything else fails.

    python tools/fp3/check_fp31_preflight.py pf-m17link-lean.json pf-m17link-dedicated.json
"""
import json
import pathlib
import sys

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1] / "phase27a"))
from check_preview_preflight import NETWORK, missing  # noqa: E402

REMOVED = {"BCAST_FM"}


def main(lean_path, image_path):
    lean, lean_bad = missing(json.loads(pathlib.Path(lean_path).read_text(encoding="utf-8")))
    image, image_bad = missing(json.loads(pathlib.Path(image_path).read_text(encoding="utf-8")))
    errors = [f"lean: {b}" for b in lean_bad] + [f"image: {b}" for b in image_bad]
    if not lean or not lean <= NETWORK:
        errors.append(f"lean misses {sorted(lean)}: not its network services")
    if image != lean | REMOVED:
        errors.append(f"image misses {sorted(image)}, expected exactly {sorted(lean | REMOVED)}")
    for e in errors:
        print("FAIL:", e)
    if not errors:
        print(f"FP3.1 preflight: every firmware/profile check passes; misses Lean's network features and {', '.join(sorted(REMOVED))}, removed by design")
    return 1 if errors else 0


if __name__ == "__main__":
    if len(sys.argv) != 3:
        sys.exit(__doc__)
    sys.exit(main(sys.argv[1], sys.argv[2]))
