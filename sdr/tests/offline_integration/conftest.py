# SPDX-License-Identifier: MIT
"""Make the real Gateway and DATA ONLY packages importable (read only) so the ``test_real_*`` tests run in the SDR CI
instead of being skipped for want of a path. A package that is genuinely missing still skips its tests (never a
substitute)."""
import pathlib
import sys

ROOT = pathlib.Path(__file__).resolve().parents[3]
for p in (ROOT / "host" / "sdk" / "python", ROOT / "gateway", ROOT / "datavoice"):
    if p.is_dir() and str(p) not in sys.path:
        sys.path.append(str(p))
