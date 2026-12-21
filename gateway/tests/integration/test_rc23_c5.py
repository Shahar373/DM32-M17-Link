# SPDX-License-Identifier: MIT
"""RC2.3 C5: the level of exactly the packet that carried it, from the radio's receiver to the handheld (docs/rc2-3/PHASE_C5.md).

HOST only, and every level is SYNTHETIC (``fw.level``): no radio, no RF, no calibration. The firmware's own code runs on both
ends as a host process (tools/rc23/fw_rx.py): a handheld's packet as M17 symbols -> the Gateway radio's framer and M17 receiver
-> m17link_port.c / m17_tnc.c -> KISS bytes -> the DM32 backend -> station model -> DT1 -> KISS -> the radio's packet encoder
-> the handheld's receiver and app state."""
from __future__ import annotations

import asyncio
import time

import pytest

from m17link import kiss as K
from test_rc23_c4b import FIELD, GOLD, GW, dm32_gateway, fw_rx, needs_tree, pump
from test_rc23_receive import d1
from vgw_fakes import wait_for

pytestmark = needs_tree
OTHER = "4X9OTH"


class Cable(fw_rx.FwTransport):
    """The serial cable, with a test's faults on whole KISS frames, radio -> host."""

    def __init__(self, link):
        super().__init__(link)
        self.part, self.fault, self.seen = b"", lambda kind, f: [f], []

    def tamper(self, rx):
        out = b""
        self.part += rx
        while (n := self.part.find(b"\xc0", 1)) > 0:
            f, self.part = self.part[:n + 1], self.part[n + 1:]
            d = K.Decoder().feed(f)
            kind = "" if not d else "packet" if d[0].port == K.PORT_FULL and d[0].cmd == K.CMD_DATA else \
                "meta" if (c := K.Control.parse(d[0].payload)) and c.opcode == K.OP_RX_META else ""
            if kind:
                self.seen.append((kind, d[0].payload))
            out += b"".join(self.fault(kind, f)) if kind else f
        return out


class Net:
    """One Gateway on the firmware's port code, on the harness clock."""

    async def start(self, make_cfg, fw, sub, *, events=True):
        self.fw, self.t0 = fw, time.monotonic()
        fw.gateway_radio(GW)
        self.cables = []
        self.g, self.skew = await dm32_gateway(make_cfg, sub, self.cable, simulated=False)
        self.tick = asyncio.create_task(self.clock())
        if events:
            await self.wait_events()
        return self

    def cable(self):
        self.cables.append(Cable(self.fw))
        return self.cables[-1]

    async def clock(self):
        while True:
            self.fw.now(1000 + int((time.monotonic() - self.t0) * 1000))
            await asyncio.sleep(0.01)

    async def wait_events(self):
        await wait_for(lambda: self.adapter.info.rx_events, timeout=10, what="receive event ids on")

    @property
    def adapter(self):
        return self.g.backend.adapter

    @property
    def why(self):
        return self.adapter.m.assoc.counters

    async def field(self, raw, dbm, src=FIELD, **kw):
        """One handheld packet heard at a SYNTHETIC level."""
        self.fw.level(dbm, **kw)
        assert self.fw.from_field(src, GW, raw)

    def station(self, call=FIELD):
        return self.g.stations.get(call) or {}

    async def reports(self, n):
        await wait_for(lambda: self.count() >= n, timeout=10, what=f"{n} reports")
        return self.g.db.all("SELECT * FROM rc23_reports ORDER BY rowid")

    def count(self):
        return self.g.db.one("SELECT COUNT(*) AS n FROM rc23_reports")["n"]

    async def stop(self):
        self.tick.cancel()
        await self.g.stop()


def link(tmp_path_factory, events):
    d = tmp_path_factory.getbasetemp() / f"fw_rx_c5_{events}"
    if not (d / "fw_rx").exists():
        d.mkdir(exist_ok=True)
        fw_rx.build(d, events)
    x = fw_rx.FwLink(d / "fw_rx")
    x.now(1000)
    x.handheld(FIELD, GW)
    return x


@pytest.fixture
def fw(tmp_path_factory):
    x = link(tmp_path_factory, True)
    yield x
    x.close()


@pytest.fixture
def old_fw(tmp_path_factory):
    x = link(tmp_path_factory, False)
    yield x
    x.close()


def dt1(i=0):
    return bytes.fromhex(GOLD["dt1"][i]["hex"])


async def return_reports(n):
    n.g.arm_tx("admin")
    for _ in range(200):
        n.g.backend.device_tx_ready()
        if n.fw.cmd("confirm") == "ok":
            break
        await asyncio.sleep(0.05)
    n.skew.s += 60
    await pump(n.g.return_telemetry, n.skew, 40)


@pytest.mark.parametrize("listener", [FIELD, OTHER])
async def test_the_whole_way_round(make_cfg, fw, listener):
    """The report goes to FIELD with the level FIELD was heard at; the other handheld hears the same symbols and takes nothing."""
    fw.handheld(listener, GW)
    n = await Net().start(make_cfg, fw, f"round{listener}")
    try:
        await n.field(dt1(), -87)
        await n.field(d1(901), -61, src=OTHER)                    # another handheld, much stronger, right after
        await n.reports(2)
        await wait_for(lambda: n.why["matched"] == 2, what="both levels")
        s, o = n.station(), n.station(OTHER)
        assert (s["rssi_dbm"], s["rssi_basis"]) == (-87, "estimated") and abs(s["link_at"] - time.time()) < 10
        assert (o["rssi_dbm"], o["rssi_basis"]) == (-61, "estimated")
        kinds = [k for k, _ in n.cables[-1].seen]
        assert kinds.count("packet") == kinds.count("meta") == 2
        await return_reports(n)
        h = fw.snap()
        assert h["sends"] == 0 and h["crc_ok"] == h["gw_packets"] >= 3 and "dt1" in n.g.return_telemetry.last
        if listener == FIELD:
            assert (h["n_dt1"], h["rssi_ours"], h["rssi"]) == (1, 1, -87) and 0 <= h["rssi_age"] <= 60
        else:
            assert (h["n_dt1"], h["rssi_ours"], h["rssi"]) == (0, 0, 999)
    finally:
        await n.stop()


async def test_faults_on_the_cable_give_unknown_never_another_packets_level(make_cfg, fw):
    n = await Net().start(make_cfg, fw, "faults")
    c = n.cables[-1]
    try:
        drop = lambda what: lambda kind, f: [] if kind == what else [f]                      # noqa: E731
        c.fault = drop("meta")
        await n.field(d1(1), -40)
        await n.reports(1)
        assert n.why["no_meta"] == 1 and n.station().get("rssi_dbm") is None
        c.fault = drop("packet")                                                            # its RX_META arrives alone
        await n.field(d1(2), -41)
        await asyncio.sleep(0.2)
        c.fault = lambda kind, f: [f, f]                                                    # everything twice
        await n.field(d1(3), -90)
        await wait_for(lambda: n.station().get("rssi_dbm") == -90, what="the level, once")
        assert n.why["duplicate"] == 1
        held = []

        def swap(kind, f):                                                                  # RX_META before its packet
            if kind == "packet":
                held.append(f)
                return []
            return [f, held.pop()]
        c.fault = swap
        await n.field(d1(4), -91)
        await wait_for(lambda: n.station()["rssi_dbm"] == -91, what="reordered")
        c.fault = lambda kind, f: [f[:-6] + bytes([f[-6] ^ 1]) + f[-5:]] if kind == "meta" else [f]      # damaged extension
        await n.field(d1(5), -42)
        await wait_for(lambda: n.why["no_meta"] == 2, what="given up")
        assert n.why["meta_damaged"] == 1 and n.station()["rssi_dbm"] == -91
        c.fault = lambda kind, f: [f]
        for age, basis in ((400, 2), (10, 0)):                                              # sampled before the packet; no unit known
            await n.field(d1(10 + age), -43, basis=basis, age_ms=age)
        await wait_for(lambda: n.why["not_measured"] == 2, what="not measured during the packet")
        assert n.station()["rssi_dbm"] == -91 and len(n.adapter.m.assoc) <= 32
        rows = await n.reports(6)
        assert {r["local_rssi_dbm"] for r in rows} == {None, -90, -91}
    finally:
        await n.stop()


async def test_the_same_vd_id_and_bytes_from_two_senders(make_cfg, fw):
    n = await Net().start(make_cfg, fw, "same")
    try:
        await n.field(d1(7), -70)
        await n.field(d1(7), -95, src=OTHER)                      # the packet CRC is the same, too
        await wait_for(lambda: n.why["matched"] == 2, what="both")
        await n.reports(2)
        assert (n.station()["rssi_dbm"], n.station(OTHER)["rssi_dbm"]) == (-70, -95)
    finally:
        await n.stop()


async def test_restart_and_reconnect_ask_again_and_mix_nothing(make_cfg, fw):
    n = await Net().start(make_cfg, fw, "reconnect")
    try:
        await n.field(d1(1), -70)
        await wait_for(lambda: n.why["matched"] == 1, what="the first")
        fw.unplugged = True
        await wait_for(lambda: n.g.backend.state != "connected", timeout=15, what="unplugged")
        fw.gateway_radio(GW)                                      # the radio restarted: it counts events from the start again
        fw.unplugged = False
        await wait_for(lambda: n.g.backend.state == "connected", timeout=20, what="back")
        await n.wait_events()
        await n.field(d1(2), -80)
        await wait_for(lambda: n.station().get("rssi_dbm") == -80, what="the level after the restart")
        assert n.why["conflicts"] == 0
    finally:
        await n.stop()


async def test_older_firmware_reports_without_a_level(make_cfg, old_fw):
    n = await Net().start(make_cfg, old_fw, "oldfw", events=False)
    try:
        assert not n.adapter.info.capabilities & K.CAP_RX_EVENT
        await n.field(dt1(), -50)
        await n.field(d1(2), -51)
        await n.reports(2)
        assert n.why["unsupported"] == 2 and n.station().get("rssi_dbm") is None and not n.adapter.info.rx_events
        await return_reports(n)
        h = old_fw.snap()
        assert (h["n_dt1"], h["rssi"], h["rssi_ours"]) == (1, 999, 0)         # returned, and says unknown
    finally:
        await n.stop()


async def test_an_older_host_gets_the_frames_it_knows(make_cfg, fw, old_fw, monkeypatch):
    """The Gateway without the request is the host before C5: the new firmware's port 1 bytes equal the older firmware's."""
    from m17link_gateway.radio import RadioAdapter
    monkeypatch.setattr(RadioAdapter, "request_rx_events", lambda self: False)
    got = []
    for i, link_ in enumerate((fw, old_fw)):
        n = await Net().start(make_cfg, link_, f"oldhost{i}", events=False)
        try:
            await n.field(dt1(), -50)
            await n.reports(1)
            got.append(list(n.cables[-1].seen))
        finally:
            await n.stop()
    assert got[0] == got[1] and [k for k, _ in got[0]] == ["packet"]
