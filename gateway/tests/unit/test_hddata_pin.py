# SPDX-License-Identifier: MIT
"""HOST. The shared HD DATA library is its owner's, unchanged, and it is the copy that these tests really import."""
import hashlib
import os
import re
from pathlib import Path

import pytest

GW = Path(__file__).resolve().parents[2]
LIB = Path(os.environ.get("M17LINK_EXPECT_ROOT", GW.parent)) / "hddata/m17link_hd"


def digest(d: Path) -> str:
    h = hashlib.sha256()
    for f in sorted(d.glob("*.py")):
        h.update(f.name.encode() + b"\0" + f.read_bytes() + b"\0")
    return h.hexdigest()


def test_the_library_that_is_imported_is_this_checkouts():
    import m17link
    import m17link_hd
    import m17link_sdr
    import m17link_vgw
    root = LIB.parent.parent.resolve()
    for m in (m17link_hd, m17link, m17link_sdr, m17link_vgw):
        assert Path(m.__file__).resolve().is_relative_to(root), f"{m.__name__} comes from {m.__file__}, not from {root}"


def test_it_is_the_pinned_one():
    pin = dict(re.findall(r"^(\w+)\s+(\S+)$", (GW / "HDDATA_PIN").read_text(), re.M))
    if digest(LIB) != pin["sha256"]:
        pytest.fail(f"hddata/m17link_hd is not the content of {pin['commit']}. If its owner published a newer one, test with it and update HDDATA_PIN: {digest(LIB)}")


def test_it_has_the_host_contract():
    from m17link_hd import rawif
    assert rawif.STATUS_GET == 7 and rawif.CAP_STATUS == 8 and rawif.HOST_RADIO_TX_ENABLED is False
