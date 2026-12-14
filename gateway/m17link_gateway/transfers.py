# SPDX-License-Identifier: MIT
"""File transfers (and voice messages) over the SDK's application layer (m17link.apl) on the gateway radio.

The transfer endpoint shares the radio's one connection with the messenger (ConnectionHub, owner "gateway-files");
the hub's TX lease keeps one transmission on air at a time. An outgoing transfer is a transmission like any other:
it waits for a person's authorization, and the radio's operator must have confirmed Host TX on the radio.
Acknowledgements this gateway owes for incoming transfers are transmissions too: with manual authorization they wait
(ack_mode "manual") until a person sends them; with simulated-auto they go at once.

States: waiting_authorization, waiting_radio, sending, delivered (the receiver confirmed the whole file, CRC-32
good), sent_unconfirmed, failed, rejected, cancelled; incoming: received, rejected.
"""
from __future__ import annotations

import collections
import hashlib
import os
import re

from m17link import apl as AP
from m17link.bearer import M17PacketBearer

from . import db as D

MAX_FILE = 256 * 1024
OUT_ACTIVE = ("waiting_authorization", "waiting_radio", "sending")
FINAL = ("delivered", "sent_unconfirmed", "failed", "rejected", "cancelled", "received")
SAFE = re.compile(r"[^A-Za-z0-9._-]+")


def safe_name(name: str) -> str:
    """A received file's name, made safe for the gateway's disk: no path, no hidden file, a plain character set."""
    base = os.path.basename((name or "").replace("\\", "/"))
    base = SAFE.sub("_", base).strip("._") or "file"
    return base[:64]


class TransferService:
    def __init__(self, core):
        self.core = core
        self.dir = os.path.join(core.cfg.gateway.data_dir, "files")
        os.makedirs(self.dir, mode=0o750, exist_ok=True)
        self.client = None
        self.ep: AP.Endpoint | None = None
        self.bearer = None
        self._out: dict[str, AP.OutMessage] = {}
        self._resumable: dict[str, AP.OutMessage] = {}   # failed sends this endpoint can continue from the last bitmap
        self._inq: collections.deque = collections.deque(maxlen=256)
        self._file_cbs: list = []
        self._last: dict[str, tuple] = {}
        self.auto = core.cfg.authorization.mode == "simulated-auto" and core.simulated
        self.problem = ""
        self._recover()

    # ---- life cycle ---------------------------------------------------------------------------------------------
    def _recover(self) -> None:
        with self.core.db.tx() as c:
            c.execute("UPDATE file_transfers SET state = 'failed', detail = 'interrupted by a gateway restart: retry "
                      "by hand', updated_at = ? WHERE state = 'sending'", (D.utcnow(),))
            c.execute("UPDATE file_transfers SET state = 'waiting_authorization', detail = 'gateway restarted: "
                      "authorize again', updated_at = ? WHERE state = 'waiting_radio'", (D.utcnow(),))
            c.execute("DELETE FROM settings WHERE key LIKE 'transfer.auth.%'")

    def on_file(self, cb) -> None:
        self._file_cbs.append(cb)

    def _open(self) -> None:
        try:
            self.client = self.core.radio.open_shared("gateway-files")
            self.bearer = M17PacketBearer(self.client, self.core.cfg.gateway.callsign,
                                          self.core.radio.info.channel_can or 0).open()
            self.ep = AP.Endpoint(self.bearer, self.core.cfg.gateway.callsign, ack_mode="auto" if self.auto else
                                  "manual", max_message=MAX_FILE, ack_timeout=4.0)
            self.ep.on_message(self._inq.append)
            self.problem = ""
        except Exception as e:  # noqa: BLE001
            self.problem = f"file transfers unavailable: {e}"
            self._close()

    def _close(self) -> None:
        for tid, m in list(self._out.items()):
            if not m.done:
                self._set(tid, "failed", "the radio link was lost during the transfer: retry by hand")
        self._out.clear()
        self._resumable.clear()
        for x in (self.ep, self.bearer):
            try:
                if x is not None:
                    x.close()
            except Exception:  # noqa: BLE001
                pass
        try:
            if self.client is not None:
                self.client.close()
        except Exception:  # noqa: BLE001
            pass
        self.ep = self.bearer = self.client = None

    def close(self) -> None:
        self._close()

    def health(self) -> dict:
        return {"problem": self.problem}

    # ---- pump ---------------------------------------------------------------------------------------------------
    def process(self) -> None:
        r = self.core.radio
        up = r.connected and not r.stale and r.info.capabilities
        if up and self.ep is None:
            self._open()
        elif not up and self.ep is not None:
            self._close()
        while self._inq:
            self._incoming(self._inq.popleft())
        if self.auto and self.ep is not None and self.ep._partials and not r.armed and not r.tx_inhibit:
            # an incoming transfer: its acknowledgements need the radio armed (the simulated operator confirms)
            try:
                r.request_arm()
            except Exception:  # noqa: BLE001
                pass
        self._dispatch()
        self._track()

    def _dispatch(self) -> None:
        rows = self.core.db.query("SELECT * FROM file_transfers WHERE direction = 'out' AND state IN "
                                  "('waiting_authorization', 'waiting_radio') ORDER BY created_at")
        if not rows:
            return
        r = self.core.radio
        for t in rows:
            authorized = self.auto or self.core.db.get_setting(f"transfer.auth.{t['id']}") is not None
            if not authorized:
                continue
            if self.ep is None or not r.armed or r.tx_inhibit:
                why = ("the radio is not connected" if self.ep is None else "TX inhibit is on in the radio"
                       if r.tx_inhibit else "authorized; the radio's operator must confirm Host TX on the radio")
                if t["state"] != "waiting_radio" or t["detail"] != why:
                    self._set(t["id"], "waiting_radio", why)
                if self.ep is not None and not r.armed and (self.core.cfg.radio.request_arm or self.auto):
                    try:
                        r.request_arm()
                    except Exception:  # noqa: BLE001
                        pass
                return
            if any(not m.done for m in self._out.values()):
                return                               # one transfer at a time
            prev = self._resumable.pop(t["id"], None)
            if prev is not None and prev.ep is self.ep and prev.state == AP.MsgState.FAILED:
                self.ep.resume(prev)                 # only the fragments the receiver does not hold
                self._out[t["id"]] = prev
                self._set(t["id"], "sending", f"resumed: {len(prev.missing)} of {prev.count} fragment(s) missing")
                self.core.db.execute("DELETE FROM settings WHERE key = ?", (f"transfer.auth.{t['id']}",))
                return
            try:
                with open(t["path"], "rb") as f:
                    data = f.read()
            except OSError as e:
                self._set(t["id"], "failed", f"file missing: {e}")
                continue
            if t["sha256"] and hashlib.sha256(data).hexdigest() != t["sha256"]:
                self._set(t["id"], "failed", "the stored file changed since it was queued")
                continue
            try:
                m = self.ep.send(t["peer"], data, kind=AP.KIND_FILE, name=t["name"])
            except (ValueError, Exception) as e:  # noqa: BLE001
                self._set(t["id"], "failed", f"the SDK refused it: {e}")
                continue
            self._out[t["id"]] = m
            self.core.db.execute("UPDATE file_transfers SET fragments = ? WHERE id = ?", (m.count, t["id"]))
            self._set(t["id"], "sending", f"handed to the SDK: {m.count} fragment(s)")
            self.core.db.execute("DELETE FROM settings WHERE key = ?", (f"transfer.auth.{t['id']}",))
            return

    def _track(self) -> None:
        for tid, m in list(self._out.items()):
            snap = (m.state, len(m.acked), m.fragments_sent)
            if self._last.get(tid) == snap and not m.done:
                continue
            self._last[tid] = snap
            prog = m.progress
            missing = len(m.missing)
            self.core.db.execute("UPDATE file_transfers SET progress = ?, missing = ?, updated_at = ? WHERE id = ?",
                                 (prog, missing, D.utcnow(), tid))
            self.core.bus.publish("transfer.progress", {"id": tid, "state": m.state.value, "progress": prog,
                                                        "missing": missing, "sent": m.fragments_sent,
                                                        "resent": m.fragments_resent})
            if m.done:
                st = {"delivered": "delivered", "sent-unconfirmed": "sent_unconfirmed", "failed": "failed",
                      "rejected": "rejected", "cancelled": "cancelled"}.get(m.state.value, "failed")
                detail = {"delivered": "the receiver confirmed the whole file (CRC-32 good)",
                          "sent_unconfirmed": "sent; nobody can say whether it arrived"}.get(st, m.error or st)
                self._set(tid, st, f"{detail}; {m.fragments_sent} fragment(s) sent, {m.fragments_resent} resent")
                self._out.pop(tid, None)
                self._last.pop(tid, None)
                if st == "failed" and m.confirmed:
                    self._resumable[tid] = m

    def _incoming(self, msg) -> None:
        data = bytes(msg.data)
        tid = D.new_id()
        name = safe_name(msg.name or f"{msg.src}-{msg.msg_id:04x}.bin")
        path = os.path.join(self.dir, f"{tid[:12]}-{name}")
        fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o640)
        with os.fdopen(fd, "wb") as f:
            f.write(data)
        now = D.utcnow()
        row = {"id": tid, "direction": "in", "peer": msg.src, "name": name, "size": len(data),
               "sha256": hashlib.sha256(data).hexdigest(), "state": "received", "progress": 1.0, "path": path,
               "created_at": now, "updated_at": now, "detail": "received whole; CRC-32 good",
               "simulated": int(self.core.simulated)}
        self.core.db.insert("file_transfers", row)
        self.core.bus.publish("transfer.progress", {"id": tid, "state": "received", "progress": 1.0,
                                                    "peer": msg.src, "name": name})
        for cb in self._file_cbs:
            try:
                cb(row, data)
            except Exception as e:  # noqa: BLE001
                self.core.db.system_event("warning", "transfer", f"file handler failed: {e}")

    # ---- operations -----------------------------------------------------------------------------------------------
    def queue_send(self, to: str, data: bytes, name: str, actor: str, kind: str = "file") -> dict:
        if len(data) > MAX_FILE:
            raise ValueError(f"{len(data)} B: {MAX_FILE} B at most")
        tid = D.new_id()
        name = safe_name(name)
        path = os.path.join(self.dir, f"{tid[:12]}-{name}")
        fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o640)
        with os.fdopen(fd, "wb") as f:
            f.write(data)
        now = D.utcnow()
        row = {"id": tid, "direction": "out", "peer": to.upper(), "name": name, "size": len(data),
               "sha256": hashlib.sha256(data).hexdigest(), "state": "waiting_authorization", "path": path,
               "created_at": now, "updated_at": now, "detail": "waiting for a person to authorize the transmission",
               "simulated": int(self.core.simulated)}
        self.core.db.insert("file_transfers", row)
        self.core.db.audit(actor, "transfer.create", tid, {"to": to, "bytes": len(data), "kind": kind})
        self.core.bus.publish("transfer.progress", {"id": tid, "state": row["state"], "progress": 0.0})
        return self.get(tid)

    def get(self, tid: str) -> dict | None:
        r = self.core.db.one("SELECT * FROM file_transfers WHERE id = ?", (tid,))
        if r:
            r.pop("path", None)
            r["simulated"] = bool(r["simulated"])
        return r

    def authorize(self, tid: str, actor: str) -> dict:
        t = self.core.db.one("SELECT * FROM file_transfers WHERE id = ?", (tid,))
        if t is None:
            raise KeyError(tid)
        if t["direction"] != "out" or t["state"] not in ("waiting_authorization", "waiting_radio"):
            raise ValueError(f"the transfer is {t['state']}: nothing to authorize")
        self.core.db.set_setting(f"transfer.auth.{tid}", {"by": actor, "at": D.utcnow()})
        self.core.db.audit(actor, "transfer.authorize", tid, {})
        if t["state"] == "waiting_authorization":
            self._set(tid, "waiting_radio", f"authorized by {actor}")
        return self.get(tid)

    def cancel(self, tid: str, actor: str) -> dict:
        t = self.core.db.one("SELECT * FROM file_transfers WHERE id = ?", (tid,))
        if t is None:
            raise KeyError(tid)
        if t["state"] in FINAL:
            raise ValueError(f"the transfer is already {t['state']}")
        m = self._out.pop(tid, None)
        self._resumable.pop(tid, None)
        if m is not None and self.ep is not None:
            self.ep.cancel(m)
        self.core.db.execute("DELETE FROM settings WHERE key = ?", (f"transfer.auth.{tid}",))
        self._set(tid, "cancelled", f"cancelled by {actor}")
        self.core.db.audit(actor, "transfer.cancel", tid, {})
        return self.get(tid)

    def retry(self, tid: str, actor: str) -> dict:
        t = self.core.db.one("SELECT * FROM file_transfers WHERE id = ?", (tid,))
        if t is None:
            raise KeyError(tid)
        if t["direction"] != "out" or t["state"] not in ("failed", "cancelled", "sent_unconfirmed"):
            raise ValueError(f"the transfer is {t['state']}: it cannot be retried")
        how = "it continues from the last acknowledgement" if tid in self._resumable else "it starts over"
        if tid not in self._resumable:
            self.core.db.execute("UPDATE file_transfers SET progress = 0, missing = NULL WHERE id = ?", (tid,))
        self._set(tid, "waiting_authorization", f"retry requested by {actor} ({how}): authorize again")
        self.core.db.audit(actor, "transfer.retry", tid, {})
        return self.get(tid)

    def pending_acks(self) -> list[dict]:
        return self.ep.pending_acks() if self.ep is not None else []

    def send_acks(self, actor: str) -> int:
        """Send the acknowledgements a person authorized. They are transmissions: the radio must be armed; if it is
        not, the radio is asked to show its Host TX question and nothing is sent (ask again after confirming)."""
        if self.ep is None or not self.ep.pending_acks():
            return 0
        if not self.core.radio.armed:
            self.core.radio.request_arm()
            raise ValueError("the radio is not armed: confirm Host TX on the radio, then send again")
        n = self.ep.send_pending_acks()
        self.core.db.audit(actor, "transfer.acks", "", {"sent": n})
        return n

    def _set(self, tid: str, state: str, detail: str) -> None:
        self.core.db.execute("UPDATE file_transfers SET state = ?, detail = ?, updated_at = ? WHERE id = ?",
                             (state, detail, D.utcnow(), tid))
        self.core.bus.publish("transfer.progress", {"id": tid, "state": state, "detail": detail})
