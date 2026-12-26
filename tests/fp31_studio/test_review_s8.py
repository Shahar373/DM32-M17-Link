# SPDX-License-Identifier: MIT
"""Regression tests for Session 8's CPS findings (docs/fp31/s8 on review/fp31-independent-s8). SYNTHETIC memory."""
import hashlib

import pytest

from m17link.domain import codeplug_import as I
from m17link.domain import codeplug_native as N
from m17link.domain import codeplug_sim as S
from m17link.domain import codeplug_snapshot as P
from m17link.domain.adapters import unwritable
from m17link.domain.model import Document
from m17link.domain.service import CpsService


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
    for stored, shown in ((1, 1), (2, 2), (0xFF, None), (0, None)):
        doc, _ = I.convert(_with_timeslot(stored))
        assert doc.codeplug.talkgroups[0]["timeslot"] == shown
        assert doc.codeplug.contacts[0].get("timeslot") == shown


def test_a_changed_timeslot_is_listed_by_the_comparison():
    a, b = _with_timeslot(1), _with_timeslot(2)
    r = P.compare(a, b)
    assert not r["empty"]
    assert [(c["id"], c["fields"]) for c in r["kinds"]["contacts"]["changed"]] == [
        (1, [{"field": "timeslot", "old": 1, "new": 2}]), (2, [{"field": "timeslot", "old": 1, "new": 2}])]


def test_any_other_changed_byte_of_a_contact_is_listed_too():
    a, b = _with_timeslot(3), _with_timeslot(4)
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
