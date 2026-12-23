"""Preflight on synthetic files: it must say NO-GO for every wrong input and never touch a port."""
import hashlib, json, os, subprocess, sys
import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
TOOL = os.path.join(ROOT, "tools", "preflight", "m17link_preflight.py")
sys.path.insert(0, os.path.dirname(TOOL))
import m17link_preflight as pf  # noqa: E402

FLAGS_OK = " ".join(["-DCONFIG_%s=1" % k for k in pf.MUST_BE_ON] +
                    ["-DCONFIG_%s=%s" % kv for kv in pf.RX_ONLY.items()]) + ' -DRFOUNDRY_BOARD_ID=\\"dm32\\"'
MAP_OK = ("Discarded input sections\n .text.radio_req_m17_packet_send 0x0 0x40 x.o\n"
          "Linker script and memory map\n .text.tx       0x0305c340        0x4 build/x/boards/dm32/radio_dm32.o\n"
          " .text.hostlink_mode 0x03000000 0x10 h.o\n")


def image(first=pf.RF_IMAGE_FIRST_WORD, off=b"AIR_RAW,APRS,M17_STATIC_CODEC,M17_VOICE,NXDN,P25"):
    return (first + b"\0" * 60 + b"RadioFoundry 56417e3e-dirty\0FM,DMR,GPS,AM_RX,BCAST_FM,HOSTLINK\0" + off + b"\0")


def fw(tmp, img=None, flags=FLAGS_OK, mp=MAP_OK):
    d = tmp / "firmware" / "daily-rx-only-novoice"
    d.mkdir(parents=True)
    (d / "rfoundry_dm32.bin").write_bytes(img or image())
    (d / "flags").write_text(flags)
    (d / "rfoundry_dm32.map").write_text(mp)
    return d


def run(tmp, *extra):
    rep = tmp / "r.json"
    rc = pf.main(["--firmware", str(tmp / "firmware" / "daily-rx-only-novoice"), "--json", str(rep), *extra])
    return rc, json.loads(rep.read_text())


def statuses(r, area):
    return [i["status"] for i in r["items"] if i["area"] == area]


def test_good_firmware_checks_pass(tmp_path):
    fw(tmp_path)
    _, r = run(tmp_path)
    assert "FAIL" not in statuses(r, "firmware") + statuses(r, "profile")


def test_nothing_on_disk_is_no_go(tmp_path):
    fw(tmp_path)
    rc, r = run(tmp_path, "--backup", str(tmp_path / "none"), "--stock", str(tmp_path / "none.bin"))
    assert rc == 1 and r["result"] == "NO-GO"


@pytest.mark.parametrize("bad", [
    dict(img=image(first=pf.VENDOR_FIRST_WORD)),
    dict(img=b"BFUV32-V2" + image()),
    dict(img=image(off=b"AIR_RAW,APRS,NXDN,P25,SFR,VIBRATE")),
    dict(flags=FLAGS_OK.replace("M17LINK_RX_ONLY=1", "M17LINK_RX_ONLY=0")),
    dict(flags=FLAGS_OK.replace("CONFIG_AM_RX=1", "CONFIG_AM_RX=0")),
    dict(mp=MAP_OK.replace("0x4 build", "0x29c build")),
    dict(mp=MAP_OK + " .text.radio_req_m17_packet_send 0x03001000 0x40 r.o\n"),
    dict(mp=MAP_OK + " .text.c2 0x0 0x1 third_party/c2fx/codec2.o\n"),
])
def test_each_wrong_firmware_fails(tmp_path, bad):
    fw(tmp_path, **bad)
    _, r = run(tmp_path)
    assert "FAIL" in statuses(r, "firmware") + statuses(r, "profile")


def make_backup(tmp, cal_at=0xB3000, extra_cal=None):
    b = tmp / "bk"
    for d in ("read1", "read2"):
        (b / d).mkdir(parents=True)
    q = bytearray(pf.DATAFLASH_SIZE)
    for a in [cal_at] + ([extra_cal] if extra_cal else []):
        q[a:a + 8] = pf.CAL_HEADER
        q[a + pf.PAGE - 1] = pf.CAL_ID
    p = bytes(range(256)) * 4096
    for d in ("read1", "read2"):
        (b / d / "q128.bin").write_bytes(q)
        (b / d / "progmem.bin").write_bytes(p)
    (b / "cal_page.bin").write_bytes(q[cal_at:cal_at + pf.PAGE])
    lines = []
    for n in ("read1/progmem.bin", "read1/q128.bin", "read2/progmem.bin", "read2/q128.bin", "cal_page.bin"):
        lines.append(hashlib.sha256((b / n).read_bytes()).hexdigest() + "  C:\\dm32\\backup\\" + n.replace("/", "\\"))
    (b / "SHA256SUMS.txt").write_text("\n".join(lines) + "\n")
    return b


def test_backup_checks(tmp_path):
    fw(tmp_path)
    b = make_backup(tmp_path)
    _, r = run(tmp_path, "--backup", str(b))
    cal = [i for i in r["items"] if i["area"] == "calibration"]
    assert all(i["status"] == "PASS" for i in cal) and len(cal) == 3
    sums = [i for i in r["items"] if "SHA256SUMS" in i["check"] and i["area"] == "backup"]
    assert sums[0]["status"] == "PASS"
    # synthetic program flash has no stock codec window: that must fail, never pass by accident
    assert any(i["status"] == "FAIL" and "codec window" in i["check"] for i in r["items"])


def test_two_calibration_pages_fail(tmp_path):
    fw(tmp_path)
    b = make_backup(tmp_path, extra_cal=0x5000)
    _, r = run(tmp_path, "--backup", str(b))
    assert "FAIL" in statuses(r, "calibration")


def test_changed_backup_file_fails(tmp_path):
    fw(tmp_path)
    b = make_backup(tmp_path)
    (b / "read2" / "progmem.bin").write_bytes(b"\1" * pf.PROGMEM_SIZE)
    _, r = run(tmp_path, "--backup", str(b))
    assert any(i["status"] == "FAIL" and "identical" in i["check"] for i in r["items"])


def test_generic_049_is_refused(tmp_path, monkeypatch):
    fw(tmp_path)
    s = tmp_path / "DM32.01.01.049.bin"
    s.write_bytes(b"x")
    monkeypatch.setattr(pf, "GENERIC_049_SHA256_PREFIX", hashlib.sha256(b"x").hexdigest()[:8])
    _, r = run(tmp_path, "--stock", str(s))
    assert any("generic" in i["check"] and i["status"] == "FAIL" for i in r["items"])


def test_read_only_id_needs_its_own_approval(tmp_path):
    fw(tmp_path)
    _, r = run(tmp_path, "--read-only-id")
    assert any(i["area"] == "device" and i["status"] == "FAIL" for i in r["items"])


def test_report_not_written_into_backup(tmp_path):
    fw(tmp_path)
    b = make_backup(tmp_path)
    p = subprocess.run([sys.executable, TOOL, "--firmware", str(tmp_path / "firmware" / "daily-rx-only-novoice"),
                        "--backup", str(b), "--json", str(b / "r.json")], capture_output=True, text=True)
    assert p.returncode == 2 and not (b / "r.json").exists()


def test_readback(tmp_path):
    fw(tmp_path)
    b = make_backup(tmp_path)
    merged = tmp_path / "merged.bin"
    merged.write_bytes(b"\x80\xc0\x20\x70" + b"\x11" * 5000)
    pm = bytearray((b / "read1" / "progmem.bin").read_bytes())
    pm[pf.APP_BASE:pf.APP_BASE + 5004] = merged.read_bytes()
    rb = tmp_path / "rb.bin"
    rb.write_bytes(bytes(pm))
    _, r = run(tmp_path, "--backup", str(b), "--merged", str(merged), "--readback", str(rb))
    assert statuses(r, "readback").count("PASS") == 3
    pm[0x100] ^= 1                       # bootloader changed
    pm[pf.APP_BASE + 10] ^= 1            # image not as written
    rb.write_bytes(bytes(pm))
    _, r = run(tmp_path, "--backup", str(b), "--merged", str(merged), "--readback", str(rb))
    assert statuses(r, "readback").count("FAIL") == 2


# ---- RX+TX profiles (--rxtx): the TX guard replaces the RX-only proofs ----
FLAGS_RXTX = " ".join(["-DCONFIG_%s=1" % k for k in pf.MUST_BE_ON] +
                      ["-DCONFIG_%s=%s" % kv for kv in pf.RXTX.items()]) + ' -DRFOUNDRY_BOARD_ID=\\"dm32\\"'
MAP_RXTX = ("Linker script and memory map\n .text.tx       0x03061158      0x29c build/x/boards/dm32/radio_dm32.o\n"
            " .text.hostlink_mode 0x03000000 0x10 h.o\n"
            + "".join(" .text.%s 0x03001000 0x20 core/radio/m17link_tx_guard.o\n" % f for f in pf.RXTX_GUARD_FUNCS))
IMAGE_RXTX = image(off=b"AIR_RAW,APRS,NXDN,P25,SFR,VIBRATE")


def test_rxtx_image_passes(tmp_path):
    fw(tmp_path, img=IMAGE_RXTX, flags=FLAGS_RXTX, mp=MAP_RXTX)
    _, r = run(tmp_path, "--rxtx")
    assert "FAIL" not in statuses(r, "firmware") + statuses(r, "profile")
    assert statuses(r, "licence") == ["PASS"]


def test_rxtx_with_c2fx_is_a_local_build_warning(tmp_path):
    fw(tmp_path, img=IMAGE_RXTX, flags=FLAGS_RXTX, mp=MAP_RXTX + " .text.c2 0x0 0x1 third_party/c2fx/codec2.o\n")
    _, r = run(tmp_path, "--rxtx")
    assert statuses(r, "licence") == ["WARN"]
    assert any("must not be redistributed" in i["check"] for i in r["items"])


@pytest.mark.parametrize("bad", [
    dict(flags=FLAGS_RXTX.replace("M17LINK_TX_GUARD=1", "M17LINK_TX_GUARD=0")),
    dict(flags=FLAGS_RXTX.replace("STUB_ENTRY=0", "STUB_ENTRY=1")),
    dict(flags=FLAGS_RXTX + " -DCONFIG_M17LINK_RX_ONLY=1"),
    dict(mp=MAP_RXTX.replace("0x29c build", "0x4 build")),
    dict(mp=MAP_RXTX.replace(" .text.m17link_remote_tx_use ", " .text.other ")),
    dict(mp=MAP_RXTX + " .text.stub 0x0 0x1 core/stubentry/stub.o\n"),
])
def test_each_wrong_rxtx_firmware_fails(tmp_path, bad):
    kw = dict(img=IMAGE_RXTX, flags=FLAGS_RXTX, mp=MAP_RXTX)
    kw.update(bad)
    fw(tmp_path, **kw)
    _, r = run(tmp_path, "--rxtx")
    assert "FAIL" in statuses(r, "profile")


def test_rx_only_image_is_not_an_rxtx_image(tmp_path):
    fw(tmp_path)
    _, r = run(tmp_path, "--rxtx")
    assert "FAIL" in statuses(r, "profile")


FLAGS_LOCKED = " ".join(["-DCONFIG_%s=1" % k for k in pf.MUST_BE_ON] + ["-DCONFIG_%s=%s" % kv for kv in pf.RF_LOCKED.items()]) + ' -DRFOUNDRY_BOARD_ID=\\"dm32\\"'
MAP_LOCKED = ("Discarded input sections\n .text.hrc7000_air_tx_begin 0x0 0x40 x.o\n"
              "Linker script and memory map\n .text.tx       0x0305c340        0x4 build/x/boards/dm32/radio_dm32.o\n"
              " .text.hostlink_mode 0x03000000 0x10 h.o\n .text.m17link_inhibit_clear_allowed 0x03000010 0x10 g.o\n"
              " .text.m17link_tx_inhibited 0x03000020 0x10 g.o\n .text.m17_engine_tx_start 0x03000030 0x10 m.o\n")


def locked(tmp_path, *mode, **kw):
    fw(tmp_path, **(dict(img=IMAGE_RXTX, flags=FLAGS_LOCKED, mp=MAP_LOCKED) | kw))
    _, r = run(tmp_path, *(mode or ("--rf-locked",)))
    return statuses(r, "firmware") + statuses(r, "profile")


def test_a_locked_receive_only_image_passes_only_in_its_own_mode(tmp_path):
    assert "FAIL" not in locked(tmp_path / "a")
    assert "FAIL" in locked(tmp_path / "b", "--rxtx")
    assert "FAIL" in locked(tmp_path / "c", "--release-only")


def test_an_image_that_transmits_is_not_a_locked_one(tmp_path):
    assert "FAIL" in locked(tmp_path, flags=FLAGS_RXTX, mp=MAP_RXTX)
    with pytest.raises(SystemExit):
        pf.main(["--firmware", "x", "--rxtx", "--rf-locked"])


@pytest.mark.parametrize("bad", [
    dict(flags=FLAGS_LOCKED.replace("RF_LOCK=1", "RF_LOCK=0")),
    dict(flags=FLAGS_LOCKED + " -DCONFIG_M17LINK_HD_TX=1"),
    dict(flags=FLAGS_LOCKED.replace("TX_GUARD=1", "TX_GUARD=0")),
    dict(flags=FLAGS_LOCKED.replace("STUB_ENTRY=0", "STUB_ENTRY=1")),
    dict(mp=MAP_LOCKED.replace("0x4 build", "0x29c build")),
    dict(mp=MAP_LOCKED.replace(" .text.tx ", " .text.other ")),
    dict(mp=MAP_LOCKED.replace("m17link_tx_inhibited", "other")),
    dict(mp=MAP_LOCKED + " .text.stub 0x0 0x1 core/stubentry/stub.o\n"),
    *[dict(mp=MAP_LOCKED + f" .text.{n} 0x03000040 0x10 x.o\n") for n in ("hrc7000_air_tx_queue", "hrc7000_air_tx_begin.constprop.0", "drive_set", "hrc7000_tx_dtmf.part.1",
                                                                       "radio_m17_hd_tx_prepare", "m17hd_link_send", "stub_entry_request")],
    dict(mp=MAP_LOCKED + " .ramfunc.hrc7000_dmr_tx_fill 0x20000000 0x10 x.o\n"),
])
def test_each_way_out_of_the_lock_is_found(tmp_path, bad):
    assert "FAIL" in locked(tmp_path, **bad)
