# SPDX-License-Identifier: MIT
"""File transfers for Studio: m17link.apl (fragments, selective ACK, CRC-32, resume) over DATA ONLY or packets.

This is an application session like data_session.DataOnlySession: every public method returns at once, all radio
I/O runs on the session's worker thread (and APL's own thread), results come back through on_event(kind, data) and
snapshot(). It builds on the existing APL protocol; it adds no protocol of its own.

States of an outgoing file are APL's: queued, sending, waiting-ack, delivered (the receiver confirmed the whole file
and its CRC-32), failed (resume() continues from the receiver's bitmap), rejected, cancelled, sent-unconfirmed
(broadcast or unconfirmed mode: nobody can say whether it arrived). DELIVERED is shown only after the receiver's
acknowledgement.

Transmit policy (Q-1, Q-4): nothing is transmitted without send_file(); the radio's Host TX arming stays on the
radio; acknowledgements this station owes are held for the operator (ack_mode "manual") on a real radio, sent at once
only in simulation, or when the operator chooses "auto" explicitly. The bearers wait for a quiet channel (bounded)
and never retry a refused transmission by themselves beyond APL's own selective-repeat rounds.
"""
from __future__ import annotations

import hashlib
import logging
import pathlib
import queue
import threading
import time
from dataclasses import dataclass, field
from typing import Callable

from . import apl as A
from . import bearer as B
from . import kiss as K
from . import payloads as PL
from . import transport_model as TM
from .ports import REGISTRY, PortRegistry

log = logging.getLogger("m17link.file_session")
MAX_FILE = 1 << 20
FRAME_S = 0.040


def fragment_plan(size: int, mtu: int, name: str = "") -> list[int]:
    """Wire size of every fragment APL makes for a message of `size` bytes on a bearer with this MTU."""
    frag = mtu - A.DATA_HDR
    first = frag - (A.FIRST_HDR - A.DATA_HDR) - len(name.encode())
    sizes = [min(size, first) + A.FIRST_HDR + len(name.encode())]
    rest = max(0, size - first)
    while rest > 0:
        n = min(rest, frag)
        sizes.append(n + A.DATA_HDR)
        rest -= n
    return sizes


def stream_air_s(n: int) -> float:
    return 0.080 + -(-(n + 4) // 16) * FRAME_S


def estimate(size: int, bearer: str, mtu: int, name: str = "", turnaround_s: float = 0.15) -> dict:
    """Clean-channel estimate (model): air time of every fragment, one turnaround per transmission, one ACK."""
    sizes = fragment_plan(size, mtu, name)
    air = stream_air_s if bearer == "stream" else B.packet_air_time
    t = sum(air(s) + turnaround_s for s in sizes) + air(6 + (len(sizes) + 7) // 8) + turnaround_s
    return {"fragments": len(sizes), "wire_bytes": sum(sizes), "est_s": round(t, 2),
            "est_bps": round(8 * size / t, 1) if t else 0.0, "estimated": True}


def _close(*opened) -> None:
    for x in opened:
        if x is not None:
            try:
                x.close()
            except Exception:  # noqa: BLE001  the error that brought us here is the one to report
                pass


@dataclass
class FileRecord:
    id: int
    direction: str                  # "out" or "in"
    name: str
    size: int
    sha256: str
    peer: str
    bearer: str
    state: str
    fragments: int = 0
    confirmed_fragments: int = 0
    missing: list = field(default_factory=list)
    sent_fragments: int = 0
    resent_fragments: int = 0
    ack_rounds: int = 0
    retries: int = 0
    est_s: float = 0.0
    elapsed_s: float = 0.0
    measured_bps: float = 0.0
    error: str = ""
    saved_as: str = ""
    crc32_ok: bool | None = None
    simulated: bool = False
    started: float = 0.0
    finished: float = 0.0

    def to_dict(self) -> dict:
        d = dict(self.__dict__)
        d["progress"] = (self.confirmed_fragments / self.fragments) if self.fragments else 0.0
        return d


class FileTransferSession:
    def __init__(self, owner: str = "FILES", on_event: Callable[[str, dict], None] | None = None,
                 registry: PortRegistry = REGISTRY, hub=None, output_dir: str | None = None):
        self.owner, self.on_event, self.registry, self.hub = owner, on_event, registry, hub
        self.output_dir = pathlib.Path(output_dir or pathlib.Path.home() / "M17Link" / "received")
        self._q: queue.Queue = queue.Queue()
        self._lock = threading.RLock()
        self._stop = threading.Event()
        self.conn = "disconnected"
        self.target = self.own = ""
        self.bearer_kind = "stream"
        self.ack_mode = "manual"
        self.fragment_mtu: int | None = None
        self.loss_est = TM.LossEstimator()
        self.simulated = False
        self.client = self.link = self.ep = None
        self.sim = None                 # dict: medium, ra, rb, peer client, peer link, peer endpoint
        self.last_error = ""
        self.files: list[FileRecord] = []
        self._out: dict[int, A.OutMessage] = {}
        self._data: dict[int, tuple[str, bytes]] = {}
        self._next = 1
        self.peer_received: list[dict] = []
        self._worker = threading.Thread(target=self._run, name="file-session", daemon=True)
        self._worker.start()

    # ---- public API: thread-safe, returns at once ---------------------------------------------------------------
    def connect(self, target: str, own: str, can: int = 0, bearer: str = "stream", ack_mode: str | None = None,
                ack_timeout: float | None = None, loss: float = 0.0, seed: int = 1,
                transport_factory: Callable[[], object] | None = None, fragment_mtu: int | None = None) -> None:
        """fragment_mtu: send fragments of at most this many bytes (None: the bearer's MTU). Smaller fragments survive
        frame loss better; suggest() proposes one (EXPERIMENTAL, model based)."""
        own = own.strip().upper()
        B.encode_callsign(own)
        if bearer not in ("stream", "packet"):
            raise ValueError("bearer is stream or packet")
        target = target.strip()
        sim = target.lower() == "simulation"
        if ack_mode is None:
            ack_mode = "auto" if sim else "manual"
        if ack_timeout is None:
            ack_timeout = 6.0 if ack_mode == "auto" else 90.0       # manual: the far operator must press Send
        with self._lock:
            if self.conn in ("connected", "connecting"):
                raise RuntimeError("already connected: disconnect first")
            self.registry.claim(target, self.owner, shared=self.hub is not None)
            self.conn = "connecting"
            self.fragment_mtu = fragment_mtu
        self._q.put(("connect", target, own, can, bearer, ack_mode, ack_timeout, loss, seed, transport_factory))

    def disconnect(self) -> None:
        self._q.put(("disconnect",))

    def request_arm(self) -> None:
        self._q.put(("arm",))

    def send_file(self, dst: str, data: bytes, name: str, confirmed: bool = True) -> int:
        dst = dst.strip().upper()
        B.encode_callsign(dst)
        if not data:
            raise ValueError("the file is empty")
        if len(data) > MAX_FILE:
            raise ValueError(f"file over {MAX_FILE // 1024} KiB")
        if B.encode_callsign(dst) == B.ADDR_BROADCAST and confirmed:
            raise ValueError("a broadcast cannot be confirmed: send it unconfirmed")
        name = PL.safe_name(name)[:A.MAX_NAME]
        with self._lock:
            if self.conn != "connected":
                raise RuntimeError("not connected")
            fid = self._next
            self._next += 1
            est = estimate(len(data), self.bearer_kind, self._mtu(), name)
            rec = FileRecord(fid, "out", name, len(data), hashlib.sha256(data).hexdigest(), dst, self.bearer_kind,
                             "queued", fragments=est["fragments"], est_s=est["est_s"], simulated=self.simulated,
                             missing=list(range(est["fragments"])))
            self.files.append(rec)
            self._data[fid] = (name, data)
        self._q.put(("send", fid, dst, confirmed))
        return fid

    def cancel(self, fid: int) -> None:
        self._q.put(("cancel", fid))

    def resume(self, fid: int) -> None:
        self._q.put(("resume", fid))

    def send_pending_acks(self) -> None:
        self._q.put(("acks", True))

    def discard_pending_acks(self) -> None:
        self._q.put(("acks", False))

    def sim_confirm(self) -> None:
        self._q.put(("sim", "confirm"))

    def sim_control(self, action: str, *args) -> None:
        self._q.put(("sim", action, *args))

    def _mtu(self) -> int:
        mtu = self.link.capabilities.mtu if self.link else TM.max_mtu(self.bearer_kind)
        return min(mtu, self.fragment_mtu) if self.fragment_mtu else mtu

    def suggest(self, size: int, overhead_s: float = 0.15) -> dict:
        """EXPERIMENTAL: the bearer and fragment MTU the transport model expects to be fastest for a file of `size`
        bytes, from the frame loss estimated on this session's delivered transfers. It only proposes: the operator
        chooses. overhead_s is the radio's per-transmission overhead; 0.15 s is an assumption, not a DM32
        measurement, and it decides packet vs stream (docs/development/ADAPTIVE_TRANSPORT.md)."""
        loss = self.loss_est.frame_loss
        ack_delay = 0.0 if self.ack_mode == "auto" else 10.0
        best = TM.choose(size, loss, overhead_s, ack_delay)
        cur = TM.expected_time(size, self.bearer_kind, self._mtu(), loss, overhead_s, ack_delay)
        best.update(current_bearer=self.bearer_kind, current_mtu=self._mtu(), current_expected_s=cur,
                    overhead_s=overhead_s, ack_delay_s=ack_delay, experimental=True)
        return best

    def find(self, fid: int) -> FileRecord | None:
        with self._lock:
            return next((f for f in self.files if f.id == fid), None)

    def snapshot(self) -> dict:
        # The endpoint is read before this session's lock is taken, never under it: the endpoint delivers a received
        # file to _on_message while it holds its own lock, and _on_message takes this one. Taking them in the other
        # order here deadlocked the UI thread against the receive thread (Phase 16.4, CI run 49663813626).
        ep = self.ep
        acks = ep.pending_acks() if ep else []
        stats = dict(ep.stats.__dict__) if ep else {}
        with self._lock:
            radio = {}
            return {"connection": self.conn, "target": self.target, "own": self.own, "bearer": self.bearer_kind,
                    "ack_mode": self.ack_mode, "simulated": self.simulated, "last_error": self.last_error,
                    "files": [f.to_dict() for f in self.files[-200:]],
                    "pending_acks": acks,
                    "stats": stats, "radio": radio,
                    "mtu": self._mtu() if self.link else 0, "fragment_mtu": self.fragment_mtu,
                    "frame_loss_estimate": round(self.loss_est.frame_loss, 6),
                    "peer_received": list(self.peer_received)}

    def shutdown(self, timeout: float = 5.0) -> bool:
        self._q.put(("disconnect",))
        self._q.put(("stop",))
        self._worker.join(timeout)
        return not self._worker.is_alive()

    # ---- worker ------------------------------------------------------------------------------------------------
    def _emit(self, kind: str, data) -> None:
        if self.on_event:
            try:
                self.on_event(kind, data)
            except Exception:  # noqa: BLE001
                log.exception("on_event")

    def _run(self) -> None:
        while not self._stop.is_set():
            try:
                cmd = self._q.get(timeout=0.1)
            except queue.Empty:
                cmd = None
            if cmd is not None:
                try:
                    self._command(cmd)
                except Exception as e:  # noqa: BLE001
                    log.exception("command %s", cmd[0])
                    self.last_error = str(e)
                    self._emit("error", {"message": str(e)})
            self._update()

    def _command(self, cmd: tuple) -> None:
        op = cmd[0]
        if op == "connect":
            self._do_connect(*cmd[1:])
        elif op == "disconnect":
            self._do_disconnect()
        elif op == "stop":
            self._stop.set()
        elif op == "arm" and self.client is not None:
            if not self.client.request_tx_arm() and self.sim is not None:
                pass                                  # the simulated operator answers via sim_confirm()
        elif op == "send":
            fid, dst, confirmed = cmd[1:]
            rec = self.find(fid)
            name, data = self._data[fid]
            try:
                m = self.ep.send(dst, data, kind=A.KIND_FILE, name=name, confirmed=confirmed)
            except (ValueError, B.BearerError) as e:
                rec.state, rec.error = "failed", str(e)
                return
            self._out[fid] = m
            rec.fragments, rec.started = m.count, time.monotonic()
        elif op == "cancel":
            m = self._out.get(cmd[1])
            if m is not None:
                self.ep.cancel(m)
        elif op == "resume":
            m = self._out.get(cmd[1])
            rec = self.find(cmd[1])
            if m is not None and m.state == A.MsgState.FAILED:
                self.ep.resume(m)
                rec.error = ""
                rec.started = rec.started or time.monotonic()
        elif op == "acks" and self.ep is not None:
            n = self.ep.send_pending_acks() if cmd[1] else self.ep.discard_pending_acks()
            self._emit("log", {"message": f"{'sent' if cmd[1] else 'discarded'} {n} acknowledgement(s)"})
        elif op == "sim":
            self._do_sim(cmd[1], *cmd[2:])

    def _make_link(self, client, own: str, can: int, bearer: str):
        from .data_only import DataOnly
        if bearer == "stream":
            return DataOnly(client, own, can).open()
        return B.M17PacketBearer(client, own, can).open()

    def _do_connect(self, target, own, can, bearer, ack_mode, ack_timeout, loss, seed, transport_factory) -> None:
        from .client import KissClient
        self.target, self.own, self.bearer_kind, self.ack_mode = target, own, bearer, ack_mode
        self.simulated = target.lower() == "simulation"
        client = link = None
        try:
            if transport_factory is not None:
                factory = transport_factory
            elif self.simulated:
                factory = self._make_sim(own, can, bearer, loss, seed)
            elif target.lower().startswith("tcp:"):
                from .transport import TcpTransport
                _, host, port = target.split(":")
                factory = lambda: TcpTransport(host, int(port))  # noqa: E731
            else:
                from .transport import SerialTransport
                factory = lambda: SerialTransport(target)  # noqa: E731
            if self.hub is not None and not self.simulated:
                client = self.hub.acquire(target, self.owner, factory)
            else:
                # ~25 s of reconnect attempts: a cable pulled and pushed back keeps this session (and its transfers)
                client = KissClient(factory(), reconnect_attempts=8, reconnect_backoff=0.1).start()
            info = client.get_info()
            if not info.capabilities & (K.CAP_TX_STREAM if bearer == "stream" else K.CAP_TX_PACKET):
                self._emit("log", {"message": f"this radio/profile cannot transmit {bearer}s: receive only"})
            link = self._make_link(client, own, can, bearer)
            if getattr(link, "can_note", ""):
                self._emit("log", {"message": f"{link.can_note} (the radio's CAN is authoritative)."})
            ep = A.Endpoint(link, own, ack_timeout=ack_timeout, max_retries=4, ack_mode=ack_mode,
                            fragment_mtu=self.fragment_mtu)
            ep.on_message(self._on_message)
        except Exception as e:  # noqa: BLE001
            _close(link, client)               # the port first: nobody else may get it while it is open
            self.registry.release(target, self.owner)
            self._teardown_sim()
            with self._lock:
                self.conn, self.last_error = "error", f"cannot connect: {e}"
            self._emit("connection", self.snapshot())
            return
        with self._lock:
            self.client, self.link, self.ep = client, link, ep
            self.conn, self.last_error = "connected", ""
        self._emit("connection", self.snapshot())

    def _do_disconnect(self) -> None:
        for m in list(self._out.values()):
            if not m.done and self.ep is not None:
                self.ep.cancel(m)
        for x in (self.ep, self.link, self.client):
            if x is not None:
                try:
                    x.close()
                except Exception:  # noqa: BLE001
                    pass
        self.ep = self.link = self.client = None
        self._teardown_sim()
        if self.target:
            self.registry.release(self.target, self.owner)
        with self._lock:
            was = self.conn
            self.conn = "disconnected"
        if was != "disconnected":
            self._emit("connection", self.snapshot())

    def _update(self) -> None:
        changed = []
        c = self.client
        if c is not None and self.conn in ("connected", "link lost"):
            up = c.connected.is_set()
            lost = "link lost" if not up else "connected"
            if lost != self.conn:
                with self._lock:
                    self.conn = lost
                    self.last_error = "" if up else "the radio link is down; transfers can be resumed once it is back"
                self._emit("connection", self.snapshot())
        with self._lock:
            for fid, m in self._out.items():
                rec = self.find(fid)
                if rec is None:
                    continue
                before = (rec.state, rec.confirmed_fragments, rec.sent_fragments)
                rec.state = m.state.value
                rec.confirmed_fragments = len(m.acked) if m.confirmed else m.count - len(m.pending)
                rec.missing = m.missing if m.confirmed else []
                rec.sent_fragments, rec.resent_fragments = m.fragments_sent, m.fragments_resent
                rec.ack_rounds, rec.retries, rec.error = m.ack_rounds, m.retries, m.error or ""
                if rec.started:
                    end = m.finished or time.monotonic()
                    rec.elapsed_s = round(end - rec.started, 2)
                    if m.state == A.MsgState.DELIVERED and rec.elapsed_s:
                        rec.measured_bps = round(8 * rec.size / rec.elapsed_s, 1)
                        rec.crc32_ok = True
                if m.finished:
                    rec.finished = m.finished
                if before != (rec.state, rec.confirmed_fragments, rec.sent_fragments):
                    changed.append(rec.to_dict())
                    if rec.state == "delivered" and before[0] != "delivered" and rec.sent_fragments:
                        # every re-sent fragment stands for one that did not arrive whole
                        per = TM.frames(self.bearer_kind, min(self._mtu(), rec.size + A.FIRST_HDR)) + 1
                        self.loss_est.update(rec.sent_fragments, rec.resent_fragments, per)
        for c in changed:
            self._emit("file", c)

    def _on_message(self, msg: A.Message) -> None:
        """A whole file arrived and its CRC-32 matched (APL checks it before delivering)."""
        name = PL.safe_name(msg.name or "received.bin")
        saved = ""
        try:
            saved = str(PL.write_new(self.output_dir, name, msg.data))     # never overwrites
        except OSError as e:
            self.last_error = f"could not save {name}: {e}"
        with self._lock:
            fid = self._next
            self._next += 1
            rec = FileRecord(fid, "in", name, len(msg.data), hashlib.sha256(msg.data).hexdigest(), msg.src,
                             self.bearer_kind, "received", fragments=msg.fragments, confirmed_fragments=msg.fragments,
                             saved_as=saved, crc32_ok=True, simulated=self.simulated, finished=time.monotonic())
            self.files.append(rec)
        self._emit("received", rec.to_dict())

    # ---- simulation: our radio and a peer station on one channel ------------------------------------------------
    def _make_sim(self, own: str, can: int, bearer: str, loss: float, seed: int):
        from . import peer_sim as S
        from .client import KissClient
        medium, ra, rb = S.pair(own, "N0PEER", S.ChannelModel(loss=loss, seed=seed), can=can)
        rb.armed = True                                  # the simulated peer's operator armed its radio
        pc = KissClient(S.PeerTransport(rb)).start()
        pl = self._make_link(pc, "N0PEER", can, bearer)
        pe = A.Endpoint(pl, "N0PEER", ack_timeout=6.0, ack_mode="auto")

        def got(msg):
            self.peer_received.append({"name": msg.name, "size": len(msg.data),
                                       "sha256": hashlib.sha256(msg.data).hexdigest(), "from": msg.src})
        pe.on_message(got)
        self.sim = {"medium": medium, "ra": ra, "rb": rb, "pc": pc, "pl": pl, "pe": pe}
        return lambda: S.PeerTransport(ra)

    def _teardown_sim(self) -> None:
        s, self.sim = self.sim, None
        if s:
            for k in ("pe", "pl", "pc"):
                try:
                    s[k].close()
                except Exception:  # noqa: BLE001
                    pass

    def _do_sim(self, action: str, *args) -> None:
        s = self.sim
        if s is None:
            return
        if action == "confirm":
            s["ra"].operator_confirm()
        elif action == "loss":
            s["medium"].ch.loss = float(args[0])
        elif action == "peer_send":
            name, data = args
            s["pe"].send(self.own, data, kind=A.KIND_FILE, name=name)
        elif action == "unplug":
            s["ra"].unplug(bool(args[0]))
