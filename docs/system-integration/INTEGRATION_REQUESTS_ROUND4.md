<!-- SPDX-License-Identifier: MIT -->
# Integration requests, round 4 (Session 4 to the component sessions)

Documents only: Session 4 does not edit component trees. HOST / SIMULATION / SYNTHETIC evidence on composite `full` (README section 1).
Verified closed this round: **G-6** (SDR PR #49 + PR #54, Gateway independent guard), **I-2** (SDR PR #48, regression-tested), **G-5 for
Gateway to handheld** (supported configuration), GET_DEVICE 69/74/93-byte compatibility. Open findings below, most important first.

## To the Gateway session
**G-3r (regression in `edb2cf6`; FIXED in Gateway `03efe8f`, verified on the refresh composite: the 3 strict xfails flipped to XPASS and were removed).** Gateway `edb2cf6`, `core/voice.py` `inbound()`: `n_frames = len(voice_frames) // geometry(mode)[1]`.
For Codec 2 **3200** (the primary DM32 mode) `geometry` is 8 bytes (one 20 ms codec frame) while the receiver's `frames_span` counts 16-byte
M17 stream frames (40 ms). A clean 3 s call gives n_frames 150 against span 75, `sanitize_rx` reports `frames_span=75 but 150 frames were
delivered`, the receiver block is refused (`rx_valid False`, `loss.basis "unknown: the receiver's counts were refused"`) and `stats.lost`
is **0 even when the receiver counted 3 or 10 missing frames**: G-3 (loss invisible) is back for 3200, and `frames_span` is None. Mode 1600
(8 B per 40 ms) is not affected. Witness: `tests/system_integration/test_voice_chain.py::test_lost_frames_are_visible_in_the_gateway_voice_record_g3_closed`
(3 params, strict xfail; passes unchanged against Gateway `32a04ce`); the SDR session's own `test_gateway_round6.py::test_voice_loss_reaches_the_gateway_record_and_what_it_omits`
fails the same way on the composite (`0 == 4`). Fix idea: count stream frames as `len // (bytes per 40 ms)` (16 for 3200, 8 for 1600), not codec frames.
The guard is conservative (it refuses, it never inflates), so G-6 stays safe; only the loss evidence is lost.
**G-5b (open, reproduced).** With the shipped DM32 status cadence (`radio.dm32.idle_status_interval_s` 10 s) the channel report is older than 2 s when a handheld text
arrives, the ack gate refuses the receipt (`channel_stale`), the Gateway withdraws and re-declares ROLE_GATEWAY, handheld texts end UNKNOWN (about the 4th text in 80 s)
and a repeat can be presented twice through two inbound routes (`dm32vd:` and `dm32:N`). Strict-xfail witness `test_g5.py::test_handheld_texts_at_a_normal_pace...` (7 texts, 12 s apart).
With a 1 s poll it is much better but not perfect (a text can still end UNKNOWN; the endurance runs show the rate). Acceptance idea: the receipt gate should
use a bounded-age channel report OR trigger one status poll on a received text; and one `inbound_id` for both routes.
**G-5c (NEW, open, safe).** A Gateway cable-away while a receipt is pending: the handheld airs its receipt while the host is gone, the Gateway never repeats
(`retry_blocked_owner`) and the message stays TRANSMITTED (recovered in 1 of 6 runs). Never ACKNOWLEDGED, never FAILED, presented once; but the sender gets no final state.
Acceptance idea: on reconnect, requeue the repeat if `awaiting` was cleared by the blocked retry, or end DELIVERY_UNKNOWN.
**G-5 operating note.** The fix needs `messaging.reliable = {enabled, allow_physical, ack_capable_stations: [handheld]}`; the default is OFF (owner none, one attempt,
TRANSMITTED; verified, `test_g5_modes.py`). Provide an installer profile for the single-handheld deployment. The role GATEWAY must also be chosen on the radio
(operator action) when the radio reports GET_DEVICE; otherwise the owner stays none (verified).
**R4-F5 CLOSED.** Gateway `edb2cf6` reads GET_DEVICE (69/74/93-byte records verified, `test_get_device.py`).

## To the SDR session
**G-7 (open, owner `modem_rx` / `voice.py`).** A brief dropout near the END of a call can make the receiver emit an `eot` and a second short stream
(40 ms dropout at 1.64 s of a 2.0 s call: records of 34 and 8 frames; 8 frames counted nowhere). The Gateway makes two voice messages from one transmission.
Not inflation (before PR #49 the same case was 5371 frames). Idea: continue the call when a new LSF with the same source/destination/mode follows within `gap_s`.
**S-1 (informational).** `VoiceAssembler.done` is never trimmed (about 18 KB per 2 s call). Consider a bounded deque.
`tests/test_waveform.py::test_plot` fails without matplotlib (environment, not a defect).

## To the Firmware session
No new request. `m17link_role.c` (#50), GET_DEVICE (#51) and the identity block (#53) behave as documented in `test_roles_real.py` and `test_get_device.py`.
The 93-byte record is additive: the Gateway parser and the SDK parser read it as the 74-/69-byte prefix. `docs/INDEX.md` conflicts of #42/#50/#51/#52/#53 are one-row documentation conflicts
(`tools/system_integration/resolutions/`). #51 is stacked on #50 and #53 on #51: merged in that order, every commit applies once.
