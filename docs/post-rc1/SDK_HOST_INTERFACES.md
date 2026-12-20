# Host SDK interfaces R-SDK-1 to R-SDK-4

Requested by the Gateway (`gateway/docs/integration/DM32_HOST_PATH.md`, section 2). Implemented in `host/sdk/python/m17link/messenger.py`.
Label: SIMULATION (SimRadio) + HOST unit tests. Not verified with a real radio.

| Request | Interface | Behavior |
|---|---|---|
| R-SDK-1 host-assigned identity | `Messenger.compose(dst, text, receipt=True, status_code=0, wire_id=None)` | `wire_id` 1..65535 goes on the wire unchanged and is the key the receipt is matched by. `None`: the SDK's own counter, as before. Out of range: `MessengerError`. Reusing an id is how a host repeats a message; the host then owns the retries and the peer's duplicate filter keeps one copy |
| R-SDK-2 explicit ACK result | `Messenger.compose_ack(dst, acked, result=ACK_OK, wire_id=None)` | `result` 0 stored, 1 duplicate, 2 rejected is encoded in the receipt body. The receipt waits for `submit()` like any transmission (the operator still decides). `HostMessage.ack_result` records it |
| R-SDK-3 hooks | `on_ack(fn(AckEvent))`, `on_vd(fn(VdEvent))` (also `on("ack"/"vd", fn)`) | `AckEvent(peer, acked, result, dup, local, via)` for every receipt addressed to this station: duplicates and refusals included, `local` is the delivered message or `None`. `VdEvent(peer, dst, msg, dup, via)` for every VD message heard, before filtering. Observation only: they change no state, and a failing hook does not stop the client |
| R-SDK-4 receipt outbox | `send_receipts=True` | **Reproduced first**: 40 receipt requests left 40 queued receipts and `compose()` failed with "the outbox is full (32)". Now owed receipts are bounded (`RECEIPT_OWED_MAX` = 32; the oldest expire as CANCELLED with a reason) and are not counted in the operator's `OUTBOX_MAX`. Nothing is transmitted without `submit()` |

Compatibility: positional callers are unchanged (`wire_id` is last and optional); `result != ACK_REJECT` still marks DELIVERED exactly as before; history files load (new field defaults). Simulator and SDK share the code path; `SimRadio.reply_result` makes the simulated peer answer with another result.

Not done: re-acknowledging a duplicate message automatically. The SDK cannot tell a peer's repeat from a repeated slot inside one transmission, so the host decides (`on_vd` shows `dup`, `compose_ack(..., ACK_DUP)` sends it).

## Validation against the Gateway head (round 8)

The branch of this PR was merged with `origin/feature/gateway` at `03efe8f` in a scratch tree (no conflict) and the whole Gateway
suite was run from `gateway/` (`python -m pytest -q tests`): **618 passed, 4 skipped**, with `sdk_interfaces()` reporting
`native SDK (R-SDK-1..4)` (`wire_id`, `ack_result` and `hooks` all true). SIMULATION and HOST only; nothing was run against a radio.
`hostmsg.py` already detects the new interfaces, so it needs no change to start using them; the table below is how to delete its
workaround once this PR is on `develop` and the Gateway branch is rebased onto it.

## Migrating `hostmsg.py` off the workaround

| Workaround in `gateway/m17link_gateway/hostmsg.py` | Replace with | Behavior kept |
|---|---|---|
| `compose_host()`: `compose()` then `m.wire_id = ...` | `m.compose(dst, text, receipt=r, wire_id=wid)` | The id is validated 1..65535 and is the key a receipt is matched by; a repeat composes again with the same id |
| `compose_ack()`: private `_new(kind="receipt")` with an `ack_result` attribute, and the copy of the SDK's transmit tail (`_transmit_inner`) | `m.compose_ack(dst, acked, result, wire_id=(acked ^ 0x8000) or 1)` | Result 0/1/2 on the wire; the receipt still waits for `submit()`; the Gateway's idempotent receipt id is passed as `wire_id` |
| `_handle_vd()` override emitting `vd_ack` / `vd_in` | `m.on_ack(fn)` and `m.on_vd(fn)` | `AckEvent` carries `peer, acked, result, dup, local, via`; `VdEvent` carries `peer, dst, msg, dup, via`. Duplicates and refusals are delivered (the workaround saw them too) |
| `check_sdk()` over the private names `_handle_vd`, `_transmit`, `_new`, `_changed`, `_wire` | `sdk_interfaces()["mode"] == "native SDK (R-SDK-1..4)"` | A refactor of the SDK can no longer silently break the Gateway: the public parameters either exist or the import-time detection says so |

```python
# before (SDK of today's develop)
local = hm.compose("N0PEER", text, receipt=True)
hm.find(local).wire_id = wid
hm.compose_ack("N0PEER", acked, 1)                # Gateway subclass with private _new / _transmit copy

# after (this PR)
local = hm.compose("N0PEER", text, receipt=True, wire_id=wid)
hm.compose_ack("N0PEER", acked, ACK_DUP, wire_id=(acked ^ 0x8000) or 1)
hm.on_ack(lambda ev: gateway.vd_ack(ev.peer, ev.acked, ev.result, ev.dup, matched=ev.local is not None))
hm.on_vd(lambda ev: gateway.vd_in(ev.peer, ev.dst, ev.msg, ev.dup))
```

Deleting the workaround is a Gateway-branch change and is not done here. Until then the fallback stays, which keeps the Gateway
working with an SDK that predates this PR. All ACK outcomes (0 stored, 1 duplicate, 2 rejected) and host-assigned ids are preserved
end to end by `tests/sdk/test_messenger_host_api.py` (19 tests).
