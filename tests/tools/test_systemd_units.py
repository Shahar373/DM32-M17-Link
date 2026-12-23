"""Phase 16.2G: a static review of every systemd unit the applications ship (HOST check; no systemd needed)."""
import glob
import os

import pytest

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))
UNITS = sorted(p for p in glob.glob(os.path.join(ROOT, "**", "*.service"), recursive=True)
               if not {"firmware", "build"} & set(p.split(os.sep)) and "_work" not in p and "station_map/examples" not in p)
HARDENING = ["NoNewPrivileges=yes", "ProtectSystem=strict", "ProtectHome=yes", "PrivateTmp=yes", "CapabilityBoundingSet=",
             "RestrictAddressFamilies=", "UMask=0027"]


# Units for a user's own systemd manager (~/.config/systemd/user). Such a unit already runs as the operator and must not
# name a User=; the manager cannot apply the mount sandbox of HARDENING. It is listed here by hand: any other unit is a
# system unit and has to name an unprivileged service user.
USER_UNITS = {"gateway/deployment/systemd/m17link-dm32.service", "gateway/deployment/systemd/m17link-rsp1b-rx.service",
              "gateway/deployment/oldsdr/m17link-gateway@.service"}


def rel(path):
    return os.path.relpath(path, ROOT).replace(os.sep, "/")


SYSTEM = [p for p in UNITS if rel(p) not in USER_UNITS]
USER = [p for p in UNITS if rel(p) in USER_UNITS]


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
    assert {rel(p) for p in USER} == USER_UNITS, "a listed user unit is missing"


def check_common(path, k):
    assert not "".join(k.get("AmbientCapabilities", [])).strip(), "no ambient capabilities"
    if k.get("Type", [""])[0] != "oneshot":
        assert k.get("Restart", [""])[0] in ("on-failure", "always"), "restarts after a crash"
        assert k.get("TimeoutStopSec"), "bounded stop"
    assert "0.0.0.0" not in open(path, encoding="utf-8").read(), "listens on loopback unless the operator changes it"


@pytest.mark.parametrize("path", SYSTEM, ids=rel)
def test_system_unit_is_hardened_and_unprivileged(path):
    k = parse(path)
    assert "default.target" not in " ".join(k.get("WantedBy", [])), "a user unit: list it in USER_UNITS"
    assert k.get("User") and k["User"][0] not in ("root", "0"), "runs as a service user"
    for h in HARDENING:
        key, _, val = h.partition("=")
        assert key in k and (not val or k[key][0].startswith(val)), f"{h} missing"
    check_common(path, k)


@pytest.mark.parametrize("path", USER, ids=rel)
def test_user_unit_stays_inside_the_operators_account(path):
    k = parse(path)
    assert not {"User", "Group", "SupplementaryGroups", "DynamicUser"} & set(k), "a user manager cannot change the account"
    assert k.get("WantedBy") == ["default.target"], "started by the user manager, not at system boot"
    assert k["NoNewPrivileges"][0] in ("yes", "true")
    assert k.get("UMask") == ["0027"]
    # systemd's prefixes + ! run a command with full privileges; everything it runs is the operator's own file
    for key in ("ExecStartPre", "ExecStart", "ExecStartPost", "ExecStop"):
        for cmd in k.get(key, []):
            assert cmd.startswith("%h/"), f"{key}={cmd}"
            assert "sudo" not in cmd and "pkexec" not in cmd
    for key in ("WorkingDirectory", "ReadWritePaths", "EnvironmentFile"):
        assert all(v.startswith("%h/") for v in k.get(key, [])), key
    check_common(path, k)


def test_phase10_uninstaller_checks_for_the_vehicle_gateway_first():
    """Both install under /opt/m17link-gateway. Read, never run: it works on the real root."""
    text = open(os.path.join(ROOT, "gateway", "deploy", "uninstall.sh"), encoding="utf-8").read()
    guard = text.index("exit 1")
    assert all(text.index(p) < guard for p in ("gateway/releases", "vehicle-gateway.toml", "gateway/vehicle"))
    assert guard < text.index("systemctl disable --now m17link-gateway 2>") < text.index("rm -rf")
