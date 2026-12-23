<!-- SPDX-License-Identifier: MIT -->
# Field Preview 3 RC1: hand-off

2026-12-23. HOST, SIMULATION, SYNTHETIC and BUILD results unless marked as the owner's report. **The only hardware result is the owner's report of radio B, below.**
No session here flashed, transmitted or published anything. [Feature matrix](FEATURE_MATRIX.md), [risks](../fp3/RISKS.md).

## The candidate

| | |
|---|---|
| Firmware source commit (frozen) | `5ea1b0df090e7ae4c049b717ee045ec7cbd926d8` |
| Profile | `m17link-fp3-full` |
| Image SHA-256 | `b880de69ad9a9b1eb62cf09afdf853687028c8a23c3b2dd1771023605e0962be`, 764,152 B |
| Flash / RAM | 84.80 % (1,800 B left under 85 %) / 83.84 % (2,457 B left) |
| Free stack, bytes | start 672, host 1,252, input 396, radio 712, ui 636, audio 1,620, dmr 696, dmrrf 436, gps 988 |
| Receive-only image at the same commit (not pinned) | `c7f3eb4e3cc34b2f5a55a61d1f5380b18bf90f0c578036e986ca5d636e219fcf`, 737,248 B |
| Gateway 0.1.0, host contract revision 4, HDRAW 1 | the same commit |
| Kit revision | `6f5e2dda4500022c030c5379340d3c71dad3b370b14354c3e1e6c3e4179dc566` |
| Pins | `candidate.json` **APPROVED** for installation on radio B and, by a later separate approval, radio A, `release_manifest.json` PINNED |

Two fresh trees give one image. The review and the kit session built the same hash on their own. The earlier reference `220911…` (`0ba6560`) no longer applies:
the commit time is part of the image, and K19 changed the code.

## Results

- [CI on `5ea1b0d`](https://github.com/Shahar373/DM32-M17-Link/actions/runs/51409955217): all jobs passed. The Gateway, SDR, data and voice workflows last ran on
  [`a04250e`](https://github.com/Shahar373/DM32-M17-Link/actions/runs/51396398854); nothing in their paths changed since.
- [Independent acceptance](https://github.com/Shahar373/DM32-M17-Link/blob/review/fp3-release-readiness/review/fp3/RELEASE_READINESS.md) (`da2cef9`): passed, no P0, no open P1.
- One Gateway test, `test_install_switch_and_roll_back`, fails in the integrator's container, on the validated `6999001` as well. It passes in CI.
- All 32 older profiles and `m17link-fp3-base` are byte-identical to their previous builds.
- Nothing is sent after abort, disarm, disconnect, reconnect, expiry or an unknown outcome. One queued thing is intentional: a text that **Disarm** takes back from the
  Gateway stays queued and goes out when TX is armed again, until it expires. Cancel removes it.

## Not verified on hardware

Everything beyond the report below. In particular: boot and persistence (K18, K19), the modem SRAM (ST-02, [step 1.5](../fp3/TWO_RADIO_PLAN.md#step-15-is-the-modem-sram-left-alone)),
codec and Viterbi timing, the serial cable, RF reception and transmission, and the Raspberry Pi deployment.

## Verdict (the review's)

The review's verdict, given before the approval: installation **conditional** on the owner's approval; receive-only evaluation **go, once installed**; every transmission
conditional, dummy load only, in the order of the review's table. Nothing was verified on air.

## The owner's decisions (2026-12-23)

Typed by the owner and confirmed by them to the integration session.

| | Decision, verbatim |
|---|---|
| IMBE licence | "I have not established the legal position. I knowingly accept that risk and decide to install and use IMBE privately." |
| Transmission | "I have confirmed that I may transmit both standard M17 and this HD emission where I operate. Each goes on air only after its dummy-load tests pass." |
| Installation | "I approve installing source `5ea1b0d`, application SHA-256 `b880de69ad9a9b1eb62cf09afdf853687028c8a23c3b2dd1771023605e0962be`, on **Radio B only**. Radio A stays on FP2 until B passes acceptance and I approve A separately." |
| Modem memory test (ST-02) | "I approve step 1.5 on Radio B, without transmission." |

**Later the same day, for radio A** (staged D2): "I choose the staged D2 approach, acknowledging that Radio B has not completed HD reception acceptance yet. I approve preparing Radio A
for installation of: Source: `5ea1b0df090e7ae4c049b717ee045ec7cbd926d8` Application SHA256: `b880de69ad9a9b1eb62cf09afdf853687028c8a23c3b2dd1771023605e0962be`". "Do not authorize transmission automatically."
This replaces "Radio A stays on FP2 until B passes acceptance" above, and the same order in `INSTALL_HE.md` (not edited: it is part of the pinned kit).

**Not approved:** any transmission stage, and step 1.5 on radio A.

The kit session wrote an automated program for step 1.5 (`tools/fp3-kit/st02`, on `release/fp3-rc1-preparation` @ `f7185cf`). It is not on this branch and not in the pinned kit, and the review
has not judged it. It writes the radio's RAM.

## Radio B installed (owner's report, 2026-12-23, not seen by any session)

Flash write and full program read-back passed; the whole 16 MB data flash, the factory calibration and the bootloader unchanged; first start, debug link, codec 049, chip `EF4018`, calibration and RF A
found; start-up stacks above their floors; heap free 6,776 B; no crash record; watchdog healthy; storage region ours, journal OK; the M17, HD LIVE, HD DATA and self-test fields present.
**Not done:** the HD self-test, ST-02, any reception or transmission.

## Outstanding: ST-02 (the modem memory)

Nobody has measured whether codec 049 or the modem writes into the RAM `0x18004F90`-`0x18007B50`, where this image keeps eleven buffers, among them the buffers of every settings and codeplug write.

- Sector writes are compared with what was meant: a changed one is refused or shown as an error. The other ten buffers have no such check.
- The radio saves settings by itself (the channel, zone and VFO among them), so ordinary use writes too. A settings or channel loss cannot be excluded. The calibration is never written.
- Until step 1.5 passed: **no setting or codeplug edit from the radio or CPS, on either radio**, beyond what an install check below names.
- The kit cannot write the data flash back. Channels come back through CPS from the file saved before; the data flash read is a record only.
- The program (`tools/fp3-kit/st02`) cannot reach PASS before M17 and HD signals exist, which need an approved transmitter. It is approved for radio B only.

## Radio A: FP2 to FP3

FP3 keeps FP2's formats for settings and channels, and `--write-app` writes the program flash only. FP2 has no M17Link preference record, so the Gateway callsign, reporting settings and role start at
defaults (read from source, not tried). In order, on the computer in the kit folder:

1. Still on FP2: save the channels with CPS; set **TX inhibit on** (M17 menu), switch off and on, see that it stayed; switch off.
2. `.\FP3.bat verify`, `.\FP3.bat prereq --radio A`, `.\FP3.bat storage --radio A` (the last looks at the factory backup, not at the radio now).
3. `.\FP3.bat before --radio A --port COM4`. It reads both flashes whole into a new folder under `C:\dm32\fp3\reads` and leaves `backup\` alone. It must say `the radio holds FP2`.
4. Storage check of that new read (below). A claim needed, or foreign or unreadable areas: stop.
5. Without a normal start in between, run the `py` command that step 3 printed, unchanged; then `.\FP3.bat after --radio A --port COM4`, which compares program and data flash.
6. First start on a dummy load: TX inhibit must be on.

```powershell
$q = (Get-ChildItem C:\dm32\fp3\reads\now-*\q128.bin | Sort-Object FullName | Select-Object -Last 1).FullName
py -3.12 -B -c "import sys; sys.path.insert(0,'.'); import fp3_storage as s; print(chr(10).join(s.report(s.analyse(open(sys.argv[1],'rb').read()))))" $q
```

Back to FP2 (radio off; A's own file only):

```powershell
py -u C:\dm32\DM32-Trunking\tools\dm32-stubtool.py --upstream C:\dm32\RadioFoundry COM4 --board dm32 --slow-cable --baud off --write-app C:\dm32\m17link\M17Link-FP2_codec.bin
.\FP3.bat rolledback --radio A --port COM4 --to previous
```

Back to factory firmware: `ROLLBACK_HE.md`, A-R1.

## Next step: build the approved kit

In WSL, inside your clone:

```sh
git fetch origin
git show origin/integration/field-preview-3:tools/fp3-kit/owner_build.sh > ~/owner_build.sh
FP3_REF=integration/field-preview-3 sh ~/owner_build.sh
```

It builds twice, checks the hash, packs the private **approved** kit (`M17Link-FP3-TRX-Kit`, no `UNVERIFIED` in its name) and runs the simulated install and rollback. The build opens no serial port.
The kit is private: do not share it.
Before radio A is ever installed: make a new backup of it (it has run FP2 since the old one).
