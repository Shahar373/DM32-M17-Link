# SPDX-License-Identifier: MIT
"""LRD signal laboratory, phase 2: offline analysis of real or synthetic captures. Reads files, writes reports; never opens a radio, an SDR or an outside connection."""
import os
import sys
from pathlib import Path

os.environ.setdefault("OPENBLAS_NUM_THREADS", "1")
HOME = Path(__file__).resolve().parents[1]                   # phase2/
sys.path.insert(0, str(HOME.parent / "src"))                 # phase 1's library, used unchanged
__version__ = "2.0"

from . import nocc  # noqa: E402

NUMPY_DECODER = nocc.install()
