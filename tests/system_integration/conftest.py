"""System-integration suite. Needs the composite tree (develop + Gateway + reliable messaging + SDR heads):
    tools/system_integration/build_composite.sh /tmp/m17link-composite && export SI_TREE=/tmp/m17link-composite
Without SI_TREE every test is SKIPPED and says so. Nothing here modifies the composite tree. SIMULATION / SYNTHETIC / HOST."""
import os
import pathlib
import sys

import pytest

HERE = pathlib.Path(__file__).resolve().parents[2]
sys.path.insert(0, str(HERE / "tools" / "system_integration"))
TREE = os.environ.get("SI_TREE", "")
HAVE = bool(TREE) and os.path.isdir(os.path.join(TREE, "gateway", "vgw", "m17link_vgw")) \
    and os.path.exists(os.path.join(TREE, "build", "core", "libm17link.so"))


def pytest_collection_modifyitems(config, items):
    if HAVE:
        return
    skip = pytest.mark.skip(reason="SI_TREE not set to a built composite tree (tools/system_integration/build_composite.sh)")
    for it in items:
        if it.module.__name__.endswith("test_guard"):
            continue                                  # the junit guard test needs no tree
        it.add_marker(skip)


if HAVE:
    from m17link_si import world
    world.setup_paths(TREE)


@pytest.fixture(scope="session")
def codec2():
    from m17link.voice_msg import Codec2
    c = Codec2()
    if not c.available:
        pytest.skip("libcodec2 not installed")
    return c


@pytest.fixture(scope="session")
def need_ffmpeg():
    import shutil
    if not shutil.which("ffmpeg"):
        pytest.skip("ffmpeg not installed")


@pytest.fixture(scope="session")
def need_fw():
    from m17link_si import fw
    if not fw.available():
        pytest.skip("no C compiler for the firmware host shim")
    if not fw.has_reliable_source():
        pytest.skip("composite tree has no reliable-messaging firmware (PR #40)")


@pytest.hookimpl(tryfirst=True)
def pytest_pyfunc_call(pyfuncitem):
    """Run `async def` tests with asyncio.run: no pytest-asyncio needed (this folder runs in its own process)."""
    import asyncio
    import inspect
    if inspect.iscoroutinefunction(pyfuncitem.obj):
        args = {k: pyfuncitem.funcargs[k] for k in pyfuncitem._fixtureinfo.argnames}
        asyncio.run(pyfuncitem.obj(**args))
        return True


# ---- matrix recording: every PATH A / PATH B test adds one row (written when SI_MATRIX_OUT is set) -------------------------
MATRIX: list[dict] = []


@pytest.fixture
def matrix():
    def add(path, direction, scenario, result, hops, **extra):
        MATRIX.append({"path": path, "direction": direction, "scenario": scenario, "result": result, "hops": hops} | extra)
    return add


def pytest_sessionfinish(session, exitstatus):
    out = os.environ.get("SI_MATRIX_OUT")
    if out and MATRIX:
        import json
        with open(out, "w") as f:
            json.dump({"tree": TREE, "rows": MATRIX}, f, indent=1, ensure_ascii=False)
