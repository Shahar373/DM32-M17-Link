# SPDX-License-Identifier: MIT
"""Make sdr/ (m17link_sdr) and the SDK (host/sdk/python, m17link) importable from a checkout without installing."""
import pathlib
import sys

REPO = pathlib.Path(__file__).resolve().parents[2]
for p in (REPO / "host" / "sdk" / "python", REPO / "sdr"):
    if str(p) not in sys.path:
        sys.path.insert(0, str(p))
