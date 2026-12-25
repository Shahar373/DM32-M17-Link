# SPDX-License-Identifier: MIT
"""The enabling model: every stored format, validation, diff, revisions. SYNTHETIC data."""
import json
from pathlib import Path

import pytest

from m17link import cps
from m17link.domain import csvio, he, limits, model, revision, validate
from m17link.domain.diff import diff
from m17link.domain.model import Document, DocumentError

FIX = Path(__file__).parent / "fixtures"


def bad(issues):
    """Errors other than the Hebrew names of the fixtures, which the radio cannot store (tested below)."""
    return [i for i in validate.errors(issues) if i.code != "name_unsupported"]


def load(name):
    return Document.from_text((FIX / name).read_text(encoding="utf-8"))


@pytest.mark.parametrize("name", ["codeplug_v1.json", "codeplug_v2.json", "backup_v1.m17bak.json",
                                  "revision_v1.json"])
def test_every_stored_format_loads_and_is_valid_apart_from_hebrew_names(name):
    doc = load(name)
    assert "ערוץ בית" in doc.names()
    issues = validate.validate(doc)
    assert not bad(issues)
    assert "name_unsupported" in {i.code for i in validate.errors(issues)}


def test_v2_document_gets_no_new_keys_so_an_older_reader_still_works():
    rev = json.loads((FIX / "revision_v1.json").read_text(encoding="utf-8"))
    assert cps.Codeplug.from_json(json.dumps(rev["codeplug"])).digest() == rev["digest"]
    backup = (FIX / "backup_v1.m17bak.json").read_text(encoding="utf-8")
    assert cps.read_backup(backup)[0].channels     # the released reader, unchanged


def test_tampered_backup_and_newer_revision_are_refused():
    d = json.loads((FIX / "backup_v1.m17bak.json").read_text(encoding="utf-8"))
    d["ext"]["profiles"][0]["can"] = 9
    with pytest.raises(DocumentError) as e:
        Document.from_text(json.dumps(d))
    assert e.value.code == "backup_corrupt"
    r = json.loads((FIX / "revision_v1.json").read_text(encoding="utf-8"))
    r["version"] = 2
    with pytest.raises(DocumentError) as e:
        Document.from_text(json.dumps(r))
    assert e.value.code == "version_newer"


@pytest.mark.parametrize("text", ["", "[]", "{", '{"schema":"m17link-cps","version":9}',
                                  '{"schema":"m17link-cps","version":2,"channels":[{"bogus":1}]}',
                                  '{"schema":"m17link-cps","version":2,"channels":[{"name":1,"rx_hz":1}]}',
                                  '{"schema":"m17link-cps","version":2,"zones":["x"]}',
                                  '{"schema":"fp31.config","version":1}'])
def test_malformed_files_raise_a_coded_error_only(text):
    with pytest.raises(DocumentError):
        Document.from_text(text)


def test_invalid_configuration_is_reported_with_codes_that_have_hebrew():
    doc = load("codeplug_v2.json")
    doc.codeplug.channels += [cps.Channel("M17 Lab", 1, 2, "M17", "Max", can=99, contact="bad!call"),
                              cps.Channel("air", 118_000_000, 118_000_000, "FM")]
    doc.codeplug.zones.append({"name": "x", "channels": ["gone", "gone"]})
    doc.codeplug.scan_lists.append({"name": "s", "channels": ["gone"], "priority": "other"})
    doc.channel_ext["gone"] = {"link_mode": "fm"}
    doc.channel_ext["ערוץ בית"] = {"link_mode": "dmr", "profile": "nope"}
    codes = {i.code for i in validate.validate(doc)}
    assert {"name_duplicate", "rx_out_of_range", "tx_out_of_range", "power_invalid", "m17_can",
            "m17_destination_invalid", "airband_mode", "rx_only_has_tx", "unknown_channel", "zone_duplicate_member",
            "scan_list_priority", "link_mode_mismatch", "unknown_profile"} <= codes
    assert codes <= set(he.MESSAGES)
    assert "⁦zzz⁩" in he.message("zzz")


def test_every_code_in_the_sources_has_hebrew():
    import ast
    codes = set()
    for name, at in (("cps.py", 2), ("domain/validate.py", 1)):   # where the code stands in each `_issue`
        for n in ast.walk(ast.parse((Path(cps.__file__).parent / name).read_text(encoding="utf-8"))):
            if isinstance(n, ast.Call) and getattr(n.func, "id", "") == "_issue" and isinstance(n.args[at], ast.Constant):
                codes.add(n.args[at].value)
    assert len(codes) > 30 and not codes - set(he.MESSAGES), codes - set(he.MESSAGES)


def test_capabilities_disable_a_mode_without_making_the_file_invalid():
    doc = load("codeplug_v2.json")
    doc.channel_ext["ערוץ בית"] = {"link_mode": "hd_live"}
    codes = lambda caps: {i.code for i in validate.validate(doc, capabilities=caps) if i.params.get("link_mode")}
    assert codes(None) == {"capability_unknown"}
    assert codes({5, 6}) == {"capability_missing"}
    assert codes({18, 19, 40}) == set()
    assert not bad(validate.validate(doc, capabilities=set()))


def test_unknown_limits_are_not_enforced_and_a_published_table_is():
    doc = load("codeplug_v2.json")
    assert "channels_max" in limits.UNKNOWN.unverified()
    table = limits.load(json.dumps({"schema": "fp31.limits", "version": 1, "channels_max": 3,
                                    "name_bytes_max": 8, "zone_channels_max": 1, "source": "SYNTHETIC"}))
    codes = {i.code for i in validate.validate(doc, limits=table)}
    assert {"limit_exceeded", "name_bytes"} <= codes


def test_large_channel_set():
    """The most the radio holds: 1024 channels in zones of 80. One more, or a larger zone, is refused."""
    doc = Document(cps.Codeplug(callsign="N0CALL", channels=[
        cps.Channel(f"ch {n}", 433_000_000 + n * 100, None) for n in range(1024)]))
    doc.codeplug.zones = [{"name": f"z{i}", "channels": doc.names()[i:i + 80]} for i in range(0, 1024, 80)]
    assert not validate.errors(validate.validate(doc))
    assert Document.from_text(doc.codeplug.to_json()).names() == doc.names()
    over = doc.copy()
    over.codeplug.channels.append(cps.Channel("one more", 433_000_000, None))
    over.codeplug.zones = [{"name": "all", "channels": over.names()}]
    over_codes = [i.params["limit"] for i in validate.errors(validate.validate(over)) if i.code == "limit_exceeded"]
    assert sorted(over_codes) == [80, 1024]
    assert diff(doc, doc.copy())["empty"]


def test_diff_by_name_shows_fields_order_and_extensions():
    a = load("backup_v1.m17bak.json")
    b = a.copy()
    b.codeplug.channels[0].power = "High"
    b.codeplug.channels.reverse()
    del b.codeplug.scan_lists[0]
    b.channel_ext["ערוץ בית"]["link_mode"] = "m17_1600"
    b.codeplug.callsign = "N1CALL"
    d = diff(a, b)
    ch = d["kinds"]["channels"]
    assert ch["reordered"] and not ch["added"] and not ch["removed"]
    assert {(c["name"], f["field"]) for c in ch["changed"] for f in c["fields"]} == \
        {("Local FM", "power"), ("ערוץ בית", "link_mode")}
    assert d["kinds"]["scan_lists"]["removed"] == ["Lab scan"]
    assert d["settings"][0]["field"] == "callsign"
    assert not d["empty"]


def test_revisions_conflict_instead_of_overwriting(tmp_path):
    store, doc = revision.RevisionStore(str(tmp_path)), load("codeplug_v2.json")
    first = store.commit("a", doc, parent_id=None, origin="imported")
    second = store.commit("a", doc, parent_id=first["revision_id"], origin="edited")
    with pytest.raises(revision.Conflict):
        store.commit("a", doc, parent_id=first["revision_id"], origin="edited")   # stale
    assert store.head_id("a") == second["revision_id"]
    assert [r["revision_id"] for r in store.history("a")] == [second["revision_id"], first["revision_id"]]
    assert store.head_id("b") is None


@pytest.mark.parametrize("bad", ["../x", "a/b", "", ".."])
def test_identifiers_never_become_paths(tmp_path, bad):
    store = revision.RevisionStore(str(tmp_path))
    for call in (lambda: store.head_id(bad), lambda: store.get("a", bad), lambda: store.read_backup("a", bad)):
        with pytest.raises(DocumentError):
            call()


def test_backups_are_verified_and_a_damaged_one_is_marked(tmp_path):
    store, doc = revision.RevisionStore(str(tmp_path)), load("backup_v1.m17bak.json")
    b = store.backup("a", doc, "before")
    assert store.read_backup("a", b["id"]).to_dict() == doc.to_dict()
    (tmp_path / "a" / "backups" / "20000101T000000Z-bad.m17bak.json").write_text("{", encoding="utf-8")
    assert [r["ok"] for r in store.backups("a")] == [True, False]


def test_hebrew_csv_round_trip_with_bom_and_mixed_direction():
    doc = load("backup_v1.m17bak.json")
    doc.codeplug.channels[0].name = "ממסר 2 TX=ק'"
    doc.channel_ext["ממסר 2 TX=ק'"] = {"note": "תדר 433.5 MHz, \"ראשי\""}
    text = csvio.export_channels(doc)
    assert text.startswith("\ufeffname,")
    chans, ext, errs = csvio.parse_channels(text)
    assert not errs
    assert chans == doc.codeplug.channels
    assert ext == {k: v for k, v in doc.channel_ext.items() if v}


def test_csv_without_the_needed_columns_is_refused():
    with pytest.raises(DocumentError) as e:
        csvio.parse_channels("שם,תדר\nא,1\n")
    assert e.value.code == "csv_header"


def test_c8_example_of_the_coordination_package_loads():
    ex = Path(__file__).resolve().parents[2] / "docs" / "fp31" / "examples" / "config_revision.json"
    assert Document.from_text(ex.read_text(encoding="utf-8")).names() == ["M17 test"]
    assert model.LINK_MODES[-1] == "unknown"


def test_the_firmware_table_refuses_what_the_radio_cannot_store():
    doc = model.Document.from_text((FIX / "codeplug_v2.json").read_text(encoding="utf-8"))
    doc.codeplug.channels[0].name = "ממסר"
    doc.codeplug.channels[0].rx_hz += 5
    codes = {i.code for i in validate.validate(doc)}
    assert {"name_unsupported", "freq_step"} <= codes
    assert limits.storable_name("Local FM") and not limits.storable_name("é") and not limits.storable_name("בית")


def test_the_alias_stays_on_the_computer_and_travels_in_csv():
    doc = model.Document.from_text((FIX / "codeplug_v2.json").read_text(encoding="utf-8"))
    first = doc.codeplug.channels[0].name
    doc.channel_ext[first] = {"alias": "ממסר הצפון"}
    assert "ממסר הצפון" not in doc.codeplug.to_json()
    _, ext, errs = csvio.parse_channels(csvio.export_channels(doc))
    assert not errs and ext[first]["alias"] == "ממסר הצפון"


def test_our_table_matches_the_one_session_3_publishes():
    path = FIX.parents[2] / "docs" / "fp31" / "s3" / "data" / "cps_limits.json"
    if not path.is_file():
        pytest.skip("Session 3's cps_limits.json is not in this branch yet")
    theirs = limits.load(path.read_text(encoding="utf-8"))
    for key in ("channels_max", "zones_max", "zone_channels_max", "contacts_max", "name_bytes_max",
                "scan_lists_supported", "freq_step_hz"):
        assert getattr(theirs, key) == getattr(limits.DM32, key), key


def _channels(n, name=lambda i: f"c{i}"):
    return [cps.Channel(name(i), 433_000_000 + i * 100) for i in range(n)]


def _limit_hits(doc, table=limits.DM32):
    return [(i.params.get("object"), i.params["limit"]) for i in validate.validate(doc, limits=table)
            if i.code in ("limit_exceeded", "name_bytes", "name_length", "m17_can") and "limit" in i.params]


@pytest.mark.parametrize("zones,over", [(68, []), (69, [("zone", 68)])])
def test_zone_count_boundary(zones, over):
    doc = Document(cps.Codeplug(callsign="N0CALL", channels=_channels(1),
                                zones=[{"name": f"z{i}", "channels": ["c0"]} for i in range(zones)]))
    assert _limit_hits(doc) == over


def test_current_and_old_zone_records():
    chans = _channels(81)
    doc = lambda n: Document(cps.Codeplug(callsign="N0CALL", channels=chans,
                                          zones=[{"name": "z", "channels": [c.name for c in chans[:n]]}]))
    codes = lambda n, t: {i.code for i in validate.validate(doc(n), limits=t)}
    assert not codes(16, limits.DM32) & {"zone_over_legacy", "limit_exceeded"}
    assert "zone_over_legacy" in codes(17, limits.DM32) and "limit_exceeded" not in codes(80, limits.DM32)
    assert "limit_exceeded" in codes(81, limits.DM32)
    assert "limit_exceeded" not in codes(16, limits.DM32.legacy_zones())
    assert "limit_exceeded" in codes(17, limits.DM32.legacy_zones())


def test_name_length_and_shared_contact_table_boundaries():
    named = lambda s: Document(cps.Codeplug(callsign="N0CALL", channels=[cps.Channel(s, 433_000_000)]))
    codes = lambda d: {i.code for i in validate.validate(d)}
    assert not codes(named("x" * 16)) & {"name_bytes", "name_length"}
    assert {"name_bytes", "name_length"} <= codes(named("x" * 17))
    mixed = Document(cps.Codeplug(callsign="N0CALL", channels=_channels(1),
                                  contacts=[{"name": f"m{i}", "kind": "M17", "address": "N0CALL"} for i in range(1000)],
                                  talkgroups=[{"name": f"t{i}", "id": i + 1} for i in range(24)]))
    assert not _limit_hits(mixed)
    mixed.codeplug.talkgroups.append({"name": "one more", "id": 99})
    assert ("contact", 1024) in _limit_hits(mixed)


def test_radio_power_level_is_separate_from_low_mid_high_and_unknown_values_survive():
    doc = Document(cps.Codeplug(callsign="N0CALL", channels=[cps.Channel("u", 433_000_000, 433_000_000, power="Mid")]))
    assert list(limits.DM32.power_labels(433_000_000))[-1] == "8W" and limits.DM32.power_vhf[-1] == "9W"
    for level in "12345":
        doc.channel_ext["u"] = {"power_level": level}
        assert "power_level_unknown" not in {i.code for i in validate.validate(doc)}
    doc.channel_ext["u"] = {"power_level": "7", "future_key": "x", "future_number": 3}
    issues = validate.validate(doc)
    assert "power_level_unknown" in {i.code for i in issues} and not validate.errors(issues)
    again = Document.from_text(model.make_backup(doc))
    assert again.channel_ext == doc.channel_ext and again.codeplug.channels[0].power == "Mid"
    _, ext, errs = csvio.parse_channels(csvio.export_channels(doc))
    assert not errs and ext["u"]["power_level"] == "7"
    assert '"power_level"' not in doc.codeplug.to_json()


def test_hebrew_device_names_only_with_a_firmware_that_says_so():
    from dataclasses import replace
    doc = Document(cps.Codeplug(callsign="N0CALL", channels=[cps.Channel("ממסר", 433_000_000)]))
    codes = lambda t: {i.code for i in validate.validate(doc, limits=t)}
    assert "name_unsupported" in codes(limits.DM32)
    future = replace(limits.DM32, utf8_names=True)
    assert "name_unsupported" not in codes(future)
    doc.codeplug.channels[0].name = "א" * 9                    # 18 bytes: still the byte limit
    assert "name_bytes" in codes(future)


@pytest.mark.parametrize("count,over", [(255, False), (256, True)])
def test_m17_channel_count_boundary(count, over):
    chans = [cps.Channel(f"c{i}", 433_000_000 + i * 100, mode="M17", can=0) for i in range(count)]
    hits = [i for i in validate.validate(Document(cps.Codeplug(callsign="N0CALL", channels=chans)))
            if i.code == "limit_exceeded"]
    assert bool(hits) is over


def test_device_names_are_ascii_only():
    assert limits.storable_name("Relay 70cm") and not limits.storable_name("中继") and not limits.storable_name("ממסר")
