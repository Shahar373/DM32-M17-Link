# SPDX-License-Identifier: MIT
"""Where artifacts come from (PD-20). Every source ends in the same local store, where the same checks run. Fetching,
building, authorizing and installing are four separate steps (PD-23)."""
import glob
import os

from .errors import UpdateError


class LocalInbox:
    """A folder the operator copies packages into (on the Pi: scp). Nothing is uploaded through the web."""

    def __init__(self, folder):
        self.folder = folder

    def fetch(self, store):
        added, refused = [], {}
        for p in sorted(glob.glob(os.path.join(glob.escape(self.folder), "*.zip"))):
            try:
                added.append(store.add_package(p))
            except UpdateError as e:
                refused[os.path.basename(p)] = e.code
        return added, refused


class GitHubReleases:
    """Disabled until the owner changes the no-publishing rule and the licences are answered (C-1, X-12)."""
    enabled = False

    def fetch(self, store):
        raise UpdateError("source_disabled", "publishing firmware to GitHub Releases is not approved (distribution review)")
