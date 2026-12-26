# SPDX-License-Identifier: MIT
"""Our programs cannot write a radio's codeplug, and no image but the prototype carries the write gate (docs/fp31/CPS_WRITE_STATUS.md).
HOST and SOURCE. A failure here means that somebody opened a way to write: that needs the owner's decision, not a change of this test."""
import ast
import importlib.util
import re
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "host/sdk/python"))

from m17link import cps  # noqa: E402
from m17link.domain import adapters, codeplug_wire  # noqa: E402
from m17link.domain.service import TARGETS, CpsService  # noqa: E402

PRODUCTS = ("host/sdk/python/m17link", "gateway/vgw", "studio", "updater", "station_map", "home_station", "sdr", "tools")
READERS = {"host/sdk/python/m17link/domain/codeplug_wire.py", "tools/fp3/radio_config.py"}


def sources():
    for top in PRODUCTS:
        for p in sorted((ROOT / top).rglob("*.py")):
            rel = p.relative_to(ROOT).as_posix()
            if not {"tests", "_work", "node_modules", "build", "dist", ".venv", "venv"} & set(rel.split("/")):
                yield rel, ast.parse(p.read_text(encoding="utf-8"))


def reader(path):
    if path.endswith("codeplug_wire.py"):
        return codeplug_wire
    spec = importlib.util.spec_from_file_location("fp3_radio_config", ROOT / path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


@pytest.mark.parametrize("path", sorted(READERS))
def test_the_readers_build_three_read_operations_and_nothing_else(path):
    m = reader(path)
    assert (m.INFO, m.SUMS, m.READ) == (0, 1, 2)
    for op in range(256):
        if op in (0, 1, 2):
            assert m.request(op, b"", 1)
        else:
            with pytest.raises(Exception):
                m.request(op, b"", 1)


def test_nobody_else_speaks_the_codeplug_command():
    found = {rel for rel, tree in sources() for n in ast.walk(tree)
             if isinstance(n, ast.Assign) and isinstance(n.value, ast.Constant) and n.value.value == 0x1C
             and any("CODEPLUG" in getattr(t, "id", "") for t in n.targets)}
    assert found == READERS


def test_only_the_simulated_radio_says_that_it_can_be_written():
    found = [(rel, {k.arg: getattr(k.value, "value", None) for k in n.keywords}) for rel, tree in sources() for n in ast.walk(tree)
             if isinstance(n, ast.Call) and any(k.arg == "can_write" and getattr(k.value, "value", None) is not False for k in n.keywords)]
    assert [rel for rel, _ in found] == ["host/sdk/python/m17link/domain/adapters.py"]
    assert found[0][1]["simulated"] is True


def test_the_service_of_a_real_radio_refuses_to_write(tmp_path):
    s = CpsService(str(tmp_path))
    for t in TARGETS:
        info = s.adapters[t].info()
        assert isinstance(s.adapters[t], adapters.DM32Adapter) and not info.can_write and not info.simulated
        with pytest.raises(adapters.AdapterError):
            s.write_preview(t, "op")
        with pytest.raises(adapters.AdapterError):
            s.adapters[t].write(None)


def test_an_approved_write_still_does_nothing():
    cp = cps.demo_codeplug()
    with pytest.raises(NotImplementedError):
        cps.write_to_radio(cp, "/dev/null", "op", cps.approval_token(cp, "op"))


def test_the_write_gate_is_in_the_prototype_only_and_no_image_has_a_staging_area():
    script = (ROOT / "firmware/scripts/build_profiles.sh").read_text(encoding="utf-8")
    profiles = re.findall(r"^\t([\w-]+)\)\s+echo (.*)$", script, re.M)
    assert len(profiles) > 30
    assert [n for n, v in profiles if "CONFIG_M17LINK_CPS_GATE=y" in v] == ["m17link-dedicated-gate"]
    assert not [n for n, v in profiles if "vars m17link-dedicated-gate" in v]        # nothing is built on the prototype
    overlays = "\n".join(p.read_text(encoding="utf-8", errors="replace") for p in sorted((ROOT / "firmware/overlays").glob("*.patch")))
    assert re.search(r"^\+CONFIG_M17LINK_CPS_GATE \?= n$", overlays, re.M)
    assert not re.search(r"^\+.*staging_addr\s*=", overlays, re.M)


def test_the_limit_of_local_ptt_stays_written_down():
    """No document may promise immediate local PTT on this cable (coordinator, 2026-12-25 and 26)."""
    text = lambda p: " ".join((ROOT / "docs/fp31" / p).read_text(encoding="utf-8").split())
    assert "No program or document may promise immediate local PTT priority on this cable." in text("PTT_TIMING.md")
    for page in ("SHARED_CONTRACTS.md", "CANDIDATE_2.md", "REVIEW_PACKAGE.md", "CANDIDATE_3_DELTA.md"):
        assert "PTT_TIMING.md" in text(page), page
