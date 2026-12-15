# SPDX-License-Identifier: MIT
"""Quick reply profiles against the SIMULATED radio (VirtualRadio quick_replies=True)."""
import pytest

from .conftest import make_cfg
from m17link_gateway.app import Gateway
from m17link_gateway.core import wait_until
from m17link_gateway.qr_profiles import ProfileError, diff
from m17link_gateway.simworld import SimWorld


@pytest.fixture
def gw(tmp_path):
    g = Gateway(make_cfg(tmp_path), start=False)
    assert wait_until(lambda: g.core.radio.connected and g.core.radio.info.capabilities, 6, step=g.core.step)
    yield g
    g.stop()


def test_save_version_dedup_export_import(gw):
    qr = gw.qr
    p, ch = qr.save("field", ["בדרך", "73", "QSL"], actor="t")
    assert ch and p["version"] == 1 and p["doc"]["replies"][0]["text"] == "בדרך"
    p2, ch2 = qr.save("field", ["בדרך", "73", "QSL"], actor="t")
    assert not ch2 and p2["version"] == 1
    p3, ch3 = qr.save("field", ["בדרך", "73", "QSL", "עוד רגע"], actor="t")
    assert ch3 and p3["version"] == 2
    with pytest.raises(ProfileError, match="already saved"):
        qr.save("copy", ["בדרך", "73", "QSL", "עוד רגע"], actor="t")
    with pytest.raises(ProfileError):
        qr.save("bad", ["x" * 25], actor="t")             # 25 bytes > 24
    with pytest.raises(ProfileError):
        qr.save("bad", ["a"] * 9, actor="t")              # 9 > 8 replies
    e, _ = qr.save("ext", ["x" * 40] * 10, limits="extended", actor="t")
    assert e["limits"] == "extended"
    text = qr.export(p3["id"])
    qr.delete(p3["id"], "t")
    imp, ch = qr.import_text(text, None, "t")
    assert ch and imp["name"] == "field" and imp["sha256"] == p3["sha256"]
    with pytest.raises(ProfileError):
        qr.import_text("{not json", None, "t")


def test_connecting_writes_nothing(gw):
    r = gw.qr.read_radio()
    before = r["sha256"]
    for _ in range(50):
        gw.core.step()
    assert gw.qr.read_radio()["sha256"] == before
    assert gw.core.db.scalar("SELECT COUNT(*) FROM audit_events WHERE action LIKE 'qr.restore%'") == 0


def test_compare_restore_readback(gw):
    qr = gw.qr
    p, _ = qr.save("net", ["שלום", "על הדרך", "73"], actor="t")
    c = qr.compare(p["id"])
    assert not c["identical"] and c["fits_radio"]
    with pytest.raises(ProfileError, match="profile changed"):
        qr.restore(p["id"], expect_sha="0" * 64, radio_sha=c["radio"]["sha256"], actor="t")
    out = qr.restore(p["id"], expect_sha=p["sha256"], radio_sha=c["radio"]["sha256"], actor="t")
    assert out["verified"] and out["radio"]["sha256"] == p["sha256"]
    assert qr.compare(p["id"])["identical"]
    # a stale preview: the radio changed after the person looked
    p2, _ = qr.save("other", ["a", "b"], actor="t")
    c2 = qr.compare(p2["id"])
    qr.restore(p["id"], expect_sha=p["sha256"], radio_sha=qr.read_radio()["sha256"], actor="t")
    gw.core.radio.quick_replies_set({"format": "m17link.quick_replies", "version": 1, "max_bytes": 24,
                                     "replies": [{"id": 1, "text": "changed on the radio"}]})
    with pytest.raises(ProfileError, match="radio's quick replies changed"):
        qr.restore(p2["id"], expect_sha=p2["sha256"], radio_sha=c2["radio"]["sha256"], actor="t")
    assert gw.core.db.scalar("SELECT COUNT(*) FROM audit_events WHERE action = 'qr.restore.done'") == 2


def test_extended_profile_refused_by_a_standard_radio(gw):
    p, _ = gw.qr.save("long", ["x" * 40], limits="extended", actor="t")
    c = gw.qr.compare(p["id"])
    assert not c["fits_radio"]
    with pytest.raises(ProfileError, match="cannot hold"):
        gw.qr.restore(p["id"], expect_sha=p["sha256"], radio_sha=c["radio"]["sha256"], actor="t")


def test_diff():
    a = {"replies": [{"id": 1, "text": "a"}, {"id": 2, "text": "b"}, {"id": 3, "text": "c"}]}
    b = {"replies": [{"id": 1, "text": "a"}, {"id": 2, "text": "B"}, {"id": 4, "text": "d"}]}
    st = {d["id"]: d["status"] for d in diff(a, b)}
    assert st == {1: "same", 2: "changed", 3: "only_profile", 4: "only_radio"}


def test_radio_without_quick_replies(tmp_path):
    world = SimWorld("4X1GW", ["4X1AAA"], gateway_radio={"quick_replies": False})
    g = Gateway(make_cfg(tmp_path), sim_world=world, start=False)
    try:
        assert wait_until(lambda: g.core.radio.connected and g.core.radio.info.capabilities, 6, step=g.core.step)
        with pytest.raises(ProfileError, match="cannot read"):
            g.qr.read_radio()
    finally:
        g.stop()


def test_readback_mismatch_is_a_failure(gw, monkeypatch):
    """A radio that stores something other than what was sent: reported as a failure and audited, never success."""
    p, _ = gw.qr.save("net", ["שלום", "73"], actor="t")
    c = gw.qr.compare(p["id"])
    real = gw.core.radio.quick_replies_set

    def lossy(doc, lim=None):
        bad = dict(doc, replies=[dict(r, text=r["text"][:1]) for r in doc["replies"]])
        real(bad, lim)
        return {"persistent": False}
    monkeypatch.setattr(gw.core.radio, "quick_replies_set", lossy)
    with pytest.raises(ProfileError, match="read back differs"):
        gw.qr.restore(p["id"], expect_sha=p["sha256"], radio_sha=c["radio"]["sha256"], actor="t")
    assert gw.core.db.scalar("SELECT COUNT(*) FROM audit_events WHERE action = 'qr.restore.mismatch'") == 1
    assert gw.core.db.scalar("SELECT COUNT(*) FROM audit_events WHERE action = 'qr.restore.done'") == 0
