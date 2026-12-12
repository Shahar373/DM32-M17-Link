# Readiness matrix (Alpha 0.1)

Two separate lists. **A software gate passing never passes a hardware gate.** Host tests, simulations, emulation
and builds are software evidence; a hardware gate passes only when the licensed operator has done the step on the real
equipment and recorded what was observed.

Status words: **PASS** (done, evidence linked), **OPEN** (not done), **PARTIAL** (done in part; the rest is named),
**BLOCKED** (cannot be done until something outside this project changes).

## Software gates

| ID | Gate | Status | Evidence |
|---|---|---|---|
| S1 | M17 conformance (official `m17-conformance` f11283b) | PASS: 969 pass, 0 fail | `tests/conformance/results/`, [SDR_DECODER.md](../protocol/SDR_DECODER.md) |
| S2 | Independent cross-check against SP5WWP's tools (separate processes) | PASS: stream both ways, packet both ways, analyzer at baseband and IQ | [CROSSCHECK.md](../development/CROSSCHECK.md) |
| S3 | Firmware profiles build; at least 10 % flash and RAM free in the Daily images | PASS: daily 594,204 B (65.94 %) / 173,128 B (81.87 %) | [RESOURCE_REPORT.md](../../firmware/RESOURCE_REPORT.md) |
| S4 | Static stack check of every task | PASS: daily, daily-rx-only, daily-rx-only-novoice (least free: idle task 120 B, as upstream) | RESOURCE_REPORT.md |
| S5 | RX-only images cannot key: board `tx()` is the 4-byte stub, the host packet TX path is absent | PASS (checked in the binary by `build_profiles.sh`) | build log |
| S6 | RadioFoundry host suite with overlays 0001 + 0002 (radio core, M17, networking, CPS, UI, host link) | PASS: `make -C tests/host` rc 0 | [TEST_REPORT.md](../development/TEST_REPORT.md) |
| S7 | Host-link UART selection, conflicts and malformed input (real `hostlink.c`, scripted serial) | PASS: `hostlinkModeTest` 419 checks, ASan/UBSan clean | [HOSTLINK_MODES.md](../architecture/HOSTLINK_MODES.md) |
| S8 | Networking regressions kept (PPP, DMR IP gateway, TCP, HTTP/Web Control, SNMP, TFTP, mDNS) | PASS | [NETWORK_SERVICES.md](../network/NETWORK_SERVICES.md) |
| S9 | Firmware UI: navigation, invalid input, layout on every display class | PASS: `run-ui`, uiSim layout 11,975 screens, 0 problems | [FIRMWARE_UI.md](../ui-ux/FIRMWARE_UI.md) |
| S10 | Host SDK: bearer, application layer, IP-over-M17 simulation, web status | PASS: `tests/sdk` | TEST_REPORT.md |
| S11 | Studio, analyzer, replay, KISS simulator (offscreen Qt, synthetic signals) | PASS: `tests/integration` | TEST_REPORT.md |
| S12 | Soak, fuzz, leaks, saturation, long IQ replay, voice continuity, mode transitions (accelerated simulation) | PASS (simulation): 24 sim. hours APL, 0 failed / 0 mismatches; 420,000 fuzz inputs, 0 exceptions; 60 min IQ 1,666/1,666; 15,000 voice frames, 0 gaps; memory flat after warm-up | `docs/development/evidence/soak_phase3.json` |
| S13 | Sanitizers and valgrind on the C core and tools | PASS for our code; one uninitialised read inside the distribution's libcodec2 (external, not on the radio path) | TEST_REPORT.md |
| S14 | Windows x64 cross-build: PE32+ x86-64, imports only system DLLs | PASS (build); not yet run on Windows (gate HW8) | [WINDOWS.md](../install/WINDOWS.md) |
| S15 | Raspberry Pi 5 class (aarch64 Linux): core, CLI, tests | PASS **under qemu emulation only**: 5/5 unit tests, decode output byte-identical to x86-64 | TEST_REPORT.md |
| S16 | OnAir plugin ABI against a stand-in host | PASS | [ONAIR_INTEGRATION.md](../development/ONAIR_INTEGRATION.md) |
| S17 | Licences of everything in the package | **PARTIAL**: all resolved except c2fx (Codec 2 tables; MIT grant requested upstream, unanswered). `daily-rx-only-novoice` contains no c2fx | [LICENSES.md](../LICENSES.md) |

## Hardware gates

All **OPEN**. Order matters: each gate needs the ones before it. Steps marked **[APPROVAL]** need the operator's
written approval in the session log first; no automation, CI or AI agent may do them.

| ID | Gate | Equipment | Acceptance | Status |
|---|---|---|---|---|
| HW0 | Read-only identification of the radio on stock firmware | DM-32UV, CH340 cable, Windows x64 | Model, board revision, stock version (expected DM32.NRF.01.049) recorded; nothing written | OPEN |
| HW1 | Backup and backup verification | same | Codeplug and data flash (incl. calibration page) read **twice**, the two reads identical (SHA-256), files stored off the radio | OPEN |
| HW2 | Revision compatibility | same | Board revision and stock version are ones RadioFoundry PR 1593 supports; the operator's stock file is at hand for recovery and for the DMR codec slot | OPEN |
| HW3 | **[APPROVAL]** Install the first image | + the Baofeng bootloader procedure | `daily-rx-only-novoice` installed (dry run first); `rfoundry_debug.py version` matches; SHA-256 recorded | OPEN |
| HW4 | RX-only validation | + RSP1B or PLUTO as a receive-only monitor | Boots, watchdog quiet; PTT on FM, DMR, M17, airband and broadcast channels refused, SDR sees no carrier | OPEN |
| HW5 | Host-link selection on the real cable | CH340, Windows x64 or Pi 5 | KISS session (`m17kiss.py info`), then PPP (IP gateway), then CPS read, then Debug Link, one after another; the page's **Port:** line follows; each returns to idle | OPEN |
| HW6 | Conventional RX modes | own licensed sources | FM (CTCSS/DCS), DMR Tier II both slots, airband AM RX, broadcast FM RX, GPS fix, scan and dual watch | OPEN |
| HW7 | SDR decoder validation with authorized signals | RSP1B, PLUTO Rev.C, OnAir 4.3.0 | Captures of the operator's own licensed M17 signal decode in the CLI, Studio and analyzer; the OnAir plugin loads and decodes (**first real OnAir run**) | OPEN |
| HW8 | Host stack on the operator's machines | Windows x64, Pi 5 | Windows package's `ctest`-equivalent self-tests, Studio and `m17kiss.py --sim selftest` run; on the Pi 5, the native build's tests | OPEN |
| H1 | **[APPROVAL] TX gate, later and separate:** bench TX | dummy load, attenuator, own licensed frequency, lowest power, TX-capable image | Deviation, occupied bandwidth, ACP, 4800 sym/s, TOT and the packet cap | OPEN, not part of Alpha 0.1 validation |
| H2 | **[APPROVAL] TX gate:** host TX via KISS | H1 passed, `daily` | Host asks, radio asks the operator (default No), one packet into the dummy load, SDR decode matches, Disarm and session time-out work | OPEN, not part of Alpha 0.1 validation |

Airband (108–136 MHz) and broadcast FM are receive-only in every profile and are never keyed, not even into a load.
The SDRs (RSP1B, PLUTO as used here) are receivers: they cannot acknowledge anything, so every SDR-side test is
one-way.

[OPERATOR_VALIDATION.md](OPERATOR_VALIDATION.md) has the step-by-step procedure for HW0–HW8.
