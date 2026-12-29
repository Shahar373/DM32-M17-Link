# SPDX-License-Identifier: MIT
"""Path questions that Windows answers differently from Linux."""
import os


def inside(path, folder):
    """Is ``path`` the folder or under it? Both absolute. On two Windows drives it is not: ``commonpath`` raises there."""
    try:
        return os.path.normcase(os.path.commonpath([path, folder])) == os.path.normcase(folder)
    except ValueError:
        return False
