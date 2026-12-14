# SPDX-License-Identifier: MIT
"""The install, upgrade, rollback, backup, restore and uninstall scripts, run ONLY inside temporary staging roots
(--root, --no-venv): no user is created, no systemctl is run, nothing outside the temporary directory is touched."""
import json
import os
import re
import shutil
import subprocess
import sys
import tarfile

import pytest

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))
T = os.path.join(ROOT, "tools", "home_station")
pytestmark = pytest.mark.skipif(not shutil.which("bash") or sys.platform != "linux", reason="bash on Linux")


def sh(*args, env=None, check=True):
    e = {**os.environ, **(env or {})}
    r = subprocess.run(["bash", *args], capture_output=True, text=True, env=e, timeout=300)
    if check and r.returncode != 0:
        raise AssertionError(f"{args} -> {r.returncode}\n{r.stdout}\n{r.stderr}")
    return r


def install(root, *extra, check=True):
    return sh(os.path.join(T, "install.sh"), "--root", str(root), "--no-venv", "--python", sys.executable, *extra,
              check=check)


def tree(root):
    out = {}
    for d, _, fs in os.walk(root):
        for f in fs:
            p = os.path.join(d, f)
            if not os.path.islink(p):
                out[os.path.relpath(p, root)] = open(p, "rb").read()
    return out


def launcher(root):
    return os.path.join(str(root), "opt", "m17link-home", "bin", "m17link-home")


def conf(root):
    return os.path.join(str(root), "etc", "m17link-home", "home.toml")


def test_fresh_install_layout(tmp_path):
    r = install(tmp_path)
    opt = tmp_path / "opt" / "m17link-home"
    assert (opt / "current").is_symlink()
    rel = opt / os.readlink(opt / "current")
    assert (rel / "MANIFEST.sha256").exists() and (rel / "VERSION").read_text().strip()
    assert sh("-c", f"cd {rel} && sha256sum --quiet --strict -c MANIFEST.sha256").returncode == 0
    for u in ("m17link-home.service", "m17link-home-receiver.service", "m17link-home-backup.timer"):
        assert (tmp_path / "etc" / "systemd" / "system" / u).exists()
    assert (tmp_path / "etc" / "tmpfiles.d" / "m17link-home.conf").exists()
    assert oct(os.stat(conf(tmp_path)).st_mode & 0o777) == "0o640"
    assert oct(os.stat(tmp_path / "var" / "lib" / "m17link-home").st_mode & 0o777) == "0o750"
    txt = open(conf(tmp_path)).read()
    assert 'bind = "127.0.0.1"' in txt and str(tmp_path) in txt                  # staging paths, loopback
    rx = open(tmp_path / "etc" / "m17link-home" / "sdr_rx.toml").read()
    assert not re.search(r'^\s*(bot_)?token\s*=', rx, re.M)                       # no token value, only a token_file
    assert re.search(r'^\s*enabled\s*=\s*false', rx, re.M)
    assert "nothing has been started" in r.stdout
    out = subprocess.run([launcher(tmp_path), "--config", conf(tmp_path), "check-config"], capture_output=True,
                         text=True)
    assert out.returncode == 0, out.stderr
    st = json.load(open(tmp_path / "var" / "lib" / "m17link-home" / "install-state.json"))
    assert st["action"] == "install" and st["profile"] == "receive-only"


def test_no_default_password_or_token_is_created(tmp_path):
    install(tmp_path)
    db = tmp_path / "var" / "lib" / "m17link-home" / "home.sqlite3"
    if db.exists():
        import sqlite3
        assert sqlite3.connect(db).execute("SELECT COUNT(*) FROM tokens").fetchone()[0] == 0
    blob = b"".join(tree(tmp_path / "etc").values())
    assert b"m17hs_" not in blob and b"m17gw_" not in blob
    code = b"\n".join(l for l in blob.splitlines() if not l.lstrip().startswith(b"#")).lower()
    assert not re.search(rb'(password|passwd|secret|token)\s*=\s*"[^"]+"', code)


def test_gateway_profile(tmp_path):
    install(tmp_path, "--profile", "gateway")
    txt = open(conf(tmp_path)).read()
    assert 'profile = "gateway"' in txt and 'adapter = "none"' in txt


def test_repeat_install_never_overwrites_config(tmp_path):
    install(tmp_path)
    with open(conf(tmp_path), "a") as f:
        f.write("# my own change\n")
    before = open(conf(tmp_path)).read()
    r = install(tmp_path)
    assert open(conf(tmp_path)).read() == before
    assert "YOUR file, not changed" in r.stdout
    assert any(n.startswith("home.toml.example-") for n in os.listdir(tmp_path / "etc" / "m17link-home"))


def test_dry_run_changes_nothing(tmp_path):
    install(tmp_path)
    before = tree(tmp_path)
    r = install(tmp_path, "--dry-run")
    assert "DRY RUN" in r.stdout and "[dry-run]" in r.stdout
    assert tree(tmp_path) == before


def test_dry_run_on_a_real_root_needs_no_privileges(tmp_path):
    r = sh(os.path.join(T, "install.sh"), "--dry-run", "--no-venv", "--python", sys.executable, "--no-systemd")
    assert r.returncode == 0 and "[dry-run]" in r.stdout


def test_version_pin_and_tarball_integrity(tmp_path):
    r = install(tmp_path, "--version", "999.0.0", check=False)
    assert r.returncode != 0 and "version pin" in r.stderr
    assert not (tmp_path / "opt" / "m17link-home" / "current").exists()
    tb = tmp_path / "rel.tar.gz"
    with tarfile.open(tb, "w:gz") as t:
        t.add(os.path.join(ROOT, "home_station", "m17link_home", "__init__.py"), arcname="x/home_station/m17link_home/__init__.py")
    r = install(tmp_path / "r", "--tarball", str(tb), "--sha256", "0" * 64, check=False)
    assert r.returncode != 0 and "SHA-256 mismatch" in r.stderr
    assert not (tmp_path / "r" / "opt" / "m17link-home" / "current").exists()


def test_upgrade_backs_up_and_rollback_on_failure(tmp_path):
    install(tmp_path)
    L, C = launcher(tmp_path), conf(tmp_path)
    subprocess.run([L, "--config", C, "token", "create", "t", "admin"], check=True, capture_output=True)
    first = os.readlink(tmp_path / "opt" / "m17link-home" / "current")
    r = sh(os.path.join(T, "upgrade.sh"), "--root", str(tmp_path), "--no-venv", "--python", sys.executable)
    assert "upgrade complete" in r.stdout
    second = os.readlink(tmp_path / "opt" / "m17link-home" / "current")
    assert second != first
    bks = os.listdir(tmp_path / "var" / "lib" / "m17link-home" / "backups")
    assert any("pre-upgrade" in b for b in bks)
    # a release that does not come up healthy is rolled back automatically
    r = sh(os.path.join(T, "upgrade.sh"), "--root", str(tmp_path), "--no-venv", "--python", sys.executable,
           "--health-timeout", "2", env={"M17HOME_TEST_FAIL_HEALTH": "1"}, check=False)
    assert r.returncode != 0 and "rolling back" in r.stderr
    assert os.readlink(tmp_path / "opt" / "m17link-home" / "current") == second
    assert subprocess.run([L, "--config", C, "check-config"], capture_output=True).returncode == 0
    # and an explicit rollback to the first release
    sh(os.path.join(T, "rollback.sh"), "--root", str(tmp_path), "--to", first)
    assert os.readlink(tmp_path / "opt" / "m17link-home" / "current") == first


def test_rollback_refuses_a_tampered_release(tmp_path):
    install(tmp_path)
    first = os.readlink(tmp_path / "opt" / "m17link-home" / "current")
    install(tmp_path)
    victim = tmp_path / "opt" / "m17link-home" / first / "src" / "home_station" / "m17link_home" / "cli.py"
    with open(victim, "a") as f:
        f.write("# tampered\n")
    r = sh(os.path.join(T, "rollback.sh"), "--root", str(tmp_path), "--to", first, check=False)
    assert r.returncode != 0 and "manifest" in r.stderr


def test_upgrade_requires_an_install(tmp_path):
    r = sh(os.path.join(T, "upgrade.sh"), "--root", str(tmp_path), "--no-venv", "--python", sys.executable,
           check=False)
    assert r.returncode != 0 and "install.sh" in r.stderr


def test_old_releases_are_pruned(tmp_path):
    for _ in range(5):
        install(tmp_path, "--keep", "3")
        import time
        time.sleep(1.05)
    assert len(os.listdir(tmp_path / "opt" / "m17link-home" / "releases")) == 3


def test_backup_and_restore_scripts(tmp_path):
    install(tmp_path)
    L, C = launcher(tmp_path), conf(tmp_path)
    subprocess.run([L, "--config", C, "token", "create", "t", "admin"], check=True, capture_output=True)
    r = sh(os.path.join(T, "backup.sh"), "--root", str(tmp_path), "--tag", "manual")
    name = json.loads(r.stdout)["file"]
    path = str(tmp_path / "var" / "lib" / "m17link-home" / "backups" / name)
    r = sh(os.path.join(T, "restore.sh"), "--root", str(tmp_path), path, check=False)
    assert r.returncode != 0 and "--yes" in r.stderr
    r = sh(os.path.join(T, "restore.sh"), "--root", str(tmp_path), path, "--yes")
    assert '"restored": true' in r.stdout
    bad = tmp_path / "bad.tar.gz"
    bad.write_bytes(b"not a backup")
    r = sh(os.path.join(T, "restore.sh"), "--root", str(tmp_path), str(bad), "--yes", check=False)
    assert r.returncode != 0 and "nothing was restored" in r.stderr


def test_preflight_and_diagnostics_scripts(tmp_path):
    install(tmp_path)
    r = sh(os.path.join(T, "preflight.sh"), "--root", str(tmp_path), "--json", check=False)
    json.loads(r.stdout)
    out = tmp_path / "diag.json"
    sh(os.path.join(T, "diagnostics.sh"), "--root", str(tmp_path), "--out", str(out))
    assert oct(os.stat(out).st_mode & 0o777) == "0o600"
    json.load(open(out))


def test_uninstall_keeps_operator_data(tmp_path):
    install(tmp_path)
    subprocess.run([launcher(tmp_path), "--config", conf(tmp_path), "token", "create", "t", "admin"], check=True,
                   capture_output=True)
    r = sh(os.path.join(T, "uninstall.sh"), "--root", str(tmp_path), "--purge-data", check=False)
    assert r.returncode != 0 and "Nothing was removed" in r.stderr
    assert (tmp_path / "opt" / "m17link-home").exists()
    sh(os.path.join(T, "uninstall.sh"), "--root", str(tmp_path))
    assert not (tmp_path / "opt" / "m17link-home").exists()
    assert not (tmp_path / "etc" / "systemd" / "system" / "m17link-home.service").exists()
    assert (tmp_path / "var" / "lib" / "m17link-home" / "home.sqlite3").exists()
    assert os.path.exists(conf(tmp_path))
    install(tmp_path)                                         # a reinstall finds the data and the config
    sh(os.path.join(T, "uninstall.sh"), "--root", str(tmp_path), "--purge-data", "--purge-config",
       "--yes-delete-my-data")
    assert not (tmp_path / "var" / "lib" / "m17link-home").exists()
    assert not (tmp_path / "etc" / "m17link-home").exists()


def test_release_tarball_roundtrip(tmp_path):
    if not shutil.which("git") or subprocess.run(["git", "-C", ROOT, "cat-file", "-e", "HEAD:tools/home_station/install.sh"],
                                                 capture_output=True).returncode != 0:
        pytest.skip("needs a git checkout with the home station committed")
    r = sh(os.path.join(T, "release.sh"), "--out", str(tmp_path))
    tb = r.stdout.splitlines()[0]
    assert os.path.exists(tb + ".sha256")
    r = install(tmp_path / "root", "--tarball", tb)
    assert "tarball SHA-256 verified" in r.stdout


def test_units_are_valid_systemd():
    if not shutil.which("systemd-analyze"):
        pytest.skip("systemd-analyze is not installed")
    d = os.path.join(ROOT, "home_station", "deploy", "systemd")
    units = [os.path.join(d, u) for u in os.listdir(d) if u.endswith((".service", ".timer"))]
    r = subprocess.run(["systemd-analyze", "verify", *units], capture_output=True, text=True)
    errs = [ln for ln in (r.stdout + r.stderr).splitlines()
            if ln.strip() and "is not executable" not in ln and "No such file" not in ln]
    assert errs == [], errs
    txt = open(os.path.join(d, "m17link-home.service")).read()
    assert "Requires=m17link-home-receiver" not in txt               # the station starts without a receiver
    rx = open(os.path.join(d, "m17link-home-receiver.service")).read()
    assert "RestartPreventExitStatus=78" in rx and "dialout" not in rx and "CAP_" not in rx
