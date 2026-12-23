# SPDX-License-Identifier: MIT
"""The whole FP3 procedure on made-up radios (SIMULATION, SYNTHETIC): first read, install, read-back, return to FP2 and to stock."""
import pytest
import simulate


@pytest.mark.parametrize("b,steps", [("nrf-049", 33), ("nrfb-050", 11)])
def test_whole_procedure(kit_zip, rf, tmp_path, b, steps):
    w, lines = simulate.World(kit_zip, tmp_path / "רדיו שני", rf, b), []
    before = (w.root("A") / "m17link/M17Link-FP2_codec.bin").read_bytes()
    assert simulate.procedure(w, lines.append) == 0, "\n".join(lines)
    assert len(lines) == steps
    assert not [x for x in lines if "GO" in x and "NOT INSTALLATION-READY" not in x and "NO-GO" not in x], "a simulation never says GO"
    assert (w.root("A") / "m17link/M17Link-FP2_codec.bin").read_bytes() == before
    if b == "nrf-049":
        for n in "AB":                      # both are back on their own stock firmware, by the tool's own writes
            assert w.flash(n).read_bytes() == (w.root(n) / "backup/read1/progmem.bin").read_bytes()
            assert w.flash(n, "q128").read_bytes() == (w.root(n) / "backup/read1/q128.bin").read_bytes()
