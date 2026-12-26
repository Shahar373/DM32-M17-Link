# SPDX-License-Identifier: MIT
"""The read-only codeplug reader on SYNTHETIC memory and a simulated radio. No port, no radio."""
import json
import struct
from pathlib import Path

import pytest

from m17link.domain import codeplug_import as I
from m17link.domain import codeplug_native as N
from m17link.domain import codeplug_sim as S
from m17link.domain import codeplug_snapshot as P
from m17link.domain import codeplug_wire as W
from m17link.domain import he
from m17link.domain.copyab import copy_config
from m17link.domain.service import CpsService
from m17link.domain.validate import validate

GOLDEN = json.loads((Path(__file__).parent / "fixtures" / "s3_radio_config_golden.json").read_text(encoding="utf-8"))
SECRET = b"SYNTHETIC-KEY-00"


def read(memory, **kw):
    dev = S.SimulatedCodeplugDevice(memory)
    snap, stats = P.read_snapshot(dev, **kw)
    return dev, snap, stats


@pytest.mark.parametrize("case", sorted(GOLDEN["cases"]))
def test_same_answer_as_session_3s_reference_reader(case):
    c = GOLDEN["cases"][case]
    assert N.decode(S.demo_memory("SHAHAR-1", **c["args"])) == c["decoded"]


def test_only_info_sums_and_read_can_be_built():
    for op in range(3, 256):
        with pytest.raises(PermissionError):
            W.request(op, b"", 1)
    dev, _, stats = read(S.demo_memory("SHAHAR-1"))
    assert set(dev.ops) == {0, 1, 2} and stats["requests"] == len(dev.ops)


def test_every_kept_byte_is_the_radios_and_progress_is_counted():
    plain = S.Memory()
    plain.channel(1, "A", 145_500_000)
    seen = []
    memory = plain.bytes()
    _, snap, _ = read(memory, progress=lambda *a: seen.append(a))
    assert snap.image == N.image_of({a: memory[a:a + W.BLOCK] for a in W.BLOCKS})
    assert [s for s, _, _ in seen][:2] == ["discover", "sums"] and seen[-1][0] == "verify"
    assert [d for s, d, _ in seen if s == "blocks"] == list(range(len(W.BLOCKS)))


def test_secrets_exist_nowhere_after_a_read():
    memory = S.demo_memory("SHAHAR-1")
    assert SECRET in memory
    _, snap, _ = read(memory)
    text = snap.to_json()
    everything = snap.image + json.dumps([snap.config, I.report(snap)]).encode()
    for block in P.Snapshot.from_json(text).blocks.values():
        everything += block
    assert SECRET not in everything and SECRET.hex().encode() not in everything
    assert snap.redacted["secrets"] == 1 and snap.config["settings_area"]["secrets"] == 1
    assert W.SETTINGS_BLOCK not in snap.sums                       # nor a CRC that says something about them
    assert snap.config["callsign"] == "SHAHAR-1" and N.decode(snap.image)["settings_area"]["state"] == "valid"
    # outside the secret's bytes and the area's CRC the block is the radio's
    was, now = memory[W.SETTINGS_BLOCK:W.SETTINGS_BLOCK + W.BLOCK], snap.blocks[W.SETTINGS_BLOCK]
    at = was.index(SECRET)
    assert [i for i in range(W.BLOCK) if was[i] != now[i] and not (at <= i < at + len(SECRET) or 8 <= i < 12)] == []


@pytest.mark.parametrize("magic,state", [(b"XXXX\x01", "bad"), (b"RFKV\x07", "newer")])
def test_an_unreadable_settings_area_is_not_kept(magic, state):
    memory = bytearray(S.demo_memory("SHAHAR-1"))
    memory[W.SETTINGS_BLOCK:W.SETTINGS_BLOCK + 5] = magic
    _, snap, _ = read(bytes(memory))
    assert snap.config["settings_area"]["state"] == state and SECRET not in snap.image
    assert snap.redacted["dropped"] and "settings_area_unreadable" in {n["code"] for n in I.report(snap)["notes"]}


def test_leftovers_behind_the_settings_entries_are_removed():
    memory = bytearray(S.demo_memory("SHAHAR-1"))
    memory[W.SETTINGS_BLOCK + 0x800:W.SETTINGS_BLOCK + 0x810] = SECRET
    _, snap, _ = read(bytes(memory))
    assert SECRET not in snap.image and snap.redacted["leftover"]


def test_native_values_survive_the_model():
    _, snap, _ = read(S.demo_memory("SHAHAR-1"))
    cfg = {c["number"]: c for c in snap.config["channels"]}
    doc, notes = I.convert(snap)
    codes = {n["code"] for n in notes}
    by = {c.name: c for c in doc.codeplug.channels}
    assert bytes.fromhex(cfg[2]["record"])[0x29] == 0x5A                      # a byte no format names
    assert (cfg[2]["tx_tone"], cfg[2]["rx_tone"]) == ("D023N", "D023I")
    assert doc.channel_ext["Repeater"]["dcs_tx"] == "D023N" and by["Repeater"].ctcss_tx is None
    assert by["Local FM"].ctcss_tx == 88.5 and "tone_dcs_kept" in codes
    assert (by["Airband"].mode, by["Airband"].tx_hz, by["Radio 88"].mode) == ("AM-RX", None, "WFM-RX")
    assert cfg[4]["mode"] == "fm"                                             # not stored: chosen by frequency
    assert cfg[6]["power_stored"] == 255 and doc.channel_ext["Simplex"]["native_power"] == "255"
    assert doc.channel_ext["Simplex"]["power_level"] == "5" and "power_level" not in doc.channel_ext["Airband"]
    assert doc.channel_ext["Simplex~7"] == {"native_number": "7", "device_name": "Simplex", "power_level": "2"}
    assert doc.codeplug.zones[0]["channels"] == ["M17 Home", "M17 All", "Local FM", "Repeater"]
    assert by["DMR TG 425"].contact == "Israel" and by["M17 Home"].contact == "N0CALL" and by["M17 All"].contact == "@ALL"
    issues = I.report(snap)["issues"]
    assert [(i["level"], i["code"], i["params"]["name"]) for i in issues] == [("warning", "power_byte_full", "Simplex")]


def test_duplicate_and_empty_names_keep_numbers_apart():
    m = S.Memory()
    for n in (1, 2, 3):
        m.channel(n, "Sixteen chars!!!", 145_500_000)
    m.zone(0, "Z", [3, 1])
    m.zone(1, "Z", [2])
    for i in (1, 2):
        m.contact(i, "Same", 0, 100 + i)
    _, snap, _ = read(m.bytes())
    doc, notes = I.convert(snap)
    assert doc.names() == ["Sixteen chars!!!", "Sixteen chars!~2", "Sixteen chars!~3"]
    assert [z["name"] for z in doc.codeplug.zones] == ["Z", "Z~2"]
    assert doc.codeplug.zones[0]["channels"] == ["Sixteen chars!~3", "Sixteen chars!!!"]
    assert [t["name"] for t in doc.codeplug.talkgroups] == ["Same", "Same~2"]
    assert [n["params"]["object"] for n in notes if n["code"] == "name_renumbered"] == ["contact", "channel", "channel", "zone"]


@pytest.mark.parametrize("legacy,per", [(False, 80), (True, 16)])
def test_both_zone_formats(legacy, per):
    m = S.Memory(legacy_zones=legacy)
    for n in range(1, per + 1):
        m.channel(n, f"C{n}", 145_500_000)
    m.zone(67, "Last", list(range(1, per + 1)))
    _, snap, _ = read(m.bytes())
    z, = snap.config["zones"]
    assert (snap.config["zone_channels_max"], z["slot"], len(z["channels"])) == (per, 67, per)
    assert I.limits_for(snap).zone_channels_max == per
    assert ("zones_old_format" in {n["code"] for n in I.report(snap)["notes"]}) == legacy


def test_full_capacity():
    m = S.Memory()
    for n in range(1, 1025):
        m.channel(n, f"Ch {n}", 145_000_000 + n * 12_500)
    for z in range(68):
        m.zone(z, f"Zone {z}", list(range(z + 1, z + 81)))
    for i in range(1, 1025):
        m.contact(i, f"C{i}", 0, i)
    _, snap, stats = read(m.bytes())
    r = I.report(snap)
    assert r["counts"] == {"channels": 1024, "zones": 68, "contacts": 1024, "rx_lists": 0}
    assert [i for i in r["issues"] if i["level"] == "error"] == []
    assert stats["requests"] < 400
    assert I.serialize(snap, I.convert(snap)[0]).blocks == snap.blocks


def test_limits_of_the_firmware_are_applied_to_what_was_read():
    m = S.Memory()
    m.identity(callsign="N0CALL")
    for n in range(1, 256):                               # 255 tags fill the settings area to the last byte
        m.m17(n, f"M{n}", 433_475_000)
    m.keys = [k for k in m.keys if k[0] != N.CALLSIGN_KEY]
    _, snap, _ = read(m.bytes())
    assert I.report(snap)["m17_channels"] == 255 and snap.config["settings_area"]["bytes"] == 4080
    doc, _ = I.convert(snap)
    doc.codeplug.channels.append(type(doc.codeplug.channels[0])("one more", 433_475_000, 433_475_000, "M17", can=0))
    assert "limit_exceeded" in {i.code for i in validate(doc, limits=I.limits_for(snap))}


def test_a_codeplug_the_radio_would_hide_is_reported():
    m = S.Memory()
    m.channel(1, "good", 145_500_000)
    m.channel(2, b"\x90\x91", 145_500_000)
    _, snap, _ = read(m.bytes())
    assert not snap.config["shown_by_radio"]
    assert "radio_hides_codeplug" in {n["code"] for n in I.report(snap)["notes"]}


def test_round_trip_of_an_unchanged_configuration_is_byte_identical():
    memory = S.demo_memory("SHAHAR-1")
    _, snap, _ = read(memory)
    doc, _ = I.convert(snap)
    assert I.serialize(snap, doc).kept_blocks == snap.blocks          # secrets removed: not the whole configuration
    again = P.Snapshot.from_json(snap.to_json())
    assert again.blocks == snap.blocks and again.sha256 == snap.sha256
    assert I.serialize(again, I.convert(again)[0]).kept_blocks == snap.blocks
    assert [a for a in W.BLOCKS if snap.blocks[a] != memory[a:a + W.BLOCK]] == [W.SETTINGS_BLOCK]     # the secret
    host_only = doc.copy()
    host_only.channel_ext["Repeater"]["alias"] = "ממסר"
    host_only.codeplug.scan_lists.append({"name": "mine", "channels": ["Repeater"], "priority": None})
    assert I.serialize(snap, host_only).kept_blocks == snap.blocks
    changed = doc.copy()
    changed.codeplug.channels[0].rx_hz += 12_500
    with pytest.raises(I.NotSerializable) as e:
        I.serialize(snap, changed)
    assert e.value.changes == ["channels"] and e.value.code == "write_not_enabled"


@pytest.mark.parametrize("harm", ["block", "digest", "schema", "version", "truncated", "bomb"])
def test_a_damaged_backup_is_refused(harm):
    import base64
    import zlib
    _, snap, _ = read(S.demo_memory("SHAHAR-1"))
    d = json.loads(snap.to_json())
    key = f"{0x3000:06x}"
    if harm == "block":
        d["blocks"][key] = base64.b64encode(zlib.compress(b"\0" * W.BLOCK)).decode()
    elif harm == "bomb":
        d["blocks"][key] = base64.b64encode(zlib.compress(b"\0" * 10_000_000)).decode()
    elif harm == "digest":
        d["config_digest"] = "0" * 64
    elif harm == "schema":
        d["schema"] = "other"
    elif harm == "version":
        d["version"] = 2
    text = json.dumps(d)
    with pytest.raises(W.ReadError) as e:
        P.Snapshot.from_json(text[:-20] if harm == "truncated" else text)
    assert e.value.code in ("backup_corrupt", "file_unknown", "version_newer")


def test_compare_names_what_changed_and_sees_unnamed_bytes():
    def mem(**kw):
        m = S.Memory()
        m.channel(1, "A", 145_500_000, **kw)
        m.channel(2, "B", 145_600_000)
        return m.bytes()
    _, a, _ = read(mem())
    _, same, _ = read(mem())
    assert P.compare(a, same)["empty"] and P.compare(a, same)["bytes_identical"]
    _, b, _ = read(mem(power=8))
    d = P.compare(a, b)
    assert d["kinds"]["channels"]["changed"][0]["fields"] == [{"field": "power_stored", "old": 1, "new": 8}]
    _, c, _ = read(mem(extra={0x29: 7}))
    assert P.compare(a, c)["kinds"]["channels"]["changed"][0]["fields"][0]["field"] == "other_bytes"
    dev = S.SimulatedCodeplugDevice(mem(power=8))
    assert a.compare_sums(W.Reader(dev).sums())["changed_blocks"] == [0x3000]
    assert a.compare_sums(W.Reader(S.SimulatedCodeplugDevice(mem())).sums())["unchanged"]


def test_every_failure_has_a_hebrew_sentence_and_yields_nothing():
    memory = S.demo_memory("SHAHAR-1")

    def fails(code, **attrs):
        dev = S.SimulatedCodeplugDevice(memory)
        for k, v in attrs.items():
            setattr(dev, k, v)
        with pytest.raises(W.ReadError) as e:
            P.read_snapshot(dev)
        assert e.value.code == code and code in he.MESSAGES

    def change_after_first_sums(dev, op, addr):
        if op == W.READ and addr == 0x3000:
            dev.memory[0x3790] ^= 1

    def change_at_the_end(dev, op, addr):
        if op == W.READ and addr == W.BLOCKS[-1]:
            dev.memory[0x100] ^= 1
    fails("read_changed", on_request=change_after_first_sums)
    fails("read_changed", on_request=change_at_the_end)
    fails("read_busy", status=3)
    fails("read_refused", status=7)
    fails("read_unsupported", status=1)
    fails("format_unsupported", info_version=2)
    fails("read_timeout", silent_after=20)
    with pytest.raises(W.ReadError) as e:
        P.read_snapshot(S.SimulatedCodeplugDevice(memory), cancel=lambda: True)
    assert e.value.code == "read_cancelled"


def test_damaged_frames_and_data_are_refused():
    memory = S.demo_memory("SHAHAR-1")

    def harmed(edit):
        dev = S.SimulatedCodeplugDevice(memory)

        def exchange(q):
            r = bytearray(dev(q))
            return edit(q, r)
        with pytest.raises(W.ReadError) as e:
            P.read_snapshot(exchange)
        return e.value.code

    def flip_crc(q, r):
        r[-1] ^= 1
        return bytes(r)

    def wrong_data(q, r):
        if q[6] != W.READ or r[11] == 2:
            return bytes(r)
        payload = bytearray(r[6:-2])
        payload[-1] ^= 0x55
        return W.frame(r[2], r[3], bytes(payload))
    assert harmed(flip_crc) == "read_frame"
    assert harmed(wrong_data) == "read_block_damaged"


def test_frames_are_found_in_a_stream_that_also_carries_kiss():
    memory = S.demo_memory("SHAHAR-1")

    class Stream:
        def __init__(self):
            self.dev, self.data = S.SimulatedCodeplugDevice(memory), b""

        def write(self, q):
            stale = W.frame(W.DL_CODEPLUG | 0x80, q[3] - 1, b"\0old")
            self.data += b"\xC0\x00kiss\xA5\xC0" + stale + b"\xA5\x5A\x00\x00\xff\xff" + self.dev(q) + b"\xC0"

        def read(self, n):
            out, self.data = self.data[:7], self.data[7:]
            return out
    snap, _ = P.read_snapshot(W.StreamExchange(Stream()))
    assert snap.config == read(memory)[1].config
    ticks = iter(range(100))

    class Silent:
        write = staticmethod(lambda q: None)
        read = staticmethod(lambda n: b"")
    with pytest.raises(W.ReadError) as e:
        P.read_snapshot(W.StreamExchange(Silent(), clock=lambda: next(ticks)))
    assert e.value.code == "read_timeout"


# ---- in the service ---------------------------------------------------------------------------------------------
def done(service, t):
    service.codeplug_read(t)
    status = service.codeplug.wait(t)
    assert status["job"]["state"] == "done", status["job"]
    return status["snapshots"][0]["id"]


def test_read_load_export_and_compare_through_the_service(tmp_path):
    s = CpsService(str(tmp_path), simulated=True)
    first = done(s, "a")
    assert s.codeplug_status("a")["job"]["step"] == "saved"
    preview = s.codeplug_load("a", 1, first)
    assert not preview["applied"] and s.draft("a")["version"] == 1
    d = s.codeplug_load("a", 1, first, apply=True)["draft"]
    assert len(d["codeplug"]["channels"]) == 9 and d["active_channel"] is None and d["dirty"]
    d = s.apply("a", d["version"], "update_channel", {"name": "Repeater", "changes": {}, "ext": {"alias": "ממסר"}})
    again = s.codeplug_load("a", d["version"], first, apply=True)["draft"]
    assert again["ext"]["channels"]["Repeater"]["alias"] == "ממסר"
    second = done(s, "a")
    assert s.codeplug_compare("a", first, second)["bytes_identical"]
    text, _ = s.codeplug_export("a", first)
    assert P.Snapshot.from_json(text).config["callsign"] == "SHAHAR-1"
    assert s.codeplug_snapshot("a", first)["report"]["counts"]["channels"] == 9
    for bad in ("../x", "nope", first + "/.."):
        with pytest.raises(W.ReadError):
            s.codeplug_export("a", bad)


def test_local_scan_lists_stay_when_a_read_is_loaded(tmp_path):
    s = CpsService(str(tmp_path), simulated=True)
    sid = done(s, "a")
    s.codeplug_load("a", 1, sid, apply=True)
    draft = s._draft("a")["session"].doc
    draft.codeplug.scan_lists = [{"name": "mine", "channels": ["Repeater", "gone"], "priority": "gone"}]
    out = s.codeplug_load("a", s.draft("a")["version"], sid, apply=True)["draft"]
    assert out["codeplug"]["scan_lists"] == [{"name": "mine", "channels": ["Repeater"], "priority": None}]


def test_a_failed_job_saves_nothing_and_says_why(tmp_path):
    s = CpsService(str(tmp_path), simulated=True)
    s.codeplug.devices["a"].status = 3
    s.codeplug_read("a")
    st = s.codeplug.wait("a")
    assert st["job"]["state"] == "failed" and st["job"]["code"] == "read_busy" and st["job"]["message_he"]
    assert st["snapshots"] == []


def test_the_read_takes_the_exclusive_lock(tmp_path):
    s = CpsService(str(tmp_path), simulated=True)
    with s._lease("a"):
        s.codeplug_read("a")
        assert s.codeplug.wait("a")["job"]["code"] == "lease_busy"


def test_a_real_radio_cannot_be_read_yet_and_nothing_writes(tmp_path):
    s = CpsService(str(tmp_path))
    assert s.codeplug_status("a") == {"available": False, "reason": "read_not_validated", "simulated": False,
                                      "job": {"state": "idle"}, "snapshots": []}
    with pytest.raises(W.ReadError) as e:
        s.codeplug_read("a")
    assert e.value.code == "read_not_validated" and not s.targets()[0]["device"]["can_write"]


def test_copy_a_to_b_does_not_take_record_numbers(tmp_path):
    _, snap, _ = read(S.demo_memory("SHAHAR-1"))
    source, _ = I.convert(snap)
    out, _ = copy_config(source, source)
    assert all("native_number" not in e and "native_power" not in e for e in out.channel_ext.values())
