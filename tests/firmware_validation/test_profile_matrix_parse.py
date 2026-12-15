# SPDX-License-Identifier: MIT
"""Regression test: the profile matrix read no RAM figure when the linker printed it in KB (Phase 16.1 found this on
m17link-experimental-5b, whose RAM use became exactly 175 KB)."""
import importlib.util
import pathlib

ROOT = pathlib.Path(__file__).resolve().parents[2]
spec = importlib.util.spec_from_file_location("profile_matrix", ROOT / "tools/fwmatrix/profile_matrix.py")
pm = importlib.util.module_from_spec(spec)
spec.loader.exec_module(pm)


def test_linker_sizes_in_bytes_and_kb():
    log = ("=== a: make BOARD=dm32\n           FLASH:      648348 B       880 KB     71.95%\n"
           "             RAM:        175 KB     211456 B     84.75%\n"
           "=== b: make BOARD=dm32\n           FLASH:      1 MB       880 KB\n             RAM:      172848 B     211456 B\n")
    r = pm.parse_build_log(log)
    assert r["a"]["linker_flash"] == 648348 and r["a"]["linker_ram"] == 175 * 1024
    assert r["b"]["linker_flash"] == 1024 * 1024 and r["b"]["linker_ram"] == 172848
