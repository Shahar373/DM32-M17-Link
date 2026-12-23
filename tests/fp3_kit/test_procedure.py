# SPDX-License-Identifier: MIT
"""The whole FP3 procedure on made-up radios (SIMULATION, SYNTHETIC): first read, install, read-back, return to FP2 and to stock,
for the receive-only and the bidirectional firmware, and from one to the other and back."""
import pytest
import simulate


@pytest.mark.parametrize("case,first,second,b,radios,steps", [
    ("rx_only", "rx-only", None, "nrf-049", "BA", 33), ("bidirectional", "bidirectional", None, "nrf-049", "BA", 33),
    ("switch_kinds", "rx-only", "bidirectional", "nrf-049", "B", 28), ("other_hardware", "bidirectional", None, "nrfb-050", "BA", 11)])
def test_whole_procedure(request, rf, tmp_path, case, first, second, b, radios, steps):
    kits = {"rx-only": "kit_zip", "bidirectional": "trx_zip"}
    w, lines = simulate.World(request.getfixturevalue(kits[first]), tmp_path / "רדיו שני", rf, b, second and request.getfixturevalue(kits[second])), []
    before = (w.root("A") / "m17link/M17Link-FP2_codec.bin").read_bytes()
    assert simulate.procedure(w, lines.append, radios) == 0, "\n".join(lines)
    assert len(lines) == steps
    assert not [x for x in lines if "GO" in x and "NOT INSTALLATION-READY" not in x and "NO-GO" not in x], "a simulation never says GO"
    assert (w.root("A") / "m17link/M17Link-FP2_codec.bin").read_bytes() == before
    if b == "nrf-049":
        for n in radios:                    # back on its own stock firmware, by the tool's own writes
            assert w.flash(n).read_bytes() == (w.root(n) / "backup/read1/progmem.bin").read_bytes()
            assert w.flash(n, "q128").read_bytes() == (w.root(n) / "backup/read1/q128.bin").read_bytes()
