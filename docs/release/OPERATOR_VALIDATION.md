# Operator validation (Alpha 0.2, this DM-32UV)

The procedure for the hardware gates of [READINESS_MATRIX.md](READINESS_MATRIX.md), written for **this** radio: the
DM-32UV with original firmware **DM32.NRF.01.049**, RF section **Revision A**, program flash `C8 40 14`, data flash
`85 20 18` (Puya), CH340 cable (COM4 last time). The licensed operator does every step in person. **No step here
transmits.**

> **Correction to Alpha 0.1.** The Alpha 0.1 kit assumed a radio on stock firmware, the generic
> `DM32.01.01.049.bin`, `dm32_migrate.py` and the Baofeng bootloader (PTT + SK1). All four are wrong for this radio:
> it was already moved off stock by DM32-Trunking, its file is `DM32_NRF_049_20251017.bin`, and the bootloader route
> erases the codec slot and has no read-back. Do not use the Alpha 0.1 install or recovery commands.

## 0. What is already done (do not repeat)

These were done and verified by the owner during DM32-Trunking (sources in
[DM32_TRUNKING_KNOWLEDGE_TRANSFER.md](../hardware/DM32_TRUNKING_KNOWLEDGE_TRANSFER.md)). They are reused, not redone.

| Done | Where it is | M17Link only re-checks |
|---|---|---|
| Two full reads of program flash (1 MB) and data flash (16 MB), identical | `C:\dm32\backup\read1`, `read2`, `SHA256SUMS.txt` | the files, offline, with the preflight |
| Factory calibration page found and extracted (one page, 0x0B3000) | `C:\dm32\backup\cal_page.bin` | the same, offline |
| Stock file checked: `DM32_NRF_049_20251017.bin`, SHA-256 `aff6b4dc09dcce45847173defba26e94157cc628af86826e21e5af227bdc52dd` | `C:\dm32\stock\` | the hash, offline |
| Boot-ROM route on COM4 with `--slow-cable`, stub v7 | DM32-Trunking install kit | nothing until HW2 |
| RF section Revision A; Puya flash accepted (`flash 852018`, `cal factory`) | DM32-Trunking research/18 | the same lines at first M17Link boot (HW3) |
| RadioFoundry RX-only images installed; FM RX and DMR RX worked | DM32-Trunking research/18, 23 | **not evidence for M17Link** |

**What is not known:** which firmware is on the radio now. DM32-Trunking installed several images after its first one,
and its records do not settle which is the last. HW0 finds out, read-only.

## Rules

- Steps marked **[APPROVAL]** start only after the operator writes in the session log: "I approve <step> on
  <radio serial>, <date, time>". No automation, CI job or AI agent does them. The preflight never does them.
- Stop at the first unexpected result. Write down what was seen. Do not go on.
- Record only what was observed. Host, simulator and earlier DM32-Trunking results never pass an M17Link gate.
- Receive only. PTT is pressed only in HW4, to see the refusal, with the SDR watching.
- Never write the data flash. Never use the Baofeng bootloader (PTT + SK1) for M17Link. Never use `--boot reset`,
  `--force`, `--attach` or `--write-q128`.
- Two failed boot-ROM attempts in a row: stop and use another cable (FTDI FT232R).

## Folders on the lab PC

| Folder | Holds |
|---|---|
| `C:\dm32\backup` | the existing backups (read only from now on) |
| `C:\dm32\stock\DM32_NRF_049_20251017.bin` | the stock file (private) |
| `C:\dm32\DM32-Trunking` | DM32-Trunking checkout (its `tools\dm32-stubtool.py` front end and restore kit) |
| `C:\dm32\RadioFoundry` | RadioFoundry at `a8941a69` (the stubtool DM32-Trunking validated on this radio) |
| `C:\dm32\RadioFoundry-m17` | RadioFoundry at `56417e3e` (PR 1593 head): `hrc7000_codec.py` and `rfoundry_debug.py` for this image |
| `C:\m17link\M17Link-alpha-0.2` | the unpacked release |
| `C:\dm32\m17link` | files made in this procedure (merged image, read-back, logs); private |

Get `RadioFoundry-m17` once:

```bash
git clone https://github.com/RadioFoundry/RadioFoundry C:\dm32\RadioFoundry-m17
```

```bash
git -C C:\dm32\RadioFoundry-m17 fetch origin pull/1593/head
```

```bash
git -C C:\dm32\RadioFoundry-m17 checkout 56417e3ea1660122d5911e94bd4f761efbc46b74
```

## G0 — Windows, no radio

[WINDOWS_VALIDATION.md](WINDOWS_VALIDATION.md), all eight steps PASS. Then the offline preflight:

```bash
C:\m17link\M17Link-alpha-0.2\tools\preflight.bat
```

Expected: `RESULT: GO`. It checks the release hashes, the image's RX-only proofs, the backups (sizes, the two reads
identical, `SHA256SUMS.txt`, the NRF-049 codec window, the calibration page at 0x0B3000 and `cal_page.bin`), the stock
file and the recovery documents. The line "the firmware now on the radio is not confirmed" is a warning until HW0.
Any NO-GO: stop and fix what it names.

## HW0 — what is on the radio now (read only)

| Step | Action | Record |
|---|---|---|
| 0.1 | Power the radio on normally (no key held). Read the start screen and the version in the radio's own menu | stock (Baofeng screen) or RadioFoundry (version and `git=` text) |
| 0.2 | If it is RadioFoundry: cable in, then `tools\preflight.bat --read-only-id --approve-read-only-id --port COM4 --rfoundry-debug C:\dm32\RadioFoundry-m17\tools\rfoundry_debug.py`. Type `READ ONLY` when asked | `version` line (revision, `off=` list), `diag` lines `flash`, `cal`, `rf` |

The read-only stage sends only `ping`, `version` and `diag`. A radio on stock firmware does not answer, which is fine.

Acceptance: you know which of these it is: (a) stock NRF-049; (b) a DM32-Trunking RadioFoundry image; (c) something
else. For (c), stop.

## HW1 — backups (already done: verify only)

Acceptance: the G0 preflight shows PASS for every `backup` and `calibration` line. **No new read of the radio.**
Optional and recommended: a third copy of `C:\dm32\backup` on another medium, checked with DM32-Trunking's
`Test-Dm32BackupCopy.ps1 -Path <copy>`.

## HW2 — **[APPROVAL]** install `daily-rx-only-novoice`

Why this image: it cannot key (`tx()` is a 4-byte stub; the host cannot write registers, memory or pins; no RAM-stub
entry; all checked in the binary by the preflight), it links no c2fx, it carries no codec bytes, and it keeps FM, DMR,
M17 RX, airband AM RX, broadcast FM RX, GPS, PPP, the DMR IP gateway, HTTP, Web Control, SNMP, TFTP, mDNS, CPS and the
Debug Link. M17 voice is decoded by the PC, not by the radio.

| Step | Action | Expected |
|---|---|---|
| 2.1 | Merge the DMR codec from **your** stock file (on the PC, no radio): `py C:\dm32\RadioFoundry-m17\tools\hrc7000_codec.py --board dm32 --stock C:\dm32\stock\DM32_NRF_049_20251017.bin --image C:\m17link\M17Link-alpha-0.2\firmware\daily-rx-only-novoice\rfoundry_dm32.bin -o C:\dm32\m17link\m17link_novoice_codec.bin` | it names the "DM32.01.01.049 NRF build" and writes the file |
| 2.2 | Check it: `tools\preflight.bat --merged C:\dm32\m17link\m17link_novoice_codec.bin` | `RESULT: GO`; the two `codec` lines PASS (code and tables are the NRF-049 ones) |
| 2.3 | Radio **off**, battery charged, cable in, nobody presses PTT | — |
| 2.4 | **[APPROVAL]** `py C:\dm32\DM32-Trunking\tools\dm32-stubtool.py --upstream C:\dm32\RadioFoundry COM4 --board dm32 --slow-cable --baud off --write-app C:\dm32\m17link\m17link_novoice_codec.bin`, then switch the radio on when it asks | "Written and verified by CRC". Exit 2 = nothing written (read the reason, stop). Exit 3 = interrupted: radio off, run the **same** command again |
| 2.5 | Switch the radio **off with the knob** | — |
| 2.6 | Read the program flash back (read only): `py C:\dm32\RadioFoundry\stub\stubtool.py COM4 --board dm32 --slow-cable --progmem C:\dm32\m17link\progmem_after.bin`, switch on when asked, off after | 1,048,576-byte file |
| 2.7 | `tools\preflight.bat --merged C:\dm32\m17link\m17link_novoice_codec.bin --readback C:\dm32\m17link\progmem_after.bin` | `readback` lines PASS: bootloader unchanged from the backup, program flash from 0xC000 equals the merged image |

The front end is DM32-Trunking's `dm32-stubtool.py` because plain upstream `stubtool` refuses the first write over
stock firmware (research/17). Over an installed RadioFoundry image the front end behaves like upstream. The stubtool
is the `a8941a69` one that wrote this radio before; its write path is the one DM32-Trunking verified (107/107 and
131/131 sectors, whole-flash compare identical).

If 2.4 or 2.7 fails: do not power-cycle repeatedly; go to [RECOVERY.md](../hardware/RECOVERY.md).

## HW3 — first boot

| Step | Action | Acceptance |
|---|---|---|
| 3.1 | Switch on. Home screen within about 5 s, no reset loop | as stated |
| 3.2 | `py C:\dm32\RadioFoundry-m17\tools\rfoundry_debug.py --port COM4 version` | revision `56417e3e`, `off=` list contains `M17_VOICE` and `M17_STATIC_CODEC`, `codec=dm32-049` (or the codec shown) |
| 3.3 | `rfoundry_debug.py --port COM4 diag` | `flash 852018`, `cal factory`, `rf A`, `uo 0`. **Stop if any differs**: the radio must not stay on this image |
| 3.4 | `rfoundry_debug.py --port COM4 view --section m17link` | `m17link.built=1`, `m17link.rx_only=1` |
| 3.5 | `rfoundry_debug.py --port COM4 watchdog show` and `crash show` after 30 minutes on | no reset, no crash record; note the watchdog's longest gap and the heap and stack lines of `diag` |

## HW4 — no emission (RX-only)

RSP1B on the channel, waterfall visible. PTT on an FM, a DMR, an M17, an airband and a broadcast-FM channel.
Acceptance: each refused on the screen; the SDR shows **no carrier**. Tools > M17 host link shows "Host TX: never
(RX-only build)". DM32-Trunking's `RF_MONITOR_PLAN.md` (positive control first, ≥40 dB pad) is the method.

## HW5 — conventional RX on M17Link

| Step | Signal | Acceptance |
|---|---|---|
| 5.1 | Own FM, with and without CTCSS/DCS | squelch opens only with the right tone or code |
| 5.2 | Own DMR Tier II repeater or hotspot, both timeslots | talkgroup and caller shown, **audio clean** (the merged codec) |
| 5.3 | Airband AM (local ATIS or tower) | audio; channel shown as receive-only |
| 5.4 | Broadcast FM | audio and station |
| 5.5 | GPS outdoors | fix and position |
| 5.6 | Scan and dual watch with 5.1/5.2 | stops on activity, resumes |

## HW6 — M17 RX to the host

| Step | Action | Acceptance |
|---|---|---|
| 6.1 | `m17kiss.bat --serial COM4 info` | KISS session, profile RX-only |
| 6.2 | Own M17 transmission (another radio of yours) with `m17kiss.bat --serial COM4 monitor --seconds 120` running | frames and callsign on the PC; radio RX counters rise |
| 6.3 | The same as a voice call, recorded through Studio's host view | voice plays on the PC (Codec 2 on the PC) |
| 6.4 | An M17 packet (text) from your other radio | text shown on the PC |
| 6.5 | `rfoundry_debug.py --port COM4 diag` after 6.2–6.4 | `ue` (UART errors) noted; compare with DM32-Trunking's `ue 7` |
| 6.6 | Frequency check | if M17 frames are lost where FM is clean, note the generator's and the radio's frequency (DM32-Trunking saw an 8.3 ppm offset stop DMR sync); do not change `ref_trim` for it |

## HW7 — host-link modes on the real cable

One tool at a time on COM4; close each before the next.

| Step | Action | Acceptance |
|---|---|---|
| 7.1 | KISS (`m17kiss.bat`), close, wait 30 s | radio page Port: KISS, then idle |
| 7.2 | PPP: the DMR IP gateway link (RadioFoundry's PPP guide); `python -m m17link.webstatus --radio http://<radio ip>` | link up; Port: PPP; Web status shows values |
| 7.3 | End PPP; CPS read (`cps_client.py` read) | Port: CPS during the read, idle after |
| 7.4 | `rfoundry_debug.py view --section m17link` | `hostlink_mode` follows each step |

## HW8 — SDR and OnAir with a real capture

| Step | Action | Acceptance |
|---|---|---|
| 8.1 | RSP1B capture of your own M17 signal (SigMF, `adapters/soapy/m17_soapy_rx.py --record`, or OnAir's recorder) | the analyzer and Studio decode it; callsigns match |
| 8.2 | OnAir 4.3.0: plugin installed (WINDOWS_VALIDATION.md step 7); play the capture of 8.1 through OnAir's file source | **first real OnAir run**: record whether the plugin receives the replayed IQ and decodes it. If OnAir does not route a file source to the plugin, record that: it is not assumed either way |

## HW9 — endurance

1 hour on, receiving, KISS session open: no reset, no crash record, heap least-free above 2,048 B.

## After the session

Copy the session log, every SHA-256, captures (SigMF, `m17link:synthetic: false`) and screenshots into one folder.
Mark in READINESS_MATRIX.md only the gates whose acceptance was observed, as **M17LINK HARDWARE VERIFIED**.
