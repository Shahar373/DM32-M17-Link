# SPDX-License-Identifier: MIT
"""Import of the application image the owner already has from an approved FP3 kit, so that the first routine update knows
what the radio runs and can go back to it. The pins are the approved entry of tools/fp3-kit/candidate.json (a test keeps
them equal). The image is recognised by its SHA-256 only, whatever the file is called. Importing approves nothing."""
import os
import zipfile

from . import layout, manifest
from .errors import UpdateError

RELEASES = ({"commit": "5ea1b0df090e7ae4c049b717ee045ec7cbd926d8", "profile": "m17link-fp3-full",
             "sha256": "b880de69ad9a9b1eb62cf09afdf853687028c8a23c3b2dd1771023605e0962be", "size": 764152,
             "name": "FP3 RC1"},)


def _candidates(path, sizes):
    """Contents of the files of the right size: the file itself, a folder tree, or a zip (the kit as downloaded)."""
    if os.path.isdir(path):
        for root, _, names in os.walk(path):
            for n in names:
                p = os.path.join(root, n)
                if os.path.getsize(p) in sizes:
                    with open(p, "rb") as f:
                        yield f.read()
    elif zipfile.is_zipfile(path):
        with zipfile.ZipFile(path) as z:
            for info in z.infolist():
                if info.file_size in sizes:
                    yield z.read(info)
    elif os.path.getsize(path) in sizes:
        with open(path, "rb") as f:
            yield f.read()


def import_release(store, path, releases=RELEASES):
    """-> the SHA-256 added to the store."""
    by_sha = {r["sha256"]: r for r in releases}
    try:
        for data in _candidates(path, {r["size"] for r in releases}):
            r = by_sha.get(layout.sha256(data))
            if r:
                return store.add(manifest.make(data, commit=r["commit"], profile=r["profile"], version=r["name"], label="candidate",
                                               reproduced=True, evidence=["tools/fp3-kit/candidate.json"]), data)
    except (OSError, zipfile.BadZipFile) as e:
        raise UpdateError("package_corrupt", f"{type(e).__name__}: {e}")
    raise UpdateError("unknown_release", "no file there is an approved release image (by SHA-256)")
