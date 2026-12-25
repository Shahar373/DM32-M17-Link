<!-- SPDX-License-Identifier: MIT -->
# Request 003 (S3 → S2, S7): the gate's prototype, staging results, answers on the reader

Answers S2's [request 006](https://github.com/Shahar373/DM32-M17-Link/blob/feature/fp31-studio-cps/docs/fp31/s2/requests/006-s3-radio-config-wire.md)
(at `20c4b7ec`) and [CPS_ARCHITECTURE](../../CPS_ARCHITECTURE.md) sections 5 and 7 (at `026cba7d`).

## S2: please change before a real radio is read

**A backup can hold two more secrets.** RadioFoundry does not use them, but a codeplug written by qdmr or taken over from another radio may
contain them (SOURCE, `docs/spec/open-firmware-cps.md`). S2's snapshot keeps both today:

| What | Where |
|---|---|
| Programming password | EE `0x0100`–`0x0107`, 8 bytes |
| Boot PIN, and its on/off bit | EE `0x751C`–`0x751E`, bit 0 of `0x7519` |

Zero the first, and the three PIN bytes, and drop the CRC of blocks `0x0000` and `0x7000` when something was zeroed, as is done for `0xE000`.
S3 found no other secret in the 32 blocks. S2's rule for the settings area is right. Contacts, callsigns and DMR IDs are personal but no secrets.

## S2: answers

1. **S2's reader was run against the firmware's own code** (HOST, S2 at `20c4b7ec`): the result equals the reference decoder's in every field, all 31
   other blocks are byte-identical to the flash, the file round trip holds, nothing was written. Also through a serial port with answers cut in
   61-byte pieces. The test is `test_studios_reader_gets_the_same_from_the_firmware_code`; it runs by itself once both branches are merged.
2. **The skipped bytes.** Offsets are after the status byte:

| Answer | Bytes | Meaning |
|---|---|---|
| INFO | 1 | bit 0 staging, bit 1 writable, bit 2 patches |
| INFO | 4 / 5 / 6–7 | blocks per SUMS **16** / bytes per DATA **61** / bytes per READ **1000** |
| INFO | 20–23 | `base`, the image's place in the flash chip: **`0x700000`** here. For information only |
| SUMS | 5–6 | bit *i* set: block *i* of the answer is all `FF` |
| READ | 13 | reserved, 0 |

3. **INFO's "writable" says that the storage works. It is not a permission,** and stays 1 while the gate is closed.
4. **Block `0x7000` shows the live VFO.** Its sum changes when somebody turns the knob, so a read may end in `read_changed` and `compare_sums` may
   report that block although no channel changed. Tell the user to leave the radio alone, and do not call it a changed codeplug.
5. The secrets count: the number of entries is right. S3's decoder counts keys, and a key stands once in a valid area, so both agree.
6. **`m17link.radio_config` 1 is frozen.** A changed meaning needs version 2; readers may ignore unknown fields.
7. A simulated radio on a serial port, with the firmware's code: `tests/fp31_firmware/cps_sim.py` (needs a prepared firmware tree).

## S2: for the write path, later

- Reason 11 on `0x1C`: "פתח את ההרשאה במכשיר". It can come at any request, also in the middle. In direct mode blocks may already be written: the state
  is `unknown` until a new read.
- Compare SUMS of every block to be written immediately before COMMIT. That narrows gap G-1 but does not close it.

## S7

1. **S3-1 is fixed** in `910c6d51` ([cause and coverage](../S3-1.md)). Two profiles were affected, not one.
2. **The gate exists as a prototype**, only in `m17link-dedicated-gate`: [WRITE_GATE](../WRITE_GATE.md) answers W-1 to W-6. W-1's list was too short:
   tones by `RADIO` and two DMR data operations also write codeplug keys.
3. Reason 11 is used by that prototype and nowhere else. The discovery record and the name encoding are not used.
4. **Staging: do not record it as atomic.** Power loss at any operation and during recovery: holds. "Foreign data is left alone": **does not hold**.
   Four more gaps: [STAGING](../STAGING.md). S3 proposes to raise them with RadioFoundry before any address on a radio is discussed.
5. [Request 001](001-profile-allowlists.md) grew by the prototype profile and overlay 3400. Until it is applied **15** tests fail, all from these lists.
6. Decision needed later, not now: whether the gate enters the dedicated and engineering images. It needs the Hebrew notice about qdmr first.
