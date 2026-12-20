# Half-duplex timing: instrumentation and an evidence-based procedure for reducing delays

**Status:** the instrumentation is implemented and tested on the simulator and against a fake Pluto (HOST, SIMULATION).
No real timing has been measured by the gateway. The only real figure is the operator's lab bridge: a TX function of
1669 ms mean (1654, 1669, 1684; three samples), of which **1100 ms are two intentional sleeps** (0.5 s after TX
configuration and 0.6 s after TX submission). The remaining about 569 ms is everything else in that function (encoding,
the sample-rate change to 1.2 MS/s and back, the driver calls, the burst itself). The whole 1669 ms must not be
attributed to the sample-rate change, and it is not the end-to-end or the receiver-recovery time.

## 1. What is recorded

One timeline per transmission, recorded by the scheduler, the backend and (after the burst) the receive thread. It is
measurement only: no delay, gate or decision depends on it. Definitions live in `vgw/m17link_vgw/radio/timing.py`.

| Mark | Set by | Meaning |
|---|---|---|
| `accepted` | scheduler (from the message's creation time) | the message was accepted |
| `submitted`, `dequeued` | scheduler | queued, taken by the worker |
| `clear_wait_start`, `clear_granted` | scheduler | listen before talk began; a fresh, consistent idle verdict and the minimum gap are satisfied |
| `encode_start`, `encode_done` | backend | baseband and IQ built |
| `rx_suspended` | backend | the receive path is blanked; the transmitter is about to be configured |
| `tx_configured` | Pluto | TX LO powered, attenuation set |
| `iq_submitted` | Pluto | the driver accepted the whole buffer |
| `tx_done_est` | Pluto | the buffer duration plus the gateway's 50 ms margin has elapsed. **An estimate**: the driver gives no "burst finished" signal |
| `tx_cleanup_done` | Pluto | attenuation back to idle, TX LO powered down |
| `rx_configured` | Pluto | the Pluto backend **does not reconfigure RX**; same time as cleanup, flagged `rx_reconfigured = false` |
| `first_rx_buffer` | receive thread | the first valid buffer fed to the receiver after the guard (`POST_TX_GUARD_S` = 0.2 s) |
| `receiver_ready` | receive thread | the receiver reports a known channel state with age at most 2 s again |
| `first_decoded` | receive thread | the first frame decoded after the burst (depends on traffic) |
| `returned` | scheduler | the backend's transmit call returned |

Reported phases (`health` / `GET /api/v1/radio` → `scheduler.timing`: `summary` over the last 50 and `recent` for the last 10):

| Phase | From → to |
|---|---|
| `queue_wait_s` | accepted (else submitted) → dequeued |
| `channel_wait_s` | clear_wait_start → clear_granted (includes the minimum gap) |
| `encoding_s` | encode_start → encode_done |
| `radio_config_s` | (rx_suspended → tx_configured) + (tx_done_est → tx_cleanup_done) |
| `waveform_s` | the buffer's duration, including its 50 ms of silence either side |
| `receiver_blind_s` | rx_suspended → first_rx_buffer (estimated blind time) |
| `rx_recovery_s` | tx_done_est → receiver_ready |
| `full_rx_recovery_s` | rx_suspended → receiver_ready |
| `tx_function_s` | encode_done → tx_cleanup_done (the nearest equivalent of the lab's "TX function" time, without encoding) |
| `end_to_end_s` | accepted (else submitted) → tx_cleanup_done |
| `to_first_decoded_s` | tx_done_est → first_decoded |

A phase is `null` when a mark is missing. Nothing is filled in by guess. The simulator records the same marks and every
timeline from it carries `simulated: true`: those numbers describe the software only.

## 2. Delays that exist in the gateway today (read from the code, not measured)

| Delay | Where | Why it exists |
|---|---|---|
| `min_tx_gap_s` = 1.0 s | scheduler, between transmissions | a minimum gap; configurable |
| `POST_TX_GUARD_S` = 0.2 s | Pluto, receive blanked after a burst | buffers captured while the transmitter was still on (about 4 buffers of 50 ms) |
| 50 ms silence either side of the carrier | `_iq_for` | edges are ramped inside it (G5) |
| `dur + 0.05` s sleep | Pluto `_go` | no burst-finished signal from the driver; the buffer is sent, then the sleep, then cleanup |
| channel report age ≤ 2 s | `CHANNEL_MAX_AGE_S` | G1: an older report is "unknown" and blocks TX |
| 50 ms RX buffer | Pluto `rx_buffer_size` | read granularity |

The lab bridge's 0.5 s and 0.6 s sleeps have no counterpart in the gateway; the gateway's equivalents are the ones above.

## 3. Procedure to reduce a delay on evidence (do not remove a settling delay blindly)

Rules: one change at a time; every change is the operator's decision on the Pi, in their own configuration file; the
TX gate, listen before talk and the arming requirement never change; a change that cannot be measured is not made.

1. **Collect a baseline.** At least 20 cycles through PL-16 with the current values. Save `scheduler.timing` (the
   evidence script does this) and the DM32 result of each cycle (decoded or not). Without a decoded result per cycle, a
   shorter delay cannot be judged.
2. **Find the largest phase.** Read `summary` (mean, max). Reduce only the phase that dominates, and only a phase the
   gateway controls: `min_tx_gap_s`, the post-TX guard, the sleep margin, and (not yet configurable) the sample rate.
3. **State the physical reason the delay exists** before touching it. Examples: the guard protects the receiver from our
   own tail; the sleep covers a driver that returns before the DAC has played the buffer.
4. **Test the reason, not just the speed.** For the guard: with the guard shortened, look for self-decodes or a busy
   channel right after TX (`blanked_samples`, `rx_invalid`, `receiver_blind_s`). For the sleep: look for a truncated tail at
   the receiving radio (does the DM32 still decode every cycle?) and for TX LO leakage after cleanup (spectrum).
5. **Change by a small step** (for example 20 percent), repeat the 20 cycles, and compare `summary` and the decode rate.
   Stop at the first sign of loss. Record both runs.
6. **Never trade the receiver's return for speed.** `receiver_ready` must still be reached before the next transmission is
   allowed; G1 already refuses a transmission until the channel is known, so a faster TX path cannot skip it.
7. **Write the decision** (old value, new value, the two summaries, the DM32 results) in the operator evidence form.

What this procedure does not do: it does not set any new default, and it does not claim that any delay is unnecessary. A
default changes only through a reviewed code change with the evidence attached.

## 4. Sample rate and timing

If a separate TX rate were ever needed, the switch would add configuration work between receive and transmit, and it
would appear in `radio_config_s`. With a common rate there is no switch. That is one reason the order of investigation is
a common 1.2 MS/s, then a common 1.0 MS/s, and a separate pair only on physical evidence (see
[SAMPLE_RATE_EVALUATION](../reports/SAMPLE_RATE_EVALUATION.md)).
