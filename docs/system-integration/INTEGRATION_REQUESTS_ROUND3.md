<!-- SPDX-License-Identifier: MIT -->
# Integration requests to the component sessions (round 3)

Session 4 does not edit component trees. Each request has a reproduction that runs on the composite
(`tools/system_integration/build_composite.sh`, `SI_TREE=...`) and a test that flips when the request is done.
Labels: SIMULATION / SYNTHETIC / HOST; nothing here was run on hardware.

## To the Gateway session
**G-5. Consume the firmware's RELIABLE bit and own the receipt on the DM32 path.**
Today `radio/dm32/__init__.py` returns `reliable_owner="none"` ("no capability bit ... question Q1"). The firmware answered Q1
(`docs/protocol/RELIABLE_MESSAGING.md` section 8.4): the host owns repeats and receipts of host packets; bit 12 `M17L_CAP_RELIABLE`
says the radio is the reliable build; the host declares `ROLE_GATEWAY` (`Client.get_info(role=ROLE_GATEWAY)`, needs bit 10) so the radio
stops acknowledging texts addressed to it. Requested: (1) `reliable_owner="gateway"` when bit 12 is set (keep "none" otherwise); (2) declare
the gateway role; (3) acknowledge field texts itself (`AckResponder`) at the same moment, because with the role declared the radio goes
silent (`test_gateway_role_declaration_changes_who_acks...`); (4) a late receipt after a restart is applied as on the SDR path.
Repro: `pytest tests/system_integration/test_paths.py -k "q1"`. Flip: `test_b_lost_air_packet_is_repeated_by_the_gateway_q1_gateway_half`
becomes XPASS (then delete the marker and its line in `tests/system_integration/EXPECTED_XFAIL.txt`); `test_gateway_does_not_declare_a_role_today`
must then be updated on purpose.

**G-6 (second half). Bound a voice record by what was on the air.** A call whose frame numbers were corrupted must not become a record of
minutes. Suggestion: cap `duration_s` at the airtime measured by the receiver (samples between first and last frame, plus a margin) and
mark the record `evidence.engine.stats.span_clamped`.

## To the SDR session
**G-6. One corrupted frame number inflates a call.** `voice.py` `VoiceAssembler` (the `elif ev == "stream"` branch): `last_fn` moves
forward for any frame ahead by less than 0x4000, **including untrusted frames**. One 60-120 ms dropout in a 1.6-2 s call gives a stream of
7000-13000 frames in ~40 % of calls (`data/fn_inflation.json`; 0 % without a dropout). Reproduction: `test_g6_witness_...`
(deterministic: SimDM32 call of 1.619 s, dropout 0.7419 s + 60 ms, CFO -2819.5 Hz, 22 dB, seed 8 -> 8082 frames, Gateway record 323.28 s).
Suggested: move `last_fn` only on trusted frames and bound `ahead` by the elapsed signal time / 40 ms plus a margin (the assembler already has
`clock`). Flip: `test_g6_a_short_dropout_must_not_inflate_the_call_duration` becomes XPASS.

## To the Firmware session
**F-3.** Closed: #46 is merged into develop and #42 (after its develop merge) merges without conflicts.
**F-4.** `CONFIG_M17LINK_DATAONLY` does not compile without `M17L_RELIABLE` (`m17l_msgr_reliable_busy`) and `M17L_APPS_POSREP` (`posrep_tx_ok`).
**Q-roles.** No Device Roles architecture exists in any head; when it lands, `tests/system_integration/test_roles.py` skips its presence probe and
asks to be extended (the invariant to keep: no role change silently authorises transmission).
