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
