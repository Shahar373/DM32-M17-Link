# SPDX-License-Identifier: MIT
"""Frozen entry point of M17Link Studio."""
import multiprocessing
import os
import sys

from m17link_studio.manager.__main__ import main

if __name__ == "__main__":
    multiprocessing.freeze_support()
    if sys.stdout is None:              # windowed program: there is no console to write to
        sys.stdout = sys.stderr = open(os.devnull, "w", encoding="utf-8")
    sys.exit(main())
