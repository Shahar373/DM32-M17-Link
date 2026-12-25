# SPDX-License-Identifier: MIT
"""Session 7's review of b33054b1: S2-1 (lock folders that cannot be checked) and S2-3 (values that damage a draft).
SYNTHETIC; no port is opened."""
import errno
import json
import os

import pytest

from m17link.domain import lease as L
from m17link.domain.model import DocumentError
from m17link.domain.service import CpsService


def test_a_folder_that_cannot_be_checked_is_busy_not_absent(tmp_path, monkeypatch):
    hidden = str(tmp_path / "private" / "run")
    monkeypatch.setattr(L, "KNOWN_LOCK_DIRS", (hidden,))
    real = os.stat

    def stat(path, *a, **kw):
        if str(path) == hidden:
            raise PermissionError(errno.EACCES, "Permission denied")
        return real(path, *a, **kw)

    monkeypatch.setattr(L.os, "stat", stat)
    with pytest.raises(L.LeaseError) as e:
        L.lock_dirs()
    assert e.value.code == "lease_busy" and hidden in e.value.detail
    with pytest.raises(L.LeaseError):
        L.SerialLease("COM5", "test")


def test_a_folder_that_certainly_does_not_exist_is_left_out(tmp_path, monkeypatch):
    monkeypatch.setattr(L, "KNOWN_LOCK_DIRS", (str(tmp_path / "no" / "such"),))
    assert len(L.lock_dirs()) == 1
    named = str(tmp_path / "named-by-a-gateway")
    assert named in L.lock_dirs(extra_dirs=(named,))


def _service(tmp_path):
    s = CpsService(str(tmp_path), simulated=True)
    d = s.draft("a")
    d = s.apply("a", d["version"], "add_channel", {"channel": {"name": "One", "mode": "FM", "rx_hz": 145500000,
                                                              "tx_hz": 145500000}})
    return s, d


def _file(tmp_path, t="a"):
    return (tmp_path / t / "draft.json").read_bytes()


def _bad_inputs(s, d):
    good = json.loads(s.export_text("a", "json")[0])
    good["talkgroups"] = [{"name": "TG", "id": float("inf")}]
    contact = {"item": {"name": "X", "dmr_id": "\u00b2"}}
    yield lambda: s.import_text("a", d["version"], "csv",
                                "name,mode,rx_hz,tx_hz,ctcss_tx\nTwo,FM,145500000,145500000,nan\n", apply=True,
                                accept_errors=True)
    yield lambda: s.import_text("a", d["version"], "json", json.dumps(good), apply=True)
    yield lambda: s.apply("a", d["version"], "put_contact", contact)
    yield lambda: s.apply("a", d["version"], "set_station", {"dmr_id": float("nan")})


def test_a_bad_value_is_refused_or_harmless_and_never_damages_the_draft(tmp_path):
    s, d = _service(tmp_path)
    for attempt in _bad_inputs(s, d):
        before = _file(tmp_path)
        try:
            attempt()
        except Exception as e:                      # a refusal with a code, not a crash
            assert getattr(e, "code", None), repr(e)
            assert _file(tmp_path) == before
        d = s.draft("a")
        json.dumps(d, allow_nan=False)
        json.dumps(CpsService(str(tmp_path), simulated=True).draft("a"), allow_nan=False)


def test_a_damaged_draft_affects_only_its_radio_and_can_be_kept_aside(tmp_path):
    s, d = _service(tmp_path)
    s.save("a", d["version"])
    (tmp_path / "a" / "draft.json").write_text('{"schema": 1, "talkgroups": [Infinity]}')
    s = CpsService(str(tmp_path), simulated=True)
    rows = {r["id"]: r for r in s.targets()}
    assert rows["a"]["damaged"] and not rows["b"]["damaged"]
    with pytest.raises(DocumentError) as e:
        s.draft("a")
    assert e.value.code == "revision_corrupt"
    s.draft("b")
    after = s.discard("a", 0)
    assert [c["name"] for c in after["codeplug"]["channels"]] == ["One"]
    assert len(list((tmp_path / "a").glob("draft.json.damaged-*"))) == 1


FM = {"mode": "FM", "rx_hz": 145500000, "tx_hz": 145500000}


def _csv(s, t, text):
    d = s.draft(t)
    return s.import_text(t, d["version"], "csv", text, apply=True)


def _op(s, t, op, **args):
    return s.apply(t, s.draft(t)["version"], op, args)


def test_equal_names_are_all_kept_and_edited_one_at_a_time(tmp_path):
    s = CpsService(str(tmp_path), simulated=True)
    out = _csv(s, "a", "name,mode,rx_hz,tx_hz\nA,FM,145500000,145500000\nA,FM,145600000,145600000\n")
    names = [c["name"] for c in out["draft"]["codeplug"]["channels"]]
    assert names == ["A", "A~2"] and out["draft"]["ext"]["channels"]["A~2"]["device_name"] == "A"
    d = _op(s, "a", "update_channel", name="A~2", changes={"rx_hz": 145700000})
    assert [c["rx_hz"] for c in d["codeplug"]["channels"]] == [145500000, 145700000]
    d = _op(s, "a", "delete_channels", names=["A"])
    assert [c["name"] for c in d["codeplug"]["channels"]] == ["A~2"]
    d = _op(s, "a", "update_channel", name="A~2", changes={"name": "B"})
    assert "device_name" not in d["ext"]["channels"].get("B", {})


def test_dcs_survives_csv_and_a_partial_table_deletes_nothing(tmp_path):
    s, d = _service(tmp_path)
    _op(s, "a", "update_channel", name="One", changes={},
        ext={"dcs_tx": "D023N", "dcs_rx": "D023I", "note": "mine", "power_level": "3"})
    text = s.export_text("a", "csv")[0]
    other = CpsService(str(tmp_path / "x"), simulated=True)
    ext = _csv(other, "a", text)["draft"]["ext"]["channels"]["One"]
    assert (ext["dcs_tx"], ext["dcs_rx"], ext["note"], ext["power_level"]) == ("D023N", "D023I", "mine", "3")
    ext = _csv(s, "a", "name,mode,rx_hz,tx_hz,alias\nOne,FM,145500000,145500000,x\n")["draft"]["ext"]["channels"]["One"]
    assert (ext["dcs_tx"], ext["note"], ext["power_level"], ext["alias"]) == ("D023N", "mine", "3", "x")


def test_copy_keeps_the_targets_contacts_and_never_redirects_a_channel(tmp_path):
    s = CpsService(str(tmp_path), simulated=True)
    for t, tg_id, contact in (("a", 100, "Src"), ("b", 200, "Mine")):
        _op(s, t, "put_contact", kind="talkgroups", item={"name": "TG", "id": tg_id})
        _op(s, t, "put_contact", item={"name": contact, "kind": "M17", "address": "N0CALL"})
        _op(s, t, "add_channel", channel={"name": f"ch-{t}", **FM, "mode": "DMR", "color_code": 1, "timeslot": 1,
                                          "contact": "TG" if t == "a" else "Mine"})
    _op(s, "a", "put_profile", profile={"name": "P", "destination": "Src"})
    d = s.draft("b")
    out = s.copy_from("b", d["version"], "a", names=["ch-a"], apply=True)["draft"]["codeplug"]
    assert sorted(t["id"] for t in out["talkgroups"]) == [100, 200]
    assert next(t["id"] for t in out["talkgroups"] if t["name"] == "TG") == 200
    copied = next(c for c in out["channels"] if c["name"] == "ch-a")
    assert next(t["id"] for t in out["talkgroups"] if t["name"] == copied["contact"]) == 100
    assert [c["name"] for c in out["contacts"]] == ["Mine"]
    d = s.draft("b")
    after = s.copy_from("b", d["version"], "a", include_contacts=True, apply=True)["draft"]
    assert {c["name"] for c in after["codeplug"]["contacts"]} == {"Mine", "Src"}
    d = s.draft("b")
    s.discard("b", d["version"])


def test_copy_without_contacts_does_not_carry_their_names_in_profiles(tmp_path):
    s = CpsService(str(tmp_path), simulated=True)
    _op(s, "a", "put_contact", item={"name": "Secret", "kind": "M17", "address": "N0CALL"})
    _op(s, "a", "add_channel", channel={"name": "c", **FM})
    _op(s, "a", "put_profile", profile={"name": "P", "destination": "Secret"})
    out = s.copy_from("b", s.draft("b")["version"], "a", apply=True)
    assert "destination" not in out["draft"]["ext"]["profiles"][0]
    assert "profile_destination_not_copied" in [w["code"] for w in out["warnings"]]


def test_a_contact_rename_or_delete_reaches_the_profiles(tmp_path):
    s, _ = _service(tmp_path)
    _op(s, "a", "put_contact", item={"name": "X", "kind": "M17", "address": "N0CALL"})
    _op(s, "a", "put_profile", profile={"name": "P", "destination": "X"})
    d = _op(s, "a", "put_contact", item={"name": "Y"}, old_name="X")
    assert d["ext"]["profiles"][0]["destination"] == "Y"
    with pytest.raises(Exception) as e:
        _op(s, "a", "delete_contact", name="Y")
    assert e.value.code == "referenced"
    assert "destination" not in _op(s, "a", "delete_contact", name="Y", remove_refs=True)["ext"]["profiles"][0]


def test_a_stop_between_saving_a_revision_and_the_draft_is_recovered(tmp_path):
    s, d = _service(tmp_path)
    s.save("a", d["version"])
    d = _op(s, "a", "add_channel", channel={"name": "Two", **FM})
    s.store.commit("a", s._draft("a")["session"].doc, parent_id=d["base_revision_id"], origin="edited")
    again = CpsService(str(tmp_path), simulated=True)
    d = again.draft("a")
    assert not d["dirty"] and d["base_revision_id"] == d["head_revision_id"]
    d = _op(again, "a", "add_channel", channel={"name": "Three", **FM})
    again.save("a", d["version"])


def test_a_callsign_alone_keeps_the_dmr_id(tmp_path):
    s, _ = _service(tmp_path)
    _op(s, "a", "set_station", callsign="N0CALL", dmr_id=1234567)
    assert _op(s, "a", "set_station", callsign="N1CALL")["codeplug"]["dmr_id"] == 1234567
    assert _op(s, "a", "set_station", dmr_id=None)["codeplug"]["dmr_id"] is None


def test_a_power_byte_above_ten_is_full_power_and_says_so(tmp_path):
    from m17link.domain import codeplug_native as N
    assert N.power_level(11) == N.power_level(255) == 4
    s, _ = _service(tmp_path)
    d = s._draft("a")["session"]
    d.doc.channel_ext["One"] = {"power_level": "5", "native_power": "200"}
    assert "power_byte_full" in [i["code"] for i in s.draft("a")["issues"]]
    assert "native_power" not in _op(s, "a", "update_channel", name="One", changes={},
                                     ext={"power_level": "2"})["ext"]["channels"]["One"]


def test_the_browser_gets_a_private_file_not_the_token(tmp_path):
    from m17link_studio.manager.__main__ import handoff
    url = handoff(str(tmp_path), "http://127.0.0.1:1/#t=SECRET")
    assert url.startswith("file:") and "SECRET" not in url
    path = tmp_path / "open.html"
    assert "SECRET" in path.read_text()
    if os.name != "nt":
        assert path.stat().st_mode & 0o77 == 0


def test_a_lock_folder_that_is_a_broken_link_is_busy(tmp_path, monkeypatch):
    link = tmp_path / "run"
    try:
        link.symlink_to(tmp_path / "gone")
    except OSError:
        pytest.skip("this account cannot make links")
    monkeypatch.setattr(L, "KNOWN_LOCK_DIRS", (str(link),))
    with pytest.raises(L.LeaseError) as e:
        L.lock_dirs()
    assert e.value.code == "lease_busy"


def test_passwords_outside_the_settings_area_never_reach_a_snapshot_or_its_backup():
    import base64
    import zlib

    from m17link.domain import codeplug_import as I
    from m17link.domain import codeplug_sim as S
    from m17link.domain.codeplug_snapshot import Snapshot, read_snapshot

    planted = {0x0100: b"PROGPASS-PLANTED", 0x751C: b"PIN-4711-PLANTED"}
    memory = bytearray(S.demo_memory("N0CALL"))
    for at, value in planted.items():
        memory[at:at + len(value)] = value
    snap, _ = read_snapshot(S.SimulatedCodeplugDevice(bytes(memory)))
    text = snap.to_json()
    kept = b"".join(zlib.decompress(base64.b64decode(v)) for v in json.loads(text)["blocks"].values())
    for value in planted.values():
        assert value not in kept and value not in snap.image
    assert snap.redacted["passwords"] == 2 and 0x0000 not in snap.sums and 0x7000 not in snap.sums
    assert Snapshot.from_json(text).blocks == snap.blocks
    assert "passwords_removed" in [n["code"] for n in I.convert(snap)[1]]


def test_a_damaged_saved_revision_does_not_condemn_the_draft(tmp_path):
    s, d = _service(tmp_path)
    d = s.save("a", d["version"])
    head = next((tmp_path).rglob(f"{d['head_revision_id']}.json"))
    head.write_text("{")
    again = CpsService(str(tmp_path), simulated=True)
    d = again.draft("a")
    assert d["dirty"] and [c["name"] for c in d["codeplug"]["channels"]] == ["One"]
    again.save("a", d["version"])
    assert not again.draft("a")["dirty"]
    # both damaged: discard sets the draft aside and leaves something that can be used, twice over
    next(tmp_path.rglob(f"{again.draft('a')['head_revision_id']}.json")).write_text("{")
    (tmp_path / "a" / "draft.json").write_text("{")
    third = CpsService(str(tmp_path), simulated=True)
    after = third.discard("a", 0)
    with pytest.raises(DocumentError) as e:                       # nothing saved can be read: a refusal with a code
        third.discard("a", after["version"])
    assert e.value.code == "revision_corrupt"
    assert third.draft("a")["codeplug"]["channels"] == []


def test_an_empty_stored_name_survives_a_reload_and_a_csv(tmp_path):
    s, d = _service(tmp_path)
    s._draft("a")["session"].doc.channel_ext["One"] = {"device_name": ""}
    d = _op(s, "a", "add_channel", channel={"name": "Two", **FM})
    again = CpsService(str(tmp_path), simulated=True)
    assert again.draft("a")["ext"]["channels"]["One"]["device_name"] == ""
    text = again.export_text("a", "csv")[0]
    assert _csv(again, "a", text)["draft"]["ext"]["channels"]["One"]["device_name"] == ""


def test_demo_data_says_it_is_synthetic(tmp_path):
    s, d = _service(tmp_path)
    s.save("a", d["version"])
    assert json.loads(s.export_text("a", "json")[0])["synthetic"] is True
    assert json.loads(s.export_text("a", "backup")[0])["synthetic"] is True
    assert json.loads(next(tmp_path.rglob("revisions/*.json")).read_text())["synthetic"] is True
    s.codeplug_read("a")
    s.codeplug.wait("a")
    name = s.codeplug_status("a")["snapshots"][0]["id"]
    assert s.codeplug_snapshot("a", name)["report"]["simulated"] is True
    assert s.codeplug_load("a", s.draft("a")["version"], name)["simulated"] is True


def test_a_false_frame_start_does_not_hide_the_answer():
    import struct

    from m17link.domain import codeplug_sim as S
    from m17link.domain import codeplug_wire as W
    from m17link.domain.codeplug_snapshot import read_snapshot

    class Stream:
        def __init__(self, device):
            self.device, self.pending = device, b""

        def write(self, data):
            # a chance A5 5A in KISS traffic that announces a long frame which never comes
            self.pending += b"\xc0" + W.MAGIC + b"\x00\x00" + struct.pack("<H", 900) + b"kiss" + self.device(data)

        def read(self, n):
            out, self.pending = self.pending[:n], self.pending[n:]
            return out

    snap, _ = read_snapshot(W.StreamExchange(Stream(S.SimulatedCodeplugDevice(S.demo_memory("N0CALL"))),
                                             timeout_s=0.5))
    assert snap.config["channels"]


def test_secrets_are_counted_by_key_and_the_password_windows_are_only_the_fields():
    from m17link.domain import codeplug_native as N
    from m17link.domain import codeplug_sim as S
    from m17link.domain.codeplug_snapshot import read_snapshot

    memory = S.Memory()
    memory.secret(0x0300, b"one")
    memory.secret(0x0300, b"two")
    raw = bytearray(memory.bytes())
    raw[0x7524:0x7526] = b"\x12\x34"                                    # a key assignment next to the PIN
    snap, _ = read_snapshot(S.SimulatedCodeplugDevice(bytes(raw)))
    assert snap.redacted["secrets"] == 1
    assert snap.image[0x7524:0x7526] == b"\x12\x34" and snap.image[0x751C:0x751F] == b"\xff" * 3
    assert N.PASSWORD_WINDOWS == ((0x0100, 0x0108), (0x751C, 0x751F))
