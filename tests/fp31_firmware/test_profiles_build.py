# SPDX-License-Identifier: MIT
# Copyright (c) 2026 The DM32-M17-Link Authors
"""HOST: what the build generates before it compiles, for every profile (finding S3-1, docs/fp31/s3/S3-1.md).

`m17link-fp3-base` stopped building because tools/i18n.py looked for --gen among its first six arguments, and that profile is the only one with
--compact and three --omit pairs. The commands are taken from the Makefile itself (make -n), so a new switch or omission is covered too. No compiler
for the radio is needed; .github/workflows/fp31-s3-firmware.yml builds the images."""
from __future__ import annotations

import os
import pathlib
import re
import shlex
import shutil
import subprocess

import pytest

ROOT = pathlib.Path(__file__).resolve().parents[2]
TREE = pathlib.Path(os.environ.get("M17LINK_FW_TREE", ROOT / "firmware/_work/pr"))
SCRIPT = ROOT / "firmware/scripts/build_profiles.sh"
PROFILES = re.findall(r"^\t([a-z0-9][a-z0-9-]*)\)", SCRIPT.read_text(), re.M)
WORKFLOW = ROOT / ".github/workflows/fp31-s3-firmware.yml"

needs_tree = pytest.mark.skipif(not (TREE / "tools/i18n.py").exists() or not shutil.which("make"), reason="no prepared firmware tree, or no make")


def variables(name):
    return subprocess.run([str(SCRIPT), "--vars", name], capture_output=True, text=True, check=True).stdout.split()


def command(name, build):
    """The language table's command for this profile, as make would run it; None: the profile has no language."""
    r = subprocess.run(["make", "-n", "-s", "BOARD=dm32", f"BUILD={build}", *variables(name), f"{build}/gen/lang_tables.h"], cwd=TREE, capture_output=True, text=True)
    lines = [x for x in r.stdout.splitlines() if "tools/i18n.py" in x and "--gen" in x]
    assert r.returncode == 0 and len(lines) == 1, r.stderr[-800:]
    return shlex.split(lines[0].split(" --used")[0])


@needs_tree
@pytest.mark.parametrize("name", PROFILES)
def test_the_language_tables_are_made(name, tmp_path):
    cmd = command(name, tmp_path / "b")
    (tmp_path / "b/gen").mkdir(parents=True, exist_ok=True)
    r = subprocess.run(cmd, cwd=TREE, capture_output=True, text=True)
    out = tmp_path / "b/gen/lang_tables.h"
    assert r.returncode == 0 and out.stat().st_size > 1000, (r.stdout + r.stderr)[-600:]
    v = dict(x.split("=", 1) for x in variables(name))
    assert ("--compact" in cmd) == (v.get("CONFIG_M17LINK_HE_COMPACT") == "y")
    assert ("--hebrew-only" in cmd) == (v.get("CONFIG_M17LINK_HEBREW_ONLY") == "y")


@needs_tree
@pytest.mark.parametrize("omits", range(6))
@pytest.mark.parametrize("flags", [[], ["--compact"], ["--hebrew-only"], ["--compact", "--hebrew-only"]], ids="+".join)
def test_an_option_counts_whatever_stands_between(flags, omits, tmp_path):
    """Any number of omissions, and the option still does its work and does not turn into a usage message."""
    def table(args, name):
        r = subprocess.run(["python3", "tools/i18n.py", *args, "--gen", str(tmp_path / name)], cwd=TREE, capture_output=True, text=True)
        assert r.returncode == 0, (r.stdout + r.stderr)[-300:]
        return (tmp_path / name).read_bytes()
    extra = [a for i in range(omits) for a in ("--omit", f"ZZ{i}_")]        # prefixes no key has
    assert table(flags + extra, "a") == table(flags, "b")


def test_every_profile_is_built_by_the_workflow():
    listed = re.findall(r"^\s+profiles: (.+)$", WORKFLOW.read_text(), re.M)
    assert sorted(" ".join(listed).split()) == sorted(PROFILES)


def test_a_failed_build_shows_why():
    assert 'tail -n 25 "$log"' in SCRIPT.read_text()
