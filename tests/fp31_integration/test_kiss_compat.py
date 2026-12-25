# SPDX-License-Identifier: MIT
"""FP3 and FP3.1 radios and hosts together (docs/fp31/SHARED_CONTRACTS.md, C1). SIMULATION."""
import pytest
from m17link import kiss as k
from m17link.client import ControlError, KissClient
from m17link.peer_sim import PeerTransport
from m17link_gateway.simworld import SimWorld


def test_fp3_and_fp31_radios_work_with_a_host_of_the_other_generation():
    """New host, old radio: the bit is absent and the operation is refused. Old host, new radio: the new bits do not disturb GET_INFO."""
    w = SimWorld("SIM1", ["SIM2"], seed=1)
    try:
        with KissClient(PeerTransport(w.gateway_radio)) as c:
            assert not c.get_info().capabilities & (k.CAP_IDENT | k.CAP_ROLE_AUTO | k.CAP_LINK_REPORT)
            for op in range(0x0B, 0x10):
                with pytest.raises(ControlError) as e:
                    c.control(op)
                assert e.value.code == k.ERR_UNKNOWN_OPCODE
            caps = w.gateway_radio._caps
            before = c.get_info()
            w.gateway_radio._caps = lambda *a: caps(*a) | k.CAP_IDENT | k.CAP_ROLE_AUTO
            after = c.get_info()
            assert after.capabilities ^ before.capabilities == k.CAP_IDENT | k.CAP_ROLE_AUTO
            assert (after.firmware, after.profile, after.own_src) == (before.firmware, before.profile, before.own_src)
            assert isinstance(c.get_status(), dict)
    finally:
        w.close()
