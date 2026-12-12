# Conventional-mode regression evidence (Phase 2)

What was run, on 2026-12-12: RadioFoundry PR 1593 head `56417e3e` with overlays 0001 and 0002 applied to a clean
tree by `firmware/scripts/build_profiles.sh`. Afterwards, `make -C tests/host` (RadioFoundry's own host test suite: 313
test programs, run in sequence by its Makefile, stopping at the first failure). **Result: exit status 0, no test
failed.** Then all nine profile images were built and checked.

**SIMULATION_VERIFIED / BUILD_VERIFIED only.** These are host tests and static checks. No radio was keyed, no RF was
measured, and nothing here replaces the bench checklist in `docs/hardware/`.

## 1. The features stay in every image (`make print-config`, per profile)

| profile | FM | sub-audio (CTCSS/DCS) | FM TX tones | DMR | DMR privacy | airband RX (AM_RX) | broadcast FM | DMR IP gateway | PPP | TCP | HTTP | web control | SNMP | TFTP | TFTP ID DB | mDNS | rig control | debug link | CPS | watchdog | M17 | M17 packet | M17 KISS | RX-only | APRS | KISS/TCP |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| baseline | y | y | y | y | y | y | y | y | y | y | y | y | y | y | y | y | y | y | y | y | n | n | n | n | y | y |
| lab-rx-only | y | y | y | y | y | y | y | y | y | y | y | y | y | y | y | y | y | y | y | y | y | y | n | y | y | y |
| m17-voice | y | y | y | y | y | y | y | y | y | y | y | y | y | y | y | y | y | y | y | y | y | n | n | n | y | y |
| m17-voice-packet | y | y | y | y | y | y | y | y | y | y | y | y | y | y | y | y | y | y | y | y | y | y | n | n | y | y |
| m17-full-exp | y | y | y | y | y | y | y | y | y | y | y | y | y | y | y | y | y | y | y | y | y | y | n | n | y | y |
| daily-no-kiss | y | y | y | y | y | y | y | y | y | y | y | y | y | y | y | y | y | y | y | y | y | y | n | n | n | n |
| daily | y | y | y | y | y | y | y | y | y | y | y | y | y | y | y | y | y | y | y | y | y | y | y | n | n | n |
| daily-rx-only | y | y | y | y | y | y | y | y | y | y | y | y | y | y | y | y | y | y | y | y | y | y | y | y | n | n |
| daily-aprs | y | y | y | y | y | y | y | y | y | y | y | y | y | y | y | y | y | y | y | y | y | y | y | n | y | y |

`daily*` drop only the operator-approved features (DMR Tier III, P25, NXDN, APRS, single-frequency and split-duplex
repeaters, the MMDVM hotspot, satellite TLE, zone sharing, Spanish). KISS over TCP and APRS-IS go with APRS because
RadioFoundry builds them only on the APRS engine; `daily-aprs` keeps all three (firmware/RESOURCE_REPORT.md).

## 2. The behaviour is tested (RadioFoundry host tests, this run)

| area | tests (checks where the test prints them) |
|---|---|
| FM receive / transmit, channel and VFO | `radioCoreTest` builds (7,130 – 7,860 checks each), `ktamfmTest` 98, `splitPairTest` 87 (repeater split / offset) |
| CTCSS / DCS | `subaudioTest`, `subaudioDspTest`, `sigToneTest`, `hrc6000ToneTest` 59, `d578uvToneSynthTest` |
| DMR Tier II (calls, slots, colour code, data, privacy) | `dmrCallTest` 9,302, `hrc7000AirTest` 13,416, `hrc7000DmrTest`, `dmrRxChainTest`, `dmrDataChainTest`, `dmrFecTest`, `ambeFecTest` 9,432, `ambeVoiceTest`, `dmrAesTest`, `roamTest` 216 |
| Repeater interop (FM and DMR Tier II repeaters as a user) | `splitPairTest` (split pairs and offsets), `dmrCallTest` (repeater slots, CACH), `roamTest` |
| Airband receive only | `boardBandTest` (108 – 136 MHz receive-only band), `radioCoreTest` (PTT in a receive-only band ends in `TXDENY_BAND` without keying), `radioListenBandsTest` 263, `radioCoreTestNoAm` |
| Broadcast FM receive only | `rda5807mTest` 124, `radioListenBandsTest` |
| Networking kept by the Mandatory Correction | `pppTest`, `tcpTest` 95, `netSvcTest` 12,891, `hostlinkNetTest` 93, `dlDmripTest` 496 (DMR IP gateway), `httpAssetsTest*` (HTTP, web control), `snmpTest` 250, `snmpAgentTest` 42, `tftpTest` 1,886, `mdnsTest` 99, `usrpNetTest` |
| CPS and debug link | `cpsTest`, `cpsClientTest`, `cpsFastTest` 766, `cpsFastClientTest`, `debuglinkTest` 1,580, `debuglinkDmrDataTest` 35 |
| Safety | `watchdogTest` 1,116, `md9600RfSeqTest` (TX built / not built) |
| M17 KISS host path (overlay 0002) | `m17MessageTxRequestKissTest`, `m17MessageTxAdapterKissTest`, `m17MessageRxKissTest`; UI: 9 `uiSim` scripts in `run-ui` |

## 3. Image-level checks (every build, `build_profiles.sh`)

- RX-only images (`lab-rx-only`, `daily-rx-only`): the board's `tx()` is a 4-byte stub (`movi r0,0; rts`), and
  `daily-rx-only` has no `radio_req_m17_packet_send`.
- KISS images: the TNC symbols are linked (`m17link_host_start`, `m17_tnc_host_bytes`, `m17l_port_output`, the taps).
- `make stack-check` (daily): every task fits; least free is the idle task, 120 B, unchanged from upstream.
- SHA-256 of every image is printed; the readiness kit records them.

## Not covered here (needs the radio)

RF output power, deviation, CTCSS/DCS decode on air, DMR timing against a real repeater, airband audio, broadcast
reception, and current draw. The bench checklist lists each, with the acceptance limit, and none of them involves
transmitting outside the operator's licensed, authorized test setup.
