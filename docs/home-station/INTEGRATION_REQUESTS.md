# Integration requests

Changes in other components that would help the home station. They were written in Phase 15 (Session 3), when the
other components could not be changed; **Phase 16 implemented all nine** (status column, and
[docs/phase16/HOME_STATION_INTEGRATION.md](../phase16/HOME_STATION_INTEGRATION.md) for the evidence). The "Meanwhile"
paragraphs below describe the Phase 15 behaviour and are kept for history.

| ID | Phase 16 status | Where | Test |
|---|---|---|---|
| IR-1 | DONE: explicit `UNCERTAIN` state; never re-sent automatically; operator re-sends, confirms (`POST .../confirm-sent`) or dismisses. No exactly-once claim | `gateway/m17link_gateway/core.py`, `telegram.py` | `tests/gateway/test_phase16_ir.py` |
| IR-2 | DONE: `expires_at` (schema v3), `[api] token_ttl_days` / `token_max_ttl_days`, `token create --ttl-days`; revocation and expiry checked on every request and every WebSocket ping. Tokens made before v3 have no expiry until replaced (`token list` says "no expiry") | `gateway/m17link_gateway/auth.py` | same |
| IR-3 | DONE: `[api] allowed_hosts` (421 `bad_host`, 403 `bad_origin`, WebSocket 4403) | `gateway/m17link_gateway/web/server.py` | same |
| IR-4 | DONE: `next_cursor` / `?cursor=` over `(created_at, id)`; `before` kept for older clients. The Home Station uses the cursor when the gateway offers it | `core.list_messages`, `gateway_api.py` | same |
| IR-5 | DONE: `m17link_sdr run --status-file` | `sdr/m17link_sdr/runner.py` | `tests/sdr/test_location.py` |
| IR-6 | DONE: `SessionLog.abandon()` | `sdr/m17link_sdr/session.py` | `tests/sdr/test_location.py` |
| IR-7 | DONE: `make_source(..., repeat=)` | `sdr/m17link_sdr/runner.py` | `tests/sdr/test_location.py` |
| IR-8 | DONE: `LOCATION` session events carry the `m17link.location.v1` event; the Home Station stores positions (`locations`, schema v2), shows them in the Station Directory with freshness rules, links to the Station Map, exports them only on explicit request. Off by default (`[integrations] station_map`) | `home_station/m17link_home/store.py`, `station.py` | `tests/home_station/test_hs_locations.py` |
| IR-9 | DONE: one module, `m17link/devlock.py` (SDK), used by the Home Station worker, `m17link_sdr run` (live sources) and the gateway's serial transport | `host/sdk/python/m17link/devlock.py` | `tests/sdk/test_devlock.py` |

Original Phase 15 list:

| ID | Component | Priority | Summary |
|---|---|---|---|
| IR-1 | gateway | high | An in-flight Telegram send is queued again after a gateway restart: possible duplicate in Telegram |
| IR-2 | gateway | medium | Gateway API tokens never expire |
| IR-3 | gateway | medium | The gateway has no Host-header allow-list (DNS rebinding) |
| IR-4 | gateway | medium | `before` paging needs a tie-breaker for equal timestamps |
| IR-5 | sdr | medium | A status/heartbeat file from the SDR receiver itself |
| IR-6 | sdr | low | A public "abandon" for `SessionLog` (simulating a crash) |
| IR-7 | sdr | low | `make_source` does not pass the synthetic source's `repeat` |
| IR-8 | station_map (Session 2) | later | `m17link.location.v1` for the Station Directory |
| IR-9 | sdr / gateway | low | A shared device-lock convention |

---

## IR-1: gateway: no automatic Telegram re-send after a restart (high)

**Where:** `gateway/m17link_gateway/core.py`, recovery at start. Telegram messages in `SUBMITTED`/`TRANSMITTING`
are set back to `QUEUED` with "gateway restarted during the send: queued again".

**Problem:** if the gateway stopped after Telegram's API accepted the message but before the state was saved, the
message is sent a second time. This conflicts with the Phase 14A rule "no automatic duplicate forwarding after
restart". The SDR receiver's bridge handles the same case without re-sending: such messages become `interrupted` or
`uncertain`.

**Request:** set such messages to an `UNCERTAIN` state ("may or may not have reached Telegram"), and re-send only on
an explicit operator action.

**Meanwhile:** the home station shows the gateway's state and detail text as the gateway reports them. It cannot
prevent the re-send, and does not try to: it never sends anything itself.

## IR-2: gateway: API tokens should expire (medium)

**Where:** `gateway/m17link_gateway/auth.py`. Tokens are valid until revoked.

**Request:** an optional expiry (`--ttl`) and a configurable maximum, as the home station's own tokens have
(SECURITY.md).

**Meanwhile:** the home station holds only a viewer token, in a 0600 file. HANDOFF.md recommends rotating it
(create, replace the file, revoke the old one).

## IR-3: gateway: a Host allow-list (medium)

**Where:** `gateway/m17link_gateway/web/server.py`.

**Problem:** without a Host check, a malicious web page can use DNS rebinding to reach the gateway's API on
loopback from the operator's browser. Bearer tokens make this hard to exploit, but a Host check is a cheap
second barrier.

**Request:** the same `allowed_hosts` check as the home station (`421` on a foreign Host, Origin check on WebSocket
and POST).

## IR-4: gateway: stable paging with equal timestamps (medium)

**Where:** `GET /api/v1/messages?before=<created_at>`: strictly `created_at < before`, newest first, no id
tie-breaker.

**Problem:** when more messages share the boundary millisecond than fit on one page, a client that pages with
`before` skips the rest of that millisecond.

**Request:** a composite cursor (`before=<created_at>,<id>`) or an `after_id` parameter.

**Meanwhile:** `GatewayApiAdapter` asks for `before = boundary + 1 ms` and removes what it has already seen by id.
This covers bursts of up to one page (500) per millisecond. Beyond its page cap (200 pages) it records a warning
event that some messages may be missing from the home station's view (they are still in the gateway). Tested with a
page size of 5 in `test_hs_gateway.py`.

## IR-5: sdr: a heartbeat/status file from the receiver (medium)

**Problem:** `m17link_sdr` reports its status only on its console and in the session log. The home station needs a
machine-readable, frequently updated status (device, rates, stage counters, Telegram state).

**Meanwhile:** the home station's receiver worker (`m17link_home/receiver_worker.py`) wraps `ReceiverRun` and writes
`receiver-status.json` atomically every second. If the receiver offered a `--status-file` option, the worker could
become a thin launcher.

## IR-6: sdr: a public way to abandon a SessionLog (low)

The simulated receiver imitates a crash (no `SESSION_END`) by closing `SessionLog`'s private file handles
(`_ev`, `_msgs_f`, under `_lock`). A public `SessionLog.abandon()` for tests and simulation would remove this
coupling to private attributes. Only the simulator and tests use it. Production code does not.

## IR-7: sdr: `make_source` does not expose the synthetic source's `repeat` (low)

`SyntheticSource(repeat=True)` exists, but `runner.make_source` does not pass `repeat`. A synthetic scenario therefore
ends, and the home station's worker starts a new session after a pause (the same path as a lost source). This is
harmless, but it makes long synthetic soaks produce many short sessions instead of one long one.

## IR-8: station_map: `m17link.location.v1` (later)

The Station Directory has a disabled placeholder (`[integrations] station_map = false`) for locations from Session
2's station map. When that work is merged, the directory can show a location column and a link to the map. No
location data is collected or stored now.

## IR-9: sdr / gateway: one device-lock convention (low)

The home station worker takes `flock` on `/run/m17link/m17link-<key>.lock` before it opens a receiver. If
`m17link_sdr` and the gateway used the same convention (directory, key, owner record), every M17Link process could
refuse a busy device with the same clear message. `m17link_home/locks.py` is small and could move to a shared
place.
