# SPDX-License-Identifier: MIT
"""FP3 review: the Remote TX permission (m17link_tx_guard.c). HOST only."""
import ctypes
import pathlib

import pytest

HERE = pathlib.Path(__file__).parent


@pytest.fixture
def g(tree, cc, tmp_path):
    rf = tree("base") / "firmware/rf_tree/core"
    (tmp_path / "input").mkdir()
    (tmp_path / "input/input.h").write_text("#pragma once\n#include <stdint.h>\ntypedef enum { INPUT_SRC_KEYS, INPUT_SRC_HOST } input_source_t;\n"
                                            "input_source_t input_last_source(void);\nuint32_t input_injected_keys(void);\n")
    (tmp_path / "hal_time.h").write_text("#pragma once\n#include <stdint.h>\nuint32_t hal_millis(void);\n")
    (tmp_path / "config.h").write_text("")
    lib = cc(f"guard_{tmp_path.name}", [rf / "radio/m17link_tx_guard.c", HERE / "guard_shim.c"], [tmp_path, rf], ["CONFIG_M17LINK_TX_GUARD=1"])
    for f in ("m17link_remote_tx_allowed", "m17link_remote_tx_grant", "m17link_remote_tx_use", "m17link_inhibit_clear_allowed"):
        getattr(lib, f).restype = ctypes.c_bool
    return lib


def test_off_at_power_up_and_only_the_radios_keys_grant(g):
    assert not g.m17link_remote_tx_allowed(0) and not g.m17link_remote_tx_use(1, 0)
    g.g_input(1, 0, 10)
    assert not g.m17link_remote_tx_grant(10)            # the host pressed "yes"
    g.g_input(0, 1, 20)
    assert not g.m17link_remote_tx_grant(20)            # an injected key is still down
    g.g_input(0, 0, 30)
    assert g.m17link_remote_tx_grant(30) and g.m17link_remote_tx_use(1, 40)
    g.m17link_remote_tx_revoke()
    assert not g.m17link_remote_tx_use(1, 50)


def test_it_lapses_after_ten_idle_minutes_also_across_the_clock_wrap(g):
    u = ctypes.c_uint32
    start = (1 << 32) - 60000
    g.g_input(0, 0, u(start))
    assert g.m17link_remote_tx_grant(u(start))
    assert g.m17link_remote_tx_allowed(u(start + 599000))
    assert not g.m17link_remote_tx_allowed(u(start + 600000))
    assert not g.m17link_remote_tx_allowed(u(start + 600001))


def test_the_host_cannot_lift_the_transmit_inhibit(g):
    g.g_input(0, 0, 1000)
    assert g.m17link_inhibit_clear_allowed(2000)
    assert not g.m17link_inhibit_clear_allowed(7000)     # no key for 5 s: a remote write
    g.g_input(1, 0, 7000)
    assert not g.m17link_inhibit_clear_allowed(7001)
