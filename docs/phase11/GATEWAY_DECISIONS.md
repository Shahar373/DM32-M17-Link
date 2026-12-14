# Gateway decisions (Phase 11.10)

These are the ten decisions from the Phase 11 brief, each checked against the gateway code as it stands (`gateway/m17link_gateway/`). Phase 11 changed only decision 1 in code. The others were already true, or are recorded here for a later phase. Nothing here touches the radio's Host TX arm, its TX guard or any regulatory limit.

Labels: **IMPLEMENTED** (in the code and tested), **PARTIAL**, **DESIGN_ONLY** (decided, not built).

| # | Decision | Status | Where |
|---|---|---|---|
| 1 | No `/approve all` | IMPLEMENTED in Phase 11 | `telegram.py`, `core.py`; `tests/gateway/test_telegram.py::test_no_bulk_approve` |
| 2 | API tokens expire, 90 days by default | DESIGN_ONLY (future phase) | `auth.py` has no expiry today |
| 3 | Explicit radio identity confirmation; device identity is not the callsign | DESIGN_ONLY | `radio.py` reads `own_src` from GET_INFO; `devices.id` is the fixed `gateway-radio` |
| 4 | DELIVERY_UNKNOWN | PARTIAL | radio UI: IMPLEMENTED (Phase 11.5); gateway: `SENT` with a detail |
| 5 | No automatic retry of an uncertain send | IMPLEMENTED (since Phase 10) | `core.py` `retry()` is manual only |
| 6 | A configurable allow-list of HTTP `Host` headers | DESIGN_ONLY | `web/server.py` does not check `Host` today |
| 7 | Bind to localhost by default | IMPLEMENTED (since Phase 10) | `config.py` `ApiCfg.bind`, `allow_public_bind` |
| 8 | Gateway authorization is separate from the radio's Host TX authorization | IMPLEMENTED (since Phase 10) | `core.py` module notes; `/approve` answers say so |
| 9 | Quick replies are restored only by hand | IMPLEMENTED (since Phase 10) | `qr_profiles.py` `restore()`, `web/qr_routes.py` (`confirm = true`) |
| 10 | Automatic authorization only in simulation | IMPLEMENTED (since Phase 10) | `config.py` refuses `simulated-auto` without the simulated radio |

## 1. No `/approve all` (IMPLEMENTED)

Phase 10 let a Telegram admin authorize every waiting radio message at once (`core.authorize_all`). That was one command for many transmissions, each of which a person should look at.

- `/approve all` (any letter case) now authorizes nothing. It answers "/approve takes one message id: each transmission is authorized on its own."
- `GatewayCore.authorize_all` is removed. No REST route used it: `POST /api/v1/messages/{id}/authorize` was already one message at a time.
- Test: two messages waiting; an admin sends `/approve all` and `/approve ALL`; both stay unauthorized, and the core has no `authorize_all`.
- Docs updated: docs/phase10/TELEGRAM.md, docs/phase10/SECURITY.md.

The radio's operator still confirms Host TX on the radio for every message. That has not changed.

## 2. Token expiry, 90 days (DESIGN_ONLY)

Today `api_tokens` has `created_at`, `last_used` and `revoked`, but no expiry. The plan for a later phase:

- an `expires_at` column, set at creation from a new `[api] token_days = 90` (0 = never, which needs a deliberate setting);
- `auth.check` refuses an expired token with `401 token_expired`;
- `m17link-gateway token list` shows the days left;
- a DB migration that gives existing tokens `created_at + 90 days`, so none expires on the upgrade day without notice.

It is not built in Phase 11. The phase changed no gateway schema.

## 3. Radio identity (DESIGN_ONLY)

A callsign says who operates, not which radio is connected. Two radios can carry one callsign, and one radio can be re-programmed. Today the gateway takes the radio's `own_src` from GET_INFO and stores the device under the fixed id `gateway-radio`. The plan:

- the device's identity comes from a value the radio reports that the operator cannot change by re-programming the codeplug (a hardware serial number or the MCU's unique ID, if the TNC exposes one; GET_INFO does not today);
- the first connection of an unknown identity waits until an admin confirms it in the dashboard or the CLI; until then the gateway submits nothing to that radio;
- a different identity on the same port is a new device, needs a new confirmation, and is audited.

This needs a TNC protocol field. It is **BLOCKED_BY_HARDWARE** for the source of a unique ID on the DM-32UV.

## 4. DELIVERY_UNKNOWN (PARTIAL)

- **Radio (IMPLEMENTED, Phase 11.5).** A sent message that asked for a receipt shows "awaiting receipt". After 2 minutes without one it shows "delivery unknown", never "delivered" (docs/phase11/MESSAGING_EXPERIENCE.md). DELIVERED comes only from a receipt.
- **Gateway (today).** `AWAITING_ACK` falls back to `SENT` after 300 s with the detail "no receipt within 300 s: sent, delivery not confirmed". A link lost while a message is in flight sets `FAILED` with "check the radio, then retry by hand", although the message may have gone out.
- **Plan.** A `DELIVERY_UNKNOWN` final state for both cases. The API, the dashboard and Telegram would show it as "sent, delivery not confirmed", and it would never count as failed or delivered. This is a schema, API and dashboard change, left for Phase 12 so that Phase 11 does not change the gateway's public contract.

## 5. No automatic retry of uncertain sends (IMPLEMENTED)

`GatewayCore.retry` and `TransferManager.retry` run only from a person's request (REST or Telegram). A retried radio message needs a new authorization (`authorized_by` is cleared). After a lost link the message is left for a person to decide. The gateway's only timed retries are for its own link to the radio (reconnect), never a message.

## 6. Host allow-list (DESIGN_ONLY)

This is Phase 10's question 5. The API and dashboard accept any HTTP `Host` header. On a loopback bind that leaves DNS rebinding: a web page can resolve its own name to 127.0.0.1 and reach the API from the operator's browser. Every API call still needs a token, except the unauthenticated liveness check (and the dashboard's static files). The plan:

- `[api] allowed_hosts`, by default the loopback names and the bind address, with the port;
- a request whose `Host` is not on the list gets `421 misdirected_request` before authentication;
- Tailscale or reverse-proxy users add their name (`radio-gw.tailnet.ts.net`) once; `check-config` prints the list.

It is not built in Phase 11. The tests' client uses its own host name, so the default list needs a test setting, and the change belongs with the token expiry work.

## 7. Localhost by default (IMPLEMENTED)

`[api] bind = "127.0.0.1"`. Any other address fails `check-config` unless `allow_public_bind = true` is set on purpose (`config.py`, `_LOOPBACK`).

## 8. Two separate authorizations (IMPLEMENTED)

The gateway's authorization (`/approve`, `POST .../authorize`) only lets a message go to the radio's queue. The radio's own Host TX arm is confirmed on the radio by its operator and is not changed by anything in the gateway. Every `/approve` answer says so.

## 9. Manual quick-reply restore (IMPLEMENTED)

Nothing writes quick replies to a radio on connection or on a timer. `POST /api/v1/qr/profiles/{id}/restore` needs `confirm = true` and the radio's current SHA. The restore is audited (`qr.restore.start` / `.done` / `.mismatch` / `.failed`). On the radio itself, Phase 11.5 also made Restore and Delete of quick replies ask twice.

## 10. Automatic authorization only in simulation (IMPLEMENTED)

`[authorization] mode = "simulated-auto"` is refused by `check-config` unless `[radio] transport = "simulation"`. The core also checks `self.simulated` at the point of use (`core.py`).

## Tests

`python3 -m pytest -q tests/gateway`: the whole gateway suite, including the new `test_no_bulk_approve`. Results are in docs/phase11/REGRESSION_REPORT.md.
