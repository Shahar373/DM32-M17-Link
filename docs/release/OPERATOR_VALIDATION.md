# Operator validation kit (Alpha 0.1)

The procedure for hardware gates HW0–HW8 of [READINESS_MATRIX.md](READINESS_MATRIX.md). It is written for the
licensed operator, who does every step in person. **No step here transmits.** The TX gates (H1, H2) come later, on
their own approval, and are not part of this kit.

Rules for the whole session:
- Steps marked **[APPROVAL]** start only after the operator writes, in the session log, "I approve <step> on
  <radio serial>, <date, time>". No automation, CI job or AI agent does these steps.
- Stop at the first unexpected result. Write down what was seen. Do not continue to the next gate.
- Record only what was observed. A gate passes when its acceptance line was seen on the real equipment; host or
  simulator results never stand in for it.
- Receive only. The radio's PTT is pressed in HW4 only to see the refusal, with the SDR watching for a carrier.
- Signals: only the operator's own licensed transmissions, public broadcasts and air traffic for listening, and the
  synthetic recordings (played back to the host software, never transmitted).

## Equipment

| Item | Role here |
|---|---|
| Baofeng DM-32UV | the radio under test; stock firmware DM32.NRF.01.049 expected |
| CH340 USB programming cable | the radio's only serial link: CPS, KISS, PPP and Debug Link share it, one at a time |
| SDRplay RSP1B | receive-only monitor (carrier check in HW4) and capture source (HW7) |
| ADALM-PLUTO Rev.C | used **as a receiver only** in this kit (capture source in HW7); its TX is not used |
| Windows x64 PC | the M17Link Windows package, the vendor CPS, OnAir 4.3.0 |
| Raspberry Pi 5 | Linux host for the same tools (HW8) |
| Own licensed signal source | for the RX checks (an M17-capable radio of the operator's, an FM radio, a DMR repeater or hotspot) |

## Before the session

1. Unpack `M17Link-alpha-0.1.zip`. Check it: on Windows
   `certutil -hashfile M17Link-alpha-0.1.zip SHA256` must match `M17Link-alpha-0.1.zip.sha256`; inside,
   `SHA256SUMS.txt` lists every file. Read `manifest.json`: `install_ready` is `false`, with the reasons listed.
2. Windows package (`windows/M17Link-0.1.0-windows-x64.zip`): unpack; install Python 3.9+ and
   `py -3 -m pip install numpy PySide6 pyserial`; run `run_studio.bat --demo` and confirm the yellow SYNTHETIC banner.
3. The CH340 driver is installed; note the COM port Windows gives the cable (Device Manager > Ports).
4. RadioFoundry's tools (`dm32_migrate.py`, `rfoundry_debug.py`) from the RadioFoundry tree the images were built from
   (`firmware/REVISIONS.txt` names the commit), and qdmr's `dmrconf` 0.15 or newer.

## HW0 — read-only identification (stock firmware)

| Step | Action | Record |
|---|---|---|
| 0.1 | Battery compartment label and boot screen | model, serial, board revision, stock firmware version |
| 0.2 | `python dm32_migrate.py backup --dry-run` | dmrconf version; nothing touches the radio |

Acceptance: model DM-32UV, stock DM32.NRF.01.049 (or a version RadioFoundry lists as supported). Nothing written.

## HW1 — backup and verification

| Step | Action | Record |
|---|---|---|
| 1.1 | `python dm32_migrate.py backup --workdir backup1` (reads the stock codeplug with dmrconf; read only) | files and SHA-256 |
| 1.2 | The same into `backup2` | SHA-256 of both reads: the codeplug files must be identical |
| 1.3 | Keep the vendor's stock firmware file (`DM32.01.01.049.bin`, `BFUV32-V2` format) with its SHA-256 | it is both the recovery image and the source of the DMR codec slot |
| 1.4 | Optional: the vendor CPS read, saved as a second, independent copy | file |

Known limit, recorded as a risk: the **data flash** (including the factory calibration page below 0x700000) can only
be read through RadioFoundry's CPS reads, after the install. `dm32_migrate.py` does that in its step 3b, after giving
RadioFoundry its settings area above 0x700000 (it saves that area raw first) and never writes below 0x700000. So the
calibration backup is taken in HW3.5, right after the first boot and before anything else.

## HW2 — revision compatibility

Acceptance: the board revision and stock version from HW0 are ones RadioFoundry PR 1593 supports
(`hardware-dm32.md` in the RadioFoundry tree), and the stock file from 1.3 is at hand. If anything does not match, stop:
nothing in this package is checked for another revision.

## HW3 — **[APPROVAL]** install `daily-rx-only-novoice`

Why this image first: it cannot key (the board's `tx()` is a 4-byte stub, checked in the binary), it links no c2fx
(no open licence question), and it keeps every network service, CPS and the Debug Link. It does not play M17 voice on
the radio's speaker: M17 voice goes to the host, which decodes it.

| Step | Action | Record |
|---|---|---|
| 3.1 | `python dm32_migrate.py flash --image firmware/daily-rx-only-novoice/rfoundry_dm32.bin --codec-from DM32.01.01.049.bin --dry-run` | the plan; nothing touched |
| 3.2 | **[APPROVAL]** the same without `--dry-run`; bootloader entry PTT + SK1 at power-on; about 2.5 minutes | loader log, image SHA-256 (must equal `manifest.json`) |
| 3.3 | Power on. `python rfoundry_debug.py --port COMx version` | version `56417e3e-dirty`, board DM-32UV |
| 3.4 | `rfoundry_debug.py storage info` (read only; do not use `storage claim` by hand) | region state |
| 3.5 | Data flash backup (dm32_migrate step 3b, stock pages) — read twice, compare | file, SHA-256, calibration page found |

Recovery if the radio does not boot: bootloader entry again and `dm32_migrate.py flash --image DM32.01.01.049.bin
--stock-image` writes the stock firmware back ([READINESS_KIT.md](../hardware/READINESS_KIT.md) section 3).

## HW4 — RX-only validation

| Step | Action | Acceptance |
|---|---|---|
| 4.1 | Leave it running 30 minutes; `rfoundry_debug.py watchdog show`, `crash show` | no reset, no crash record |
| 4.2 | RSP1B on the channel, waterfall visible. PTT on an FM, a DMR, an M17, an airband and a broadcast channel | each refused on the screen; the SDR shows **no carrier** |
| 4.3 | Tools > M17 host link | "Host TX: never (RX-only build)"; Port: idle |

## HW5 — host-link selection on the real cable

One tool at a time on the COM port; close each before the next.

| Step | Action | Acceptance |
|---|---|---|
| 5.1 | `m17kiss.bat --serial COMx info`, then `monitor --seconds 30` | KISS session, profile RX-only, capabilities; radio page Port: KISS |
| 5.2 | Close it; wait 30 s | radio page Port: idle |
| 5.3 | PPP: start the DMR IP gateway link from the host (RadioFoundry's PPP guide) | link up; radio page Port: PPP (IP gateway); Web status read with `python -m m17link.webstatus --radio http://<radio ip>` shows values and "unavailable" where the radio has none |
| 5.4 | End PPP; vendor-independent CPS read (`dm32_migrate.py backup` against RadioFoundry, or `cps_client.py` read) | Port: CPS during the read, idle after |
| 5.5 | `rfoundry_debug.py view --section m17link` | `m17link.built=1`, `m17link.rx_only=1`, `m17link.hostlink_mode` follows |

## HW6 — conventional RX modes

| Step | Signal | Acceptance |
|---|---|---|
| 6.1 | Own FM, with and without CTCSS/DCS | squelch opens only with the right tone or code |
| 6.2 | Own DMR Tier II repeater or hotspot, both timeslots | talkgroup and caller shown, audio clean |
| 6.3 | Airband AM (local ATIS or tower) | audio; the channel is shown as receive-only |
| 6.4 | Broadcast FM | audio and station |
| 6.5 | GPS outdoors | fix and position |
| 6.6 | Scan list and dual watch with 6.1/6.2 sources | stops on activity, resumes |
| 6.7 | Own M17 transmission (another radio of the operator's) with `m17kiss.bat --serial COMx monitor` running | frames and callsign on the host; radio page RX counters rise; voice playable in Studio (SDR research) from a capture. Note whether the radio shows the caller (voice is off in this image) |

## HW7 — SDR decoder validation (authorized signals only)

| Step | Action | Acceptance |
|---|---|---|
| 7.1 | Synthetic first: `m17analyze.bat recordings\m17_packet_sms_240k.sigmf-meta --csv tx.csv` | one SYNTHETIC packet transmission, text decoded |
| 7.2 | RSP1B capture of the operator's own M17 signal (SigMF, `adapters/soapy/m17_soapy_rx.py --record` or OnAir's recorder) | analyzer and Studio decode it; callsigns match the sender |
| 7.3 | The same with the PLUTO as receiver | same |
| 7.4 | OnAir 4.3.0: install `onair/m17link-m17-0.1.0.onairplugin`, play the capture of 7.2 | the plugin loads, decodes, and its counters agree with Studio's. **First real OnAir run**: record the OnAir version and log |

## HW8 — host stack on the operator's machines

| Step | Action | Acceptance |
|---|---|---|
| 8.1 | Windows: `m17kiss.bat --sim selftest`, Studio demo, analyzer on the recordings | all pass |
| 8.2 | Pi 5: build from source (`cmake -S . -B build && cmake --build build && ctest --test-dir build`), then `pytest tests/integration tests/sdk` | all pass; note CPU load of `m17link decode` on a 240 kS/s recording |

## After the session

Copy the session log, every SHA-256, captures (SigMF, `m17link:synthetic: false`) and screenshots into one folder.
Mark in READINESS_MATRIX.md only the gates whose acceptance was observed. The TX gates H1 and H2 stay closed until the
operator decides to schedule them, on their own approval.
