# SPDX-License-Identifier: MIT
"""Read-only status page: a fake radio HTTP server on loopback and the simulated TNC. No radio."""
import json
import pathlib
import sys
import threading
import urllib.error
import urllib.request

LOCAL = urllib.request.build_opener(urllib.request.ProxyHandler({}))
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

ROOT = pathlib.Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "host/sdk/python"))

import pytest  # noqa: E402

from m17link import webstatus as W  # noqa: E402
from m17link.client import KissClient  # noqa: E402
from m17link.tnc_sim import SimulatedTNC  # noqa: E402
from m17link.transport import SimTransport  # noqa: E402

STATUS = {"radio": "DM-32UV", "version": "56417e3e-dirty", "uptime_s": 99, "state": "rx", "mode": "fm",
          "channel_number": 3, "channel": "RPT 1", "rx_hz": 438650000, "tx_hz": 431050000, "rssi_dbm": -88,
          "squelch": 1, "battery_pct": 71, "battery_mv": 7700, "dmr": {"own_id": 4251234, "cc": 1, "ts": 2}}
M17LINK = {"section": "m17link", "m17link.built": "1", "m17link.rx_only": "0", "m17link.session": "1",
           "m17link.armed": "0", "m17link.rx_packets": "5", "m17link.tx_refused": "2"}


class FakeRadio(BaseHTTPRequestHandler):
    seen: list = []

    def log_message(self, *a):
        pass

    def do_GET(self):
        FakeRadio.seen.append(("GET", self.path))
        if self.path == "/status":
            body = STATUS
        elif self.path == "/api/view?section=m17link":
            body = M17LINK
        else:
            self.send_response(404)
            self.end_headers()
            return
        b = json.dumps(body).encode()
        self.send_response(200)
        self.send_header("Content-Length", str(len(b)))
        self.end_headers()
        self.wfile.write(b)

    def do_POST(self):
        FakeRadio.seen.append(("POST", self.path))
        self.send_response(500)
        self.end_headers()


@pytest.fixture
def radio():
    srv = ThreadingHTTPServer(("127.0.0.1", 0), FakeRadio)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    FakeRadio.seen = []
    yield f"http://127.0.0.1:{srv.server_address[1]}"
    srv.shutdown()


def test_model_maps_and_marks_unavailable(radio):
    m = W.build_model(W.RadioHttpSource(radio, timeout=1).read())
    s = m["sections"]
    assert s["Device"]["firmware"] == {"value": "56417e3e-dirty", "source": "radio /status"}
    assert s["Radio"]["repeater_shift"]["value"] == "-7.6000 MHz"
    assert s["DMR"]["cc"]["value"] == 1 and s["DMR"]["private"]["value"] == W.UNAVAILABLE
    assert s["M17 host link"]["session"]["value"] == "1" and s["M17 host link"]["tx_capable"]["value"] == W.UNAVAILABLE
    assert s["Packet stats"]["tx_refused"]["value"] == "2"
    assert s["Power"]["supply_mv"] == {"value": W.UNAVAILABLE, "source": ""}
    assert s["Faults"] == {"faults": {"value": W.UNAVAILABLE, "source": ""}}       # 404 sections: unavailable
    assert not m["simulated"]
    assert all(method == "GET" for method, _ in FakeRadio.seen)                    # the page only ever reads


def test_no_radio_everything_unavailable():
    m = W.build_model(W.RadioHttpSource("http://127.0.0.1:9", timeout=0.2).read())
    vals = [f["value"] for sec in m["sections"].values() for f in sec.values()]
    assert set(vals) == {W.UNAVAILABLE}


def test_server_is_read_only_and_loopback(radio):
    tnc = SimulatedTNC()
    c = KissClient(SimTransport(tnc), keepalive=None).start()
    s = W.StatusServer([W.RadioHttpSource(radio, timeout=1), W.KissSource(c)], port=0)
    try:
        assert s.httpd.server_address[0] == "127.0.0.1"
        s.refresh()
        s.start(interval=10)
        base = f"http://127.0.0.1:{s.port}"
        page = LOCAL.open(base + "/").read().decode()
        assert "read only" in page and "unavailable" in page
        model = json.loads(LOCAL.open(base + "/model.json").read())
        dev = model["sections"]["Device"]
        assert dev["tnc_firmware"]["source"] == "KISS GET_INFO" and "tx_packet" in dev["capabilities"]["value"]
        assert model["sections"]["M17 host link"]["armed (TNC)"]["value"] is False
        for method in ("POST", "PUT", "DELETE", "PATCH"):
            with pytest.raises(urllib.error.HTTPError) as e:
                LOCAL.open(urllib.request.Request(base + "/model.json", data=b"{}", method=method))
            assert e.value.code == 405
        assert not tnc.armed and not tnc.arm_pending                                 # nothing asked to arm
    finally:
        s.close()
        c.close()


def test_simulation_is_labelled():
    s = W.StatusServer([W.SimSource()], port=0, simulated=True)
    try:
        s.refresh()
        assert s.model["simulated"] and s.model["sections"]["Device"]["radio"]["source"] == "simulation"
        assert "SIMULATION" in W.PAGE
    finally:
        s.close()
