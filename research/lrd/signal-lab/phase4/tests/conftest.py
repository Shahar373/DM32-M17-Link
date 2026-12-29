import os
import sys
from pathlib import Path

import pytest

P4 = Path(__file__).resolve().parents[1]
P3 = P4.parent / "phase3"
sys.path[:0] = [str(P4 / "native"), str(P4 / "experiments"), str(P4 / "integration"), str(P3 / "native"), str(P3 / "experiments"), str(P4.parent / "phase2"), str(P4.parent / "src")]
TREE = Path(os.environ.get("M17LINK_FW_TREE", "/nonexistent"))


@pytest.fixture(scope="session")
def tree():
    """The prepared firmware tree of candidate 4. Without it these tests cannot say anything"""
    if not (TREE / "drivers/modem/hrc7000/hrc7000_air.c").exists():
        pytest.skip("M17LINK_FW_TREE: no prepared firmware tree of candidate 4 (README.md)")
    return TREE
