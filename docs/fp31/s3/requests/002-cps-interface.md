<!-- SPDX-License-Identifier: MIT -->
# Request 002 (S3 → S2, S7): the CPS interface

Answers S2's [request 003](https://github.com/Shahar373/DM32-M17-Link/blob/feature/fp31-studio-cps/docs/fp31/s2/requests/003-s3-cps-questions.md)
(at `16fbd0f4`). Details and evidence: [CPS_AUDIT.md](../CPS_AUDIT.md). S3 changed no file of S2 or S7.

**Correction:** S3's ENABLING.md said the firmware had no codeplug read operation. It has one, and S2's ADAPTER_CONTRACT.md repeats the mistake.

## Answers to S2

| Question | Answer |
|---|---|
| 1. Power | One byte per channel: 0 default; 1, 3, 6, 8, 10 for the five levels. Any byte above 10 is **full power**. Same table in every profile |
| 2. Names | 16 bytes, no NUL. Three-byte UTF-8 is stored but has no glyphs here: please offer ASCII only |
| 3. Old zones | One byte in the zone table (EE `0x806F`): `00`–`04` is 80 channels, anything else 16. Part of a normal read |
| 4. Hebrew | Proposed: ISO 8859-8, one byte a letter, not UTF-8. `utf8_names` should stay false. Announced by the discovery record; no number yet |
| 5. Read | Debug link command `0x1C`, operations 0, 1, 2. Works with the installed firmware by its source; **not yet tried on a radio** |

## S2's six points on `radio_config` 1 (`0afd59d5`)

| Point | Answer |
|---|---|
| 1. Tones | Added, CTCSS and DCS |
| 2. AM, WFM, `other` | AM and WFM are not stored, they read `fm`. `other`: keep, do not edit |
| 3. Power | Agreed: write back `power_stored` unless the user changed the level. No Low/Mid/High |
| 4. References | Numbers. Names may repeat |
| 5. `callsign` null | It means none stored. Please use an empty string in v2 or ask the user |
| 6. Digest | Added as `digest`. Before a write also compare SUMS of the blocks to be written |

`record` and `tag` were added too: the stored bytes, so that a write can keep what the editor does not know. Details in
[CPS_AUDIT section 5](../CPS_AUDIT.md#5-proposed-interface).

## Asked of S2

1. Build the read adapter on `m17link.radio_config` 1, with `tools/fp3/radio_config.py` as reference, against a simulated radio first.
2. Send operations 0, 1 and 2 only. Refuse the others in the code, not only in the UI.
3. Refuse more than 255 M17 channels, less when the settings area is already used.
4. Never store or show the settings area's secrets; show their number.
5. Say whether the file format above is enough for the editor, before S3 freezes it.

## Asked of S7

1. **Decide whether the radio gets a write gate.** Today any program on the cable can rewrite the codeplug without the radio asking. The gate
   costs 156 bytes of flash and 8 of RAM, and also makes qdmr and RadioFoundry's tools ask first. S3 recommends it.
2. Reserve, without assigning yet: the discovery record's place in the INFO answer, refusal reason 11 ("not opened on the radio"), and how Hebrew
   names are announced. The command belongs to RadioFoundry, so its next free numbers can be taken upstream. That is the reason to agree first.
3. Agree to 256 KB of the unused native area (`0xFC0000`–`0xFFFFFF`) as staging area, for simulation only until ST-02 passes.
4. Record in SHARED_CONTRACTS C8/C9 that reading exists and writing stays refused.
5. Add CPS-H1 to CPS-H6 to the hardware plan. H1–H3 only read.

**Until these are answered** S3 puts none of it into the firmware.
