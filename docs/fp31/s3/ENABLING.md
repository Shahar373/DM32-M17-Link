<!-- SPDX-License-Identifier: MIT -->
# S3 enabling package for S1, S2 and S4

**Use commit `6ddb12e0b774596c2c88b85584265b12bcb61ee4`.** The first one, `3fb91aaa`, does not compile inside the firmware (two names
collided); the formats are the same. The role of section 2 is implemented since overlay 3300: [ROLE.md](ROLE.md).

Contract version `fp31-contracts 1`. The enabling commit changes **no firmware behaviour**: it assigns numbers and formats, adds
parsers to the SDK and records measurements. The installed FP3 radios have none of the new bits.

| For | What |
|---|---|
| S1, S4 | sections 1–3: bits, operations, formats; `m17link.kiss` constants and parsers |
| S2 | section 4 and [cps_limits.json](data/cps_limits.json) |
| all | [the baseline's resource report](data/resources-fp3-full-5ea1b0d.md) ([JSON](data/resources-fp3-full-5ea1b0d.json)) |

## 1. Assignments

| Bit | Name | Set when |
|---|---|---|
| 20 | IDENT | the image has the operation **and** the radio read an identity at start-up |
| 21 | ROLE_AUTO | the image has the automatic role |
| 22 | LINK_REPORT | never yet. Reserved |
| 7, 23 | – | unused |

| Operation | Name | Bit | Arguments → answer |
|---|---|---|---|
| 0x0B | ROLE_GET | 21 | – → role record |
| 0x0C | HOST_ATTACH | 21 | attach request (16) → result (1), role record |
| 0x0D | HOST_DETACH | 21 | nonce u32 → role record |
| 0x0E | IDENT | 20 | – → identity record |
| 0x0F | LINK_REPORT | 22 | reserved, no format |

New transmit refusal reason **13**: the operator pressed PTT since the host attached.

**FP3 compatibility.** An FP3 radio answers these operations with "unknown operation". A host reads GET_INFO first and uses
one only with its bit. A host that knows none of this works with a new image as it does with FP3: it can still declare its
role in GET_INFO, and the operator can still choose Gateway by hand. No existing field, length or number changes.

All numbers are big endian. A reader accepts a longer record of version 1.

## 2. Automatic role

### Attach request (16 bytes)

| Offset | Field |
|---|---|
| 0 | version, 1 |
| 1 | host role, 1 = gateway |
| 2 | callsign of the radio the host is configured for, 6-byte M17 address |
| 8 | host capabilities, u32 |
| 12 | nonce, u32, not 0, new for every attach |

Host capabilities: 1 answers receipts itself; 2 a stop or a local PTT ends its transmission **and its queue**; 4 sends
nothing interrupted again without a person asking; 8 uses HDRAW (information). 1, 2 and 4 are required. They are promises:
the radio cannot check them, and enforces its own side in any case.

Results: 0 ok, 1 version, 2 role, 3 the radio has no callsign or no M17 channel, 4 callsign differs, 5 capabilities missing,
6 stale nonce (the last one it saw), 7 the gateway role was not declared in GET_INFO, 8 PTT is pressed now.

### Role record v1 (20 bytes)

| Offset | Field |
|---|---|
| 0 | version, 1 |
| 1 | policy: 0 automatic, 1 standalone, 2 gateway, 3 PC / terminal |
| 2 | effective role, as GET_DEVICE: 0 handheld, 1 gateway, 2 terminal |
| 3 | source: 0 default, 1 radio key, 2 stored setting, 3 automatic |
| 4 | evidence bits: 1 session, 2 role declared, 4 attached, 8 callsign, 16 capabilities, 32 heard in the last 12 s |
| 5 | first thing missing: 0 nothing, 1 manual choice, 2 session, 3 role, 4 attach, 5 callsign, 6 capabilities, 7 silence, 8 local PTT, 9 radio busy |
| 6 | flags: 1 attached, 2 PTT hold, 4 change waits for the radio to be idle |
| 7 | PTT priority: 0 local. No other value is defined |
| 8 | result of the latest attach, 0xFF none |
| 9 | 0 |
| 10 | time since the host proved itself, u16 in 0.1 s, 0xFFFF unknown |
| 12 | nonce of the attach in force, 0 none |
| 16 | local PTT events, u16 |
| 18 | automatic Gateway role lost, u16 |

### Rules

- **No cable detection.** Gateway needs all six kinds of evidence at once.
- **Attaching never permits a transmission.** TX_ARM_REQUEST and the operator's key on the radio stay as they are.
- Taking the role waits for an idle radio. Losing it does not wait, and drops the permission and what the host queued.
- A manual choice on the radio's keys always wins. A host cannot change the policy.
- After a local PTT host transmissions are refused with 13. The host checks status and attaches again **with a new nonce**. It
  starts only new work: what was interrupted stays interrupted until a person sends it again.
- Program start, restart or silence voids the attach. Attach again.

Host sequence: TX_DISARM, GET_INFO(role gateway), check bit 21 and the callsign, HOST_ATTACH, then ROLE_GET or GET_STATUS at
least every few seconds. HOST_DETACH before closing.

## 3. Unit identity

**Result: feasible, not verified on these two radios.** The firmware already reads the unique ID of the 16 MB data flash
(command 0x4B) once at start-up, `platform/hrc7000/flash_spi0.c` and `system.c`. It uses it as "chip ID" in the debug link's
INFO_CHIP, also in the installed FP3. The processor itself has no readable ID that the project knows.

| Question | Answer |
|---|---|
| What it identifies | the flash chip on the board. A repair that swaps the chip changes it |
| Is it unique | by the maker's data sheet. Nobody has compared the two radios. Radio A has a Puya chip, radio B a Winbond one |
| Known weak spot | a part with a 64-bit ID sends only 8 bytes; what follows is undefined. The driver reads 16. **Whether B's value is stable from start to start must be checked on the radio** |
| When it was not read | the bit stays clear. No identity is made up |

Identity record v1 (13 bytes): version 1; source 1 = data flash; 8 bytes of ID; 3 bytes JEDEC ID. The 8 bytes are the start of
SHA-256 over `"M17L-UNIT-1"` and the chip ID as the firmware keeps it (three little-endian 32-bit words), so the raw ID does not travel.

For S1 and S4: this may confirm a binding that was verified through the boot loader. It does not replace the
fingerprint of contract C1, and must not permit a write by itself until the hardware check is done.

## 4. CPS limits for S2

The table is [cps_limits.json](data/cps_limits.json). These results change plans:

1. **No scan lists.** The firmware scans zones; a channel can be left out. A scan list has no place in the radio.
2. **No Hebrew in stored names.** Half the letters fail the radio's name check. Enough of them and the radio treats the
   whole codeplug as another firmware's and hides it. Refuse Hebrew names before a write; keep an alias on the computer.
3. **An M17 channel is two records.** The base record says "DMR, receive only"; the M17 part is a tag in the settings area.
   Writing only the base records loses the M17 channels.

4. **At most 255 M17 channels**, because the tags share a 4 KB area.

**Correction.** An earlier version of this page said the firmware had no codeplug protocol. The installed FP3 has one that reads, and it also writes
without asking on the radio. [CPS_AUDIT.md](CPS_AUDIT.md) has the interface, the measurements and the proposal; a one-byte Hebrew name format is
part of it. Writing a radio stays refused by our programs, as contract C8 says.

## 5. Tools

`tools/fwmatrix/resource_report.py` makes the resource reports and checks the 85 % line (`--budget`), which nothing did before.
