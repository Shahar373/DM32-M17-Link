# SPDX-License-Identifier: MIT
"""Phase 18A.2: the offline backup analyzer, tested only on SYNTHETIC images built by synth_images.py."""
import hashlib
import json
import os
import shutil
import subprocess
import sys

import pytest

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.abspath(os.path.join(HERE, "..", ".."))
TOOL = os.path.join(ROOT, "tools", "storage-analysis")
sys.path.insert(0, HERE)
sys.path.insert(0, TOOL)

import analyze_backup as ab  # noqa: E402
import ownership  # noqa: E402
import synth_images as si  # noqa: E402


def write(path, data):
    with open(path, "wb") as fh:
        fh.write(data)
    return path


def snapshot(path):
    st = os.stat(path)
    with open(path, "rb") as fh:
        return hashlib.sha256(fh.read()).hexdigest(), st.st_size, st.st_mtime_ns, st.st_mode


@pytest.fixture()
def hebrew_dir(tmp_path):
    d = tmp_path / "גיבוי רדיו" / "with spaces"
    d.mkdir(parents=True)
    return d


def run(args):
    return ab.main([str(a) for a in args])


def load(out):
    with open(os.path.join(out, "summary.json"), encoding="utf-8") as fh:
        return json.load(fh)


def test_ownership_map_covers_chip_and_lists_nothing_free():
    assert ownership.check()
    j = ownership.as_json()
    assert j["free_documented_bytes"] == 0
    assert sum(j["bytes_by_class"].values()) == 16 * 1024 * 1024
    assert all(r["class"] in (ownership.CU, ownership.CR, ownership.PU, ownership.UK, ownership.CF)
               for r in j["regions"])
    for r in ownership.regions():
        assert r["sources"] and r["confidence"] in ("HIGH", "MEDIUM", "LOW")
        assert r["start"] >= 0x700000 or r["class"] in (ownership.CU, ownership.CR, ownership.PU, ownership.UK)


def test_data_image_markers_and_input_unchanged(hebrew_dir):
    src = write(hebrew_dir / "q128 גיבוי.bin", bytes(si.data_image()))
    before = snapshot(src)
    out = hebrew_dir / "דוח"
    assert run([src, "--out", out]) == 0
    assert snapshot(src) == before
    rep = load(out)
    f = rep["files"][0]
    assert f["kind"] == "data" and f["size"] == si.DATA_SIZE
    assert f["sha256"] == before[0]
    found = {m["name"]: m for m in f["markers"]}
    assert found["factory calibration page (block id 2)"]["found"]
    assert "0x005000" in found["factory calibration page (block id 2)"]["detail"]
    assert "CRC good" in found["RFKV codeplug settings area"]["detail"]
    assert found["settings ring records ('OSET')"]["detail"].startswith("3 valid")
    assert "1 other" in found["settings ring records ('OSET')"]["detail"]
    assert found["sector journal J0"]["found"]
    assert found["open-firmware custom data ('OpenGD77')"]["found"]
    assert "2 records" in found["DMR ID database header"]["detail"]
    assert found["voice prompts file ('VP')"]["found"]
    assert found["native codeplug header ('ODRN')"]["found"]
    assert "3 channels" in found["open-firmware channels 1-128 in use"]["detail"]
    assert "2 zone" in found["open-firmware zones in use"]["detail"]
    assert not found["M17Link research store sectors ('M17P')"]["found"]
    obs = f["observed_sectors"]
    assert obs["zero"] == 1 and obs["uniform"] >= 1 and obs["dense"] >= 2
    assert sum(obs.values()) == 4096
    # each region row carries the source class beside the observation
    assert len(f["regions"]) == len(ownership.regions())
    assert (out / "report.html").exists()


def test_no_private_contents_in_reports(tmp_path):
    src = write(tmp_path / "q128.bin", bytes(si.data_image()))
    out = tmp_path / "out"
    assert run([src, "--out", out]) == 0
    for name in ("summary.json", "report.html"):
        blob = (out / name).read_bytes()
        assert si.FAKE_CALLSIGN not in blob
        assert si.FAKE_NAME not in blob
        assert si.FAKE_PIN not in blob


def test_erased_is_never_reported_as_free(tmp_path):
    src = write(tmp_path / "blank.bin", bytes(si.data_image(with_markers=False)))
    out = tmp_path / "out"
    assert run([src, "--out", out]) == 0
    rep = load(out)
    f = rep["files"][0]
    assert f["observed_sectors"]["erased"] == 4096
    assert all(r["ownership"] != "FREE" for r in f["regions"])
    assert "free" not in json.dumps(f["observed_sectors"]).lower()
    html = (out / "report.html").read_text(encoding="utf-8")
    assert "erased sector is <b>not</b> free" in html


def test_identical_and_compare(tmp_path):
    a = si.data_image()
    b = bytearray(a)
    b[0x711000 + 3 * 256:0x711000 + 3 * 256 + 4] = b"\x00\x00\x00\x00"   # program bits
    b[0x7E0000:0x7E0010] = b"\x11" * 16                                    # inside ID DB area 2
    pa = write(tmp_path / "a.bin", bytes(a))
    pb = write(tmp_path / "b.bin", bytes(b))
    pc = write(tmp_path / "c.bin", bytes(a))
    out = tmp_path / "o1"
    assert run([pa, pc, "--out", out, "--no-html"]) == 0
    c = load(out)["comparison"]
    assert c["identical"] and c["same_sha256"] and c["changed_bytes"] == 0
    assert not (out / "report.html").exists()
    out2 = tmp_path / "o2"
    sa, sb = snapshot(pa), snapshot(pb)
    assert run([pa, pb, "--out", out2]) == 0
    assert snapshot(pa) == sa and snapshot(pb) == sb
    c = load(out2)["comparison"]
    assert not c["identical"] and c["range_count"] == 2
    assert c["ranges"][1] == {"start": "0x7E0000", "end": "0x7E000F", "bytes": 16}
    assert c["bits_erased_0to1"] == 0 and c["bits_programmed_1to0"] > 0
    assert sum(c["changed_bytes_by_region"].values()) == c["ranges"][0]["bytes"] + 16
    assert c["changed_sectors"] == 2


def test_compare_ranges_split_across_regions():
    a = bytearray(b"\xff" * si.DATA_SIZE)
    b = bytearray(a)
    b[0x6FFFF0:0x700010] = b"\x00" * 32   # crosses the write floor
    c = ab.compare(bytes(a), bytes(b))
    assert c["range_count"] == 1 and len(c["changed_bytes_by_region"]) == 2
    assert sorted(c["changed_bytes_by_region"].values()) == [16, 16]


def test_program_image_and_raw(tmp_path):
    p = write(tmp_path / "progmem.bin", bytes(si.prog_image()))
    out = tmp_path / "o"
    assert run([p, "--out", out]) == 0
    f = load(out)["files"][0]
    assert f["kind"] == "program"
    names = {m["name"]: m["found"] for m in f["markers"]}
    assert names["codec slot header ('DDRC')"] and names["bootloader range holds data"]
    r = write(tmp_path / "odd size.bin", b"\x00" * 5000)
    out2 = tmp_path / "o2"
    assert run([r, "--out", out2]) == 0
    f = load(out2)["files"][0]
    assert f["kind"] == "raw" and f["sectors"] == 2


def test_different_sizes_compare(tmp_path):
    a = write(tmp_path / "a.bin", b"\xff" * 8192)
    b = write(tmp_path / "b.bin", b"\xff" * 4096 + b"\x00")
    out = tmp_path / "o"
    assert run([a, b, "--out", out]) == 0
    c = load(out)["comparison"]
    assert not c["identical"] and "sizes differ" in c["note"]


def test_refuses_missing_and_overwriting_input(tmp_path):
    assert run([tmp_path / "missing.bin"]) == 2
    out = tmp_path / "o"
    out.mkdir()
    victim = write(out / "summary.json", b"keep me")
    assert run([victim, "--out", out]) == 2
    assert victim.read_bytes() == b"keep me"


def test_m17p_sector_is_detected(tmp_path):
    img = bytearray(b"\xff" * 0x10000)
    import struct
    h = b"M17P" + bytes([1, 2, 12, 0]) + struct.pack("<III", 1, 0, 0)
    img[0x3000:0x3018] = h + struct.pack("<I", si.crc32(h))
    p = write(tmp_path / "s.bin", bytes(img))
    out = tmp_path / "o"
    assert run([p, "--out", out]) == 0
    m = {x["name"]: x for x in load(out)["files"][0]["markers"]}
    assert m["M17Link research store sectors ('M17P')"]["detail"] == "1 sectors"


@pytest.mark.skipif(os.name == "nt" or shutil.which("bash") is None, reason="POSIX launcher")
def test_linux_launcher_with_hebrew_path(hebrew_dir):
    src = write(hebrew_dir / "progmem גיבוי.bin", bytes(si.prog_image()))
    before = snapshot(src)
    out = hebrew_dir / "דוח launcher"
    r = subprocess.run(["bash", os.path.join(TOOL, "analyze_backup.sh"), str(src), "--out", str(out)],
                       capture_output=True, text=True, encoding="utf-8")
    assert r.returncode == 0, r.stderr
    assert "kind program" in r.stdout
    assert snapshot(src) == before
    assert (out / "summary.json").exists()


def test_windows_launcher_text():
    # Phase 18B merged the 18A analyze_backup.bat into ANALYZE_BACKUP.bat: Windows file names ignore case, so the two
    # could not exist side by side. The 18A contract stays: no file (scripted) exits 2, a failed analysis exits 1, and
    # the report goes next to the backup in m17link-storage-report.
    names = [f for f in os.listdir(TOOL) if f.lower() == "analyze_backup.bat"]
    assert names == ["ANALYZE_BACKUP.bat"]
    lower = {}
    for f in os.listdir(TOOL):
        assert f.lower() not in lower, (f, lower.get(f.lower()))   # no names that collide on Windows
        lower[f.lower()] = f
    raw = open(os.path.join(TOOL, "ANALYZE_BACKUP.bat"), "rb").read()
    bat = raw.decode("utf-8")
    assert "chcp 65001" in bat and '"%~1"' in bat and "storage_tools.py" in bat
    assert raw.count(b"\n") == raw.count(b"\r\n")
    assert "exit /b 2" in bat and "exit /b 1" in bat and "m17link-storage-report" in bat
    # cmd expands %errorlevel% when it parses a ( ) block, and non-ASCII text inside blocks has broken parsing after
    # chcp 65001 (CI exit 0 instead of 2): keep Hebrew text and errorlevel expansion out of blocks in every launcher.
    for f in os.listdir(TOOL):
        if f.lower().endswith(".bat"):
            depth = 0
            for line in open(os.path.join(TOOL, f), encoding="utf-8").read().splitlines():
                if line.lstrip().lower().startswith("rem "):
                    continue
                if depth:
                    assert "%errorlevel%" not in line.lower(), (f, line)
                    assert line.isascii(), (f, line)
                depth += line.count("(") - line.count(")")


def test_no_network_imports():
    src = open(os.path.join(TOOL, "analyze_backup.py"), encoding="utf-8").read()
    for mod in ("socket", "urllib", "http.client", "requests", "subprocess"):
        assert "import %s" % mod not in src
    for mode in ('"wb"', '"r+b"', '"ab"', "'wb'"):
        assert mode not in src
