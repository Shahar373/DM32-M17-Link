"""Phase 16.2G: a static review of every systemd unit the applications ship (HOST check; no systemd needed)."""
import glob
import os

import pytest

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))
UNITS = sorted(p for p in glob.glob(os.path.join(ROOT, "**", "*.service"), recursive=True)
               if "firmware" not in p.split(os.sep) and "_work" not in p and "station_map/examples" not in p)
HARDENING = ["NoNewPrivileges=yes", "ProtectSystem=strict", "ProtectHome=yes", "PrivateTmp=yes", "CapabilityBoundingSet=",
             "RestrictAddressFamilies=", "UMask=0027"]


def parse(path):
    keys = {}
    for ln in open(path, encoding="utf-8"):
        ln = ln.strip()
        if ln and not ln.startswith(("#", "[")) and "=" in ln:
            k, _, v = ln.partition("=")
            keys.setdefault(k, []).append(v)
    return keys


def test_units_found():
    names = {os.path.basename(p) for p in UNITS}
    assert {"m17link-gateway.service", "m17link-home.service", "m17link-home-receiver.service",
            "m17link-station-map.service"} <= names


@pytest.mark.parametrize("path", UNITS, ids=lambda p: os.path.relpath(p, ROOT))
def test_unit_is_hardened_and_unprivileged(path):
    text = open(path, encoding="utf-8").read()
    k = parse(path)
    assert k.get("User") and k["User"][0] not in ("root", "0"), "runs as a service user"
    for h in HARDENING:
        key, _, val = h.partition("=")
        assert key in k and (not val or k[key][0].startswith(val)), f"{h} missing"
    assert "CAP_" not in "".join(k.get("AmbientCapabilities", [""])), "no ambient capabilities"
    if k.get("Type", [""])[0] != "oneshot":
        assert k.get("Restart", [""])[0] in ("on-failure", "always"), "restarts after a crash"
        assert k.get("TimeoutStopSec"), "bounded stop"
    assert "0.0.0.0" not in text, "listens on loopback unless the operator changes it"
