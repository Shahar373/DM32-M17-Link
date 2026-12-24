# SPDX-License-Identifier: MIT
"""The gateway hand-over (contract C3, against a stand-in: the gateway side does not exist yet) and the GET_INFO check
against the SDK's simulated TNC."""
import io
import json
import urllib.error

import pytest

from m17link_updater import lease, postcheck
from m17link_updater.errors import UpdateError


class Gateway:
    def __init__(self, fail=None):
        self.calls, self.fail = [], fail

    def __call__(self, req, timeout):
        self.calls.append(req.full_url.rsplit("/", 1)[1])
        if isinstance(self.fail, int):
            raise urllib.error.HTTPError(req.full_url, self.fail, "no", {}, None)
        if self.fail:
            raise self.fail
        return io.BytesIO(json.dumps({"generation": 7}).encode())


def gw(tmp_path, fake):
    return lease.GatewayLease(lease.GatewayClient("http://127.0.0.1:8480", "t", opener=fake), lease.LocalLease(str(tmp_path)))


def test_hand_over_and_return(tmp_path):
    g = Gateway()
    gw(tmp_path, g).acquire("/dev/ttyUSB0", "update")(resume=True)
    assert g.calls == ["release", "resume"]


def test_no_resume_after_a_doubtful_write(tmp_path):
    g = Gateway()
    gw(tmp_path, g).acquire("/dev/ttyUSB0", "update")(resume=False)
    assert g.calls == ["release"]


@pytest.mark.parametrize("status,code", [(409, "handover_refused"), (404, "handover_unsupported")])
def test_refused_hand_over_opens_nothing(tmp_path, status, code):
    with pytest.raises(UpdateError, match=code):
        gw(tmp_path, Gateway(status)).acquire("/dev/ttyUSB0", "update")
    assert not list(tmp_path.glob("*.lock"))


def test_a_stopped_gateway_leaves_the_lock_to_decide(tmp_path):
    release = gw(tmp_path, Gateway(urllib.error.URLError("refused"))).acquire("/dev/ttyUSB0", "update")
    with pytest.raises(UpdateError, match="port_busy"):
        lease.LocalLease(str(tmp_path)).acquire("/dev/ttyUSB0", "x")
    release()


def test_get_info_against_the_simulated_tnc():
    from m17link.transport import SimTransport
    info = postcheck.kiss_info("sim", transport=SimTransport())
    assert info["capabilities"] and info["profile"] is not None
    postcheck.compare(info, {"callsign": info["callsign"]}, {"capabilities": []})
