<!-- SPDX-License-Identifier: MIT -->
# Lean firmware profiles (Phase 15A)

Two additional profiles. The default profiles (`m17link-daily`, `m17link-experimental`, `m17link-integration`) are unchanged. These two are not in the default profile list of `build_profiles.sh`.

| Profile | Base | Removed | Kept |
|---|---|---|---|
| `m17link-lean` (A) | `m17link-integration` | Band scope, combined inbox, advanced DMR services (SMS, TMS, ARS, LRRP, DMR GPS, signaling, roaming, privacy/AES, talker alias, compact ID database, UDP compression), the DMR IP gateway and all on-radio IP (PPP, TCP, HTTP, web control, rigctld, SNMP, TFTP, mDNS, control station) | everything in the brief's mandatory list: M17 (voice 3200/1600, packet, messenger, quick replies, Hebrew, link quality), analog FM/NFM/WFM, broadcast FM RX, airband AM RX, CTCSS/DCS/DTMF, scan, dual watch, basic DMR Tier II with emergency, GPS, KISS, DebugLink, CPS, crash log and crash report, TX guard, TX inhibit, watchdog |
| `m17link-lean-net` (B) | `m17link-integration` | as A, but PPP, TCP and the read-only HTTP server (`/status`, `/api/view`) and the DMR IP gateway stay; web control, rigctld, SNMP, TFTP, mDNS and the control station go; TCP connections 3 → 2 | as A, plus the HTTP status views |

Sizes, savings and the feature matrix: [docs/memory/BUILD_MATRIX.md](../../docs/memory/BUILD_MATRIX.md). Host-tool compatibility: [docs/memory/NETWORK_COMPATIBILITY.md](../../docs/memory/NETWORK_COMPATIBILITY.md).

Both are **BUILD_VERIFIED** and **HARDWARE_UNVERIFIED**. As with the other profiles, no binary is published.

## Overlays

- `0500-m17link-lean-guard-includes.patch` fixes a compile error with `CONFIG_DMR_IP_GATEWAY=n`. The TX guard headers in `debuglink_dmr_data.c` were included only with the IP gateway, while their use is under `CONFIG_DMR_DATA_CORE`. The integration image is bit-identical with and without it.
- `0501-m17link-lean-no-roaming-tool.patch` hides Tools > Roaming when `CONFIG_DMR_ROAMING=n`. Without roaming, that screen only shows rows that say "not in this build". The integration image is bit-identical.
- `0502-m17link-lean-data-core-guard.patch` guards the `dmrDataSetClearedBitsRepair()` call in `radio_sm.c` with `CONFIG_DMR_DATA_CORE`, the condition its definition is built under. Without it, a lean build that also turns off emergency and crash report (B20a) fails to link. B00, B18 and B19 are bit-identical.

## Build (Windows WSL 2, Ubuntu 24.04)

Set up once, as in [docs/development/WSL_BUILD.md](../../docs/development/WSL_BUILD.md) sections 1-3:

```bash
sudo apt-get update
```

```bash
sudo apt-get install -y build-essential git curl python3 python3-pip python3-venv cmake zlib1g-dev
```

```bash
cd ~ && git clone https://github.com/Shahar373/DM32-M17-Link.git && cd DM32-M17-Link
```

```bash
git checkout claude/trusting-dirac-jdzh3t
```

```bash
firmware/scripts/fetch_toolchain.sh
```

```bash
firmware/scripts/fetch_radiofoundry.sh
```

Build both lean images with the candidate identity (this repository's HEAD commit time), twice from clean, and compare the SHA256:

```bash
firmware/lean/build_lean.sh --twice m17link-lean m17link-lean-net
```

Each profile writes `firmware/_work/memory/candidates/<profile>.txt` with the commit, commit time, RadioFoundry commit, compiler, make variables, build directory, sizes and SHA256. The images are `firmware/_work/pr/build/m17link-m17link-lean/rfoundry_dm32.bin` and `firmware/_work/pr/build/m17link-m17link-lean-net/rfoundry_dm32.bin`.

The same through the normal script (it also runs the lean symbol checks):

```bash
firmware/scripts/build_profiles.sh m17link-lean m17link-lean-net
```

## Measurement and reports

```bash
tools/memory/build_matrix.sh
```

```bash
python3 tools/memory/make_reports.py
```

`build_matrix.sh` builds every row of `firmware/memory/matrix.tsv` with a fixed **measurement identity** (`RFOUNDRY_GIT_TIME=1797270058`, the commit time of the physically verified baseline 8636788). It writes to `firmware/_work/memory/<ID>/` and takes about 40 minutes on 4 cores. The measurement identity is not a candidate identity, so its SHA256 values are only for comparing builds with each other. `make_reports.py` regenerates `docs/memory/BUILD_MATRIX.md`, the data files in `docs/memory/data/` and `docs/memory/MEMORY_DASHBOARD.html`.

One build, analyzed:

```bash
python3 tools/memory/analyze_firmware.py --build firmware/_work/pr/build/m17link-m17link-lean --output /tmp/lean-analysis
```

Two builds, compared:

```bash
python3 tools/memory/compare_builds.py --baseline firmware/_work/memory/B00 --candidate firmware/_work/memory/B18 --output /tmp/lean-vs-integration
```

Menu audit of integration, lean and lean-net:

```bash
tools/memory/menu_audit.sh
```

## Hardware gate

Nothing here flashes a radio. Before a lean image goes on the operator's radio, follow the RX+TX operator test plan ([docs/release/RXTX_OPERATOR_TEST_PLAN.md](../../docs/release/RXTX_OPERATOR_TEST_PLAN.md)) with runtime TX inhibit on, and the checklist in [docs/memory/HANDOFF.md](../../docs/memory/HANDOFF.md).
