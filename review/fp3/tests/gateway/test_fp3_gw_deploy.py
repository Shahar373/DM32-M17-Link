# SPDX-License-Identifier: MIT
"""FP3 gateway review: upgrade and rollback with the reviewed scripts, unchanged, in a temporary root (M17VGW_ROOT). install.sh
and the releases' Python are stubs; nothing outside the temporary directory is touched and systemd is never called."""
import os
import shutil
import sqlite3
import subprocess
import sys

import pytest
from fp3_gw_lib import native_lib, scenario

OLD, NEW = "m17link-vgw-old", "m17link-vgw-new"


def sh(*a, env):
    return subprocess.run(["sh", *map(str, a)], env=env, capture_output=True, text=True, timeout=60,
                          stdin=subprocess.DEVNULL)


def schema(db):
    c = sqlite3.connect(db)
    try:
        return int(c.execute("SELECT value FROM meta WHERE key='schema_version'").fetchone()[0])
    finally:
        c.close()


class Box:
    """An installed OLD release whose gateway is the reviewed one, and an extracted NEW release that migrates the database to
    a newer schema and then does not become healthy."""

    def __init__(self, old, new, tmp):
        self.fixed, self.root = new != old, tmp / "root"
        self.opt = self.root / "opt/m17link-gateway"
        self.data = self.root / "var/lib/m17link-gateway/vehicle"
        self.backups = self.root / "var/lib/m17link-gateway/vehicle-backups"
        self.env = {**os.environ, "M17VGW_ROOT": str(self.root), "M17LINK_LIB": native_lib(str(old)),
                    "PYTHONDONTWRITEBYTECODE": "1"}
        self.new = tmp / NEW
        for d, tree in ((self.opt / "releases" / OLD, old), (self.opt / "releases" / NEW, new), (self.new, new)):
            shutil.copytree(tree / "gateway/deployment/raspberry-pi", d / "deployment/raspberry-pi")
            py = d / "venv/bin/python"
            py.parent.mkdir(parents=True)
            py.write_text(f'#!/bin/sh\nPYTHONPATH="{tree}/gateway/vgw" exec "{sys.executable}" "$@"\n')
            py.chmod(0o755)
        self.opt.joinpath("current").symlink_to(f"releases/{OLD}")
        self.data.mkdir(parents=True)
        self.cfg = self.root / "etc/m17link-gateway/vehicle-gateway.toml"
        self.cfg.parent.mkdir(parents=True)
        self.cfg.write_text(f'[gateway]\ncallsign = "GW1TST"\ndata_dir = "{self.data}"\n')
        self.db = self.data / "gateway.sqlite3"
        assert self.gateway("import sys; from m17link_vgw.storage import Database; "
                            "Database(sys.argv[1]).kv_set('mark', 1)", self.db).returncode == 0
        self.v = schema(self.db)
        (self.new / "deployment/raspberry-pi/install.sh").write_text(
            f'. "$(dirname "$0")/common.sh"\necho {OLD} > "$OPT/previous"\n'
            f'ln -sfn releases/{NEW} "$OPT/current.new" && mv -Tf "$OPT/current.new" "$CURRENT"\n'
            f'"{sys.executable}" - "$DATA/gateway.sqlite3" <<E\nimport sqlite3, sys\nc = sqlite3.connect(sys.argv[1])\n'
            f"c.execute(\"UPDATE meta SET value='{self.v + 1}' WHERE key='schema_version'\"); c.commit()\nE\nexit 1\n")

    def gateway(self, code, *a):
        return subprocess.run([str(self.opt / "releases" / OLD / "venv/bin/python"), "-c", code, *map(str, a)],
                              env=self.env, capture_output=True, text=True, timeout=60)

    def current(self):
        return os.path.basename(os.readlink(self.opt / "current"))

    def old_release_opens_the_database(self):
        r = self.gateway("import sys; from m17link_vgw.storage import Database; "
                         "print(Database(sys.argv[1]).kv_get('mark'))", self.db)
        return r.returncode == 0 and r.stdout.strip() == "1", r.stderr[-300:]

    def upgrade(self):
        return sh(self.new / "deployment/raspberry-pi/upgrade.sh", "--yes", env=self.env)

    def script(self, name, *a):
        """With the fix: the newer release's script, as the upgrade itself uses it. The installed older one cannot be repaired."""
        return sh(self.opt / "releases" / (NEW if self.fixed else OLD) / "deployment/raspberry-pi" / name, *a, env=self.env)


@pytest.fixture(params=["base", "gw"])
def box(tree, tmp_path, request):
    """From the installed base release to a newer one with the scripts of: base, the Gateway branch."""
    return Box(tree("base"), tree(request.param), tmp_path)


def test_failed_upgrade_backs_up_first_and_switches_the_program_back(box):
    r = box.upgrade()
    assert r.returncode != 0 and f"{OLD} restored" in r.stderr, r.stdout + r.stderr
    assert box.current() == OLD
    b, = box.backups.iterdir()
    assert schema(b / "gateway.sqlite3") == box.v and (b / "vehicle-gateway.toml").exists()


@pytest.mark.finding("GW-03", on=("base",))
def test_after_an_automatic_rollback_the_old_release_can_open_its_database(box):
    box.upgrade()
    ok, err = box.old_release_opens_the_database()
    assert ok, err


@pytest.mark.finding("GW-03", on=("base",))
def test_the_documented_restore_recovers_after_an_automatic_rollback(box):
    """`rollback.sh --restore-db DIR` is what the script's own note tells the operator to use."""
    box.upgrade()
    b, = box.backups.iterdir()
    r = box.script("rollback.sh", "--to", OLD, "--restore-db", b, "--yes")
    assert box.current() == OLD and box.old_release_opens_the_database()[0], r.stdout + r.stderr


@pytest.mark.finding("GW-03", on=("base",))
def test_restore_without_a_release_name_does_not_go_back_to_the_failed_release(box):
    box.upgrade()
    b, = box.backups.iterdir()
    box.script("rollback.sh", "--restore-db", b, "--yes")
    assert box.current() == OLD


def test_a_manual_rollback_with_restore_works_and_keeps_the_newer_database(box):
    box.upgrade()
    b, = box.backups.iterdir()
    cur = box.opt / "current"
    cur.unlink()
    cur.symlink_to(f"releases/{NEW}")                              # as if the operator had stayed on NEW
    r = box.script("rollback.sh", "--to", OLD, "--restore-db", b, "--yes")
    assert r.returncode == 0, r.stdout + r.stderr
    assert box.current() == OLD and box.old_release_opens_the_database()[0]
    assert any(".before-rollback-" in p.name for p in box.data.iterdir())


def test_backup_rotation_keeps_the_newest(box):
    for i in range(16):
        d = box.backups / f"20200101T0000{i:02d}Z"
        d.mkdir(parents=True)
    assert box.script("backup.sh").returncode == 0
    left = sorted(p.name for p in box.backups.iterdir())
    assert len(left) == 14 and not left[-1].startswith("2020")


CONFIG = '[gateway]\ncallsign = "GW1TST"\n\n[hddata]\nenabled = false\n'


def test_hddata_section_is_known_to_the_hd_data_branch_and_off(tree):
    r = scenario(str(tree("data")), "data_section", CONFIG)
    assert r["ok"] and r["loaded"] and not r["enabled"], r


@pytest.mark.finding("GW-03", on=("base",))
def test_a_rollback_notices_that_the_older_release_refuses_the_configuration(box):
    """[hddata] stops the FP2.1 gateway. The rollback must say so before it changes anything, and must have a way out."""
    box.script("backup.sh")
    b, = box.backups.iterdir()
    cur = box.opt / "current"
    cur.unlink()
    cur.symlink_to(f"releases/{NEW}")
    box.cfg.write_text(box.cfg.read_text() + "\n[hddata]\nenabled = false\n")
    check = "import sys; from m17link_vgw.config import load; load(sys.argv[1])"
    if box.gateway(check, box.cfg).returncode == 0:
        raise RuntimeError("the older release takes this configuration")
    r = box.script("rollback.sh", "--to", OLD, "--yes")
    assert r.returncode != 0 and box.current() == NEW, r.stdout + r.stderr
    r = box.script("rollback.sh", "--to", OLD, "--restore-db", b, "--restore-config", "--yes")
    assert r.returncode == 0 and box.current() == OLD and box.gateway(check, box.cfg).returncode == 0, r.stdout + r.stderr


def test_hddata_probe_ran_on_base(tree):
    assert scenario(str(tree("base")), "data_section", CONFIG)["ok"]
