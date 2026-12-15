# SPDX-License-Identifier: MIT
"""WCAG 2.1 contrast of the page's palettes (both themes), read from styles.css.

Text colours need 4.5:1 (AA, normal text); status colours are used as text in pills and warnings, so they need
4.5:1 on the panels too; icon-only colours need 3:1 (non-text contrast).
"""
import re
from pathlib import Path

import pytest

CSS = (Path(__file__).resolve().parents[2] / "station_map" / "m17link_station_map" / "web" / "styles.css").read_text()


def _lum(h):
    r, g, b = (int(h[i:i + 2], 16) / 255 for i in (1, 3, 5))
    f = lambda c: c / 12.92 if c <= 0.03928 else ((c + 0.055) / 1.055) ** 2.4  # noqa: E731
    return 0.2126 * f(r) + 0.7152 * f(g) + 0.0722 * f(b)


def ratio(a, b):
    la, lb = sorted((_lum(a), _lum(b)), reverse=True)
    return (la + 0.05) / (lb + 0.05)


def palette(theme):
    root = dict(re.findall(r"--([a-z0-9_-]+):\s*(#[0-9a-fA-F]{6})", CSS.split("}")[0]))
    body = re.search(r"\.theme-" + theme + r"\s*\{([^}]*)\}", CSS).group(1)
    root.update(re.findall(r"--([a-z0-9_-]+):\s*(#[0-9a-fA-F]{6})", body))
    return root


TEXT = ["text", "muted", "accent", "danger", "c-current", "c-recent", "c-stale", "c-old", "c-no_fix"]


@pytest.mark.parametrize("theme", ["dark", "light"])
def test_text_contrast_aa(theme):
    p = palette(theme)
    bad = [(fg, bg, round(ratio(p[fg], p[bg]), 2)) for fg in TEXT for bg in ("bg", "panel", "panel2", "raised")
           if ratio(p[fg], p[bg]) < 4.5]
    assert not bad, bad


@pytest.mark.parametrize("theme", ["dark", "light"])
def test_icon_contrast(theme):
    p = palette(theme)
    for bg in ("bg", "panel", "panel2", "raised"):
        assert ratio(p["faint"], p[bg]) >= 3.0, (bg, ratio(p["faint"], p[bg]))
