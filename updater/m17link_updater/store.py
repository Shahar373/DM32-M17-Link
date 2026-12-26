# SPDX-License-Identifier: MIT
"""Local artifacts, the owner's approvals, and which versions were installed. Everything stays on this machine."""
import io
import json
import os
import re
import time
import zipfile

from . import layout, manifest
from .errors import UpdateError


class Store:
    def __init__(self, root):
        self.root = os.path.abspath(root)
        self.artifacts = os.path.join(self.root, "artifacts")

    # ---- artifacts ------------------------------------------------------------------------------------
    def _dir(self, sha):
        if not re.fullmatch(r"[0-9a-f]{64}", sha or ""):
            raise UpdateError("artifact_unknown", "not a SHA-256")
        return os.path.join(self.artifacts, sha)

    def add(self, man, app):
        manifest.validate(man, app)
        d = self._dir(man["application"]["sha256"])
        p = os.path.join(d, "manifest.json")
        if os.path.isfile(p):
            self.load(man["application"]["sha256"])         # an existing entry is checked, never replaced
            return man["application"]["sha256"]
        layout.write_atomic(os.path.join(d, "app.bin"), app)
        layout.write_atomic(p, manifest.dumps(man))
        return man["application"]["sha256"]

    def export(self, sha, path):
        """One package as ``add_package`` reads it, to carry to another computer. Its approval does not go with it."""
        man, app = self.load(sha)
        buf = io.BytesIO()
        with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as z:
            z.writestr("manifest.json", manifest.dumps(man))
            z.writestr("app.bin", app)
        layout.write_atomic(os.path.abspath(path), buf.getvalue())
        return os.path.abspath(path)

    def add_package(self, path):
        """A local package: a folder or a zip holding manifest.json and app.bin, and nothing that is read besides."""
        try:
            if os.path.isdir(path):
                parts = {n: _read_limited(os.path.join(path, n)) for n in ("manifest.json", "app.bin")}
            else:
                with zipfile.ZipFile(path) as z:
                    parts = {}
                    for n in ("manifest.json", "app.bin"):
                        if z.getinfo(n).file_size > manifest.MAX_PACKAGE:
                            manifest.bad(f"{n} is too large")
                        parts[n] = z.read(n)
            man = json.loads(parts["manifest.json"].decode("utf-8"))
        except (OSError, KeyError, ValueError, zipfile.BadZipFile, RecursionError, RuntimeError, NotImplementedError) as e:
            raise UpdateError("package_corrupt", f"{type(e).__name__}: {e}")
        return self.add(man, parts["app.bin"])

    def load(self, sha):
        """(manifest, image), verified again on every use."""
        d = self._dir(sha)
        if not os.path.isfile(os.path.join(d, "manifest.json")):
            raise UpdateError("artifact_unknown", sha[:16])
        try:
            with open(os.path.join(d, "manifest.json"), "rb") as f:
                man = json.load(f)
            app = _read_limited(os.path.join(d, "app.bin"))
        except (OSError, ValueError, RecursionError) as e:
            raise UpdateError("package_corrupt", str(e))
        manifest.validate(man, app)
        if man["application"]["sha256"] != sha:
            raise UpdateError("integrity_mismatch", "the stored artifact is filed under another hash")
        return man, app

    def list(self):
        out = []
        for sha in sorted(os.listdir(self.artifacts)) if os.path.isdir(self.artifacts) else []:
            try:
                out.append(self.load(sha)[0])
            except UpdateError:
                continue
        return out

    # ---- approvals and history: append-only ------------------------------------------------------------
    def _append(self, name, rec):
        os.makedirs(self.root, exist_ok=True)
        with open(os.path.join(self.root, name), "ab") as f:
            f.write((json.dumps(rec, ensure_ascii=False) + "\n").encode("utf-8"))
            f.flush()
            os.fsync(f.fileno())

    def _lines(self, name):
        try:
            with open(os.path.join(self.root, name), "rb") as f:
                rows = f.read().split(b"\n")
        except FileNotFoundError:
            return []
        out = []
        for row in rows:
            try:
                out.append(json.loads(row))
            except ValueError:
                continue                        # a torn last line is not a record
        return out

    def authorize(self, sha, device_id, confirm, by="owner"):
        """The owner's approval of one image, as its manifest describes it, for one radio. ``confirm`` is the last 8 digits
        of the SHA-256, typed."""
        man = self.load(sha)[0]
        if (confirm or "").strip().lower() != sha[-8:]:
            raise UpdateError("confirmation_mismatch", "the typed digits are not the end of this SHA-256")
        self._append("approvals.jsonl", {"sha256": sha, "manifest": layout.sha256(manifest.dumps(man)), "device_id": device_id,
                                         "scope": "install", "by": by, "at": time.time()})

    def authorized(self, sha, device_id):
        """False once the manifest is not the one that was approved (S8-51)."""
        try:
            now = layout.sha256(manifest.dumps(self.load(sha)[0]))
        except UpdateError:
            return False
        return any(a.get("sha256") == sha and a.get("device_id") == device_id and a.get("manifest") == now
                   for a in self._lines("approvals.jsonl"))

    def record_install(self, sha, device_id, job_id, **outcome):
        """Every verified write, with what was learnt after the restart."""
        self._append("installs.jsonl", {"sha256": sha, "device_id": device_id, "job_id": job_id, "at": time.time(), **outcome})

    def history(self, device_id):
        return [r for r in self._lines("installs.jsonl") if r.get("device_id") == device_id]

    def installed_versions(self, device_id):
        """Versions that ran on this radio, newest first: approved, written, verified and confirmed to start."""
        seen, out = set(), []
        for r in reversed(self.history(device_id)):
            sha = r.get("sha256")
            ran = r.get("boot") == "confirmed" and r.get("identity") in ("verified", "not_applicable")
            if ran and sha not in seen and self.authorized(sha, device_id):
                seen.add(sha)
                out.append(sha)
        return out


def _read_limited(path):
    if os.path.getsize(path) > manifest.MAX_PACKAGE:
        manifest.bad(f"{os.path.basename(path)} is too large")
    with open(path, "rb") as f:
        return f.read()
