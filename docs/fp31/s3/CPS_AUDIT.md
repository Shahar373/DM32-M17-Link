<!-- SPDX-License-Identifier: MIT -->
# CPS on the radio: what exists, what is proposed, what it costs

Session 3, for Sessions 2 and 7. Installed firmware: FP3 Full, `5ea1b0d`. Evidence: **SOURCE** read in the firmware, **HOST** the firmware's own
storage code run on a simulated flash ([test_cps.py](../../../tests/fp31_firmware/test_cps.py)), **BUILD** measured image, **SIMULATION** drawn by
the UI simulator. **HARDWARE: nothing. No radio was read, written or connected.**

## The result

1. **The installed FP3 can already be read.** It has a codeplug read command. ENABLING.md said there was none; that was wrong and is corrected.
   The first Studio reader needs **no new firmware and no new wire number**.
2. **The installed FP3 can also already be written, by any program on the cable, and the radio does not ask.** "Writing is refused" is today only
   a rule in our own programs. A gate on the radio is proposed below.
3. **Hebrew names are possible at 32 bytes of flash,** in a one-byte encoding that the installed FP3 also accepts. UTF-8 Hebrew is not.
4. **A write of several blocks can be left half done.** Each 4 KB block is old or new, the whole is not. The code that fixes this is in the image
   but has no staging area on this board. Giving it one costs no flash or RAM.
5. **All writes wait for ST-02.**

> **Since this audit (2026-12-25):** the gate exists as a prototype, [WRITE_GATE](WRITE_GATE.md), and costs more than estimated here. The staged
> mode has five gaps, [STAGING](STAGING.md); "whole or nothing" below is true for loss of power only. This audit counted two ways to write over the
> cable; there are six. `m17link.radio_config` **1 is frozen** as described in section 5: a field that changes meaning needs version 2.

## 1. Where the configuration is stored (SOURCE, HOST)

Everything is in the data flash; nothing in the calibration area below `0x700000` is part of it. "EE" is `0x700000 + n`, "FL" is `0x720000 + n`.

| What | Where | Size |
|---|---|---|
| Channels 1–128 | EE `0x3780`: 16-byte bitmap, then records | 56 bytes each |
| Channels 129–1024 | FL `0x7B1B0`, seven banks of the same shape | 7,184 bytes a bank |
| Zones, 68 | bitmap EE `0x8010`, records EE `0x8030` | 176 or 48 bytes, section 4 |
| Contacts, 1024 | FL `0x87620` | 24 bytes each |
| Receive lists, 76 | counts FL `0x8D620`, records FL `0x8D6A0` | 80 bytes each |
| Radio name, DMR ID | EE `0xE0`, `0xE8` | 8 and 4 bytes |
| **Keyed settings area** | EE `0xE000`, one 4 KB block, CRC-32 | 4,080 bytes of entries |

- **An M17 channel is two records**: a base record that says "DMR, receive only", and a tag in the settings area with CAN, destination and the
  transmit permission. The tag holds a check of the channel's name. Rename only the base record and the tag no longer counts: the channel stays
  receive only. Both must be written together.
- **At most 255 M17 channels.** A tag takes 16 bytes and the area holds 4,080, shared with other settings. S2 had no number for this.
- **The settings area also holds keys and secrets.** A reader must drop them. The reference reader only counts them.
- **The radio can hide everything.** When bad records exceed a quarter of the good ones, it treats the codeplug as foreign, shows none of it and
  refuses edits.

## 2. Names, and what blocks Hebrew (SOURCE, HOST)

A name is 16 bytes, padded with `0xFF`; all 16 may be used, there is no NUL.

| Possible blocker | Blocks UTF-8 Hebrew? | Blocks one-byte Hebrew (ISO 8859-8, `E0`–`FA`)? |
|---|---|---|
| Storage encoding | no, bytes are kept as they are | no |
| **Validation** | **yes.** 16 of 27 letters have a second byte `90`–`9F`, which the check refuses; then the hiding rule applies | no, every letter passes |
| **Record size** | **yes in practice.** 8 letters fit | no, 16 letters fit |
| Font | no, the Hebrew image has the letters | no, the same letters |
| Drawing | no | **yes today**: drawn as accented Latin letters. 32 bytes of code fix it |
| **Legacy compatibility** | **yes.** An older or other firmware hides the codeplug | no. It shows accented Latin letters and hides nothing |

Three-byte UTF-8 passes the check and is stored, but these images have no glyphs for it. **S2 should offer printable ASCII only.**

## 3. The five power levels (SOURCE, HOST)

One byte per channel, on a ten-step scale. The radio writes the middle column and reads the right one.

| `power_level` (proposed, 0–4) | Label VHF / UHF | Byte written | Bytes read as this level |
|---|---|---|---|
| none | the radio's own default, 1 W | 0 | 0 |
| 0 | 500mW | 1 | 1, 2 |
| 1 | 1W | 3 | 3, 4 |
| 2 | 2.5W | 6 | 5, 6 |
| 3 | 5W | 8 | 7, 8 |
| 4 | 9W / 8W | 10 | 9, 10 **and every byte from 11 to 255** |

- **A damaged or unknown byte means full power.** A writer must allow only 0, 1, 3, 6, 8 and 10.
- The watts are RadioFoundry's labels. The real output depends on each radio's calibration and was not measured here.
- The table is the board's and is the same in all our profiles.
- Low / Mid / High has no counterpart in the radio. S2's decision not to map it is right. S2's `ext.power_level` counts from 1, so
  `ext.power_level = power_level + 1`.

## 4. Zone layouts (SOURCE, HOST)

One byte, EE `0x806F`, decides for the whole table: `00`–`04` means 80 channels a zone (176-byte records); anything else means the older 16
(48-byte records). A new table starts with 80. An old one stays old, and the radio refuses a 17th channel. Changing the layout means rewriting
every zone in one go, so it belongs behind the staged write of section 7. A host finds the layout by reading that byte: no new command is needed.

## 5. Proposed interface

### Stage R: read only, with the firmware that is installed

Debug link command `0x1C` CODEPLUG, specified in RadioFoundry's `docs/spec/cps-fast.md`. **Only operations 0, 1 and 2 may be sent.**

| Op | Request | Answer |
|---|---|---|
| 0 INFO | – | version, block size, staging and writable flags, limits |
| 1 SUMS | first block, count ≤ 16 | a CRC-32 for each 4 KB block |
| 2 READ | block, offset | the block, LZ4 compressed, ≤ 1,000 bytes an answer |

- **It lives beside KISS.** The frame starts `A5 5A` and has its own CRC. A debug frame between KISS frames does not end the KISS session; the
  upstream test for that passes on our tree (HOST).
- **Consistency:** SUMS, then READ, then SUMS again. A difference means "changed while reading": discard and tell the user.
- **It detects the ST-02 fault instead of showing wrong data.** READ passes through the buffer ST-02 asks about, SUMS does not. If the modem
  damaged the buffer, the two disagree.
- **Cost:** 32 blocks. A full radio (1,024 channels, 68 zones, 1,024 contacts) takes 78 requests and 59,880 bytes, about **5.2 s** on the wire at
  115,200 baud, plus the radio's own time (not measured). An unchanged radio needs only the sums.
- **Nothing is written:** the simulated flash counts zero operations during a full read.
- **Not while transmitting.** The serial line shares its pin with PTT, so the reader needs the port lease and a disarmed, idle radio.

Reference: [`tools/fp3/radio_config.py`](../../../tools/fp3/radio_config.py). It cannot build a write request and opens no port. Its result is the
proposed file format **`m17link.radio_config` 1**: `shown_by_radio`, `records`, `zone_channels_max`, `settings_area` (state, bytes used, number of
secrets), `callsign`, `radio_name`, `dmr_id`, `channels`, `zones`, `contacts`, `rx_lists`. Each name comes with its raw bytes (`name_raw`).

Added after S2's review (`0afd59d5`); still version 1, because no reader existed yet:

- **Tones:** `rx_tone`, `tx_tone`: `null`, `"123.0"` for CTCSS, `"D023N"` / `"D023I"` for DCS. Checked against the firmware's decoder.
- **Lossless:** `record` is the channel's 56 stored bytes, `tag` the M17 tag. A future write changes only the edited fields in them and keeps the
  rest, among them fields this format does not name.
- **`mode`:** `fm`, `dmr`, `m17` or `other`. AM and broadcast FM are **not stored**: such a channel reads `fm`, and the radio chooses the receiver by
  frequency. `other` is a tagged channel of a kind these images do not run (`kind`: 1 DMR Tier III, 2 and 3 P25, 4 NXDN, 5 DMR AES). Keep it, do not
  offer it for editing.
- **A damaged tag** (S8-16) is read as the radio reads it: a tag that announces a fallback channel (flag bit 2) but is shorter than 9 bytes is no tag.
  The stored channel record then counts, with its own mode and receive-only bit. The reference had this wrong until 2026-12-26.
- **`digest`:** SHA-256 over channels, zones, contacts, lists, callsign, radio name and DMR ID. The live VFO and other settings do not change it.
- **References are numbers.** The radio accepts equal names in channels, zones and contacts.
- **`callsign` is `null`** when no M17 callsign is stored. That is a state of its own; the host must ask, not invent one.

S2's adapter steps: **1–6 are possible with the installed firmware**, 8 also. 7 and 9 are not offered.

### Stage D: discovery, new firmware (PROPOSED; no number is assigned)

Bytes appended to the INFO answer, which older hosts ignore: record version, whether the codeplug is shown or hidden, change counter, good and bad
record counts, channels per zone, number of power levels, supported name encodings, settings area use. **Convenience only**: stage R finds all but
the change counter and the encodings itself. **Hebrew support has to be announced this way** (or by a GET_INFO bit), because a host cannot see it.

### Stage W: writes, simulated only

| Part | Proposal |
|---|---|
| Gate on the radio | A write session is refused unless the user opened a window with the radio's own keys. It lives in RAM, closes after 5 minutes or a restart, and covers both existing write protocols. Reading is not affected |
| Whole or nothing | The existing staged mode, with 256 KB of the unused 1 MB "native" area as its staging area: 63 blocks, all applied or none |
| Before | a complete stage R backup, read back and stored by the host. **Not enough to go back** as it is today: it has no secrets (section 7) |
| After | SUMS and a full read; a difference is `failed`, silence is `unknown`, never `done` |
| Limits | only blocks of section 1; power bytes only from the table; base record and tag in the same session |

**A gate has a price for the owner:** qdmr and RadioFoundry's own tools would also need the window opened first. That is a product decision.

## 6. Hebrew names: recommendation

1. **Now:** S2's alias on the computer, as built. Device names stay ASCII.
2. **Next firmware:** the one-byte Hebrew format, for channels, zones and contacts together. The prototype drew these names:

![SIMULATION, prototype: Hebrew channel names on the Home screen and in the status list](screens/cps_hebrew_name_prototype.png)

- **Ambiguity:** the same bytes are accented Latin letters elsewhere (`E9` is é or י). In the Hebrew-only image they would always be Hebrew.
  A host must therefore show such a name by the radio's announced encoding, and as raw bytes when none is announced.
- An alias table on the radio was considered and is **not recommended**: a second copy of every name, more storage and another thing to keep
  consistent, for nothing the one-byte format does not give.
- The radio's own name editor would still type Latin letters only. A Hebrew keyboard there was not measured.

## 7. Interrupted writes, rollback, ST-02 (HOST, simulated flash)

| Case | Result |
|---|---|
| Power cut during one block | the old or the new block, never a torn one; finished at the next start |
| Power cut during several blocks, direct mode (**all the board has today**) | **a mixture**: some blocks new, some old. Seen in the test at every stage |
| An M17 channel renamed in one half | receive only: it does not transmit by mistake, and does not work |
| The same blocks sent again | completes the change; repeating is harmless |
| Staged mode with the proposed area | power lost at any of 36,954 points: always all old or all new. Other faults: [STAGING](STAGING.md) |
| Staged mode today | refused, "no staging area" |
| The host goes silent | the session ends after 10 s. Until then no setting can be saved on the radio |

- **There is no rollback on the radio in either mode.** Going back means writing the host's backup, which is another write. Without a backup
  nothing can be restored.
- **Today's backup is not a way back** (S8-14). The host leaves the traffic keys and the programming password out of it, so writing it as it is would erase
  them on the radio. A writer must first take the secrets from the radio itself, at the time of the write, and must refuse a backup that is marked as
  redacted. None of this exists.
- **ST-02** ([state](../ST02_CURRENT_STATE.md)): every write, also a staged one, uses the shared buffer in the modem's memory. With this radio's
  codec nobody has measured whether the modem writes there. Software compares each block after writing and reports an error, but cannot
  prevent the damage. **No write, staged or not, before ST-02 passes on both radios.** Reading does not depend on it.

## 8. Resource budget (BUILD, dedicated image, clean baseline 688,536 / 170,696)

| Item | Flash | RAM | Smallest stack margin affected |
|---|---:|---:|---|
| Stage R, reading | **0** | **0** | none |
| Hebrew names, drawing | +32 | 0 | none |
| Discovery record | +124 | 0 | host 1,256 → 1,252 |
| Gate for both write protocols | +156 | +8 | none further |
| Staging area | 0 | 0 | none; 256 KB of the data flash |
| **All of it** | **≈ +312** | **+8** | UI 1,148 and input 392 unchanged |
| *For comparison: removing the fast protocol* | *−4,204* | *−224* | *also removes reading* |
| *Removing both CPS protocols* | *−7,748* | *−288* | |

The first four rows were measured on prototypes in a scratch tree and removed again; the sum is added up, not built. A menu entry that opens the
gate is not included (estimate, not measured: under 500 bytes). **None of this is in the firmware on this branch.** In `m17link-fp3-full` the
parts would fit the flash but that image has no UI stack to spare, so the proposal is for the dedicated and engineering images.

## 9. Needed on hardware, in this order

| | Test | Writes? |
|---|---|---|
| CPS-H1 | INFO and SUMS on one radio; the KISS session still works afterwards | no |
| CPS-H2 | a full read of both radios; compare with what their screens show; measure the time | no |
| CPS-H3 | READ against SUMS after voice and data traffic: is the buffer intact | no |
| CPS-H4 | ST-02 as planned | RAM only |
| CPS-H5 | only after H1–H4 and the owner's approval: one changed channel on one radio, with backup and read back | yes |
| CPS-H6 | power removed during a staged write | yes |

No step here was run. The operator starts each one.
