<!-- SPDX-License-Identifier: MIT -->
# Feature matrix (FP2.1, 2026-12-22)

The one list of what exists, where, and how far it is proven. Older matrices in `docs/` are history. It was made by reading code, build profiles, tests and
records on `integration/field-preview-2.1`; the regression run is in [RELEASE_NOTES](RELEASE_NOTES.md#tests).

## How to read it

| Class | Meaning |
|---|---|
| ready | works, and the evidence fits its use (hardware for radio features, host tests for file and PC tools) |
| unverified | complete and tested off the radio; hardware is still missing |
| experimental | may change, or has a known open point |
| disabled | works in tests, but no recommended profile turns it on |
| unsupported | not implemented, or refused on purpose |
| broken | present and known not to work. None is left: the one found, a Studio hint to a command that does not exist, is corrected |

| Evidence | Meaning |
|---|---|
| HOST | unit or integration tests on a computer |
| SYNTHETIC | generated signals or data |
| SIMULATION | simulated radio, screens or gateway |
| BUILD | built for the radio, size and stack checked |
| HARDWARE (op) | **the operator reported it.** No log was supplied, and nobody else reproduced it |

Operator reports used here:

| Tag | Date | What |
|---|---|---|
| H11, H12 | 2026-12-14 | integration images `b07c0f6`, `8636788`: codec self-test, Hebrew screens, 2 of 2 SMS to Telegram through an RSP1A |
| RC1 | 2026-12-17 | `m17link-preview` `1579c0e`: install, boot, Hebrew SMS both ways with lab scripts, RSP1B and Pluto |
| GW22 | 2026-12-22 | the gateway application on the Pi with the RSP1B: SMS, voice, GPS, DT1, user service, Tailscale. The commits on the Pi and in the handheld were not stated |
| FP2 | stated 2026-12-22 | `4720bd3` is on the operator's radio. No filled-in result sheet is in the repository, so FP2 rows stay "unverified" unless another report covers them |

**No feature has hardware evidence on FP2.1 itself.** Acceptance numbers (1.5, 2.3 …) refer to [HARDWARE_COMMISSIONING](HARDWARE_COMMISSIONING.md); DM-x.y to the
[DM32 checklist](../../gateway/docs/hardware/DM32_BRINGUP.md#supervised-commissioning-checklist).
Costs are flash / static RAM in bytes, each measured against its own base image: **do not add them up.** "–" means not measured.

## Firmware

Hardware for all rows: Baofeng DM-32UV, RadioFoundry `56417e3e` with overlays from `firmware/overlays`, own code in `firmware/apps` and `firmware/rf_tree`.
Flags are `CONFIG_…`, `M17LINK_` shortened to `ML_`. "Both" = in `m17link-preview-rc2-fp2` and `m17link-preview-rc2-fp21`.

### Voice and audio

| Feature · source | Flags (default) | In | Needs · conflicts | Cost | Evidence | Known issue | Acceptance | Class |
|---|---|---|---|---|---|---|---|---|
| M17 voice, Codec 2 3200 · c2fx | `M17`, `M17_VOICE`, `M17_STATIC_CODEC` | Both | `DMR` | about 6 / 15 ms per 20 ms block (third-party figure) | HARDWARE (op): received by the gateway, GW22. The radio's own playback: none | metallic sound ([AUDIO](AUDIO.md)); table licence open | 2.5, stage 5 | unverified |
| Voice 1600 + data · overlay 0005 | `ML_C2_1600` | Both | static codec, KISS | 9,020 / 576; peak 24 ms against 20 ms (estimate at 84 MHz) | HARDWARE (op): self-test only, H11 | may miss its deadline | timing on the radio | experimental |
| Audio Test · 1300 | `ML_AUDIO_TEST=3`, pool 8192 | Both | voice; pool in RAM | 15,980 / 9,136 | HOST, SIMULATION | microphone route unchecked | AUDIO plan A | unverified |
| Start-up melody · 1675 | `ML_STARTUP_TONE` | Both | beeps on | 372 / 0 | SIMULATION | | 1.2 | unverified |
| Voice messages stored on the radio · `m17l_vmsg` | none: the build refuses it | – | flash area not assigned | est. 2,978 / 6,352 | SIMULATION | dropped by product decision | – | unsupported |
| Data plus voice sent by the radio itself | none | – | | | | the host can stream it | – | unsupported |
| VOX | `VOX` | – | needs a microphone level the DM32 driver lacks | – | – | | – | unsupported |

### Messages

| Feature · source | Flags (default) | In | Needs · conflicts | Cost | Evidence | Known issue | Acceptance | Class |
|---|---|---|---|---|---|---|---|---|
| Packet SMS · 0006, 1699–1703 | `M17_PACKET` | Both | `M17` | – | HARDWARE (op): both ways, H12, RC1; GW22 receive | later fixes are SYNTHETIC only | 2.2 | ready |
| Chats · 0900, 0910 | `ML_MSG_V2` | Both | quick editor | 22,428 / 736 | SIMULATION; Hebrew list seen on RC1 | in RAM: lost at power-off | 2.2 | unverified |
| Receipts, retries, no duplicates · 1650 | `ML_RELIABLE`; answering receipts off at every start | Both | not `ML_RX_ONLY` | – | HOST, SIMULATION | a text without an ID that arrives by two routes shows twice | 2.3, 2.4 | experimental |
| Quick replies, editor · 0205 | `ML_QUICK_EDIT` | Both | keypad | – | HARDWARE (op) H11 | in RAM | 2.2 | ready |
| Own M17 inbox · 1600 | `ML_OWN_M17_INBOX` | Both | | +64 | SIMULATION | fixes the RC1 notification bug KI-14; photo pending | 2.2 | unverified |
| Combined inbox · 0205 | `ML_INBOX_ALL` | integration, experimental | | 1,084 / 40 | SIMULATION | | – | disabled |
| 160-byte texts · 0104 | `ML_MSG_LONG` | `msg-long` | UI stack 332 B, floor 384 | 368 / 3,000 | HOST, BUILD | fails the stack floor | – | disabled |
| DATA ONLY receiver · 1670 | `ML_DATAONLY` | rc21, rc23 variants | the FP2 profiles refuse it; not `ML_RX_ONLY` | 1,868 / 1,480 | HOST | answers by radio | – | disabled |
| Messages kept across restarts · `research/storage` | none | – | flash area not assigned | – | SIMULATION | | – | unsupported |

### Location, telemetry, link

| Feature · source | Flags (default) | In | Needs · conflicts | Cost | Evidence | Known issue | Acceptance | Class |
|---|---|---|---|---|---|---|---|---|
| Location v1, by hand · 1620, 1640 | `ML_POSREP`; sharing **off at every start** | Both | GPS; not `ML_RX_ONLY` | 3,680 / 80 | HOST; GPS received in GW22 (format not stated) | not encrypted; broadcast reaches everyone | 2.7–2.9 | unverified |
| D1 / DT1 reports to one gateway · 1695–1697 | `ML_RC23`, `ML_RC23_TX`; **off at every start** | Both | replaces the older automatic reports | 21,408 / 1,144 + 5,580 / 256 | HARDWARE (op): DT1 received, GW22 | a queued report cannot be recalled; PTT priority not checked on air; not encrypted | 2.7–2.10 | experimental |
| Reports from the gateway (GWS1), receive · 1698 | `ML_RC23_GWS1` | Both | | 1,928 / 48 | HOST | sender not authenticated; type number provisional | with stage 4 | experimental |
| Link quality · 0205, 0302, 1690 | `ML_LINKQ`, `ML_RC21` | Both | | 2,240 / 480 | HOST, SIMULATION | RSSI not calibrated; no SNR or BER | compare with a meter | unverified |
| Link tester · `m17l_lt` | `ML_APPS` | Both | answering is off until allowed | – | HOST | | two radios | unverified |
| Channel-busy record · 0309 | `ML_CSMA_DIAG` | Both | | 3,360 / 152 | HOST | cause of VHF "busy" open | FP2 sheet | unverified |
| Band scope · 0006 | `ML_SCOPE`, off at power-on | daily, integration, experimental | VFO | 3,792 / 504 | HOST | level and timing unmeasured | – | disabled |
| Spectrum, waterfall | none | – | | | | only the stepped scope exists | – | unsupported |

### Radio operation

| Feature · source | Flags (default) | In | Needs · conflicts | Cost | Evidence | Known issue | Acceptance | Class |
|---|---|---|---|---|---|---|---|---|
| Kept preferences and role · 1800, `m17l_settings` | `ML_FP21` | **FP2.1 only** | zone editor, `ML_RC23_TX` | 6,244 / 568 for all of `ML_FP21` | HOST, SIMULATION (329 power cuts) | development key `0x8D17`; the last 3 s can be lost | 1.5, 1.6, 1.12 | experimental |
| Channel and zone operations with guards · 1800 | `ML_FP21` | **FP2.1 only** | own codeplug | same | HOST, SIMULATION | | 1.8–1.10 | experimental |
| Live callsign check, latest report result · 1800 | `ML_FP21` | **FP2.1 only** | | same | SIMULATION | | 1.7, 2.7 | experimental |
| Hebrew screens and keypad · 0200, 0204, 0206, 0304 | `ML_HEBREW`, `LANG_HE`, `ML_INPUT` | Both | | 11 KB font, 25,632 text | HARDWARE (op) H11, RC1 | two cosmetic points | 1.2 | ready |
| Home E.3, 9-entry menu, role homes · 1100, 1690 | `ML_HOME=6`, `ML_RC21` | Both | one home per image | 5,580 / 80 | SIMULATION; RC1 booted with E.3 | readability in sunlight | 1.2 | unverified |
| Homes D, E; boot screen A | `ML_HOME=4/5`, `ML_BOOT=1` | older profiles | | – | D: HARDWARE (op) H11 | | – | disabled |
| Device role · 1680 | `ML_ROLE` | Both; kept only in FP2.1 | KISS | 3,664 / 112 | HOST, SIMULATION | | 1.5 | experimental |
| Device info, stack view · 1400, 0601 | `ML_DEVDIAG=2`, `ML_STACK_DIAG` | Both | | 9,148 / 1,416 | HOST | charging is never known | 1.11 | unverified |
| Processor timing build · 0100, 0102 | `ML_TASK_CPU`, `ML_FFT_RAM` | test profiles | | about 1.2 KB RAM | BUILD | adds load | – | disabled |

### Computer link and transmit protection

| Feature · source | Flags (default) | In | Needs · conflicts | Cost | Evidence | Known issue | Acceptance | Class |
|---|---|---|---|---|---|---|---|---|
| KISS over the cable · `host_interface`, 0002, 1610, 1630, 1701 | `ML_KISS`, `ML_GW_META`, `ML_RX_HOLD`, `ML_RX_EVENT` | Both | one protocol owns the port: KISS, APRS KISS, PPP, CPS or hotspot | 10,620 / 6,408 | HOST, SIMULATION | **data line = PTT line** | DM-1.1–1.5 | unverified |
| Transmission for the computer · `m17_tnc.c` | needs "Host TX?" on the radio's keys; **off at every start** | Both | ends on channel change or 30 s silence | – | HOST, SIMULATION | | DM-3.1, 4.1 | unverified |
| TX guard, Remote TX, inhibit · 0004, `m17link_tx_guard` | `ML_TX_GUARD` | Both | the build stops if it is not linked | – | HOST, SIMULATION | does not cut a running transmission | 1.4, 2.10 | unverified |
| Receive-only image | `ML_RX_ONLY` | rx-only profiles | excludes receipts, location, DATA ONLY | – | BUILD | | – | disabled |

### From RadioFoundry

| Feature | Flags | In | Cost | Evidence | Known issue | Class |
|---|---|---|---|---|---|---|
| Analog FM, broadcast FM, airband receive | `FM`, `BCAST_FM`, `AM_RX` | Both | – | BUILD | no hardware row filled in | unverified |
| DMR Tier II voice, emergency | `DMR`, `DMR_EMERGENCY` | Both | 26,240 / 6,616 (emergency, crash report) | BUILD | codec comes from the owner's firmware file | unverified |
| DMR SMS, GPS, LRRP, ARS, roaming | `DMR_SMS`, `DMR_GPS`, `DMR_LRRP`, `DMR_ARS`, `DMR_ROAMING` | other profiles | up to 13,084 / 1,384 each | BUILD | | disabled |
| DMR privacy, AES | `DMR_PRIVACY`, `DMR_AES` | other profiles | 7,708 / 920 | BUILD | legal check before use | disabled |
| IP gateway, PPP, network services | `DMR_IP_GATEWAY`, … | daily, integration, experimental | 73,340 / 16,232 | BUILD, HOST | | disabled |
| APRS | `APRS` | `daily-aprs` | 37,452 / 6,304 | BUILD | | disabled |
| DMR trunking | `DMR_TRUNK` | `m17-full-exp` | 41,380 / 5,776 | BUILD | under 10 % free there | disabled |
| P25, NXDN, hotspot, satellite | same names | base profiles | – | BUILD | satellite screen bug KI-13 | disabled |
| Encryption for M17, frequency hopping | none | – | – | – | paused | unsupported |

### Room left

FP2.1 uses 84.30 % of flash and 84.72 % of RAM. The planning limit is 85 %, so about 585 B of RAM are left. **Any one of** 160-byte texts, DATA ONLY,
the network services or a 16 KB audio pool goes past it. The smallest free stack is 120 B (idle); radio has 716 B with a floor of 704 B.

## Vehicle gateway

`gateway/vgw/m17link_vgw` · Raspberry Pi 5 or a PC · one backend at a time. A computer load of 0.6 to 1.6 % of an x86 core and 86 MB was measured in simulation;
no Pi figure exists for the application.

| Feature · source | Configuration (default) | Hardware | Needs · conflicts | Evidence | Known issue | Acceptance | Class |
|---|---|---|---|---|---|---|---|
| Receive-only gateway · `radio/rsp1b` | `backend = "rsp1b"` | RSP1B | SoapySDR; refuses every transmit option | HARDWARE (op) GW22 | evidence files missing | 3.1–3.6 | ready |
| Simulator · `radio/simulator` | `backend = "simulator"` | none | | SIMULATION | 12 h run not completed | – | ready |
| DM32 text, position, telemetry · `radio/dm32` | `backend = "dm32"`, TX off | second DM32, CH340 | FP2 or FP2.1 firmware; same callsign on both | SIMULATION (firmware C code included) | | DM-0.1–3.3 | unverified |
| DM32 voice · `voice_rx.py`, `voice_tx.py` | `voice_rx`, `voice_tx` (off) | same | stream capability; 50 kB per stream | SIMULATION, SYNTHETIC | | DM-2.1, 4.1 | disabled |
| DM32 preflight | `preflight` command | none | never opens the port | HOST | | DM-0.1 | ready |
| Pluto, transmit and receive · `radio/pluto` | `backend = "pluto"`, TX off | ADALM-Pluto | pyadi-iio; about 10 % of a core, 392 MB peak (x86) | HOST, SYNTHETIC. The hardware demonstration used a separate lab script | may see its own channel as busy | gateway matrix PL rows | unverified |
| RSP1B receive with Pluto transmit · `radio/split_sdr` | `rx_source = "sdrconnect"` | both | device locks | HOST | changes SDRconnect's rate and centre | SP rows | unverified |
| AFC receiver · `radio/modem.py` | `receiver = "baseline"`; the RSP1B profile sets `"modem"` | SDR | falls back to baseline | SYNTHETIC; HARDWARE (op) stand-alone | | 3.3 | experimental |
| Transmit permission · `radio/txgate.py` | `tx_enabled = false`; arming ends after 10 min and is not stored | any transmitter | listens first; hourly limits | HOST, SIMULATION | | DM-3.1, 5.4 | ready |
| Messages with history · `core/messages.py` | on | any | transmission: every backend but RSP1B | receive: HARDWARE (op) GW22; send: SIMULATION | | 3.3 | ready to receive, sending unverified |
| `DELIVERY_UNKNOWN`, held after restart | on | any | | HOST, SIMULATION | | DM-5.1, 5.2 | ready |
| Receipts and retries · `core/reliable.py` | `messaging.reliable` (off, and `allow_physical` off) | SDR or DM32 with support | | SIMULATION | not verified on air | separate decision | disabled |
| Voice from the web or Telegram · `core/voice.py` | on; 30 s | any | ffmpeg, libcodec2 | receive: HARDWARE (op) GW22; send: SIMULATION | the DM32's playback of our Codec 2 unchecked | 3.3, DM-4.1 | ready to receive, sending unverified |
| Call recording | `rsp1b.voice_record`, `voice_telegram` (off) | RSP1B | | HARDWARE (op) GW22 (settings not stated) | records other people: local law | 3.3 | disabled |
| `datavoice` engine | `voice.engine = "dv"` (off) | any | not in the release package: falls back | SIMULATION | | – | experimental |
| DATA ONLY | none | – | | SIMULATION | no radio transport | – | unsupported |
| Unattended sending · `core/autonomy.py` | `autonomy.enabled` (off) | simulator | refused on any radio in code | SIMULATION | | – | unsupported |
| Telemetry back to the handheld · `returntel.py` | `telemetry.return_tx` (off) | transmitters | sends the gateway's position if set | SIMULATION | | – | disabled |
| Map, tracks, export · `location`, frontend | on, offline | any | | SIMULATION; positions GW22 | no street detail offline | 3.4 | ready |
| Online streets | `[maps] online` (off), then a choice in each browser | browser with Internet | the provider sees address and area | SIMULATION (provider mocked) | older gateways refuse `[maps]` | 3.5 | disabled |
| Telegram · `telegram/` | `mode = "mock"` | Internet, own bot | after `live` **forwarding is on for every configured route** | HOST with a mock; HARDWARE (op) GW22 for received traffic | no per-send confirmation | 3.3 | ready |
| Position to Telegram | `location.sharing_enabled` (off), `telegram_sources` | same | | HOST (mock) | empty list restricts only on RSP1B; `/stations` and `/battery` answer allowed users even when it is off | – | disabled |
| Readiness, dashboard, English and Hebrew · `api`, `frontend` | on, login required, local address | browser | Node 20 to build | SIMULATION (Chromium); reached through Tailscale GW22 | no Safari, Firefox or phone run | 3.1, 3.2 | ready |
| Network check | on with a radio | | connects to `api.telegram.org` or `1.1.1.1` every 30 s, without data, also in mock mode | HOST | no switch | – | ready |
| Backup, retention, damaged-database recovery | on | any | recordings and tokens are not in a backup | HOST | | 3.1, 3.7 | ready |
| Install, upgrade, rollback scripts under `/opt` | by hand | Pi | no RSP1B choice | HOST dry run | [limits](RASPBERRY_PI_DEPLOYMENT.md#release-under-opt) | on a Pi | unverified |

## Other gateways and maps

| Feature · source | Configuration (default) | Hardware | Evidence | Known issue | Class |
|---|---|---|---|---|---|
| Phase 10 gateway: text, files, voice messages · `gateway/m17link_gateway` | simulated radio; a person permits each transmission | DM32 cable | SIMULATION | replaced by the vehicle gateway, which still imports parts of it. Same port 8017 as `m17link.webstatus` | unverified |
| Its uninstaller next to a vehicle gateway | | | HOST | deleted the shared folder; **fixed in FP2.1**, older copies still do | ready |
| Station Map, live, replay, simulation · `station_map` | port 8417; sources must be named | any | HOST; 100 stations 2.3 % of a core, 61 MB (x86) | not run on a Pi | ready |
| Station Map history of real stations | `history.real_enabled` (off) | any | HOST | personal data | disabled |
| Station Map online streets | `online_maps` (off) | Internet | HOST (mocked) | | disabled |
| Station Map sharing its own position | – | | HOST | sends nothing by design | unsupported |
| Home Station with its own receiver · `home_station` | `m17link-home run`, port 8020 | RSP1A/B | HOST, SIMULATION; about 60 MB | not run on a Pi | unverified |
| Home Station fed by a gateway | `profile = "gateway"` | none | SIMULATION | can show a message twice (IR-1) | unverified |

## Computer tools

| Feature · source | How (default) | Hardware | Evidence | Known issue | Class |
|---|---|---|---|---|---|
| M17 core library, CLI, KISS library · `core`, `host/kiss`, `tools/cli` | CMake | none | HOST: 969 conformance checks | weak signals lose more than the AFC modem | ready |
| SDK: messages, files, voice data, location · `host/sdk/python` | import | DM32 for live use | HOST, SIMULATION | not run against a radio | unverified |
| IP over M17, adaptive transport | API | – | SIMULATION | no other implementation tested | experimental |
| CPS files: channels, CSV, backup · `cps.py` | Studio | none | HOST | | ready |
| CPS writing to the radio | – | | | always refuses | unsupported |
| SDR receiver with Telegram notice · `sdr/m17link_sdr` | `python -m m17link_sdr`; Telegram off | RSP1A, RSP1B | HARDWARE (op) H12 with RSP1A; 2.3 to 3 % of an x86 core | a timeout can send a notice twice; logs text and positions in plain files | ready |
| Same, with Pluto | `source = "pluto_iio"` | Pluto | HARDWARE (op): 10 of 10 SMS in the lab | the rate fix was not run again | experimental |
| Pluto transmit library | `allow_tx` and `arm()` in code; no command does it | Pluto | SYNTHETIC | spectrum and switching time unmeasured | experimental |
| RTL-SDR | none | | | generic Soapy arguments only | unsupported |
| Studio · `studio` | `python -m m17link_studio` | DM32, SDR | HOST, Windows CI | not used with a radio | unverified |
| OnAir plugin · `plugins/onair` | install by hand | OnAir 4.3 | HOST with a stand-in | never loaded in OnAir | unverified |
| Audio lab · `tools/audio-lab` | local page, port 8765 | none | HOST | microphone needs consent | ready |
| FP2.1 audio research · `tools/audio-lab/fp21` | script | none | HOST | downloads sources on first run; no blind listening yet | experimental |
| Data and voice bridge · `datavoice` | `python -m m17link_dv` | none | HOST | in no image | experimental |
| Firmware preflight, stack gate, build scripts · `tools/preflight`, `tools/fwmatrix`, `tools/fp21` | command line | none | HOST, BUILD | the lab kit ([how](BUILD_PREFLIGHT.md#lab-kit)) is rehearsed in simulation; no install yet | ready |
| Radio diagnostics collector · `tools/diagnostics` | asks before reading | DM32 | SYNTHETIC | not run on a radio | unverified |

## Three profiles

A profile here is a firmware image plus settings. None turns on something that conflicts, and none is a permission to transmit.

| | Field | Gateway | Lab |
|---|---|---|---|
| Purpose | the handheld you carry | the Pi in the vehicle or at home | trying things on the bench |
| Firmware | FP2 `4720bd3` today; `m17link-preview-rc2-fp21` after stages 1 and 2 | radio B: the same image, role Gateway | the same, or another profile from `firmware/profiles.md`, on a spare radio only |
| Pi or PC | – | `oldsdr-rsp1b.toml` today; `oldsdr-dm32.toml` after stage 4 | `sim`, `oldsdr-sim.toml`, `oldsdr-lab.toml`, Station Map simulation, audio lab |
| On | voice 3200, SMS, Chats, Hebrew, link quality, Audio Test | receive, history, offline map, readiness; what you allow to Telegram | what is under test, one thing at a time |
| Off, turned on when wanted | sharing position, answering receipts, sharing battery | online streets, call recording, position to Telegram; later: transmission | Pluto transmit, receipts on radio, telemetry back, DM32 voice |
| Stays off | Host TX unless a computer is meant to transmit | unattended sending, `messaging.reliable` | unattended sending on a radio (refused in code) |
| Load | dummy load for first tests | – | **always a dummy load or cable with attenuators** |

### What always asks a person

| Action | Asked how |
|---|---|
| Radio transmits by PTT | the key itself |
| Computer transmits through the DM32 | configuration, then arming on the web page, then "Host TX?" on the radio; again after every restart |
| Radio sends its position or telemetry by itself | a confirmation naming the destination, after every start |
| Radio answers receipts | a menu choice, after every start |
| Pluto transmits | configuration, then arming, 10 minutes |
| Position leaves to Telegram | `sharing_enabled` and, on the RSP1B, the station's name in a list |
| Text and voice leave to Telegram | live mode, a bot token and a route. No question per message |
| Streets from the Internet | configuration, then a choice in the browser |

## Corrections to older documents

| Older statement | Now |
|---|---|
| "No M17Link image has hardware evidence" (`docs/release/READINESS_MATRIX.md`, `HARDWARE_COMPATIBILITY.md`) | H11, H12 and RC1 are operator reports |
| "Nothing of the gateway ran on a Pi" (`gateway/KNOWN_ISSUES.md` K1, K2; `gateway/README.md`) | true for DM32 and Pluto; the RSP1B gateway runs there (GW22) |
| "The DM32 backend has no voice, position or RSSI" (K6, K37, K43, K45) | the code has them; voice is off, none ran on hardware |
| "A 12 h run" as evidence (gateway matrix AU-1, PL-11) | it stopped at 5.0 h |
| "The gateway never reconfigures SDRconnect" (SP-1) | it sets rate and centre frequency |
