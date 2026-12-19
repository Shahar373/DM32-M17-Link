import os
import pathlib
import sys

import pytest

R = pathlib.Path(__file__).resolve().parents[2]
for p in (R / "host/sdk/python", R / "sdr", R / "datavoice"):
    if str(p) not in sys.path:
        sys.path.insert(0, str(p))
os.environ.setdefault("M17LINK_LIB", str(R / "build/core/libm17link.so"))


@pytest.fixture(scope="session")
def codec2():
    from m17link.voice_msg import Codec2
    c = Codec2()
    if not c.available:
        pytest.skip("libcodec2 not installed")
    return c


@pytest.fixture(scope="session")
def need_ffmpeg():
    from m17link_dv import audio
    if not audio.ffmpeg():
        pytest.skip("ffmpeg not installed")


@pytest.fixture(scope="session")
def need_core():
    if not pathlib.Path(os.environ["M17LINK_LIB"]).exists():
        pytest.skip("build the core first: cmake -S . -B build && cmake --build build --target m17link_core")
