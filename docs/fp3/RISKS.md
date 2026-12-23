<!-- SPDX-License-Identifier: MIT -->
# FP3 HD laboratory: known issues and risks

**H** high, **M** medium, **L** low. "Closes with" names the step in [HARDWARE_PLAN.md](HARDWARE_PLAN.md) or the person who decides.

## Known issues

| # | Issue | Effect | What to do |
|---|---|---|---|
| K1 | With the modem fix, standard M17 voice loses some frames, and gets some wrong, from about 1000 Hz off frequency | at −1000 Hz 15 frames of 25,000 missing instead of 6, 5 wrong instead of 1; at −1200 Hz 79 instead of 30, 51 instead of 3. Nothing up to ±800 Hz ([study](MODEM_OFFSET_1000HZ.md)) | keep the fix: without it whole packets are lost. Calibrate the reference oscillator; measure in B5. Candidate for a separate change: accept syncs up to 2.5 levels off while locked |
| K2 | Near the threshold the radio's chain loses more HD DATA frames than the HD DATA study's receiver model, most at rates 1 and 2 ([numbers](data/hd_data_firmware.json)) | the model knew where frames start; the radio must find them. Rates 1 and 2 gain little range over rate 3 | use the firmware's numbers, not the model's, for range. A slow rate needs a stronger header or better tracking |
| K3 | A receiver that never answers takes objects of one block only: 2,992 B, about 5 s of IMBE | longer files and voice messages stay unfinished | needs answers, so a transmitter |
| K4 | The sender never learns that an object arrived | UNKNOWN although it was delivered | as K3 |
| K5 | The mode is not kept over a restart | the operator selects it again | on purpose, for research |
| K6 | Noise that looks like a header's sync word opens a raw reception with nothing readable in it | a few short messages on the serial line | the computer drops them; counted |
| K7 | The SDR receiver does not correct the frequency by itself | both sides together may be off by about 600 Hz, 1.4 ppm at 433 MHz | calibrate, `--offset` |
| K8 | For about 60 ms after an HD call ends, chance matches in the noise make the framer search its 192-symbol buffer again, up to 20 times in 20 ms. It is RadioFoundry's mechanism, busier with HD's extra sync words | the most expensive moment of all: 19 to 25 ms of work in one 20 ms step, **estimated**. The receive ring holds 64 ms, so one such moment fits, a longer one would not | measure in A4 and C1. If it is too much: fewer repeated searches, in the framer |
| K10 | Full image: 1,804 B of flash and 2,457 B of RAM are left under the limits | no room for another feature, and little for repairs | save first |
| K11 | Full image: telemetry over HD DATA from a station that is not the chosen one is confirmed to the sender, and then not shown | the sender sees "delivered" | documented; choose the station |
| K12 | An M17 message that waits for its receipt is sent up to three times by itself | the owner's decision ([policy](../protocol/RELIABLE_MESSAGING.md#11-the-owners-repeat-policy-2026-12-23-m17link-fp3-full-only)). The RC1 stability campaign counts it as "sent without a key" when a random script makes such a message | none |
| K13 | FP2.1 has the review's findings FW-01, FW-02, FW-03, FW-07 and UI-01 too, and FW-04, FW-09 and ST-01 to ST-03 are in code that it shares (not tried there one by one). They are repaired in the full image only | FP2.1: a packet can leave after Abort; a new program inherits the permission for up to 30 s; a settings write that fails can cost a flash sector if another write follows | the owner decides about FP2.1 |
| K14 | A program that starts within 4 s of the last one's end, with exactly the next request number (1 in 256), or up to 8 ahead of it and then the next, cannot be told from the last one | it has the permission until it goes quiet | send TX_DISARM when the port is opened ([contract](HOST_CONTRACT.md#permission-to-transmit)) |
| K15 | Nothing a computer sends is taken without a status request in the 0.8 s before it. Programs that write packets straight to the port have to be changed | refused, reason "status not asked"; no transmission | the SDK's messenger does it already |
| K16 | A flash sector that is worn out (three attempts to write it fail while the journal beside it can be written) loses its contents; the write that met it was reported as failed | that sector's channels or settings; everything else can still be saved. Before the repair of ST-01 one failure was enough | restore from the backup; replace the radio's flash if it repeats |
| K17 | The receive-only image `m17link-fp3-hd-lab` does not have the storage repairs of ST-01 and ST-02 (they are compiled with the transmit code only), as no older profile has them | with it, a failed flash erase followed by another write can lose channels, and a changed sector buffer is written and reported good. Calibration is not affected | on either image: no setting or CPS write before [step 1.5](TWO_RADIO_PLAN.md#step-15-is-the-modem-sram-left-alone) passed; a code change would need a new acceptance (finding FW-11 of the review) |
| K18 | A radio with data of another program where M17Link keeps its settings or codeplug runs without saving them: the guard works as designed. The owner reports (2026-12-23, offline dumps of both radios, relayed by the review and not seen by it) that `0x700000` and `0x711000`-`0x71BFFF` are erased on both, so the **settings ring and journal** (`0x711000`-`0x71AFFF`) should not trigger it. The **codeplug areas and kept preferences** (`0x703000`-`0x705000`, `0x708000`-`0x70A000`, `0x70E000`, `0x79B000`-`0x7A7000`, `0x7AD000`) were not checked when this was written; **later the same day the owner reported that both original dumps pass the whole start-up check** (settings usable, codeplug not foreign, preferences empty), relayed by the review and not seen by it | a foreign codeplug: channels and preferences not kept. `storage claim` does not cure that, it covers ring and journal only. Nothing about start-up or persistence is verified on hardware | run `review/fp3/tools/q128_startup_check.py` (offline, read only; on the review branch) on both dumps; on the radio, change a setting and a channel, switch off and on, and see both again. Any claim or new codeplug writes the flash and needs the owner's approval after backups |
| K19 | TX inhibit is a stored setting and is **off** until one is saved: at the first start, and at every start if the settings region is foreign (K18) | a radio believed inhibited can key | set and check TX inhibit on the radio after the first start and again after a restart; until it has survived one, use the dummy load |
| K20 | A codeplug area that holds another program's data but no channel records counts as blank: the first channel edit clears the channel, zone and list tables without asking (reported by the kit session; the foreign test in `codeplug.c` needs a failing record) | what was in those tables is lost, only the backup has it | backups first; run the storage check (`FP3 storage --radio X`) before editing channels |

## Risks

| # | Risk | | Closes with |
|---|---|---|---|
| R1 | The DM-32's receive path does not give usable soft values for HD (filter, discriminator, pulse shape). Everything here rests on a model of that path | **H** | C1, C2 |
| R2 | IMBE licence and patents | **H** | legal review. Until then no image or built library is given away, and no new recordings are added |
| R3 | IMBE or the HD frame decoder is too slow on the radio. All times are estimates | M | A3, A4 |
| R4 | The codec or the modem writes into the modem SRAM where ordinary buffers now lie, among them the buffer of every settings and codeplug write (ST-02). RadioFoundry tried this area with codec 047 only; these radios have 049 | M | [step 1.5](TWO_RADIO_PLAN.md#step-15-is-the-modem-sram-left-alone). In software every sector is now compared with what was meant, byte by byte: a change is refused or shown as an error, never stored as good. `CONFIG_M17LINK_COLD_RAM=n` moves our nine buffers out for 5,056 B of RAM, which this image does not have |
| R5 | A real task uses more stack than the static analysis says | M | A5 |
| R6 | The serial line at 115,200 baud loses raw frames under load. HD DATA needs about 41 % of it | M | C6 |
| R7 | The transmitter lock has a hole that the image check does not know | M (a transmission nobody wants) | A2, with a dummy load and the RSP1B watching. The lock is a research aid and not a substitute for the dummy load |
| R8 | HD frames have a sync word that another M17 receiver could mistake | L | C7. In simulation none of the M17 receivers here did |
| R9 | HD is not M17, and nobody else can receive it | M | the owner and the M17 community decide whether it should exist |
| R10 | KISS port 3 and capability bit 16 are used, but nobody has allocated them | L | the owner and RadioFoundry |
| R11 | RadioFoundry moves on and the overlays no longer apply | M | the pin in `firmware/upstream.lock`; CI applies all overlays on every run |
| R12 | HD DATA has no protection against a forged sender or a replay, as with M17 text | M | said in the documents; nothing may act on a received object |
| R13 | Full image: the encoder is late on the real radio while the engine asks for frames | M | [two radios](TWO_RADIO_PLAN.md) 1.2, 3.2. A late frame becomes silence |
| R14 | Full image: the real modulator distorts HD's frames, or the emission is wider than M17's | **H** | 3.1 |
| R15 | Full image: an unwanted transmission. The rules are tested in simulation only | M, with a high cost | stage 1, dummy load, RSP1B |
| R16 | Full image: the time from receiving to answering is a guess of the simulation | M | 4.2 |
| R17 | Full image: the DM-32's serial data line is also its PTT line. Writing in both directions at once latched it on a similar radio until power was removed | **H** for HD LIVE over the cable | the rule "one direction at a time" in the [contract](HD_VOICE_SERIAL.md); [two radios](TWO_RADIO_PLAN.md) 5.6 to 5.8 |
| R18 | Full image: while a computer transmits, the radio does not see its operator's PTT. A held PTT only interrupts the computer's data, and the call ends about 0.7 s later | M | 5.7. TX inhibit works at once |
