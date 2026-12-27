<!-- SPDX-License-Identifier: MIT -->
# Reading the stored configuration (Phase 3, read only)

Evidence: **HOST / SYNTHETIC**. No radio, port or cable was used. Wire contract and layout: Session 3's
[CPS_AUDIT](https://github.com/Shahar373/DM32-M17-Link/blob/94806081ddeafdafeb779a8ebe1754a6bcf93a62/docs/fp31/s3/CPS_AUDIT.md)
at `94806081`.

## What is built

| Part | Where (`host/sdk/python/m17link/domain/`) |
|---|---|
| CODEPLUG operations 0, 1, 2; frames; LZ4; frames on a KISS byte stream | `codeplug_wire.py` |
| Stored records to `m17link.radio_config` 1; removal of secrets | `codeplug_native.py` |
| Snapshot: the bytes, backup file, verification, comparison | `codeplug_snapshot.py` |
| Conversion to the editor's model, notes, limits, no-change serialization | `codeplug_import.py` |
| Synthetic memory and a simulated radio | `codeplug_sim.py` |
| Background read with progress, verified files | `codeplug_jobs.py` |
| API `/api/v1/cps/targets/{a,b}/codeplug...`; screen "התצורה השמורה במכשיר" | `webapi.py`, `features/cps/StoredConfig.tsx` |

Any operation other than 0, 1, 2 cannot be built (`PermissionError`). There is no route that writes a radio.

## A read

1. INFO: version 1 and the known block and flash layout, or `format_unsupported`.
2. SUMS of the 32 blocks, READ each, check its CRC-32, SUMS again. Any difference is `read_changed`; nothing is saved.
3. Secrets are removed, then the snapshot is written, read back and verified (block sizes, SHA-256 of all blocks, the
   radio's CRCs, the decoded digest).

## What is kept, and what is not

- Every byte of the 32 blocks, except in the settings block `0xE000`: secret values (keys `0x300`–`0x3FF`,
  `0x1900`–`0x1CFF`) become zeros and the area's CRC follows; bytes left behind the last entry are blanked; an area that
  is damaged or of a newer version is not kept at all. No CRC of a block that held secrets is stored.
- The programming password (8 bytes at EE `0x0100`) and the boot PIN (3 bytes at EE `0x751C`) are erased, and the CRCs
  of those two blocks are not stored. A writer takes them from the radio. Session 7 checked the upstream specification:
  it names no other password or key.
- The radio's serial number (EE `0x0098`, 16 bytes) is kept and said: it is private, not secret.
- DTMF codes stay in the file, those that stun and wake a radio included (S8-16). The radio sends them in the clear, so they
  are not treated as keys, but whoever gets the file can read them: look at them before you pass a backup on.
- So a backup **cannot restore keys**, and a future writer has to take block `0xE000` from the radio, not from a backup.
- The DMR ID database, calibration and firmware are not read.

## Byte-identical round trip

Reading and serializing an unchanged configuration returns the snapshot's blocks, also after saving and loading the file
and after passing through the editor's model. Aliases, notes, link modes, profiles and scan lists are on the computer
only and do not count as a change. A real change is refused (`write_not_enabled`): there is no encoder for edits.

**A file without its secrets is not a backup to write back** (S8-14). `serialize` answers `WholeImage` only when nothing
was taken out; otherwise `RedactedImage`, which has no `blocks` and is no mapping. Writing those bytes to a radio would
erase its keys and passwords. A writer would have to merge them from the radio at write time; there is none.

## What the editor's model cannot carry

Each is a note in the read report; the bytes stay in the snapshot.

| Stored | In the editor |
|---|---|
| Equal or empty names | `name~number`, the stored name in `device_name`; zones and contacts follow record numbers |
| Power byte | level 1–5 in `power_level`; an unusual byte also in `native_power`. Low/Mid/High is a placeholder |
| AM airband, broadcast FM (stored as FM) | `AM-RX`, `WFM-RX`, receive only, chosen by frequency |
| DCS | `dcs_tx`, `dcs_rx`, shown, not editable |
| Other tagged channel kinds, receive lists, unknown contact kinds | in the snapshot only |

## Not enabled: a real radio

A real target answers `read_not_validated`. To enable it: hardware tests CPS-H1 to H3 (read only), a serial transport
under the exclusive lease with the radio idle and TX disarmed (the data line shares its pin with PTT), and the owner's
approval.

## What the evidence does not cover

The decoder gives the same result as Session 3's reference reader on committed synthetic memory
(`tests/fp31_studio/fixtures/s3_radio_config_golden.json`), and that reader accepts the simulator. Session 3 tests the
reference reader on the firmware's own code; **this** reader has not run against that code.

![Read report](screenshots/10-stored-configuration.png)
![Preview before loading into the editor](screenshots/11-load-preview.png)

## Session 7's rules (CPS_ARCHITECTURE section 3) and review

- Equal names: the editor gives later ones a handle `name~number`, shows the stored name ("השם השמור במכשיר") and says
  so; references follow record numbers for what was read. A JSON or CSV file cannot say which of two equal names a
  reference meant: it stays with the first.
- DCS is kept in `dcs_tx`, `dcs_rx`, also through CSV and JSON.
- A power byte above 10 is shown as full power with a warning.
- One fingerprint: `digest` of `m17link.radio_config` 1. The SHA-256 in a backup file only checks the file.
- F1: a saved revision is verified whole (`revision.verify`: both digests, no unknown settings) on every read of it,
  and the write preview and write refuse while the saved one does not verify.
- F4 and S2-18: the station and private contacts are 1..16,776,415, talkgroups 1..16,777,214, and 16,777,215 is the
  all call only, on a contact of that type (`test_codeplug_real_firmware.py` reads such a codeplug).
- Still open: a real read needs the lease with TX disarmed and a serial transport.
