# SPDX-License-Identifier: MIT
"""The installer with every system command replaced, writing under a temporary folder (S8-37). HOST: not run on a Pi."""
import os
import subprocess

import pytest

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))
STUBS = {
    "id": 'case "$1" in -u) echo 0 ;; -gn) echo "$2" ;; m17gw) [ -n "$HAS_M17GW" ] ;; pi) : ;; *) exit 1 ;; esac',
    "getent": 'echo "pi:x:1000:1000::$HOME_OF_PI:/bin/sh"',
    "systemctl": "",
    "systemd-tmpfiles": 'echo "tmpfiles $*" >> "$LOG"',
    "install": 'echo "install $*" >> "$LOG"; case "$1" in -m) cp "$3" "$4" ;; -d) : ;; esac',
    "python3": 'mkdir -p "$3/bin"; printf "#!/bin/sh\\n" > "$3/bin/pip"; '
               'printf "#!/bin/sh\\necho \'{\\"available\\": true}\'\\n" > "$3/bin/python"; chmod +x "$3/bin/pip" "$3/bin/python"',
}


def install(tmp_path, *user, has_m17gw=False):
    bin_, rf, home, out = (tmp_path / n for n in ("bin", "rf", "home", "out"))
    for d in (bin_, rf / "stub", rf / "tools/rfoundry", rf / "boards/dm32", home / "m17link/gateway-current/lib"):
        d.mkdir(parents=True, exist_ok=True)
    (rf / "stub/stubtool.py").write_text("")
    (rf / "tools/hrc7000_codec.py").write_text("")
    (home / "m17link/gateway-current/lib/libm17link.so").write_bytes(b"lib")
    for name, body in STUBS.items():
        (bin_ / name).write_text("#!/bin/sh\n" + body + "\n")
        (bin_ / name).chmod(0o755)
    env = dict(os.environ, PATH=f"{bin_}:{os.environ['PATH']}", M17LINK_INSTALL_ROOT=str(out), LOG=str(tmp_path / "log"),
               HOME_OF_PI=str(home), HAS_M17GW="1" if has_m17gw else "")
    r = subprocess.run(["sh", os.path.join(ROOT, "gateway/deployment/updater/install.sh"), str(rf), *user], env=env,
                       capture_output=True, text=True)
    log = (tmp_path / "log").read_text() if (tmp_path / "log").exists() else ""
    return r, out, log


@pytest.mark.skipif(os.name != "posix", reason="a shell script for the Pi")
def test_the_oldsdr_gateway_and_the_updater_share_a_user_and_a_lock_folder(tmp_path):
    r, out, log = install(tmp_path, "pi")
    assert r.returncode == 0, r.stderr
    assert (out / "etc/tmpfiles.d/m17link-updater.conf").read_text() == "d /run/m17link 0750 pi pi -\n"
    drop = (out / "etc/systemd/system/m17link-updater.service.d/user.conf").read_text()
    assert "User=pi\nGroup=pi\n" in drop and "M17LINK_LIB=" in drop and "tmpfiles --create" in log
    assert "PYTHONPATH" in (out / "etc/systemd/user/m17link-gateway@.service.d/updater.conf").read_text()
    assert "install -d -o pi -g pi" in log
    unit = (out / "etc/systemd/system/m17link-updater.service").read_text()
    assert "M17LINK_RUN_DIR=/run/m17link\n" in unit         # the folder the line above creates


@pytest.mark.skipif(os.name != "posix", reason="a shell script for the Pi")
def test_the_vehicle_gateway_is_installed_as_before_and_the_two_are_not_mixed(tmp_path):
    r, out, log = install(tmp_path, has_m17gw=True)
    assert r.returncode == 0, r.stderr
    assert (out / "etc/systemd/system/m17link-vgw.service.d/updater.conf").exists() and not (out / "etc/tmpfiles.d").exists()
    assert "install -d -o m17gw -g m17gw" in log
    for user, has in ((("pi",), True), (("nobody-here",), False), (("root",), False), (("a b",), False), ((), False)):
        assert install(tmp_path, *user, has_m17gw=has)[0].returncode == 1, user
