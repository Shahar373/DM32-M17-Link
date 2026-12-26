# SPDX-License-Identifier: MIT
"""Session 7's findings F1 (a saved revision is verified whole) and F4 (the radio's limit of DMR IDs). SYNTHETIC."""
import json

import pytest

from m17link.domain.model import Document, DocumentError
from m17link.domain.revision import Conflict  # noqa: F401
from m17link.domain.service import CpsService
from m17link.domain.validate import errors, validate

FM = {"name": "One", "mode": "FM", "rx_hz": 145500000, "tx_hz": 145500000}
LIMIT, ALL_CALL = 16776415, 16777215


def _op(s, op, **args):
    return s.apply("a", s.draft("a")["version"], op, args)


def _saved(tmp_path):
    s = CpsService(str(tmp_path), simulated=True)
    _op(s, "add_channel", channel=FM, ext={"note": "mine", "power_level": "2"})
    d = s.save("a", s.draft("a")["version"])
    return s, d["head_revision_id"], next(tmp_path.rglob(f"{d['head_revision_id']}.json"))


def _change(path, fn):
    rev = json.loads(path.read_text(encoding="utf-8"))
    fn(rev)
    path.write_text(json.dumps(rev), encoding="utf-8")


@pytest.mark.parametrize("name,fn,code", [
    ("changed extension", lambda r: r["ext"]["channels"]["One"].update(power_level="5"), "revision_corrupt"),
    ("changed digest", lambda r: r.update(ext_digest="0" * 64), "revision_corrupt"),
    ("missing digest", lambda r: r.pop("ext_digest"), "revision_corrupt"),
    ("newer format", lambda r: r.update(version=2), "version_newer"),
    ("newer extension", lambda r: r["ext"].update(tx_permission=True), "version_newer"),
    ("newer profile key", lambda r: r["ext"]["profiles"].append({"name": "P", "squelch": 3}), "version_newer"),
    ("newer codeplug key", lambda r: r["codeplug"].update(roaming=[]), "version_newer"),
])
def test_a_revision_that_cannot_be_verified_is_refused_and_nothing_is_prepared(tmp_path, name, fn, code):
    s, rid, path = _saved(tmp_path)
    s.codeplug_read("a")
    s.codeplug.wait("a")
    native = next(tmp_path.rglob("*.m17cp.json"))
    _change(path, fn)
    before = {p: p.read_bytes() for p in (path, native, tmp_path / "a" / "draft.json")}
    d = s.draft("a")
    for attempt in (lambda: s.store.get("a", rid), lambda: s.restore("a", d["version"], f"revision:{rid}"),
                    lambda: s.write_preview("a", "operator"),
                    lambda: s.write("a", d["version"], device_id="x", device_digest="x", token="x", operator="o")):
        with pytest.raises(DocumentError) as e:
            attempt()
        assert e.value.code == code, name
    assert all(p.read_bytes() == b for p, b in before.items())
    assert not list((tmp_path / "a" / "backups").glob("*")) if (tmp_path / "a" / "backups").exists() else True


def test_an_untouched_revision_still_verifies(tmp_path):
    s, rid, _ = _saved(tmp_path)
    assert s.store.get("a", rid)["revision_id"] == rid
    assert s.write_preview("a", "operator")["diff"] is not None      # the revision verifies: a preview is made


def _codes(doc):
    return [(i.code, i.params.get("object")) for i in errors(validate(doc))]


@pytest.mark.parametrize("value,ok", [(1, True), (LIMIT, True), (LIMIT + 1, False), (ALL_CALL, False), (2**32, False)])
def test_the_station_id_stops_at_the_radios_limit_and_is_never_cut(tmp_path, value, ok):
    s = CpsService(str(tmp_path), simulated=True)
    _op(s, "add_channel", channel=FM)
    d = _op(s, "set_station", callsign="N0CALL", dmr_id=value)
    assert d["codeplug"]["dmr_id"] == value
    assert ("dmr_id_range" in [i["code"] for i in d["issues"]]) is not ok
    assert (s.write_preview("a", "operator")["token"] is not None) is ok


GROUP_MAX = ALL_CALL - 1


def _bad(**kw):
    return {c for c, _ in _codes(Document.from_codeplug_dict({"schema": "m17link-cps", "version": 2,
                                                              "callsign": "N0CALL", **kw}))}


@pytest.mark.parametrize("value,ok", [(0, False), (1, True), (LIMIT + 1, True), (GROUP_MAX, True),
                                      (ALL_CALL, False), (1.5, False)])
def test_a_talkgroup_may_use_everything_below_all_call(value, ok):
    assert ("talkgroup_id" not in _bad(talkgroups=[{"name": "TG", "id": value}])) is ok


@pytest.mark.parametrize("value,ok", [(0, False), (1, True), (LIMIT, True), (LIMIT + 1, False),
                                      (GROUP_MAX, False), (ALL_CALL, False)])
def test_a_private_contact_stops_where_the_station_id_does(value, ok):
    bad = _bad(contacts=[{"name": "P", "kind": "DMR", "address": str(value)}])
    assert ("contact_dmr_address" not in bad) is ok


@pytest.mark.parametrize("value,ok", [(ALL_CALL, True), (GROUP_MAX, False), (1, False), (ALL_CALL + 1, False)])
def test_all_call_is_its_own_type_with_its_own_address(value, ok):
    bad = _bad(contacts=[{"name": "All", "kind": "DMR", "address": str(value), "all_call": True}])
    assert ("contact_dmr_address" not in bad) is ok


def test_the_all_call_mark_does_not_follow_an_edit(tmp_path):
    s = CpsService(str(tmp_path), simulated=True)
    s.store.commit("a", Document.from_codeplug_dict({"schema": "m17link-cps", "version": 2, "contacts": [
        {"name": "All", "kind": "DMR", "address": str(ALL_CALL), "all_call": True}]}), parent_id=None, origin="imported")
    d = _op(s, "put_contact", item={"name": "Everyone"}, old_name="All")
    assert d["codeplug"]["contacts"][0]["all_call"] is True
    d = _op(s, "put_contact", item={"address": "1234"}, old_name="Everyone")
    assert "all_call" not in d["codeplug"]["contacts"][0]


def test_the_hebrew_message_names_the_limit():
    from m17link.domain import he
    assert "16776415" in he.MESSAGES["dmr_id_range"] and "16776415" in he.MESSAGES["contact_dmr_address"]
    assert str(GROUP_MAX) in he.MESSAGES["talkgroup_id"]
