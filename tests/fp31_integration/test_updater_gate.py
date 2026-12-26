# SPDX-License-Identifier: MIT
"""The mandatory S1/S4 scenarios, I-1 to I-17 (docs/fp31/UPDATE_ARCHITECTURE.md) cannot be forgotten: a tree that contains the updater
fails until each has a test, and a skipped or expected failure in that file is a failure too. Without the updater nothing is claimed."""
import re

import rig

DOC = rig.ROOT / "docs/fp31/UPDATE_ARCHITECTURE.md"
UPDATER = rig.ROOT / "updater/m17link_updater"
SCENARIOS = rig.HERE / "test_updater_scenarios.py"
IDS = [f"I-{n}" for n in range(1, 18)]


def problems(updater_present: bool, source: str | None) -> list[str]:
    if not updater_present:
        return []
    if source is None:
        return ["the updater is in the tree without test_updater_scenarios.py"]
    have = {int(n) for n in re.findall(r"^(?:async )?def test_i(\d+)_", source, re.M)}
    out = [f"{i} has no test" for i in IDS if int(i[2:]) not in have]
    if re.search(r"\bskip(if)?\(|mark\.skip|xfail|importorskip", source):
        out.append("a scenario may be skipped or fail as expected")
    return out


def test_the_document_still_names_all_of_them():
    assert re.findall(r"^\| (I-\d+) \|", DOC.read_text(encoding="utf-8"), re.M) == IDS


def test_the_updater_does_not_come_without_its_scenarios():
    assert not problems(UPDATER.is_dir(), SCENARIOS.read_text(encoding="utf-8") if SCENARIOS.is_file() else None)


def test_the_gate_itself():
    whole = "\n".join(f"def test_i{n}_x(): ..." for n in range(1, 18))
    assert not problems(False, None) and problems(True, None) and not problems(True, whole)
    assert problems(True, whole.replace("test_i7_", "test_other_")) == ["I-7 has no test"]
    assert problems(True, "@pytest.mark.skip\n" + whole)
