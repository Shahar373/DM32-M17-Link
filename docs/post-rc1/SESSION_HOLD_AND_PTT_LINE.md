# Session hold and the DM32 PTT/data line (post-RC1, R2)

Status: **implemented, HOST and SIMULATION verified, HARDWARE_UNVERIFIED.** Built only into `m17link-preview-next`
(overlay `1630-m17link-session-hold.patch`, switches `CONFIG_M17LINK_RX_HOLD` and `CONFIG_M17LINK_HOST_TX_IDLE`, both
off by default). RC1 (`m17link-preview`) and every other profile are unchanged.

This note is the firmware side of the interface for the vehicle gateway session. The firmware session does not change
`gateway/`; the gateway session decides how its host loop adopts the rules in section 4.

## 1. The conflict

| Fact | Source |
|---|---|
| The DM32 has no USB data. The host link is UART0 through the programming cable, and the cable's data line is also the radio's PTT line | `docs/hardware/HARDWARE_PROFILE.md`, RadioFoundry `docs/spec/hardware-dm32.md` 6.2 |
| On another radio with the same jack, traffic in both directions at once latched the line low until a power cycle. A latched line reads as a held PTT | RadioFoundry `docs/spec/gotchas.md` 16.5 |
| RadioFoundry protects that board by making the radio wait for the host to stop sending (`HRC_HOST_TX_IDLE_MS=2`). The DM32 board does not set it | `platform/hrc7000/uart.c`, `boards/rt10/board.mk` |
| A received stream reaches the host only while a host session is open: 30 s after the host's last valid KISS frame | `KISS_INTERFACE.md` 2.4 (F4) |
| The gateway contract planned GET_STATUS every 0.25 s to keep the session open, which means writing while the radio forwards a call | gateway handoff, F4 |

So until now a gateway had to choose between losing a long call (no writes for 30 s) and writing during it (the
pattern that latched the line).

## 2. What the firmware now does

**Session hold (`CONFIG_M17LINK_RX_HOLD`, capability bit 11, `KISS_INTERFACE.md` 2.5).** In the port layer
(`firmware/host_interface/m17link_port.c`):

- When the host has been silent for 30 s, the session stays open, for RX only, while a received stream goes on (a frame
  within the last 1 s) or while records the host has not read are queued (at most 2 s after the last one).
- A held session ends 2 s after the last record of that reception. A host frame in that window makes it an ordinary
  session again, with its role.
- It is never held for more than 300 s past the 30 s, whatever the receiver reports.
- **TX rights still lapse at 30 s**: the radio disarms host TX when the hold starts. Arming needs the operator's
  confirmation again. Nothing is persisted or resent.

**Quiet line before a write (`CONFIG_M17LINK_HOST_TX_IDLE`).** Sets RadioFoundry's existing `HRC_HOST_TX_IDLE_MS=2`
for the DM32: every host port write (KISS and debug link) waits until no character has arrived for 2 ms, 50 ms at
most. This is the radio's half of "one direction at a time". The logic is RadioFoundry's own, with its host test
(`tests/host` target `hrc7000UartIdleTest`); this switch only turns it on for the DM32.

Neither switch changes the on-air protocol, a regulatory limit, the TX guard, the shared-PTT gate or anything stored.

## 3. Cost (measured: the real images, built here, not run on a radio)

| Image | Flash | RAM | Stack (free, tightest tasks) |
|---|---|---|---|
| `m17link-preview` (RC1 configuration), on this branch | 697,356 | 175,888 | UI 640, dmrrf 436: unchanged |
| `m17link-preview-next` before (KI-14 + GW_META, develop) | 698,288 | 175,920 | unchanged |
| + `RX_HOLD` | 698,520 (+232) | 175,936 (+16) | host 1,228 free, unchanged |
| + `HOST_TX_IDLE` | 698,580 (+60) | 175,936 (0) | unchanged |

`m17link-preview` builds to the RC1 size; the stack gate and the Preview preflight pass for both images. The port
structure grows by 8 B with the hold (5,360 → 5,368 B on the host build).

## 4. Host rules (for the gateway session)

1. **Detect.** Read capability bit 11 (`CAP_SESSION_HOLD`, `host/sdk/python/m17link/kiss.py`) in GET_INFO. Without it,
   the radio is RC1 or older: the section 2.4 caution applies, and a host that stays quiet loses the session after 30 s
   of a call.
2. **Write only on an idle link.** No port 2 frame and no `rx_active` in the last 1 s, and the last GET_STATUS answer did
   not show `channel_busy`. Never write while port 2 frames arrive.
3. **Keepalive while idle.** One frame about every 20 s (GET_INFO with role 1, or GET_STATUS). The 0.25 s poll of the
   contract is not needed for the session; poll faster only for what the UI needs, and only while idle.
4. **After a call.** On the loss frame (0-byte port 2 frame), wait about 100 ms, then send one keepalive within 2 s:
   session and role carry on. If that window is missed, the session has closed: send GET_INFO with role 1 again.
5. **Long calls.** A call longer than about 5 min 30 s from the last host frame loses its tail; the counters show it
   (`no_session_drops`). Write nothing during it; re-open after the loss frame.
6. **Host TX.** Hold-time does not keep TX rights. Before a host transmission, the host must have spoken within 30 s
   and hold an operator-confirmed arm, as before.

| Host state | May write? |
|---|---|
| Idle, nothing received for 1 s, `channel_busy` clear | yes; keepalive about every 20 s |
| Port 2 frames arriving, or `rx_active` | **no** |
| Loss frame seen | after about 100 ms, one keepalive within 2 s |
| Host's own TX stream (armed, confirmed) | yes, that is the stream; the radio waits for a quiet line before it answers |

## 5. Tests

| Test | Result | Label |
|---|---|---|
| `tests/unit/test_m17link_port.c` `test_session_hold`: call held past 30 s, TX disarmed, end and grace, fade (1 s gap), host speaks during a hold, 5 min cap, unread packet, unread packet with a host that never reads, receiver clock ahead of the poll | 112 checks, 0 failures, ASan/UBSan; also built with `M17L_RX_HOLD=0` and `M17L_GW_META=0`, `-Werror` | HOST |
| `tests/sdk/test_session_hold.py`: the real port layer against a fake radio; a host silent from 25 s before a 20 s call gets all 500 frames and the end, with the hold; without it, the call is cut at 30 s | 4 passed | SIMULATION |
| `tests/preview/test_preview_profile.py`: preview-next = preview + the switches; RC1 has none of them | passed | HOST |

## 6. Hardware checks to add to RC2 (no radio was used for any of this)

| Check | Steps | Pass |
|---|---|---|
| H2b | Host silent from 25 s before a received 2 min M17 call | every frame and the loss frame arrive; `session_holds` 1; no PTT, no latch |
| H3 (unchanged) | Same with 0.25 s polling, only if the owner wants the comparison | latch or PTT: stop, power cycle, record |
| H7 | Host keepalive every 20 s for 30 min, idle channel | no PTT, no latch, session stays open |
| H8 | Debug link polling with `HOST_TX_IDLE` on, 10 min | answers arrive; no PTT; no time-outs in the tool |
