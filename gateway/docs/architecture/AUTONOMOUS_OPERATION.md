# Autonomous vehicle operation: proposed policy (NOT enabled)

**Status: PROPOSAL awaiting the licence holder's approval. Nothing in this document changes the gateway's
behaviour today.** Physical transmission stays off by default (`radio.tx_enabled = false`), arming still lapses after
`radio.arm_timeout_s` (600 s) without a transmission, and arming is still forgotten at every restart. No code that
transmits unattended exists in the repository. Hebrew summary: [../hebrew/AUTONOMOUS_OPERATION_HE.md](../hebrew/AUTONOMOUS_OPERATION_HE.md).

## 1. The operating model and why today's defaults do not fit it

The operator starts the Raspberry Pi in the vehicle, walks away carrying a DM32, and keeps using the gateway
(Telegram ⇄ radio, live location) without a laptop for hours.

Today the TX gate needs, for every transmission: `tx_enabled` in the configuration, an administrator's arming (in
memory only, lapses after 600 s without a transmission), no persisted inhibit, the hourly count and airtime budgets,
a ready device and a connected radio (`radio/txgate.py`). An operator who leaves the vehicle can re-arm only from the
web app or Telegram (`/arm`, admin role), and the arming lapses after 10 quiet minutes, so traffic that arrives later
waits in the queue (`not_armed` / `arm_expired`) until someone re-arms. That is safe, and it is what the defaults
should stay. It is not usable for hours of unattended operation.

Raising `arm_timeout_s` (allowed up to 86 400 s) is **not** the proposed answer: it would remove the only automatic
stop without adding the controls below.

## 2. Proposal: an authorized autonomous session

A separate, explicit TX state, `autonomous`, alongside `armed`:

| Control | Proposed rule |
|---|---|
| Availability | Off unless the configuration says `[autonomy] enabled = true` **and** `radio.tx_enabled = true`. Default: false. The installer never sets it. |
| Explicit activation | Only an administrator, only from the web app (or Telegram `/autonomy start <hours>` from an admin chat), with a confirmation that repeats the frequency, callsign, duration and budgets. Logged with who, when and from where. Never started by a configuration file, an API default, a radio message or a reboot. |
| Session duration | Chosen at activation, `1 … autonomy.max_session_h` (proposed default cap 12 h). A hard end time, not an idle timeout. At the end the gateway returns to disarmed and tells Telegram. An admin can extend it (counts as a new activation). |
| Who may cause TX | Only traffic that already passes the existing rules: Telegram users on the allow-list, the web app, the queue. No relay of radio → radio. |
| Radio health monitoring | Any of these ends the session (back to disarmed, held queue, Telegram alert): radio not connected for more than `autonomy.radio_down_s` (proposed 120 s); a TX watchdog event (`tx_stuck`); `tx_failed` 3 times in a row; the device lock lost; a Pluto that reports a different serial than at activation. |
| Channel occupancy | Listen-before-talk stays mandatory: with a backend that can tell (`channel_busy`, Pluto and split SDR), wait up to `channel_clear_timeout_s` and give up that attempt if the channel stays busy. The DM32 backend cannot tell yet (K7, firmware F1): **autonomous sessions are proposed for Pluto / split SDR only until F1 exists**. |
| Airtime limitations | The existing budgets apply (count `max_tx_per_hour` 120, airtime `max_airtime_s_per_hour` 360 s, both persisted across restarts), plus a session total `autonomy.max_airtime_s_per_session` (proposed 1800 s) and a stricter voice limit (proposed: voice only from admins, ≤ 3 voice messages per hour). Reaching a limit holds traffic; it never drops it. |
| Emergency TX inhibit | Already implemented and persisted: web app (Radio page) and `POST /api/v1/radio/inhibit`. Proposed additions: Telegram `/inhibit` for any allow-listed user (stopping is always allowed, resuming is admin-only), and an M17 SMS `STOP` to the gateway's callsign from any callsign on `autonomy.stop_callsigns` (the operator's own DM32). M17 has no authentication, so a radio message may only **stop**, never start or resume. |
| Queue expiration | Already implemented: text TTL `messaging.ttl_s` (3600 s), voice TTL 1800 s, queue limits 200 / 20, Telegram location answers expire with the fix. Proposed: on session end, everything still queued is held and expires normally; nothing is sent at the next activation without an operator looking at it. |
| Reboot recovery | Proposed default `autonomy.resume_after_reboot = false`: after a power cut or reboot the gateway comes back **disarmed, with the session ended**, held messages stay held, and Telegram gets "gateway restarted, TX disarmed". An optional `true` would resume only if the session's end time has not passed, the boot was not a crash loop (fewer than 3 starts in 30 min), and the radio identity matches; it would be a second, separate approval. |
| Remote status reporting | Already: Telegram `/status`, alerts (radio down/up once per outage, TX stuck, budgets, queue congested, disk, temperature), the web app. Proposed: a session heartbeat to the admin chat every `autonomy.report_every_min` (proposed 60) with TX count, airtime, queue depth, radio state, temperature, and the time left. A missing heartbeat is itself the alarm for the operator. |
| Fail-safe behaviour | Any doubt ends in "not transmitting": a crash, an exception in the gate, a lost database, low disk, CPU temperature above `autonomy.max_temp_c` (proposed 80 °C), clock jump of more than 5 min, an unknown session state → disarmed. The TX watchdog (implemented) reports a stuck transmission and blocks further TX. Physical TX hardware state after a crash is the backend's `tx_idle()` / LO power-down, which is **not yet verified on a real Pluto** (PLUTO_PATH_REVIEW §10, §16). |

## 3. What would have to be built (estimate, not done)

1. `[autonomy]` configuration section (all off), a persisted session record (start, end, by, limits, radio identity).
2. TX gate: `autonomous` as an alternative to `armed`, checked with the same order (inhibit first). Unit tests for
   every end condition above, including restart, clock jump and crash-loop.
3. Web app: activation dialog with typed confirmation, a session banner with the time left and a STOP button.
4. Telegram: `/autonomy start|stop|status`, `/inhibit` (any allow-listed user), heartbeat.
5. Radio STOP command (text match on an SMS to our callsign from `stop_callsigns`), inbound only.
6. Simulation and endurance runs of a 12 h session, then the Pluto hardware checklist steps 9–11 (dummy load)
   before any on-air use.

## 4. What is needed from the licence holder before any of this is enabled

- Approval of the policy above, or changes to its numbers (session cap, budgets, voice limit, stop callsigns,
  report interval, temperature limit).
- A decision on `resume_after_reboot` (proposed: stays false).
- Confirmation that unattended operation of the station is permitted under their licence and local rules for the
  frequency used. This repository cannot judge that.
- Completion of the Pluto hardware validation steps 0–8 (receive only) first, then 9–11 (dummy load) under their
  own decision.

Until then the implemented behaviour stays: TX off by default, arming by an administrator, 600 s lapse, nothing
resumed after a restart.
