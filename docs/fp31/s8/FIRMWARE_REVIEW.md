<!-- SPDX-License-Identifier: MIT -->
# Firmware: resources, role, transmit control, local PTT

Session 8, 2026-12-26. Revision `08b389239e9d8e097c8372f0bfbeaf17540edb17`. No radio was connected. Evidence is labelled BUILD, HOST, SIMULATION or SOURCE.

## Reproduced

| Claim | How | Result |
|---|---|---|
| The four images | own clone, own fetch of the pinned toolchain and upstream, BUILD | all four SHA-256 equal to the claimed ones: dedicated `455085ed…a2d5`, engineering `1e2df7ac…e8de`, fp3-full `2fd1f116…2bce`, fp3-base `0601f3c0…10b4` |
| Modem SRAM layout | the linker maps compared, BUILD | the same buffers at the same addresses in full, dedicated and engineering, `0x18004F90`–`0x18007B50`; the sector buffer of every settings write at `0x180057A8` |
| `tests/fp31_firmware` | with the prepared tree | 229 passed, 0 skipped |
| `tests/fp3`, a whole `dedicated` radio | own library | 219 passed, 3 skipped (private codec, research build) |
| `tests/fp31_timing` | on `dedicated` **and** on `full` | 18 passed each, equal numbers |
| The receipt rules are tested | the 17 mutations of `mutate_receipts.py`, own run | see [VALIDATION_REVIEW](VALIDATION_REVIEW.md#mutations) |

## Resources

| Question | Finding |
|---|---|
| What was taken out of `dedicated` | English, crash report over DMR, DMR text and IP buffers, signalling tones, broadcast FM, satellite page, HD self-test, audio test, debug memory writes. Each is a listed switch, and the build stops if a protection is missing. No removed part is called by a kept one |
| Hidden cost of the removals | the **test tools** went too: ST-02 needs debug memory writes and the HD self-test (S8-05). A DMR data packet sent to the radio is not acknowledged any more. A DMR position does not reach the station list. All are in OPTIMIZATION.md except the first |
| Stacks | static upper bounds. The screen task gained 512 B. Two others stay 8 B above their floor (radio, start). The floor has a reserve of its own, so this is not a defect, but no stack was ever measured on a radio |
| Modem SRAM | eleven buffers, among them the one that every settings and codeplug sector passes through, rest on a range that upstream measured with codec 047. Both radios have 049. **The installed FP3 has the same exposure today** |
| Processor time | never measured on a DM-32. The project's own estimate has one thin deadline: a receive block of 32 ms may take 30 to 40 ms just after an HD call ends, with two blocks of room (K8). The owner reports working IMBE voice, which is encouraging and is not a measurement |
| Heap | 6,776 B free after start, owner-reported, FP3. Unknown for FP3.1 |
| Interrupts, buffer lifetime | the ones in modem SRAM are not touched by an interrupt, the audio task or the modem task (the build checks it). I found no use after hand-over in the message, receipt and HD LIVE paths |
| Restart | permission, attach, nonce, queue and Standalone do not survive it. Nothing is sent by itself |

## Role and the right to transmit

The chain is sound: attach needs the station's callsign, three capability promises, a new nonce, a declaration and no key held; it drops an older permission and gives none.
The permission needs the operator's own key, with nothing injected since the question nor in the 10 s before it. Every packet needs a status request at most 0.8 s before it.
TX inhibit, receive-only, wrong callsign, a session of 30 s and a changed channel refuse or end it. I tried to break each with mutations (S8-M1 to M12).

Three things to know:

1. **Break-in is forgotten (S8-01).** See below.
2. **Permission by coincidence (S8-09).** A second program whose first request number follows the last one is taken for the first program. RISKS K14 says "within 4 s". In simulation the exact next number
   works after 0.5, 2, 6, 11 **and 20 s**, that is as long as the 30 s session lives (an attached one loses it after 12 s). The chance is 1 in 256 and the vehicle gateway disarms first, so this is small.
3. **Standalone does not silence a program's claim on the receipts (S8-02).**

## Local PTT while a computer transmits

My numbers equal the documented ones, on both images. Split into its parts, HD LIVE, 3 units ahead:

| Part | Time | Can software change it? |
|---|---|---|
| Detection | **none.** The driver takes no new press while the radio transmits; the call starves instead | no, not on this wire |
| Held audio still sent | 40 ms × units held (7–8: about 300 ms) | yes: the look-ahead |
| Gap limit | 400 ms | yes, at the price of good calls on a slow computer |
| Modem queue and end words | about 190 ms | little |
| **Carrier off** | **870–930 ms**; 1,050–1,110 with 8 ahead; **1,710–1,770 with 24** | |
| Packet or HD DATA burst | **not shortened**, up to 2.6 s | only by shorter bursts |
| Held key taken afterwards | 0, 36 or 76 % of the presses, by the order of the radio's last report | partly |
| New press afterwards | 30–88 ms, then carrier within 60 ms | no |
| First syllable | up to 60 ms plus 30–39 ms of detection lost or faint | no |
| Press while idle and polled every 2 s | about 1.2 % not seen until the next press | yes: the polling rhythm |

**A held PTT may have to be released and pressed again. This is confirmed**, and with a final report right at the end it is the rule and not the exception (0 of 800 presses taken).

### S8-01: the radio does not remember that the operator tried

[`evidence/test_break_in.py`](evidence/test_break_in.py), SIMULATION. The program is attached and armed and speaks HD LIVE. The operator holds PTT; the call dies; the operator lets go.

| | Role afterwards | Permission | The program's next packet |
|---|---|---|---|
| Press seen (a contact of its own) | Handheld | gone | refused, reason 13 |
| **Press on the shared wire** | **Gateway** | **still there** | **transmitted** |

ROLE.md promises "the operator first: a press ends the attach and the permission". In the one moment when the operator most needs it, that promise does not hold, and the documents
that describe the delay do not say this. The radio ends such a call as `audio_too_late`, a signal it could use.

### Mitigations

| Kind | What |
|---|---|
| Software, radio | treat "the computer's call starved while the line stood low" as a local press: drop attach and permission. If the line cannot be told from a slow computer, dropping is the safe side |
| Software, gateway | after `audio_too_late` stop the queue and ask the operator; look-ahead 3 also for recordings; no HD DATA burst above 1 s while an operator may be at the radio |
| Screen | "לחיצה על PTT לא עוצרת מיד את שידור המחשב. המתן לסוף, שחרר ולחץ שוב." and a mark while the computer transmits. A sound or light when a held key was not taken |
| Hardware, later | a contact of its own, or a data path that does not share the wire. Only this gives real priority: the same firmware then hands over within 240 ms |

## What only a radio can answer

Stack low-water marks after an hour, free heap, `c1600_*`, `hd.*_us`, `hdt.*_us` under traffic; ST-02; PT-1 to PT-8; the voltage and latching of the shared line; encoder start-up;
and whether `dedicated` keeps the FP3 settings and channels over its first start.
