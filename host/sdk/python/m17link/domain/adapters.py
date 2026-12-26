# SPDX-License-Identifier: MIT
"""Configuration adapters and the only write procedure (contract C8).

`DM32Adapter` is the real radio: no protocol reads or writes its codeplug, so it says so and does nothing.
`SimulatedRadio` is a SYNTHETIC radio stored in a file; it exists to test the procedure, including a write that
is interrupted half way, a restart, and another radio appearing on the same cable."""
from __future__ import annotations

import hashlib
import json
import os
import secrets
import time
import uuid
from dataclasses import dataclass, field

from .. import cps
from .model import Document, DocumentError
from .revision import _atomic
from .validate import errors, validate


@dataclass
class DeviceInfo:
    binding: str = "unknown"                 # verified | assumed | unknown (C1)
    device_id: str | None = None
    callsign: str | None = None
    capabilities: set | None = None
    can_read: bool = False
    can_write: bool = False
    read_reason: str | None = None
    write_reason: str | None = None
    simulated: bool = False
    fingerprint: dict = field(default_factory=dict)
    zone_channels_max: int | None = None     # 16 or 80, from the codeplug's zone record format; None: not read

    def to_dict(self) -> dict:
        d = dict(self.__dict__)
        d["capabilities"] = None if self.capabilities is None else sorted(self.capabilities)
        return d


class AdapterError(RuntimeError):
    def __init__(self, code: str, detail: str = ""):
        super().__init__(detail or code)
        self.code, self.detail = code, detail


# The steps of talking to a radio, in order (docs/fp31/s2/ADAPTER_CONTRACT.md). An adapter says for each whether it
# can do it and why not; a step is never available when an earlier one it needs is not.
STAGES = ("capabilities", "identify_format", "read", "compare", "preview", "backup", "write", "readback",
          "after_reboot")
_READ_STAGES = STAGES[:6]


def stages(info: DeviceInfo, *, post_reboot: bool = False) -> list[dict]:
    """A file backup is always possible; these are the steps against the device."""
    out = []
    for name in STAGES:
        if name in _READ_STAGES:
            ok, why = info.can_read, info.read_reason or "no_read_protocol"
        else:
            ok, why = info.can_read and info.can_write, info.write_reason or "no_write_protocol"
        if name == "after_reboot" and ok and not post_reboot:
            ok, why = False, "needs_reboot_support"
        out.append({"stage": name, "available": ok, "reason": None if ok else why})
    return out


class DM32Adapter:
    """The real radio. No codeplug protocol exists in the firmware, so every step is unavailable. Nothing here opens
    a port, and there is no raw flash path."""

    def info(self) -> DeviceInfo:
        return DeviceInfo(read_reason="no_read_protocol", write_reason="no_write_protocol")

    def read(self):
        raise AdapterError("no_read_protocol")

    def write(self, doc: Document) -> None:
        raise AdapterError("no_write_protocol")


class SimulatedRadio:
    """State: identity, the v2 codeplug the radio holds, and its active channel. Extensions never reach it."""
    CAPABILITIES = {0, 1, 2, 3, 5, 6, 8, 10, 11, 12, 13, 14, 15, 16, 17, 18, 19}

    def __init__(self, path: str, *, seed: cps.Codeplug | None = None, callsign: str = "SIM"):
        self.path = path
        self.fail_after: int | None = None    # test fault: interrupt the next write after this many records
        self.corrupt_write = False            # test fault: the radio stores something else
        if not os.path.exists(path):
            cp = seed or cps.demo_codeplug()
            cp.callsign = callsign
            os.makedirs(os.path.dirname(path) or ".", exist_ok=True)
            self._save({"device_id": str(uuid.uuid4()), "callsign": callsign, "codeplug": json.loads(cp.to_json()),
                        "active_channel": cp.channels[0].name if cp.channels else None})

    def _load(self) -> dict:
        try:
            with open(self.path, encoding="utf-8") as f:
                return json.load(f)
        except (OSError, json.JSONDecodeError) as e:
            raise AdapterError("device_unreachable", str(e)) from e

    def _save(self, state: dict) -> None:
        _atomic(self.path, json.dumps(state, ensure_ascii=False))

    def info(self) -> DeviceInfo:
        s = self._load()
        return DeviceInfo(binding="verified", device_id=s["device_id"], callsign=s["callsign"],
                          capabilities=set(self.CAPABILITIES), can_read=True, can_write=True, simulated=True,
                          fingerprint={"data_flash_jedec": "SIMULATED"})

    def read(self) -> tuple[Document, str | None]:
        s = self._load()
        try:
            return Document.from_codeplug_dict(s["codeplug"]), s.get("active_channel")
        except DocumentError as e:
            raise AdapterError(e.code, e.detail) from e

    def write(self, doc: Document) -> None:
        """Record by record, like a real radio: an interruption leaves a mixture of old and new."""
        state, new = self._load(), doc.codeplug_dict()
        limit, self.fail_after = self.fail_after, None
        records = [("callsign", None), ("dmr_id", None)] + [("channels", i) for i in range(len(new["channels"]))] + \
            [(k, None) for k in ("zones", "contacts", "talkgroups", "scan_lists")]
        cp = state["codeplug"]
        for n, (key, i) in enumerate(records):
            if limit is not None and n >= limit:
                self._save(state)
                raise AdapterError("write_interrupted")
            if i is None:
                cp[key] = new[key]
            elif i < len(cp["channels"]):
                cp["channels"][i] = new["channels"][i]
            else:
                cp["channels"].append(new["channels"][i])
        del cp["channels"][len(new["channels"]):]
        if self.corrupt_write and cp["channels"]:
            cp["channels"][0]["power"] = "Mid" if cp["channels"][0]["power"] != "Mid" else "Low"
        self._save(state)

    def replace_device(self, callsign: str = "OTHER") -> None:
        """Another radio on the same cable."""
        s = self._load()
        s.update(device_id=str(uuid.uuid4()), callsign=callsign)
        self._save(s)


# per-channel settings that are the radio's own, which the write path cannot put there (S8-11)
UNWRITABLE_KEYS = ("dcs_tx", "dcs_rx", "native_power")


def unwritable(doc: Document) -> list[tuple[str, str]]:
    """(channel, setting) for everything a write would drop without saying so. Aliases, notes, power levels, profiles
    and scan lists are not here: the preview lists them as staying on the computer. A writer for a real radio must
    write the power level or refuse it (Session 8, condition 12); there is no such writer."""
    out = [(n, k) for n, e in doc.channel_ext.items() for k in UNWRITABLE_KEYS if e.get(k)]
    return out + [(n, "device_name") for n, e in doc.channel_ext.items()
                  if e.get("device_name") is not None and e["device_name"] != n]


APPROVAL_S = 300                                            # how long an approval may wait


class Approvals:
    """Write approvals (S8-15): random, used once, expiring, and bound to the operator, the radio, what it held when
    shown and the whole document. They live in memory only: a restart forgets them."""

    def __init__(self, clock=time.monotonic):
        self.clock, self._live = clock, {}

    @staticmethod
    def _bound(doc: Document, operator: str, device_id: str, device_digest: str) -> tuple:
        content = json.dumps(doc.to_dict(), sort_keys=True, ensure_ascii=False)
        return operator, device_id, device_digest, hashlib.sha256(content.encode()).hexdigest()

    def issue(self, doc: Document, operator: str, device_id: str, device_digest: str) -> str:
        now = self.clock()
        self._live = {k: v for k, v in self._live.items() if v[1] > now}
        token = secrets.token_hex(32)
        self._live[token] = (self._bound(doc, operator, device_id, device_digest), now + APPROVAL_S)
        return token

    def take(self, token: str, doc: Document, operator: str, device_id: str, device_digest: str) -> bool:
        """True once. Whatever the answer, this token is spent."""
        bound, until = self._live.pop(token, (None, 0))
        return self.clock() < until and bound == self._bound(doc, operator, device_id, device_digest)


def write_configuration(adapter, doc: Document, *, device_id: str, device_digest: str, token: str, operator: str,
                        approvals: Approvals, lease, store, target: str) -> dict:
    """{outcome: not_started | done | failed | unknown, code, backup_id}. Never retried here (contract rule 4)."""
    result = {"outcome": "not_started", "code": None, "backup_id": None}

    def stop(code, outcome="not_started"):
        return {**result, "outcome": outcome, "code": code}

    try:
        info = adapter.info()
        if not info.can_write:
            return stop(info.write_reason or "no_write_protocol")
        if info.binding != "verified":
            return stop("binding_not_verified")
        if info.device_id != device_id:
            return stop("device_mismatch")
        if lease is None or not lease.held:
            return stop("lease_required")
        if errors(validate(doc, capabilities=info.capabilities)):
            return stop("invalid_configuration")
        if unwritable(doc):
            return stop("unwritable_setting")
        current, active = adapter.read()
        if current.codeplug.digest() != device_digest:
            return stop("conflict")
        if active and not doc.channel(active):
            return stop("active_channel")
        if not approvals.take(token, doc, operator, device_id, device_digest):
            return stop("approval_required")
        result["backup_id"] = store.backup(target, current, note="before write")["id"]
        if adapter.info().device_id != device_id:
            return stop("device_mismatch")
    except (AdapterError, OSError) as e:
        return stop(getattr(e, "code", "device_unreachable"))
    try:
        adapter.write(doc)
    except (AdapterError, OSError):
        return stop("write_interrupted", "unknown")
    try:
        if adapter.info().device_id != device_id:
            return stop("device_mismatch", "unknown")
        back, _ = adapter.read()
    except (AdapterError, OSError):
        return stop("device_unreachable", "unknown")
    if back.codeplug.digest() != doc.codeplug.digest() or unwritable(back) != unwritable(doc):
        return stop("readback_mismatch", "failed")
    return {**result, "outcome": "done"}
