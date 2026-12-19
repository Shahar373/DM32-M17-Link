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
