# SPDX-License-Identifier: MIT
"""Build on demand (PD-21), on a PC with the pinned toolchain (Linux or WSL): a ref becomes an exact commit, the
repository's own tools/fp3/clean_build.sh builds it twice from fresh trees, and only two equal images become an artifact,
labelled experimental. It authorizes nothing and installs nothing."""
import os
import subprocess

from . import manifest
from .errors import UpdateError

PROFILES = ("m17link-fp3-full", "m17link-fp3-hd-lab")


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
    if os.path.commonpath([work, repo]) == repo:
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
    man = manifest.make(app, commit=commit, profile=profile, branch_requested=ref, label="experimental", reproduced=True,
                        built_by="m17link-updater build", evidence=["tools/fp3/clean_build.sh: two trees, one image, preflight, stack gate"])
    return store.add(man, app)
