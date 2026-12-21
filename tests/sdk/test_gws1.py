# SPDX-License-Identifier: MIT
"""RC2.3 C4: GWS1 reference codec, golden vectors, strict malformed input, the display rules, and the C decoder
byte for byte (tests/unit/m17l_gws1_cli.c). HOST / SYNTHETIC."""
from __future__ import annotations

import itertools
import json
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
sys.path.append(str(ROOT / "host/sdk/python"))
sys.path.append(str(ROOT / "tools/rc23"))

from m17link.telemetry import gws1  # noqa: E402
from m17link.telemetry.gws1 import GWS1, GWS1Error  # noqa: E402

VEC = json.loads((ROOT / "docs/rc2-3/golden/gws1_vectors.json").read_text())


def test_vectors_are_current():
    r = subprocess.run([sys.executable, str(ROOT / "tools/rc23/gws1_vectors.py"), "--check"], capture_output=True,
                       text=True, env={"PYTHONPATH": str(ROOT / "host/sdk/python")})
    assert r.returncode == 0, r.stdout + r.stderr


def test_valid_vectors_round_trip():
    assert VEC["len"] == 6 and VEC["vd_type_proposed"] == 10
    for v in VEC["valid"]:
        b = bytes.fromhex(v["hex"])
        g = gws1.decode(b)
        assert gws1.encode(g) == b, v["name"]
        assert gws1.fields(b)["reserved"] == 0


@pytest.mark.parametrize("v", VEC["malformed"], ids=lambda v: v["name"])
def test_malformed_vectors_refused(v):
    with pytest.raises(GWS1Error):
        gws1.decode(bytes.fromhex(v["hex"]))


@pytest.mark.parametrize("v", VEC["tolerated"], ids=lambda v: v["name"])
def test_reserved_bits_ignored(v):
    same = next(x for x in VEC["valid"] if x["name"] == v["same_as"])
    assert gws1.decode(bytes.fromhex(v["hex"])) == gws1.decode(bytes.fromhex(same["hex"]))


def test_every_body_either_decodes_or_is_refused_cleanly():
    # all codes of the 2-bit health fields and pos_src, with and without the Telegram capability
    base = gws1.fields(bytes.fromhex(VEC["valid"][0]["hex"]))
    for ver, tg, pos, caps in itertools.product(range(4), range(4), range(8), (0x07, 0x0F)):
        v = base | {"version": ver, "bridge": tg, "pos_src": pos, "caps": caps}
        n = 0
        for name, w in gws1.FIELDS:
            n = (n << w) | v[name]
        b = n.to_bytes(6, "big")
        ok = ver == 0 and pos <= 5 and (tg == 0 or caps & 0x08)
        if ok:
            assert gws1.encode(gws1.decode(b)) == b
        else:
            with pytest.raises(GWS1Error):
                gws1.decode(b)


@pytest.mark.parametrize("bad", [
    dict(host="online"), dict(bridge="online"), dict(pos_src="gps"), dict(status_age_s=-1),
    dict(caps=("rx_v1", "flying")), dict(sw_major=15), dict(sw_minor=-1), dict(boot_epoch=16)])
def test_encoder_refuses_invalid_input(bad):
    with pytest.raises(GWS1Error):
        gws1.encode(GWS1(**bad))


def test_encoder_never_makes_up_values():
    g = gws1.decode(gws1.encode(GWS1()))
    assert all(getattr(g, k) is None for k in gws1.HEALTH)
    assert g.pos_src is None and g.status_age_s is None and g.sw_major is None and g.caps == ()


def test_status_age_steps():
    for s, want, older in ((0, 0, False), (1, 0, False), (122, 122, False), (123, 122, False), (124, 124, True),
                           (10_000, 124, True)):
        g = gws1.decode(gws1.encode(GWS1(status_age_s=s)))
        assert (g.status_age_s, g.status_age_older) == (want, older), s


def test_view_never_shows_stale_or_timeless_as_connected():
    ok = GWS1("connected", "ok", "ok", "connected", "online", "configured", 10, caps=("chat_bridge",))
    assert gws1.view(ok, 5)["host"] == gws1.CONNECTED
    assert gws1.view(ok, 290)["internet"] == gws1.CONNECTED
    assert set(gws1.view(ok, 291)[k] for k in gws1.HEALTH) == {gws1.STALE}
    assert set(gws1.view(ok, None)[k] for k in gws1.HEALTH) == {gws1.UNKNOWN}
    assert gws1.view(None, 1)["host"] == gws1.UNKNOWN
    older = GWS1("connected", "unavailable", status_age_s=500)
    v = gws1.view(gws1.decode(gws1.encode(older)), 5)
    assert v["host"] == gws1.UNKNOWN and v["radio"] == gws1.DISCONNECTED
    assert v["bridge"] == gws1.NOT_CONFIGURED and v["authenticated"] is False


@pytest.fixture(scope="module")
def cli(tmp_path_factory):
    import gws1_handheld
    exe = gws1_handheld.build(tmp_path_factory.mktemp("gws1"))

    def run(lines):
        return subprocess.run([str(exe)], input="\n".join(lines) + "\n", text=True, capture_output=True,
                              check=True).stdout.splitlines()
    return run


def test_c_decoder_matches_python_byte_for_byte(cli):
    allv = VEC["valid"] + VEC["tolerated"] + VEC["malformed"]
    out = cli([f"dec {v['hex']}" for v in allv])
    for v, got in zip(allv, out):
        try:
            g = gws1.decode(bytes.fromhex(v["hex"]))
        except GWS1Error:
            assert got.startswith("E"), v["name"]
            continue
        f = gws1.fields(bytes.fromhex(v["hex"]))
        want = [f["host"], f["radio"], f["service"], f["internet"], f["bridge"], f["pos_src"],
                65535 if g.status_age_s is None else g.status_age_s, f["caps"] & 0x7F,
                255 if g.sw_major is None else g.sw_major, 255 if g.sw_minor is None else g.sw_minor, g.boot_epoch]
        assert got.split() == [str(x) for x in want], v["name"]
