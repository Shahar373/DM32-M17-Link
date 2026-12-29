# SPDX-License-Identifier: MIT
"""Build on demand (PD-21), on a PC with the pinned toolchain (Linux or WSL): a ref becomes an exact commit, the
repository's own tools/fp3/clean_build.sh builds it twice from fresh trees, and only two equal images become an artifact,
labelled experimental. It authorizes nothing and installs nothing."""
import os
import subprocess

from . import manifest
from .errors import UpdateError
from .paths import inside

PROFILES = ("m17link-fp3-full", "m17link-fp3-hd-lab", "m17link-dedicated", "m17link-engineering")

# The GET_INFO bits that the profile's own build flags put into the image, as rf_tree/core/m17link/m17link_rf.c and
# host_interface/m17link_port.c wire them. A bit that depends on anything else is left out: the check after the restart
# requires every bit named here.
CAPABILITY_FLAGS = ((8, ()), (9, ("APPS",)), (10, ("GW_META",)), (11, ("RX_HOLD",)), (12, ("RELIABLE",)),
                    (13, ("ROLE",)), (14, ("RX_EVENT", "GW_META")), (16, ("HD_DATA",)), (21, ("ROLE_AUTO", "HD_TX", "GW_META")))


def capabilities(make_variables):
    have = set(make_variables.split())
    if not any(v.startswith("M17LINK_PROFILE=") for v in have):
        raise UpdateError("build_failed", "the profile's build flags could not be read")
    return [bit for bit, flags in CAPABILITY_FLAGS if all(f"CONFIG_M17LINK_{f}=y" in have for f in flags)]


def _run(args, cwd, env=None):
    p = subprocess.run(args, cwd=cwd, env=env, capture_output=True, text=True, errors="replace")
    if p.returncode:
        raise UpdateError("build_failed", (p.stderr or p.stdout)[-600:])
    return p.stdout


def build(repo, ref, profile, work, store, run=_run):
    if profile not in PROFILES:
        raise UpdateError("bad_request", f"profile must be one of {', '.join(PROFILES)}")
    if ref.startswith("-"):
        raise UpdateError("bad_request", "not a ref")
    repo, work = os.path.abspath(repo), os.path.abspath(work)
    if inside(work, repo):
        raise UpdateError("bad_request", "build outside the repository")
    commit = run(["git", "rev-parse", "--verify", ref + "^{commit}"], repo).strip()
    tree, out = os.path.join(work, "src-" + commit[:12]), os.path.join(work, f"out-{commit[:12]}-{profile}")
    if os.path.exists(tree) or os.path.exists(out):
        raise UpdateError("bad_request", f"{work} already holds a build of this commit")
    os.makedirs(work, exist_ok=True)
    run(["git", "worktree", "add", "--detach", tree, commit], repo)
    env = dict(os.environ)
    env.setdefault("M17LINK_FW_WORK", os.path.join(repo, "firmware", "_work"))
    run(["sh", "tools/fp3/clean_build.sh", out, profile], tree, env)
    with open(os.path.join(out, "1", "pr", "build", "m17link-" + profile, "rfoundry_dm32.bin"), "rb") as f:
        app = f.read()
    flags = run(["sh", "firmware/scripts/build_profiles.sh", "--vars", profile], tree, env).strip()
    man = manifest.make(app, make_variables=flags, capabilities=capabilities(flags), commit=commit, profile=profile, branch_requested=ref, label="experimental", reproduced=True,
                        built_by="m17link-updater build", evidence=["tools/fp3/clean_build.sh: two trees, one image, preflight, stack gate"])
    return store.add(man, app)
