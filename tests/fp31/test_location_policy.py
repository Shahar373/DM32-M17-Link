# SPDX-License-Identifier: MIT
"""The four location switches (docs/fp31/LOCATION_POLICY.md, contract C13). HOST."""
import itertools
import json
import pathlib

import pytest
from m17link.location_policy import DISPLAY, EXPORT, SHARE, STORE, USES, LocationPolicy, load, save, withhold

DOC = json.loads((pathlib.Path(__file__).parents[2] / "docs/fp31/examples/location_policy.json").read_text())


def test_the_vectors_are_whole_and_hold():
    seen = {(tuple(v["switches"][u] for u in USES), v["station_allows"]) for v in DOC["allows"]}
    assert seen == set(itertools.product(itertools.product((True, False), repeat=4), (True, False)))
    for v in DOC["allows"]:
        p = LocationPolicy(**v["switches"])
        assert {u: p.allows(u, v["station_allows"]) for u in USES} == v["allows"]
        # said again without the module: display follows its switch, the others need the station's word too
        assert v["allows"] == {u: v["switches"][u] and (u == DISPLAY or v["station_allows"]) for u in USES}
    for v in DOC["read"]:
        assert {k: getattr(LocationPolicy.read(v["stored"]), k) for k in USES} == v["read"]


@pytest.mark.parametrize("damaged", [None, {}, [], "on", 1, *({k: x} for k in USES[1:] for x in (1, "true", "on", None, [True]))])
def test_nothing_but_true_is_consent(damaged):
    p = LocationPolicy.read(damaged)
    assert not (p.store_history or p.external_sharing or p.export_coordinates)


def test_one_switch_changes_one_switch():
    for u, start in itertools.product(USES, itertools.product((True, False), repeat=4)):
        old = LocationPolicy(*start)
        new = old.change(**{u: not getattr(old, u)})
        assert [k for k in USES if getattr(old, k) != getattr(new, k)] == [u]
    for wrong in ({"share": True}, {STORE: 1}, {STORE: "true"}):
        with pytest.raises(ValueError):
            LocationPolicy().change(**wrong)
    with pytest.raises(ValueError):
        LocationPolicy().allows("live")


def test_a_restored_backup_switches_nothing_on():
    everything = LocationPolicy(True, True, True, True)
    p, asked = LocationPolicy().restored(everything.to_dict())
    assert p == LocationPolicy() and asked == [STORE, SHARE, EXPORT]
    assert everything.restored(LocationPolicy(False).to_dict()) == (LocationPolicy(False), [])


def test_withheld_is_said_and_is_not_no_position():
    d = {"station": "A", "position": {"lat": 31.95, "lon": 35.05, "age_s": 3}, "gateway": {"latitude": 1.5, "bearing_deg": 7, "distance_m": 9},
         "track": [{"last_lat": 2.5, "t": 1}], "geometry": {"type": "Point", "coordinates": [35.05, 31.95]}, "none": {"lat": None, "lon": None},
         "latency_ms": 4, "platform": "x", "flat": 5}
    w = withhold(d)
    assert w["position"] == {"lat": None, "lon": None, "age_s": 3, "position_withheld": True}
    assert w["track"] == [{"last_lat": None, "t": 1, "position_withheld": True}] and w["geometry"]["coordinates"] is None
    assert w["gateway"] == {"latitude": None, "bearing_deg": None, "distance_m": None, "position_withheld": True}
    assert "position_withheld" not in w["none"] and (w["latency_ms"], w["platform"], w["flat"]) == (4, "x", 5)
    assert d["position"]["lat"] == 31.95                                     # the original is not touched


def test_the_file_beside_the_database(tmp_path, monkeypatch):
    assert load(tmp_path) == LocationPolicy() and load(tmp_path, LocationPolicy(store_history=True)).store_history
    save(tmp_path, LocationPolicy(external_sharing=True))
    assert load(tmp_path, LocationPolicy(store_history=True)) == LocationPolicy(external_sharing=True)   # a person's word wins over the file's
    before = (tmp_path / "location_policy.json").read_bytes()
    monkeypatch.setattr("os.replace", lambda *a: (_ for _ in ()).throw(OSError(28, "no space")))
    with pytest.raises(OSError):
        save(tmp_path, LocationPolicy(store_history=True))
    assert [(p.name, p.read_bytes()) for p in tmp_path.iterdir()] == [("location_policy.json", before)]
    for damaged in ("", "{", "null", "[]", "\x00\x00", '"on"', "[" * 100_000):
        (tmp_path / "location_policy.json").write_text(damaged)
        assert not any(load(tmp_path, LocationPolicy(store_history=True)).allows(u) for u in USES), damaged[:20]


def test_a_switch_is_not_a_coordinate():
    """Found by tools/fp31/location_run.py: with display off, the settings said null for the export switch itself."""
    d = {**LocationPolicy(local_display=False, export_coordinates=True).to_dict(), "contains_coordinates": False, "lat": 31.9}
    assert withhold(d) == {**d, "lat": None, "position_withheld": True}
