# SPDX-License-Identifier: MIT
"""Regression tests for Session 8's CPS findings (docs/fp31/s8 on review/fp31-independent-s8). SYNTHETIC memory."""
from m17link.domain import codeplug_import as I
from m17link.domain import codeplug_native as N
from m17link.domain import codeplug_sim as S
from m17link.domain import codeplug_snapshot as P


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
