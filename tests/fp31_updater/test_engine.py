# SPDX-License-Identifier: MIT
"""The update paths that succeed, and everything that is refused before a byte is written (SIMULATION)."""
import json
import shutil
import zipfile

import pytest

from m17link_updater import layout, manifest, sim
from m17link_updater.errors import UpdateError
from world import World


@pytest.fixture
def w(tmp_path, rf_root):
    return World(tmp_path, rf_root)


def writes(w):
    return w.radio.counts.get(0x0E, 0)


def unchanged(w, before):
    assert w.radio.images == before


def test_routine_update_writes_only_the_changed_sectors_and_reads_everything_back(w):
    before = dict(w.radio.images)
    job = w.run()
    assert job.state == "DONE" and job.verified
    assert job.result["sectors_written"] == 5 == writes(w)
    assert w.app_region() == layout.pad_app(w.v2)
    pm, old = w.radio.images["progmem"], before["progmem"]
    assert pm[:layout.APP_BASE] == old[:layout.APP_BASE]            # bootloader
    assert pm[layout.CODEC_SLOT:] == old[layout.CODEC_SLOT:]        # codec
    assert w.radio.images["q128"] == before["q128"]                 # calibration and data
    assert job.result["current"]["commit"] == sim.commit_of(1)
    assert w.states()[-5:] == ["WRITING", "VERIFYING", "WAIT_RESTART", "CHECKING", "DONE"]
    assert w.radio.sessions == 1                                    # one power-on from identification to read-back
    assert w.store.installed_versions(w.record["device_id"]) == [w.sha2]


def test_previous_version_can_be_selected(w):
    assert w.run().state == "DONE"
    job = w.run(sha="v1")
    assert job.state == "DONE" and w.app_region() == layout.pad_app(w.v1)
    assert job.result["current"]["sha256"] == w.sha2
    assert w.store.installed_versions(w.record["device_id"]) == [w.sha1, w.sha2]


def test_installing_what_is_there_writes_nothing_and_still_verifies(w):
    job = w.run(sha="v1")
    assert job.state == "DONE" and job.verified and job.result["sectors_written"] == 0


def test_unknown_current_application_is_saved_before_it_is_replaced(w):
    other = sim.fixture_app(w.radio.st, seed=77, size=50000)
    pm = w.radio.images["progmem"]
    w.radio.images["progmem"] = pm[:layout.APP_BASE] + layout.pad_app(other) + pm[layout.CODEC_SLOT:]
    job = w.run()
    assert job.state == "DONE" and job.result["current"] is None
    kept = w.data / "images" / w.record["device_id"] / (layout.sha256(layout.pad_app(other)) + ".app-region.bin")
    assert kept.read_bytes() == layout.pad_app(other)              # kept, and not offered as a way back (S8-44)
    back = w.run("recover", sha="before")
    assert (back.state, back.error["code"]) == ("ABORTED", "no_recovery_image")


def test_restore_stock_from_the_radios_own_backup_and_then_no_routine_update(tmp_path, rf_root):
    w = World(tmp_path, rf_root)
    shutil.rmtree(tmp_path / "kit")
    w.registry.import_kit(w.radio.kit_folder(str(tmp_path / "kit"), stock=True), "B", codec_valid=w.tool.codec_slot_valid)
    job = w.run("restore_stock")
    assert job.state == "DONE", job.error
    assert w.radio.images["progmem"][layout.APP_BASE:layout.APP_BASE + 4] == layout.VENDOR_WORD
    again = w.run()
    assert again.state == "ABORTED" and again.error["code"] in ("codec_missing", "initial_install_required")


def test_config_backup_reads_the_data_flash_and_claims_no_restore(w):
    job = w.run("config_backup")
    assert job.state == "DONE", job.error
    rec = w.registry.get(w.record["device_id"])["data_backup"]
    assert rec["restorable"] is False and rec["sha256"] == layout.sha256(w.radio.images["q128"])
    assert writes(w) == 0


def test_identify_only(w):
    before = dict(w.radio.images)
    job = w.run("identify")
    assert job.state == "DONE" and job.result["current"]["sha256"] == w.sha1 and writes(w) == 0
    unchanged(w, before)


# ---- refusals: the radio is not written -----------------------------------------------------------------
def refused(w, job, code, before):
    assert (job.state, job.error["code"], job.error["outcome"]) == ("ABORTED", code, "not_started"), job.error
    assert not job.touched and writes(w) == 0
    unchanged(w, before)


def test_wrong_radio_on_the_cable(tmp_path, rf_root):
    w = World(tmp_path, rf_root)
    other = sim.SimRadio(w.tool, "A", seed=3)
    w.registry.import_kit(other.kit_folder(str(tmp_path / "kit-a")), "A")
    w.engine.port_factory = other.port                              # radio A plugged into the same cable and port
    before = dict(other.images)
    job = w.run()
    assert job.error["code"] == "wrong_radio" and job.state == "ABORTED" and other.images == before


def test_unregistered_radio(w, rf_root):
    other = sim.SimRadio(w.tool, "B", seed=4)                       # same chips and address, another calibration
    w.engine.port_factory = other.port
    job = w.run()
    assert job.error["code"] == "unknown_device" and job.state == "ABORTED"


def test_two_records_for_one_radio_are_ambiguous(w):
    twin = dict(w.record, device_id="00000000-0000-4000-8000-0000000000ff", label="A")
    w.registry.save(twin)
    before = dict(w.radio.images)
    refused(w, w.run(), "ambiguous_device", before)


def test_import_refuses_a_second_radio_with_the_same_calibration(w, tmp_path):
    twin = sim.SimRadio(w.tool, "B")
    w.record["label"] = "A"
    w.registry.save(w.record)
    with pytest.raises(UpdateError, match="ambiguous_device"):
        w.registry.import_kit(twin.kit_folder(str(tmp_path / "again")), "B")


def test_wrong_hardware_revision_other_chip(w):
    w.radio.ids["q128"] = bytes.fromhex("684018")
    before = dict(w.radio.images)
    refused(w, w.run(), "unknown_device", before)


def test_wrong_revision_other_bootloader(w):
    pm = w.radio.images["progmem"]
    w.radio.images["progmem"] = b"\x55" * 4096 + pm[4096:]
    before = dict(w.radio.images)
    refused(w, w.run(), "revision_mismatch", before)


def test_artifact_for_other_chips(w):
    app = sim.fixture_app(w.radio.st, seed=8, size=1000)
    sha = w.store.add(*sim.artifact(app, 8, data_flash_jedec=["852018"]))
    w.store.authorize(sha, w.record["device_id"], sha[-8:])
    before = dict(w.radio.images)
    refused(w, w.run(sha=sha), "incompatible", before)
    assert w.radio.sessions == 0


def test_another_data_format_is_refused(w):
    app = sim.fixture_app(w.radio.st, seed=8, size=1000)
    sha = w.store.add(*sim.artifact(app, 8, data_format="fp4"))
    w.store.authorize(sha, w.record["device_id"], sha[-8:])
    before = dict(w.radio.images)
    refused(w, w.run(sha=sha), "data_format_change", before)


def test_image_for_another_board(w):
    app = layout.RF_WORD + b"RadioFoundry\0" + b"x" * 5000
    sha = w.store.add(*sim.artifact(app, 8))
    w.store.authorize(sha, w.record["device_id"], sha[-8:])
    before = dict(w.radio.images)
    refused(w, w.run(sha=sha), "incompatible", before)


def test_not_authorized_and_typed_confirmation(tmp_path, rf_root):
    w = World(tmp_path, rf_root, authorize=False)
    before = dict(w.radio.images)
    refused(w, w.run(), "not_authorized", before)
    with pytest.raises(UpdateError, match="confirmation_mismatch"):
        w.store.authorize(w.sha2, w.record["device_id"], "00000000")
    assert w.radio.sessions == 0


@pytest.mark.parametrize("how", ["blank", "damaged", "other"])
def test_codec_slot(w, how):
    pm, a = w.radio.images["progmem"], layout.CODEC_SLOT
    slot = {"blank": b"\xff" * (layout.PROGMEM - a), "damaged": pm[a:a + 500] + b"\0" * 8 + pm[a + 508:],
            "other": sim.codec_slot(99)}[how]
    slot += b"\xff" * (layout.PROGMEM - a - len(slot))
    w.radio.images["progmem"] = pm[:a] + slot
    before = dict(w.radio.images)
    refused(w, w.run(), "codec_changed" if how == "other" else "codec_missing", before)


def test_maker_firmware_needs_the_first_install(w):
    pm = w.radio.images["progmem"]
    w.radio.images["progmem"] = pm[:layout.APP_BASE] + layout.VENDOR_WORD + b"\x11" * 100 + pm[layout.APP_BASE + 104:]
    before = dict(w.radio.images)
    refused(w, w.run(), "initial_install_required", before)


def test_port_contention(w):
    release = w.leases.acquire("COM4", "another program")
    before = dict(w.radio.images)
    refused(w, w.run(), "port_busy", before)
    assert w.radio.sessions == 0
    release.release()
    assert w.run().state == "DONE"


def test_missing_or_modified_tool(tmp_path, rf_root):
    from m17link_updater.tool import FlashTool
    copy = tmp_path / "rf"
    shutil.copytree(rf_root, copy, ignore=shutil.ignore_patterns(".git"))
    assert FlashTool(str(copy)).problems() == []
    (copy / "stub" / "zlib.py").write_text("raise SystemExit('planted')\n")
    assert FlashTool(str(copy)).problems() == ["unlisted code: stub/zlib.py"]
    (copy / "stub" / "zlib.py").unlink()
    with open(copy / "stub" / "stubtool.py", "a") as f:
        f.write("\n# changed\n")
    with pytest.raises(UpdateError, match="tool_unavailable"):
        FlashTool(str(copy)).modules()
    assert not FlashTool(None).describe()["available"]


# ---- packages ---------------------------------------------------------------------------------------
def package(tmp_path, man, app, name="p.zip"):
    p = tmp_path / name
    with zipfile.ZipFile(p, "w") as z:
        z.writestr("manifest.json", json.dumps(man))
        z.writestr("app.bin", app)
    return str(p)


def test_local_package(w, tmp_path):
    man, app = sim.artifact(sim.fixture_app(w.radio.st, seed=12, size=900), 9)
    assert w.store.add_package(package(tmp_path, man, app)) == man["application"]["sha256"]


@pytest.mark.parametrize("damage,code", [
    ("flip", "integrity_mismatch"), ("short", "integrity_mismatch"), ("branch_commit", "package_corrupt"),
    ("merged", "package_corrupt"), ("stock", "package_corrupt"), ("zip", "package_corrupt"), ("no_app", "package_corrupt")])
def test_corrupt_package(w, tmp_path, damage, code):
    man, app = sim.artifact(sim.fixture_app(w.radio.st, seed=12, size=900), 9)
    if damage == "flip":
        app = app[:100] + bytes([app[100] ^ 1]) + app[101:]
    elif damage == "short":
        app = app[:-1]
    elif damage == "branch_commit":
        man["commit"] = "develop"
    elif damage in ("merged", "stock"):
        app = app + b"\xff" * (layout.APP_REGION - len(app)) + b"codec" if damage == "merged" else layout.VENDOR_WORD + app[4:]
        man["application"] = {"sha256": layout.sha256(app), "size": len(app)}
    p = package(tmp_path, man, app)
    if damage == "zip":
        open(p, "wb").write(b"PK\x03\x04 cut off")
    if damage == "no_app":
        with zipfile.ZipFile(p, "w") as z:
            z.writestr("manifest.json", json.dumps(man))
    with pytest.raises(UpdateError) as e:
        w.store.add_package(p)
    assert e.value.code == code


def test_stored_artifact_changed_on_disk_is_refused(w):
    p = w.data / "artifacts" / w.sha2 / "app.bin"
    p.write_bytes(p.read_bytes()[:-1] + b"\0")
    before = dict(w.radio.images)
    job = w.run()
    assert job.error["code"] in ("integrity_mismatch", "package_corrupt") and job.state == "ABORTED"
    unchanged(w, before)
    assert manifest.SCHEMA == "fp31.artifact"
