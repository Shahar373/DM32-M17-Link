<!-- SPDX-License-Identifier: MIT -->
# CPS: reader, editor, write gate, staging

Session 8, 2026-12-26. Revision `08b389239e9d8e097c8372f0bfbeaf17540edb17`. HOST and SIMULATION, synthetic data only. Findings in full: [FINDINGS](FINDINGS.md).

## Verdicts

- **Nothing that is enabled can write a radio's codeplug.** The reader cannot build a write request (operations 0, 1, 2 only), the real adapter refuses, `write_to_radio` always raises.
- **Production CPS writing: NO-GO.**
- Reading stays suitable for the read-only stage. A read uses the radio's shared sector buffer in modem SRAM, so it changes RAM: radio idle, and listen to the audio afterwards.

## Is a native read lossless?

The **snapshot** is: 200 fuzzed images went through read, file, reload, model and back, and differed only in the windows removed on purpose (keys, programming password, boot PIN).
The **decoded configuration** is not quite:

| Subject | Result against the firmware's own C code |
|---|---|
| CTCSS, DCS with both polarities, RX and TX apart, power, frequency, CAN, references | 7,680 random channel slots and 15,360 contacts agree |
| Contact timeslot | **not decoded, not in the digest, not in the comparison** (S8-10) |
| Malformed M17 tag (corrupt data only) | 54 of 7,680 random slots: the host says "may transmit", the radio says receive only (S8-16) |
| Duplicate names | refused for new entries, kept with their number for stored ones |
| Limits: channels, zones, contacts, M17 channels | refused one above each limit |
| Hebrew | refused for names the radio stores, counted in bytes; allowed as an alias on the computer |
| Boot text, quick keys, VFO, preferences | outside the digest, inside the backup's SHA-256 (documented) |
| Secrets | removed before a snapshot exists. DTMF remote kill and wake codes stay in, without a note (S8-16) |

## Write gate prototype

I found no way to open it without the operator: injected keys, a held key, the 10 s rule, timeout, clock wrap and restart hold; one session per opening. It is **not bound to a program or to the content**: whoever is on
the cable uses the window that the operator opened. And it is in **no shipping image**: on `dedicated`, `engineering`, `fp3-full` and the installed FP3, any program on the cable can rewrite the codeplug
without a question. That is documented. It is one more reason to keep unknown programs off the cable.

## Staging: "five gaps" is not the whole list

All five are real and reproduced by the project's own tests. No image has a staging area, so all are latent.

| Gap | If enabled | Complete? |
|---|---|---|
| G-1 an edit on the radio is overwritten unseen | P1 | mostly: a whole block at `0xE000` also puts back the radio's own preferences |
| G-2 a staged block goes bad while applying | P1 | **no**: an intact block and **one failed read** do the same (S8-12) |
| G-3 a sector cannot be written | P2 | yes |
| G-4 foreign data in the staging area is erased | P2 | yes |
| G-5 another firmware in between, old record applied later | P1 | **no**: a commit record that could not be erased does the same with the same firmware (S8-13) |

## Conditions before the first production write

Marked **new** where the project's documents do not ask for it.

1. ST-02 passed on both radios, with the codec they run.
2. Read-only checks CPS-H1 to H3 passed on both; exclusive lease; permission dropped; radio idle.
3. The gate in the production image, with the qdmr notice, and its refusal shown on hardware.
4. **New:** the gate bound to the content (a fingerprint on the radio's screen that the operator compares).
5. Staging with G-1 to G-5 **and S8-12, S8-13** closed; or the owner's written acceptance of direct mode, where an interruption leaves a mixture.
6. A mixed state is stored and still shown after a restart.
7. The base sum of every block compared by the radio at COMMIT. The host's comparison alone leaves a window.
8. An encoder that changes only edited bytes. None exists.
9. **New:** keys and passwords merged from the radio at write time, never from a backup, and the "go back = write the backup" sentence in the two CPS documents corrected (S8-14).
10. A rollback tried on real hardware.
11. **New:** live VFO and radio preferences left out or merged.
12. **New:** DCS, five-level power and contact timeslot written, or the write refused (S8-10, S8-11).
13. Values the menus refuse and the storage takes are refused by the writer.
14. M17 base record and tag in one session.
15. **New:** a random, single-use, expiring approval bound to the whole content (S8-15).
16. **New:** brown-out and partly programmed cells on real flash; an erase fault in the simulator.

## Tests

| Suite | Result |
|---|---|
| `tests/fp31_studio` | 166 passed, 3 skipped, 1 failed: `libEGL` is missing in this container |
| CPS, gate, staging and real-firmware suites | 83 + 15 passed, 0 skipped |
| Gateway lease and CPS API | 22 passed |
| Mutations | 24 tried, 21 caught. Survivors: the warning for a power byte above 10; `local_only` without power; the protected-area check at recovery (two earlier checks cover it) |

Not checked: anything on a radio, the Qt window, the built web screens, qdmr.
