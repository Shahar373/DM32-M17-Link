import sys
from pathlib import Path

P3 = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(P3 / "native"), str(P3 / "experiments"), str(P3.parent / "phase2"), str(P3.parent / "src")]
