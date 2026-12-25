# SPDX-License-Identifier: MIT
"""DMR ID limits (S7's S2-18) on a codeplug written by the firmware's own code (S3's harness, simulated flash) and read
by S2's reader. HOST: no port is opened and no radio is known. Skipped where no prepared firmware tree is here; the
`firmware` job of fp31-s2-studio.yml has one and refuses a skip."""
import importlib.util
import sys
from pathlib import Path

# loaded by path under its own name: this folder has a test_cps.py too, and a bare `import test_cps` collides with it
_spec = importlib.util.spec_from_file_location("s3_test_cps", Path(__file__).resolve().parents[1] / "fp31_firmware/test_cps.py")
s3 = importlib.util.module_from_spec(_spec)
sys.modules[_spec.name] = s3
_spec.loader.exec_module(s3)            # skips this module where there is no prepared firmware tree

from m17link.cps import DMR_ALL_CALL, DMR_GROUP_MAX, DMR_ID_MAX  # noqa: E402
from m17link.domain import codeplug_import, codeplug_snapshot  # noqa: E402
from m17link.domain.validate import errors, validate  # noqa: E402

lib = s3.lib
GROUP, PRIVATE, ALL = 0, 1, 2       # the firmware's contact types


def test_what_the_firmware_stores_is_judged_by_the_firmwares_limits(lib):
    r = s3.Radio(lib)
    assert r.ch(1, "One")
    # the storage setters accept more than the radio's menus do (they took a station ID above the limit in CI), so the
    # limits here are the menus' and the define's, not a refusal by storage
    assert r.so.c_ident(DMR_ID_MAX, b"ME")
    rows = [(1, b"TG high", GROUP, DMR_ID_MAX + 1), (2, b"TG top", GROUP, DMR_GROUP_MAX),
            (3, b"Friend", PRIVATE, DMR_ID_MAX), (4, b"Too high", PRIVATE, DMR_ID_MAX + 1),
            (5, b"Everyone", ALL, DMR_ALL_CALL)]
    for i, name, kind, ident in rows:
        assert r.so.c_set_contact(i, name, kind, ident, 0), name
    doc, _ = codeplug_import.convert(codeplug_snapshot.read_snapshot(r.exchange)[0])
    cp = doc.codeplug
    assert cp.dmr_id == DMR_ID_MAX
    assert {t["name"]: t["id"] for t in cp.talkgroups} == {"TG high": DMR_ID_MAX + 1, "TG top": DMR_GROUP_MAX}
    assert {c["name"]: (c["address"], c.get("all_call", False)) for c in cp.contacts} == {
        "Friend": (str(DMR_ID_MAX), False), "Too high": (str(DMR_ID_MAX + 1), False),
        "Everyone": (str(DMR_ALL_CALL), True)}
    bad = {(i.code, i.params.get("name", i.where)) for i in errors(validate(doc))
           if i.code in ("talkgroup_id", "contact_dmr_address", "dmr_id_range")}
    assert len(bad) == 1 and "Too high" in str(bad), bad
