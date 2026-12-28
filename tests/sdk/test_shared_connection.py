# SPDX-License-Identifier: MIT
"""CR-007: one radio connection shared by several applications (Messenger, DATA ONLY, raw bearers).
PROTOCOL SIMULATION over two virtual radios, real time, real KissClient and reader thread."""
import pathlib
import sys
import threading
import time

import pytest

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[2] / "host/sdk/python"))
from m17link import bearer as B, payloads as PL, peer_sim as S  # noqa: E402
from m17link.client import KissClient, RxPacket, TxLease  # noqa: E402
from m17link.connection import ConnectionHub  # noqa: E402
from m17link.data_only import DataOnly  # noqa: E402
from m17link.data_session import DataOnlySession  # noqa: E402
from m17link.messenger import Messenger, State  # noqa: E402
from m17link.ports import PortBusy, PortRegistry  # noqa: E402


class Opened:
    """Counts how many transports the hub opened."""

    def __init__(self, radio):
        self.radio, self.n = radio, 0

    def __call__(self):
        self.n += 1
        return S.PeerTransport(self.radio)


@pytest.fixture
def rig():
    medium, ra, rb = S.pair("N0AAA", "N0BBB")
    ra.armed = rb.armed = True
    hub = ConnectionHub()
    opened = Opened(ra)
    peer = KissClient(S.PeerTransport(rb)).start()
    yield medium, ra, rb, hub, opened, peer
    hub.close_all()
    peer.close()


def _threads(prefix):
    return [t for t in threading.enumerate() if t.name.startswith(prefix) and t.is_alive()]


def test_one_physical_connection_reference_counted(rig):
    medium, ra, rb, hub, opened, peer = rig
    a = hub.acquire("sim-radio", "Conversations", opened)
    b = hub.acquire("sim-radio", "DATA ONLY", opened)
    assert opened.n == 1 and a.shared is b.shared and hub.users("sim-radio") == ["Conversations", "DATA ONLY"]
    with pytest.raises(ValueError):
        hub.acquire("sim-radio", "DATA ONLY", opened)
    a.close()
    assert b.shared._thread.is_alive() and b.ping()
    b.close()
    assert not b.shared.connected.is_set() and hub.users("sim-radio") == []
    c = hub.acquire("sim-radio", "DATA ONLY", opened)          # a fresh connection after the last user left
    assert opened.n == 2 and c.ping()


def test_every_user_receives_every_event(rig):
    medium, ra, rb, hub, opened, peer = rig
    a = hub.acquire("sim-radio", "Conversations", opened)
    b = hub.acquire("sim-radio", "DATA ONLY", opened)
    for i in range(20):
        peer.send_full_packet(B.make_lsf("N0AAA", "N0BBB", stream=False), bytes([0, i]))
        time.sleep(0.15)                                       # one packet on air at a time
    got = {}
    for name, v in (("a", a), ("b", b)):
        evs = [e for e in v.events(timeout=0.5) if isinstance(e, RxPacket)]
        got[name] = [e.data[1] for e in evs]
    assert got["a"] == got["b"] == list(range(20))


def test_concurrent_control_requests_never_swap_answers(rig):
    medium, ra, rb, hub, opened, peer = rig
    ra.cfg.serial_latency_s = 0.002
    views = [hub.acquire("sim-radio", f"user{i}", opened) for i in range(4)]
    errors = []

    def worker(v, i):
        for k in range(150):
            data = f"{i}:{k}".encode()
            try:
                if not v.ping(data):
                    errors.append(("mismatch", i, k))
                if k % 10 == 0:
                    v.get_status()
            except Exception as e:  # noqa: BLE001
                errors.append((repr(e), i, k))
    ts = [threading.Thread(target=worker, args=(v, i)) for i, v in enumerate(views)]
    for t in ts:
        t.start()
    for t in ts:
        t.join(60)
    assert errors == []


def test_transmissions_are_serialised_no_packet_inside_a_stream(rig):
    medium, ra, rb, hub, opened, peer = rig
    va = hub.acquire("sim-radio", "DATA ONLY", opened)
    vb = hub.acquire("sim-radio", "Packets", opened)
    stream = DataOnly(va, "N0AAA").open()
    packets = B.M17PacketBearer(vb, "N0AAA").open()
    rxs = DataOnly(peer, "N0BBB").open()
    try:
        data = bytes(range(256)) * 6                            # ~4 s stream
        t1 = stream.submit("N0BBB", data)
        time.sleep(0.3)                                         # the stream is on air now
        t2 = packets.submit("N0BBB", b"short message")
        assert t1.wait(15) and t2.wait(15)
        assert t1.state == B.TransferState.SENT and t2.state == B.TransferState.SENT, (t1.error, t2.error)
        assert t2.milestones["frames_handed"] >= t1.milestones["radio_finished"]
        assert ra.c.protocol_violations == 0 and ra.c.tx_refused == 0 and ra.c.zero_fill == 0
        assert rxs.receive(2).payload == data
    finally:
        for x in (stream, packets, rxs):
            x.close()


def test_messenger_and_data_only_session_share_one_radio(rig):
    medium, ra, rb, hub, opened, peer = rig
    ra.cfg.ext_status = True        # as the integrated firmware: its status numbers each packet; without it "sent" is never said
    says = ra._packet_result        # and it says when a packet has gone out, not only that it took it over
    ra._packet_result = lambda code, refusal=0: says(1 if code == 8 else code, refusal)
    reg = PortRegistry()
    m = Messenger("N0AAA")
    reg.claim("sim-radio", "Conversations", shared=True)
    m.connect(opened, client_factory=lambda: hub.acquire("sim-radio", "Conversations", opened))
    events = []
    s = DataOnlySession(registry=reg, hub=hub, on_event=lambda k, d: events.append(k))
    try:
        s.connect("sim-radio", "N0AAA", transport_factory=opened)
        end = time.monotonic() + 5
        while s.snapshot()["connection"] != "CONNECTED" and time.monotonic() < end:
            m.process()
            time.sleep(0.02)
        assert opened.n == 1 and sorted(hub.users("sim-radio")) == ["Conversations", "DATA ONLY"]
        watch = peer.subscribe(name="test")                   # sees every event the peer's DataOnly also sees
        rxs = DataOnly(peer, "N0BBB").open()
        data = "שלום מהמחשב ".encode() * 40
        xid = s.send("N0BBB", PL.make("text", data.decode()))
        time.sleep(0.4)
        local = m.compose("N0BBB", "during the data transfer", receipt=False)
        m.submit(local)
        end = time.monotonic() + 20
        while time.monotonic() < end:
            m.process()
            r = s.find(xid)
            if r.state in ("SUBMITTED", "FAILED", "TIMEOUT") and m.find(local).state in (State.SENT, State.FAILED):
                break
            time.sleep(0.02)
        r = s.find(xid)
        assert r.state == "SUBMITTED", r.error
        assert m.find(local).state == State.SENT, m.find(local).error
        assert ra.c.protocol_violations == 0 and ra.c.tx_refused == 0
        assert rxs.receive(2).payload == data
        packets = []
        while (e := watch.get_event(0.3)) is not None:
            if isinstance(e, RxPacket):
                packets.append(e)
        assert any(b"during the data transfer" in e.data for e in packets)
        rxs.close()
    finally:
        s.disconnect()
        s.shutdown()
        m.disconnect()


def test_lease_expires_when_an_owner_dies():
    lease = TxLease()
    assert lease.acquire("crashed", hold_s=0.2)
    assert not lease.acquire("other", hold_s=1, timeout=0.05)
    t0 = time.monotonic()
    assert lease.acquire("other", hold_s=1, timeout=1.0)
    assert 0.1 < time.monotonic() - t0 < 0.5 and lease.expired == 1
    assert lease.acquire("other") and lease.holder() == "other"      # re-entrant
    lease.release("other")
    assert lease.holder() == "other"
    lease.release("other")
    assert lease.holder() is None


def test_reconnect_keeps_every_user(rig):
    medium, ra, rb, hub, opened, peer = rig
    a = hub.acquire("sim-radio", "Conversations", opened)
    b = hub.acquire("sim-radio", "DATA ONLY", opened)
    ra.unplug()
    time.sleep(0.15)
    ra.unplug(False)
    end = time.monotonic() + 3
    ok = False
    while time.monotonic() < end and not ok:
        try:
            ok = a.ping() and b.ping()
        except Exception:  # noqa: BLE001
            time.sleep(0.1)
    assert ok and a.shared.stats.reconnects >= 1
    peer.send_full_packet(B.make_lsf("N0AAA", "N0BBB", stream=False), b"\x00after")
    time.sleep(0.4)
    for v in (a, b):
        assert any(isinstance(e, RxPacket) and e.data == b"\x00after" for e in v.events(timeout=0.3))


def test_dead_connection_is_replaced_and_shutdown_leaves_no_threads(rig):
    medium, ra, rb, hub, opened, peer = rig
    before = len(_threads("m17link-kiss-rx"))
    a = hub.acquire("sim-radio", "Conversations", opened)
    a.shared.close()                                         # the link died under its users
    b = hub.acquire("sim-radio", "DATA ONLY", opened)
    assert opened.n == 2 and b.ping()
    hub.close_all()
    time.sleep(0.3)
    assert len(_threads("m17link-kiss-rx")) == before


def test_registry_shared_and_exclusive_claims():
    reg = PortRegistry()
    reg.claim("COM7", "Conversations", shared=True)
    reg.claim("COM7", "DATA ONLY", shared=True)
    with pytest.raises(PortBusy):
        reg.claim("COM7", "Terminal")                        # exclusive after shared
    reg.release("COM7", "Conversations")
    reg.release("COM7", "DATA ONLY")
    reg.claim("COM7", "Terminal")
    with pytest.raises(PortBusy):
        reg.claim("COM7", "DATA ONLY", shared=True)          # shared after exclusive


def test_stress_mixed_traffic_on_one_connection(rig):
    """Two applications transmit as fast as they can on one shared connection while two more poll the radio:
    every transmission is either sent whole or not at all, the radio never sees a packet inside a stream, and no
    control answer is lost or swapped."""
    medium, ra, rb, hub, opened, peer = rig
    va = hub.acquire("sim-radio", "DATA ONLY", opened)
    vb = hub.acquire("sim-radio", "Packets", opened)
    pollers = [hub.acquire("sim-radio", f"poll{i}", opened) for i in range(2)]
    stream = DataOnly(va, "N0AAA").open()
    packets = B.M17PacketBearer(vb, "N0AAA", tx_queue=64).open()
    watch = peer.subscribe(name="watch")
    stop = threading.Event()
    errors = []

    def poll(v, i):
        k = 0
        while not stop.is_set():
            k += 1
            try:
                if not v.ping(f"{i}/{k}".encode()):
                    errors.append("swapped")
                v.get_status()
            except Exception as e:  # noqa: BLE001
                errors.append(repr(e))
    ps = [threading.Thread(target=poll, args=(v, i)) for i, v in enumerate(pollers)]
    for t in ps:
        t.start()
    try:
        ts = []
        for i in range(15):
            ts.append(stream.submit("N0BBB", bytes([i]) * (100 + 37 * i)))
            ts.append(packets.submit("N0BBB", b"p%02d" % i))
        for t in ts:
            assert t.wait(60), t
        assert all(t.state == B.TransferState.SENT for t in ts), [t.error for t in ts if t.error]
    finally:
        stop.set()
        for t in ps:
            t.join(5)
        stream.close()
        packets.close()
    time.sleep(0.5)
    rx_streams = rx_packets = 0
    from m17link.client import RxStream
    while (e := watch.get_event(0.2)) is not None:
        rx_packets += isinstance(e, RxPacket)
        rx_streams += isinstance(e, RxStream) and e.frame.eos
    assert errors == []
    assert ra.c.protocol_violations == 0 and ra.c.tx_refused == 0 and ra.c.zero_fill == 0
    assert ra.c.dropped_host_frames == 0 and ra.c.underruns == 0
    assert rx_packets == 15 and rx_streams == 15
    assert va.shared.tx.grants >= 2
