# SPDX-License-Identifier: MIT
"""File transfers (m17link.file_session over m17link.apl) through two virtual radios that follow the firmware's
stream and packet rules. PROTOCOL SIMULATION, real time: elapsed times here are simulated-radio seconds that happen
to run in real time. Larger files run on the time-scaled model in tests/tools/test_file_sizes_scaled.py."""
import hashlib
import pathlib
import random
import sys
import threading
import time

import pytest

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[2] / "host/sdk/python"))
from m17link import apl as A, peer_sim as S  # noqa: E402
from m17link.client import KissClient  # noqa: E402
from m17link.data_only import DataOnly  # noqa: E402
from m17link.file_session import FileTransferSession, estimate  # noqa: E402
from m17link.ports import PortRegistry  # noqa: E402

FINAL = ("delivered", "failed", "cancelled", "rejected", "sent-unconfirmed")


def data_of(n, seed=1):
    return bytes(random.Random(seed).randrange(256) for _ in range(n))


def wait(cond, timeout):
    end = time.monotonic() + timeout
    while time.monotonic() < end:
        if cond():
            return True
        time.sleep(0.05)
    return False


@pytest.fixture
def session(tmp_path):
    s = FileTransferSession(registry=PortRegistry(), output_dir=str(tmp_path / "rx"))
    yield s
    assert s.shutdown()


def open_sim(s, bearer="stream", **kw):
    s.connect("simulation", "N0AAA", bearer=bearer, **kw)
    assert wait(lambda: s.snapshot()["connection"] == "connected", 5), s.snapshot()["last_error"]
    s.request_arm()
    time.sleep(0.2)
    s.sim_confirm()
    assert wait(lambda: s.sim["ra"].armed, 3)


@pytest.mark.parametrize("kib", [1, 3, 4, 10])
def test_file_sizes_over_data_only(session, kib):
    s = session
    open_sim(s)
    data = data_of(kib * 1024, kib)
    fid = s.send_file("N0PEER", data, f"file{kib}k.bin")
    assert wait(lambda: s.find(fid).state in FINAL, 60), s.find(fid)
    r = s.find(fid)
    assert r.state == "delivered", r.error
    assert r.crc32_ok and r.confirmed_fragments == r.fragments and r.missing == []
    peer = s.snapshot()["peer_received"]
    assert peer[-1]["sha256"] == hashlib.sha256(data).hexdigest() == r.sha256
    est = estimate(len(data), "stream", 3836, r.name)
    assert r.fragments == est["fragments"] and 0.5 * est["est_s"] < r.elapsed_s < 2.0 * est["est_s"] + 2
    assert s.sim["ra"].c.zero_fill == 0 and s.sim["ra"].c.tx_refused == 0


def test_packet_transport_and_estimate(session):
    s = session
    open_sim(s, bearer="packet")
    data = data_of(2000, 9)
    fid = s.send_file("N0PEER", data, "p.bin")
    assert wait(lambda: s.find(fid).state in FINAL, 60)
    r = s.find(fid)
    assert r.state == "delivered" and r.fragments == 3 and r.bearer == "packet"


def test_loss_is_repaired_by_selective_retransmission(session):
    # Frame loss 0.3 %: a 240-frame fragment arrives whole with p = 0.997**240 = 0.49. (At 1 % only 9 % of such
    # fragments survive and the transfer runs out of retries: see docs/development/ADAPTIVE_TRANSPORT.md.)
    s = session
    open_sim(s, loss=0.003, seed=4)
    data = data_of(10 * 1024, 4)
    fid = s.send_file("N0PEER", data, "lossy.bin")
    assert wait(lambda: s.find(fid).state in FINAL, 120)
    r = s.find(fid)
    assert r.state == "delivered", (r.error, r.to_dict())
    assert r.resent_fragments >= 1 and r.ack_rounds >= 2
    assert s.snapshot()["peer_received"][-1]["sha256"] == r.sha256


def test_cancel_mid_transfer(session):
    s = session
    open_sim(s)
    fid = s.send_file("N0PEER", data_of(10 * 1024), "big.bin")
    assert wait(lambda: s.find(fid).sent_fragments >= 1, 20)
    s.cancel(fid)
    assert wait(lambda: s.find(fid).state == "cancelled", 5)
    assert wait(lambda: s.sim["ra"].burst is None, 3)              # the radio stopped (OP_ABORT)
    fid2 = s.send_file("N0PEER", b"after the cancel", "small.txt")
    assert wait(lambda: s.find(fid2).state in FINAL, 20) and s.find(fid2).state == "delivered"


def test_resume_after_the_cable_was_unplugged(session):
    s = session
    open_sim(s)
    s.ep.ack_timeout, s.ep.max_retries = 1.5, 1
    data = data_of(10 * 1024, 7)
    fid = s.send_file("N0PEER", data, "resume.bin")
    assert wait(lambda: s.find(fid).sent_fragments >= 2, 30)
    s.sim_control("unplug", True)
    assert wait(lambda: s.find(fid).state == "failed", 30), s.find(fid)
    s.sim_control("unplug", False)
    time.sleep(1.0)                                                # the client reconnects
    s.ep.max_retries = 4
    s.resume(fid)
    assert wait(lambda: s.find(fid).state in FINAL and s.find(fid).state != "failed", 60), s.find(fid)
    r = s.find(fid)
    assert r.state == "delivered", r.error
    assert s.snapshot()["peer_received"][-1]["sha256"] == hashlib.sha256(data).hexdigest()


def test_received_files_are_saved_without_overwriting(session, tmp_path):
    s = session
    open_sim(s)
    for n in (1, 2):
        s.sim_control("peer_send", "../../etc/notes.txt", "שלום עולם 123\n".encode() * 20)
        assert wait(lambda n=n: sum(f.direction == "in" for f in s.files) >= n, 20)
    ins = [f for f in s.files if f.direction == "in"]
    paths = [pathlib.Path(f.saved_as) for f in ins]
    assert [p.name for p in paths] == ["notes.txt", "notes (2).txt"]
    assert all(p.parent == tmp_path / "rx" and p.read_bytes().startswith("שלום".encode()) for p in paths)
    assert all(f.crc32_ok for f in ins)


def test_broadcast_must_be_unconfirmed(session):
    s = session
    open_sim(s)
    with pytest.raises(ValueError):
        s.send_file("@ALL", b"x", "x")
    fid = s.send_file("@ALL", b"to everyone", "all.txt", confirmed=False)
    assert wait(lambda: s.find(fid).state in FINAL, 20)
    assert s.find(fid).state == "sent-unconfirmed"                 # never DELIVERED without an acknowledgement


def test_manual_acknowledgements_wait_for_the_operator():
    """Q-4: on a radio, this station's acknowledgements are transmissions and wait for the operator."""
    medium, ra, rb = S.pair("N0AAA", "N0BBB")
    ra.armed = rb.armed = True
    ca, cb = KissClient(S.PeerTransport(ra)).start(), KissClient(S.PeerTransport(rb)).start()
    la, lb = DataOnly(ca, "N0AAA").open(), DataOnly(cb, "N0BBB").open()
    ea = A.Endpoint(la, "N0AAA", ack_timeout=8.0)
    eb = A.Endpoint(lb, "N0BBB", ack_mode="manual")
    try:
        m = ea.send("N0BBB", data_of(500), kind=A.KIND_FILE, name="m.bin")
        assert wait(lambda: eb.pending_acks(), 10)
        bursts = rb.c.tx_bursts
        time.sleep(1.0)
        assert rb.c.tx_bursts == bursts and m.state == A.MsgState.WAITING_ACK     # B transmitted nothing
        p = eb.pending_acks()[0]
        assert p["complete"] and p["to"] == "N0AAA"
        assert eb.send_pending_acks() == 1
        assert m.wait(10) and m.state == A.MsgState.DELIVERED
        assert rb.c.tx_bursts == bursts + 1
    finally:
        for x in (ea, eb, la, lb, ca, cb):
            x.close()


def test_never_mode_sends_nothing():
    medium, ra, rb = S.pair("N0AAA", "N0BBB")
    ra.armed = rb.armed = True
    ca, cb = KissClient(S.PeerTransport(ra)).start(), KissClient(S.PeerTransport(rb)).start()
    la, lb = DataOnly(ca, "N0AAA").open(), DataOnly(cb, "N0BBB").open()
    ea = A.Endpoint(la, "N0AAA", ack_timeout=1.0, max_retries=1)
    eb = A.Endpoint(lb, "N0BBB", ack_mode="never")
    try:
        m = ea.send("N0BBB", b"hello", kind=A.KIND_FILE, name="n.bin")
        assert m.wait(15) and m.state == A.MsgState.FAILED
        assert rb.c.tx_bursts == 0 and eb.receive(1).data == b"hello"
    finally:
        for x in (ea, eb, la, lb, ca, cb):
            x.close()


def test_disconnect_and_shutdown_leave_no_threads(tmp_path):
    before = {t.name for t in threading.enumerate()}
    s = FileTransferSession(registry=PortRegistry(), output_dir=str(tmp_path))
    open_sim(s)
    s.disconnect()
    assert wait(lambda: s.snapshot()["connection"] == "disconnected", 5)
    assert s.shutdown()
    time.sleep(0.5)
    left = [t.name for t in threading.enumerate() if t.is_alive() and t.name not in before]
    assert left == [], left


def test_fragment_size_choice_and_experimental_suggestion(session):
    s = session
    s.connect("simulation", "N0AAA", fragment_mtu=1024)
    assert wait(lambda: s.snapshot()["connection"] == "connected", 5)
    s.request_arm()
    time.sleep(0.2)
    s.sim_confirm()
    assert wait(lambda: s.sim["ra"].armed, 3)
    assert s.snapshot()["mtu"] == 1024
    data = data_of(3000, 3)
    fid = s.send_file("N0PEER", data, "small-frags.bin")
    assert s.find(fid).fragments == 3
    assert wait(lambda: s.find(fid).state in FINAL, 40) and s.find(fid).state == "delivered"
    g = s.suggest(100 * 1024)
    assert g["experimental"] and g["current_mtu"] == 1024 and g["expected_s"] <= g["current_expected_s"]
    assert s.snapshot()["fragment_mtu"] == 1024 and s.bearer_kind == "stream"     # nothing switched by itself


def test_snapshot_reads_the_endpoint_without_the_session_lock(session):
    """Lock order (Phase 16.4): the endpoint calls _on_message under its own lock, and _on_message takes the session's
    lock. snapshot() must therefore never hold the session's lock while it asks the endpoint for anything, or a UI
    refresh and a received file deadlock (seen once in CI on the Studio files test). Checked directly: while the
    endpoint answers, another thread must be able to take the session's lock at once."""
    s = session
    open_sim(s)
    ep = s.ep
    free = []

    def probe():
        got = s._lock.acquire(timeout=0.5)
        free.append(got)
        if got:
            s._lock.release()

    real = ep.pending_acks

    def checked():
        t = threading.Thread(target=probe)
        t.start()
        t.join()
        return real()

    ep.pending_acks = checked
    try:
        s.snapshot()
    finally:
        ep.pending_acks = real
    assert free == [True], "snapshot() held the session lock while it called the endpoint"
