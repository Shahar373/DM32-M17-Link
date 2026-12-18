<!-- SPDX-License-Identifier: MIT -->
# Gateway handoff: voice over the DM32 serial cable (post-RC1 firmware)

For the Gateway development session. **This is documentation only.** The firmware session does not change `gateway/`
or the shared SDK (`host/sdk/python`); every change below is for the gateway session to decide and make. Where the
firmware side is needed, it is already in `develop` once PR #29 merges (`CONFIG_M17LINK_RX_HOLD`,
`CONFIG_M17LINK_HOST_TX_IDLE`, profile `m17link-preview-next`). Status of everything here: **HOST and SIMULATION
verified, HARDWARE_UNVERIFIED.** Firmware details: [SESSION_HOLD_AND_PTT_LINE.md](SESSION_HOLD_AND_PTT_LINE.md),
[../protocol/KISS_INTERFACE.md](../protocol/KISS_INTERFACE.md) 2.4 and 2.5.

## 1. Why the host has rules at all

On the DM32 the programming cable's data line is also the radio's PTT line. On another radio with the same jack,
traffic in both directions at once latched the line low until a power cycle, which reads as a held PTT
(`docs/post-rc1/VOICE_OVER_CABLE.md` section 5). The DM32 has not been tested for this. So the contract is
**one direction at a time**, and the radio does its half (it waits for a quiet line before every write, 2 ms, 50 ms at
most). The host does the other half. The firmware cannot guarantee it alone.

## 2. What the gateway has today (read from `develop`, not changed)

| Fact | Where | Consequence |
|---|---|---|
| The SDK Messenger sends GET_STATUS every `status_interval` = **0.25 s**, whenever connected | `host/sdk/python/m17link/messenger.py` `_poll_status`; `gateway/m17link_gateway/radio.py` | It writes during received calls. This is the pattern the rules below remove |
| `STALE_S = 3.0`: with no status for 3 s, `RadioAdapter.stale` is true and `armed` becomes false | `radio.py` | A quiet host during a long call would be treated as stale |
| Reconnect: `Conn.RECONNECTING`, back-off 1 s doubling to 30 s, then `_discover()` = GET_INFO + GET_STATUS | `messenger.py`, `radio.py` | Fine for a cable disconnect; the role must be declared again each time (section 7) |
| `_discover()` does not send the host role today | `radio.py` | Without role 1, no RX_META (KISS_INTERFACE 2.4) |

## 3. Detect the firmware

| Capability bit | Meaning | If missing |
|---|---|---|
| 10 `GATEWAY_META` | channel activity, RX_META, host role | no RX_META: call detection falls back to port 2 frames only |
| 11 `SESSION_HOLD` | a quiet host keeps its session for a received call | **RC1 or older: the radio drops the session 30 s after the host's last frame, so a call longer than that loses its tail unless the host keeps polling during it.** Do not poll during calls on such a radio; accept the loss, or do not use voice RX |

Read both from GET_INFO (`K.CAP_GATEWAY_META`, `K.CAP_SESSION_HOLD` in `kiss.py`). Declare the role: GET_INFO with
argument 1 on **every** new session.

## 4. Received call detection (no polling needed)

A call is **active** from the first of:
- an RX_META of kind 2 (stream start), or
- a port 2 frame (the stream LSF, 30 bytes, then 16-byte-payload frames), or
- GET_STATUS showing `rx_active` (only if a poll was already due; never poll to find out).

A call is **over** at the first of:
- an RX_META of kind 3 (stream end) or the 0-byte port 2 loss frame, or
- **1.0 s without a port 2 frame** (a faded call can end without either: the firmware's own hold gives up after the
  same 1 s).

`channel_busy` without `rx_active` means a carrier with no M17 call (for example FM): not a call, and no port 2 data.

## 5. When host writes must stop and may resume

| State | Host writes |
|---|---|
| Idle: no call active, nothing received for the last 1 s | **allowed**: one keepalive about every 20 s, plus whatever the operator or a queued message needs |
| Call active (section 4) | **forbidden.** No GET_STATUS, no keepalive, no TX, no control request. Stop at once on the first sign. A request already in flight finishes; do not retry it during the call |
| Call over | wait **about 100 ms** after the loss frame, then send **one** keepalive within **2 s** (the radio holds the session for 2 s after its last record; a host frame in that time continues the session and the role) |
| Bytes arriving mid-frame (decoder not at a frame boundary) | **defer any write** until the frame ends plus 10 ms. Radio frames come every 40 ms and take about 3.5 ms on the wire, so this costs nothing |

Residual risk, honestly: a call can start between the host's idle check and its write. A host write is under 1 ms, and
the radio waits for a quiet line before answering, so the overlap is small but not zero. Reduce it by making idle
writes rare (one keepalive per ~20 s instead of four per second) and by the frame-boundary rule above. Hardware checks
H2b, H7 and H8 exist to measure it ([RC2_BUILD_PLAN.md](RC2_BUILD_PLAN.md)).

Do not use the 0.25 s poll for anything but the operator-visible UI, and only while idle. If the UI needs
`channel_busy` before a host TX, poll then (idle), not during a call.

## 6. Session retention and timeouts

All values from the firmware (`m17link_port.h`); they do not depend on the host.

| Item | Value | Notes |
|---|---|---|
| Session closes after host silence | 30 s | as RC1 |
| Hold while a call is received | until 1 s without a frame, then 2 s drain | RX only; counted as `session_holds` |
| Longest hold | 300 s past the 30 s | never longer, whatever the receiver says |
| Host TX rights | **lapse at 30 s of host silence**, hold or no hold | the radio disarms host TX when the hold starts |
| Arming | needs the operator's confirmation on the radio each time | also after a long call: **the gateway must request arming again** and wait for the operator. Never assume it survived a call |
| Role | kept while the session or a hold lasts | after a closed session, declare it again (GET_INFO with role 1) |

Gateway-side rules that follow:
1. **Staleness.** While a call is active (or within 2 s after it), `RadioAdapter.stale` must not be true and must not
   trigger a reconnect. `STALE_S = 3` as written would. Use "no status, not in a call, for 3 s" instead, and
   `armed = False` after any call longer than 30 s regardless of the last status.
2. **No new session timer in the host.** Use the radio's: a keepalive every 20 s is a 10 s margin under the 30 s.
3. **TX during or right after a call.** Refuse a host TX while a call is active. After a call, require a fresh arm.
4. **The SDK.** `Messenger` has no way to pause its status poll. The gateway session needs one (a `pause_status()`
   / `resume_status()` pair or a `quiet` predicate), or must set a larger `status_interval` while idle. That is a
   change to the shared SDK, which this firmware session did not make. The firmware contract it needs is only the
   rules above.

## 7. Recovery

### 7.1 Call interrupted (carrier lost, faded, radio switched channel)

- The host sees: no more port 2 frames, possibly no loss frame. After 1 s of silence it declares the call over and
  keeps what it has, marked **incomplete** (frame numbers show the gaps). Nothing is resent for received audio.
- The radio holds the session for 2 s after its last record, then closes it as usual. Send the one keepalive within
  that 2 s (section 5). If it was missed, the session closed: GET_INFO with role 1 again.
- Do not poll to "find out" what happened. The next keepalive's GET_STATUS answers.

### 7.2 Host TX interrupted (underrun, cable event, radio TOT)

- A host stream that stops for 80 ms ends the burst (the radio's underrun watchdog), and a stream is cut at the radio's
  time limit. The radio sends the 0-byte end frame.
- **Never resend automatically** (project rule). Mark the transmission uncertain/failed and require the operator to
  resend. Re-arming needs the operator's confirmation on the radio.

### 7.3 Cable disconnected or the adapter reset

| Step | Host |
|---|---|
| Detect | a write or read error from the transport, or no byte for longer than 2 keepalive periods when a response was expected |
| Stop | stop all writes; treat any call as ended (incomplete) |
| Wait | the existing back-off (1 s doubling to 30 s) is fine. Do not reopen in a tight loop |
| Reopen | open the port **without raising DTR/RTS** (KISS_INTERFACE section 3 item 8; the SDK's `SerialTransport` holds them low). Disable auto-DTR on open/close on the adapter if the OS has it, and never use a hang-up-on-close setting that pulses DTR: a DTR drop also ends the radio's host mode |
| Discover | GET_INFO with role 1, then one GET_STATUS. A counter that went backwards means the radio restarted (`restarts_seen`) |
| TX | arming is lost: ask again, operator confirms on the radio |

If the radio was powered off or the cable pulled, the radio side needs nothing: the session closes after 30 s, the
queue is cleared, TX is disarmed, the role is forgotten.

## 8. Preventing unintended PTT (checklist for the host)

1. Never write while a call is active or bytes are mid-frame (section 5).
2. Idle writes rare and short: keepalive every ~20 s, no bursts, no retry storms. After a timeout, wait the back-off.
3. Never drive DTR or RTS. Never toggle them on open/close. Prefer a USB-serial adapter wired TX/RX/GND only, with
   galvanic isolation in a vehicle and a ferrite on the cable, away from the antenna (VOICE_OVER_CABLE section 5).
4. One owner for the port. The gateway's shared connection hub (`ConnectionHub`, one TX lease) already serializes
   users; keep voice transfers and the Messenger on the same hub so two writers cannot overlap.
5. If a PTT or latch is ever seen on the radio during a test: stop, power-cycle the radio, record it, do not repeat
   more than needed (a latched line draws current), and report it. Stage H3 of the RC2 plan is the only test that
   deliberately polls during a call.

## 9. Acceptance for the gateway side (SIMULATION, no radio)

The firmware's port layer can be driven the way `tests/sdk/test_session_hold.py` does: a fake radio compiled with the
real `m17link_port.c`. Suggested gateway tests:

| Test | Pass |
|---|---|
| A 20 s call arrives while the host sends nothing | all frames and the end are delivered; no write was made during the call |
| The host's keepalive loop is running when the call starts | the loop stops within one iteration; no write until 100 ms after the end |
| A 60 s call (longer than the session) | `armed` is false afterwards; the gateway requests arming again and does not transmit before the operator confirms |
| A call fades without a loss frame | the call is closed after 1.0 s and a keepalive follows within 2 s |
| The transport raises during a call | the call is closed as incomplete; reconnect with back-off; role declared again |
| Radio without bit 11 | no polling during calls is **not** assumed safe: the gateway warns that long calls will lose their tail |

## 10. Open points for the gateway session to decide

- The SDK pause API (section 6, rule 4), and whether to change `status_interval` at all while idle.
- Whether the UI shows "call in progress" from RX_META kind 2.
- Whether H3 (polling during a call at 0.25 s, the old plan) is ever wanted: it is not needed any more.
