# SPDX-License-Identifier: MIT
"""Regression tests for Session 8's CPS findings (docs/fp31/s8 on review/fp31-independent-s8). SYNTHETIC memory."""
import csv
import hashlib
import io

import pytest

from m17link import cps
from m17link.domain import codeplug_import as I
from m17link.domain import csvio
from m17link.domain import codeplug_native as N
from m17link.domain import codeplug_sim as S
from m17link.domain import codeplug_snapshot as P
from m17link.domain import adapters as A
from m17link.domain.adapters import unwritable
from m17link.domain.model import Document
from m17link.domain.service import CpsService
from m17link.domain.validate import validate


def _read(memory):
    return P.read_snapshot(S.SimulatedCodeplugDevice(memory))[0]


# ---- S8-10: the timeslot of a contact --------------------------------------------------------------------------------
def _with_timeslot(value):
    m = S.Memory()
    m.channel(1, "One", 145_500_000)
    m.contact(1, "TG", 0, 777)
    m.contact(2, "Friend", 1, 1234)
    for i in (1, 2):
        m.image[N.CONTACTS_AT + 24 * (i - 1) + 0x17] = value
    return _read(m.bytes())


def test_the_timeslot_of_a_contact_is_in_the_model():
    for stored, shown in ((0, 1), (2, 2), (4, 1), (1, None), (3, None), (0xFF, None)):
        doc, _ = I.convert(_with_timeslot(stored))
        assert doc.codeplug.talkgroups[0]["timeslot"] == shown
        assert doc.codeplug.contacts[0].get("timeslot") == shown


def test_a_changed_timeslot_is_listed_by_the_comparison():
    a, b = _with_timeslot(0), _with_timeslot(2)
    r = P.compare(a, b)
    assert not r["empty"]
    assert [(c["id"], c["fields"]) for c in r["kinds"]["contacts"]["changed"]] == [
        (1, [{"field": "timeslot", "old": 1, "new": 2}]), (2, [{"field": "timeslot", "old": 1, "new": 2}])]


def test_any_other_changed_byte_of_a_contact_is_listed_too():
    a, b = _with_timeslot(0), _with_timeslot(4)          # both slot 1: only an unnamed bit differs
    r = P.compare(a, b)
    assert [c["fields"][0]["field"] for c in r["kinds"]["contacts"]["changed"]] == ["other_bytes", "other_bytes"]


def test_the_frozen_radio_config_is_unchanged_by_this():
    snap = _with_timeslot(2)
    assert snap.config["version"] == 1 and all("timeslot" not in c for c in snap.config["contacts"])


# ---- S8-11: a simulated write must not say "done" for what it dropped ------------------------------------------------
FM = {"name": "One", "mode": "FM", "rx_hz": 145_500_000, "tx_hz": 145_500_000}


def _op(s, op, **args):
    return s.apply("a", s.draft("a")["version"], op, args)


def _service(tmp_path):
    s = CpsService(str(tmp_path), simulated=True)
    s.read_radio("a", s.draft("a")["version"])         # start from what the radio holds: its active channel stays
    return s


def _write(s):
    s.save("a", s.draft("a")["version"])
    p = s.write_preview("a", "op")
    r = s.write("a", s.draft("a")["version"], device_id=p["device_id"], device_digest=p["device_digest"],
                token=p["token"] or "none", operator="op")
    return p, r


@pytest.mark.parametrize("ext", [{"dcs_tx": "D023N"}, {"dcs_rx": "D023I"}, {"device_name": "Other"}])
def test_what_cannot_be_written_is_refused_not_dropped(tmp_path, ext):
    s = _service(tmp_path)
    _op(s, "add_channel", channel=FM, ext=ext)
    held = s.adapters["a"].read()[0].codeplug.digest()
    p, r = _write(s)
    assert p["token"] is None and "unwritable_setting" in [i["code"] for i in p["issues"]]
    assert r["outcome"] == "not_started" and r["code"] == "unwritable_setting"
    assert s.adapters["a"].read()[0].codeplug.digest() == held


def test_what_stays_on_the_computer_by_design_is_still_written(tmp_path):
    s = _service(tmp_path)
    _op(s, "add_channel", channel=FM, ext={"alias": "ממסר", "note": "n", "power_level": "2"})
    p, r = _write(s)
    assert r["outcome"] == "done" and p["local_only"]["alias"] == 1 and p["local_only"]["power_level"] == 1


def test_an_empty_stored_name_and_a_raw_power_byte_would_be_lost_too():
    doc = Document.from_codeplug_dict({"schema": "m17link-cps", "version": 2, "channels": [dict(FM)]})
    doc.channel_ext["One"] = {"device_name": "", "native_power": "200"}
    assert sorted(k for _, k in unwritable(doc)) == ["device_name", "native_power"]


# ---- S8-14: a backup without its secrets is named as what it is ------------------------------------------------------
def test_blocks_without_the_secrets_are_not_offered_as_the_whole_configuration():
    snap = _read(S.demo_memory("SHAHAR-1"))              # it holds a secret key, which the reader removes
    got = I.serialize(snap, I.convert(snap)[0])
    assert isinstance(got, I.RedactedImage) and not got.complete and got.removed["secrets"] == 1
    assert not hasattr(got, "blocks") and not isinstance(got, dict)      # nothing a writer could take as whole
    assert got.kept_blocks == snap.blocks


def test_a_configuration_that_held_no_secret_is_whole():
    m = S.Memory()
    m.channel(1, "One", 145_500_000)
    snap = _read(m.bytes())
    got = I.serialize(snap, I.convert(snap)[0])
    assert isinstance(got, I.WholeImage) and got.complete and got.blocks == snap.blocks


# ---- S8-15: one approval, one write ----------------------------------------------------------------------------------
def _approved(s):
    _op(s, "add_channel", channel=FM)
    s.save("a", s.draft("a")["version"])
    return s.write_preview("a", "op")


def _send(s, p, token=None, operator="op"):
    return s.write("a", s.draft("a")["version"], device_id=p["device_id"], device_digest=p["device_digest"],
                   token=token or p["token"], operator=operator)


def test_a_token_cannot_be_computed(tmp_path):
    s = _service(tmp_path)
    p = _approved(s)
    doc = s.store.head("a")
    cp = Document.from_dict(doc).codeplug
    forged = hashlib.sha256((hashlib.sha256(f"approve-write:op:{cp.digest()}".encode()).hexdigest()
                             + f":{p['device_id']}:{p['device_digest']}").encode()).hexdigest()
    assert _send(s, p, token=forged)["code"] == "approval_required" and forged != p["token"]
    assert s.write_preview("a", "op")["token"] != p["token"]


def test_an_approval_is_used_once_even_after_the_radio_is_put_back(tmp_path):
    s = _service(tmp_path)
    p = _approved(s)
    radio = s.adapters["a"]
    before, _ = radio.read()
    assert _send(s, p)["outcome"] == "done"
    radio.write(before)                                  # the owner puts the old configuration back
    assert _send(s, p)["code"] == "approval_required"


def test_an_approval_expires_and_belongs_to_one_operator_and_one_content(tmp_path):
    now = [100.0]
    s = _service(tmp_path)
    s.approvals.clock = lambda: now[0]
    p = _approved(s)
    now[0] += 301
    assert _send(s, p)["code"] == "approval_required"
    p = s.write_preview("a", "op")
    assert _send(s, p, operator="other")["code"] == "approval_required"
    p = s.write_preview("a", "op")
    _op(s, "add_channel", channel={**FM, "name": "Two"}, ext={"note": "added after the approval"})
    assert _send(s, p)["code"] == "approval_required"


# ---- S8-16: small points ---------------------------------------------------------------------------------------------
def _issues(**channel):
    doc = Document.from_codeplug_dict({"schema": "m17link-cps", "version": 2, "channels": [{**FM, **channel}]})
    return {(i.code, i.level) for i in validate(doc)}


@pytest.mark.parametrize("tone,expected", [(29.9, "error"), (30.0, "warning"), (66.9, "warning"), (67.0, None),
                                           (254.1, None), (300.0, "warning"), (300.1, "error")])
def test_a_stored_ctcss_tone_is_not_refused_for_being_unusual(tone, expected):
    got = [level for code, level in _issues(ctcss_tx=tone) if code.startswith("ctcss")]
    assert got == ([expected] if expected else [])


def test_the_length_of_an_alias_is_checked_by_the_service_too(tmp_path):
    s = _service(tmp_path)
    d = _op(s, "add_channel", channel=FM, ext={"alias": "א" * 40})
    assert "alias_too_long" not in [i["code"] for i in d["issues"]]
    d = _op(s, "add_channel", channel={**FM, "name": "Two"}, ext={"alias": "א" * 41})
    assert "alias_too_long" in [i["code"] for i in d["issues"]]


@pytest.mark.parametrize("text", ["=1+1", "+1", "-2", "@SUM(A1)", "\t=x", "'=kept"])
def test_a_csv_cell_is_never_a_formula_and_comes_back_as_it_was(text):
    doc = Document.from_codeplug_dict({"schema": "m17link-cps", "version": 2, "channels": [{**FM, "name": text}]})
    doc.channel_ext[text] = {"note": text}
    out = csvio.export_channels(doc)
    cells = [c for row in csv.reader(io.StringIO(out.lstrip("\ufeff"))) for c in row]
    assert not [c for c in cells if c[:1] in ("=", "+", "-", "@", "\t", "\r") and c != "@ALL"]
    channels, ext, errors = csvio.parse_channels(out)
    assert not errors and channels[0].name == text and ext[text]["note"] == text


def test_contact_csv_is_safe_too_and_all_call_stays_readable():
    cp = cps.Codeplug(contacts=[{"name": "=cmd", "kind": "M17", "address": "@ALL"}])
    out = cp.list_to_csv("contacts")
    assert "'=cmd" in out and ",@ALL" in out
    back = cps.Codeplug()
    assert back.list_from_csv("contacts", out) == [] and back.contacts == cp.contacts


# ---- S2-18, the remaining point: true is not a DMR ID ----------------------------------------------------------------
@pytest.mark.parametrize("value", [True, False])
def test_a_boolean_is_neither_a_dmr_target_nor_a_station_id(value):
    cp = cps.Codeplug(callsign="N0CALL", dmr_id=value,
                      talkgroups=[{"name": "TG", "id": value}],
                      contacts=[{"name": "Friend", "kind": "DMR", "address": value}])
    codes = {i.code for i in cps.validate(cp) if i.level == "error"}
    assert {"dmr_id_range", "talkgroup_id", "contact_dmr_address"} <= codes


# ---- S8-16: a damaged M17 tag (rule from S3: RadioFoundry codeplug_tag.c parse()) ------------------------------------
@pytest.mark.parametrize("length, counts", [(5, False), (8, False), (9, True)])
def test_a_tag_cut_inside_its_announced_fallback_is_no_tag(length, counts):
    m = S.Memory()
    m.channel(1, "Tagged", 433_500_000)                                  # FM that may transmit
    m.tag(1, "Tagged")
    key, value = m.keys.pop()
    value = value[:4] + bytes([value[4] | 4]) + bytes(8)                 # flag 4: a fallback channel is announced
    m.keys.append((key, value[:length]))
    c = _read(m.bytes()).config["channels"][0]
    assert (c["mode"], c["rx_only"], c.get("stale_tag", False)) == (("m17", False, False) if counts else ("fm", False, True))


# ---- S8-72: two properties that no test held (mutations M5 and M6 of Session 8's candidate 3 review) -----------------
def test_an_approval_does_not_survive_a_change_outside_the_codeplug():
    """S8-15: bound to the whole document, so also to what stays on the computer (names, notes)."""
    doc = Document.from_codeplug_dict({"schema": "m17link-cps", "version": 2, "channels": [dict(FM)]})
    approvals, who = A.Approvals(), ("op", "radio", "digest")
    token = approvals.issue(doc, *who)
    doc.channel_ext[FM["name"]] = {"note": "added after the approval"}
    assert not approvals.take(token, doc, *who)
    assert approvals.take(approvals.issue(doc, *who), doc, *who)          # and unchanged it is accepted


@pytest.mark.parametrize("header", [b"not a settings area", b"RFKV\x02"])      # damaged, and a newer format
def test_a_backup_with_a_left_out_settings_area_is_not_whole(header):
    """S8-14: the area was not kept at all, though no secret was counted in it."""
    m = S.Memory()
    m.channel(1, "One", 145_500_000)
    image = bytearray(m.bytes())
    image[N.SETTINGS_BLOCK:N.SETTINGS_BLOCK + len(header)] = header
    snap = _read(bytes(image))
    assert snap.redacted["dropped"] and not snap.redacted["passwords"]
    got = I.serialize(snap, I.convert(snap)[0])
    assert isinstance(got, I.RedactedImage) and not got.complete and got.removed["dropped"]
