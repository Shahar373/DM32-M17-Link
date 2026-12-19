# SPDX-License-Identifier: MIT
"""Capability RELIABLE (bit 12, post-RC1; docs/protocol/KISS_INTERFACE.md 2.6): the SDK constant and the firmware header
agree. HOST only."""
import pathlib
import re
import sys

ROOT = pathlib.Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "host/sdk/python"))
from m17link import kiss as K  # noqa: E402


def test_cap_reliable_matches_the_header():
    hdr = (ROOT / "host/kiss/include/m17link/kiss.h").read_text()
    m = re.search(r"#define\s+M17L_CAP_RELIABLE\s+\(1u\s*<<\s*(\d+)\)", hdr)
    assert m and int(m.group(1)) == 12
    assert K.CAP_RELIABLE == 1 << 12


def test_cap_reliable_is_not_another_bit():
    others = [K.CAP_GATEWAY_META, K.CAP_SESSION_HOLD]
    assert K.CAP_RELIABLE not in others and K.CAP_RELIABLE & (K.CAP_GATEWAY_META | K.CAP_SESSION_HOLD) == 0
