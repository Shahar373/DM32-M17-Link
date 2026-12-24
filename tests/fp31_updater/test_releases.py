# SPDX-License-Identifier: MIT
"""Import of the owner's existing FP3 image, and the local version library. HOST (synthetic images)."""
import json
import pathlib
import zipfile

import pytest

from m17link_updater import layout, library, releases, sim
from m17link_updater.errors import UpdateError
from m17link_updater.store import Store
from world import World

ROOT = pathlib.Path(__file__).resolve().parents[2]


@pytest.fixture
def image(tmp_path, rf_root):
    return sim.fixture_app(World(tmp_path / "world", rf_root).radio.st, size=40000, seed=5)


def pin(image):
    return ({"commit": "a" * 40, "profile": "m17link-fp3-full", "sha256": layout.sha256(image), "size": len(image),
             "name": "FP3 RC1"},)


def test_the_pin_is_the_approved_candidate():
    c = json.loads((ROOT / "tools" / "fp3-kit" / "candidate.json").read_text(encoding="utf-8"))["bidirectional"]
    pin, = releases.RELEASES
    assert (pin["commit"], pin["profile"], pin["sha256"]) == (c["source_commit"], c["profile"], c["image_sha256"])


@pytest.mark.parametrize("how", ["file", "folder", "zip"])
def test_import_finds_the_image_by_its_digest_and_approves_nothing(tmp_path, how, image):
    kit = tmp_path / "kit"
    kit.mkdir()
    (kit / "any-name.bin").write_bytes(image)
    (kit / "decoy.bin").write_bytes(image[::-1])
    path = {"file": kit / "any-name.bin", "folder": kit, "zip": tmp_path / "kit.zip"}[how]
    if how == "zip":
        with zipfile.ZipFile(path, "w") as z:
            for f in kit.iterdir():
                z.write(f, "M17Link-FP3/" + f.name)
    store = Store(str(tmp_path / "data"))
    sha = releases.import_release(store, str(path), pin(image))
    assert sha == layout.sha256(image) and store.load(sha)[0]["commit"] == "a" * 40
    assert not store.authorized(sha, "any-radio")


def test_anything_else_is_refused(tmp_path, image):
    p = tmp_path / "x.bin"
    p.write_bytes(image[::-1])
    with pytest.raises(UpdateError, match="unknown_release"):
        releases.import_release(Store(str(tmp_path / "data")), str(p), pin(image))


def test_library_keeps_each_radio_apart_and_separates_written_from_working(tmp_path):
    a, b = {"device_id": "a"}, {"device_id": "b"}
    first = library.keep(str(tmp_path), a, b"one")
    library.installed(a, first, man=None, artifact=None, job_id="1")
    library.observed(a, reboot="confirmed", identity="not_checked")
    second = library.keep(str(tmp_path), a, b"two")
    library.installed(a, second, man=None, artifact=None, job_id="2")
    lib = library.of(a)
    assert (lib["installed"]["image"], lib["previous"]["image"], lib["confirmed"]["image"]) == (second, first, first)
    assert library.recovery_image(a) == first and library.read(str(tmp_path), a, first) == b"one"
    library.observed(a, reboot="confirmed", identity="mismatch")
    assert library.of(a)["confirmed"]["image"] == first
    with pytest.raises(UpdateError, match="no_recovery_image"):
        library.read(str(tmp_path), b, first)                  # another radio's image is not there for this one
