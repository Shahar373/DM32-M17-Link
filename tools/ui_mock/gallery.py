#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
"""Render every DM32 screen (both themes) to PNG: docs/ui-ux/screens/ and the regression goldens.

  python3 tools/ui_mock/gallery.py [--out DIR]
"""
import argparse
import pathlib
import sys

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
import dm32ui as U  # noqa: E402

ROOT = pathlib.Path(__file__).resolve().parents[2]


def scenarios():
    """(name, state) pairs reached through the real navigation code, not by setting screen names directly."""
    def nav(keys, theme="dark", **kw):
        s = U.RadioState(theme=theme, **kw)
        for k in keys:
            U.key(s, k)
        return s
    menu = U.MENU.index
    down = lambda n: ["DOWN"] * n  # noqa: E731
    out = [
        ("home_dual_vfo", nav([])),
        ("menu", nav(["MENU"])),
        ("mode_selector", nav(["MENU", "OK"])),
        ("airband_rx_only", nav(["MENU", "OK"] + down(3) + ["OK"])),
        ("airband_ptt_refused", nav(["MENU", "OK"] + down(3) + ["OK", "PTT"])),
        ("bcast_fm_rx_only", nav(["MENU", "OK"] + down(4) + ["OK"])),
        ("zones", nav(["MENU"] + down(menu("Zones")) + ["OK"])),
        ("contacts", nav(["MENU"] + down(menu("Contacts")) + ["OK"])),
        ("talkgroups", nav(["MENU"] + down(menu("Talkgroups")) + ["OK"])),
        ("m17_menu", nav(["MENU"] + down(menu("M17")) + ["OK"])),
        ("m17_stream", nav(["MENU"] + down(menu("M17")) + ["OK", "OK"])),
        ("m17_sms", nav(["MENU"] + down(menu("M17")) + ["OK", "DOWN", "OK"])),
        ("m17_bert", nav(["MENU"] + down(menu("M17")) + ["OK", "DOWN", "DOWN", "OK"])),
        ("scan", nav(["MENU"] + down(menu("Scan")) + ["OK", "OK"])),
        ("last_heard", nav(["MENU"] + down(menu("Last Heard")) + ["OK"])),
        ("host_link", nav(["MENU"] + down(menu("Host Link")) + ["OK"])),
        ("diagnostics", nav(["MENU"] + down(menu("Diagnostics")) + ["OK"])),
        ("fm_repeater", nav(["MENU"] + down(menu("FM Repeater")) + ["OK"])),
        ("dmr_repeater", nav(["MENU"] + down(menu("DMR Repeater")) + ["OK"])),
        ("rx_only_build_ptt", nav(["PTT"], tx_inhibit=True)),
    ]
    s = U.RadioState()
    U.host_arm_request(s)
    out.append(("host_tx_confirm", s))
    s = U.RadioState(vfo_a=U.Vfo("A", 145_500_000, "FM", "CTCSS 88.5"))
    U.key(s, "PTT")
    out.append(("home_transmitting", s))
    return out


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", default=str(ROOT / "docs/ui-ux/screens"))
    a = ap.parse_args()
    out = pathlib.Path(a.out)
    out.mkdir(parents=True, exist_ok=True)
    n = 0
    for name, s in scenarios():
        for theme in ("dark", "light"):
            s.theme = theme
            U.render(s).save(out / f"{name}_{theme}.png", optimize=True)
            n += 1
    print(f"{n} screens -> {out}")


if __name__ == "__main__":
    main()
