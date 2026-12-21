<!-- SPDX-License-Identifier: MIT -->
# Field Preview 2: firmware stabilization fixes

Branch `fix/fp2-firmware-stability`, from `integration/rc23-rx-quality-c5` at `cffba8a` (C5). Follows findings F-01 to
F-19 of the independent pre-flash review. Everything here is **HOST, SIMULATION or BUILD** evidence. **Nothing was
flashed, transmitted or measured on a radio.**

This is the record of that branch. The integrated state, the profile and the install package are in
[docs/field-preview-2](../field-preview-2/README.md).

| Commit | Contents |
|---|---|
| `a327c28` | Address, channel and result binding; overlay `1710-m17link-fp2-radio.patch`; unit tests |
| `a969927` | Screens, TX inhibit, recipient choice; overlay `1711-m17link-fp2-ui.patch`; simulator scenes |

## Disposition

| Id | Status | What changed, or what remains |
|---|---|---|
| F-01 | FIXED | APL packets are answered only when addressed to this radio's own callsign. Broadcast, third-party, no own callsign: no answer. Receipts off: no answer |
| F-02 | FIXED | Queued texts, ACKs, retries, reports and link-test replies end when the channel, VFO frequency or CAN changes. A text not yet sent becomes Failed; one waiting for its ACK becomes Unconfirmed |
| F-03 | FIXED | With `RC23_TX` there is one sharing state. The legacy automatic report is forced off on every poll. A manual report goes to the confirmed destination, never to Everyone by fallback. A channel change needs a new confirmation |
| F-04 | FIXED | APL `COMPLETE` is sent only after the text is in the inbox. Other kinds, too-long texts and invalid text are answered `REJECTED` |
| F-05 | OWNED_BY_OTHER_SESSION | Not touched |
| F-06 | FIXED | Results are matched by serial and the radio keeps the last two. A result that is lost ends as Unknown, after 12 s at most, and is not sent again automatically |
| F-07 | FIXED | A new message has no recipient; Send opens the picker. Private text redirected to Everyone needs a second Send |
| F-08 | FIXED | Unconfirmed, rejected and expired messages are announced and shown as such |
| F-09 | FIXED | A message banner appears once per message; position and battery packets do not raise it again |
| F-10 | FIXED | No "dry run" or "nothing is sent" text where reports are sent |
| F-11 | FIXED, with a limit | Message ids start at a random number after power-up, without a flash write. See Limits |
| F-12 | FIXED | "TX inhibit" is row 6 of the M17 menu, with an indicator on the home screen. Coverage below |
| F-13 | FIXED in simulation, HARDWARE_REQUIRED | Reproduced: keying over a call being received left it "being received", which blocked automatic traffic. Hardware test below |
| F-14 | FIXED | Injected keys cannot start sharing, receipts, battery sharing or a manual report, nor clear TX inhibit |
| F-15 | FIXED for key hints and the editor counter | Pieces are drawn separately, in order. General mixed-direction layout is unchanged |
| F-16 | DEFERRED to integration | Requirements below |
| F-17 | DEFERRED | Replying from a banner replaces an unfinished draft. The recipient shown is always the real one. Keeping both would cost about 170 B of RAM |
| F-18 | VERIFIED, unchanged | Defaults stay: ask for receipts On, send receipts Off (privacy). Two radios on defaults therefore show Unconfirmed |
| F-19 | OWNED_BY_OTHER_SESSION | Not touched |

Received RSSI in the RC2.3 reports is shown with `~` (estimate). The DT1 wire format is unchanged.

## TX inhibit coverage

Every keying in `radio_sm.c` goes through `key_tx()`, which refuses while inhibit is set. The debug-link bench goes
through `tx_check()` and `key_tx()` as well. No caller of the board's `tx()` outside `key_tx()` was found (code reading).

- Exercised in simulation: automatic position reports, handheld texts. ACKs, KISS host packets and PTT use the same gate.
- It does not cut a transmission already on the air.
- Any key, or a host, may switch it on. Only the radio's own keys switch it off.
- It is a stored radio setting, so it is expected to survive a restart (not verified on hardware).

## Test evidence

| Check | Result |
|---|---|
| `m17l_fp2_unit` (F-01, 02, 03, 04, 06, 11, counter wrap) | C5 sources: 88 of 365 checks fail. FP2: 376 checks, 0 fail |
| Unit tests (`ctest`) | 33 of 33 |
| `m17MessageRadioTest`, F-13 scene | Fails without the fix; passes with it (297 checks, Kiss variant 366) |
| `make run-m17l-fp2` (new) | 18 English scenes with expectations; 4 Hebrew renders |
| 18 other `run-m17l-*` simulator targets | All pass |
| `radioCoreTest`, `NoAm`, `M17`; M17 voice tests | Pass (7305, 7305, 7473 checks) |
| Gateway tests against the firmware code (C4B, C5) | 4 and 7 pass |
| `tests/device_diagnostics`, `messenger-ui`, `datavoice` (3 files), `sdk` codecs and vdata, `preview` profile, quick replies | Pass |
| `tests/system_integration` (`g5`, `reliable`, `reeval`) | **Not run**: 51 skipped, they need a composite tree (`SI_TREE`) |

Interacting scenarios: a packet while the recipient list is open (`pick_while_rx`), channel change with an ACK pending
(`pending_chan`) and with sharing on (`share_chan`), sharing off with legacy settings (`share_off`, `test_m17l_rtx`),
recipient changed after writing (`private_to_all`, `draft_to_all`), host and handheld results in one slot, restart and
duplicates (`test_m17l_fp2`), PTT over a call (`m17MessageRadioTest`), malformed text (`test_m17l_fp2`), mixed Hebrew
and Latin (Hebrew renders, checked by eye, no pixel assertions).

Existing tests changed because behaviour changed on purpose: input scripts now choose a recipient, and
`test_m17l_rtx` expects no legacy report.

## Build

Profile `m17link-rc23-c4` at `a969927`: two clean builds are identical, SHA-256
`0b0c58defb1c3a5cc94d5653e286fa4be1a0dd43d92b7d2e51aa531f68f15609`. The build stamp uses the commit time, so any later
commit (this document too) gives another hash.

| | C5 | FP2 | Change | FP2 with `DATAONLY=n` |
|---|---|---|---|---|
| Flash (of 901,120 B) | 753,292 | 755,556 (83.85 %) | +2,264 | 753,048 |
| Static RAM (of 211,456 B) | 180,016 | 180,104 (85.17 %) | +88 | 178,584 |

Stack gate: ok; free stack of every task is the same as C5 (UI 640 B, radio 716 B, least: idle task 120 B).
`m17link-lean` and `m17link-integration` also build and pass the gate.

## `CONFIG_M17LINK_DATAONLY`

Recommendation: **`CONFIG_M17LINK_DATAONLY=n` for FP2.** The flag adds only the experimental APL receiver.

- Symbols that leave the image with `n`: `aplm_crc32`, `aplm_rx_*`, `do_accept`. KISS, the message slot, messenger
  receipts, D1, DT1, GWS1 and voice stay linked.
- The host simulator never defines the flag, so all screen, messaging, report and GWS1 scenes above already ran with it off.
- Lost: the handheld no longer receives or acknowledges APL texts from Studio or the Gateway's DATA ONLY tools. Standard
  M17 SMS and the messenger's own receipts are unaffected.
- With `y`, F-01 and F-04 are fixed, but APL is still an extra automatic transmitter with no hardware evidence.

Recommended flags: those of `m17link-rc23-c4` with `CONFIG_M17LINK_DATAONLY=n`. Keep `RELIABLE`, `ROLE`, `KISS`,
`TX_GUARD`, `RC23`, `RC23_TX`, `RC23_GWS1` and `RX_EVENT` at `y`. No profile was added or changed. The `n` image was
built and stack-checked by hand; it did not go through `build_profiles.sh` checks.

## Limits

- F-11: a random 16-bit start can still repeat a recent id, with low probability. The inbox is not kept over a restart,
  so a message repeated by its sender after our restart can appear twice.
- F-06: an Unknown message may have gone out. It is not resent automatically, to avoid duplicates.
- F-02: coming back to the same channel does not revive ended work. Resend is by hand.
- A message already in the radio's transmit slot at a channel change is decided by the radio core.

## Hardware tests still needed

1. **F-13.** Radio B transmits M17 voice. During it, press and release PTT on radio A, on the same channel. Let B stop.
   Within 10 s A must show idle, and a text from A must go out without a restart. Repeat 10 times.
2. **Inhibit.** With inhibit on, watch a receiver for 15 minutes: no position, no ACK to a text, no host packet, no PTT.
   Restart the radio and check that it is still on.
3. **Channel change.** Send to a radio that is off, change channel within 5 s: no retry on the new channel.
4. **Restart.** Exchange texts, restart A, send again: B shows every new text once.

## F-16: requirements for the install package (integration phase)

- A dedicated FP2 profile and image name. Install and rollback documents now describe
  `M17Link-RC21-Field-Preview-1.bin`; its name, size and end address must not be reused.
- `SHA256SUMS.txt` and `PROVENANCE.txt` made from the final commit, after two identical clean builds.
- Address range in the guide recomputed. For this image: `0x0300C000` to `0x030C4764`, below the codec at `0x030E8000`.
- Backup verified before install, codec merged from the owner's own stock file, and rollback R1 to R3 repeated for FP2.
- Preflight run against the FP2 image and its manifest.
- Acceptance sheet with the hardware tests above; receipts and sharing Off after power-up stated.

## Integration notes

- Overlay 1710 edits `core/radio/radio_m17.c` (the end of our own transmission, not the packet receiver). If overlay
  1702 touches the same lines, check that both apply in number order.
- `run-m17l-fp2` is not in CI yet; the workflows belong to another session.
- `tests/host/m17lInputTest.c` is a synced file: edit `firmware/rf_tree`, not an overlay.

## Release blockers

1. F-05 and F-19, in the other session, and a combined build and test after the merge.
2. The hardware tests above.
3. The FP2 profile with the flags above, built through `build_profiles.sh`, and the F-16 package.
