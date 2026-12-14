# Performance and build report — Phase 12.2 to 12.4

All numbers measured in this development container (Linux x86-64). Nothing was flashed or transmitted. None of the
images below is HARDWARE_VERIFIED.

> **Interim:** the table below is for f5119a5. Commit a6470c2 shortened a Hebrew string, so the RX+TX images
> change; the rebuild at a6470c2 is in progress and will replace this table.

## Which commit the hashes belong to

Every image below was built from **f5119a5b56204722249de4be4f4fa64cf75575eb** (the last commit that changes firmware
sources in this phase), with RadioFoundry PR 1593 at `56417e3e` and the overlays of that commit.
`build_profiles.sh` embeds the M17Link HEAD commit time in the image (`RFOUNDRY_GIT_TIME=1797277807` here), so the
same firmware built at a later commit has a different hash (KNOWN_ISSUES 22). The CI images of later, docs-only
commits differ from these for that reason only.

Reproducibility check: the images were built twice, in two independent RadioFoundry trees, both at f5119a5 (the main
`_work/pr` tree, and a fresh git worktree with its own PR 1593 checkout). All 15 default-profile hashes matched
byte for byte.

## Images (BUILD_VERIFIED, 0 warnings)

| Profile | Flash (B) | RAM (B) | SHA-256 (`rfoundry_dm32.bin`) |
|---|---|---|---|
| m17link-daily | 683164 | 183704 | `2cc0b9912e1d046394e9d5718188261d5e2b458d2aa9911634540343f0c9deeb` |
| m17link-integration | 758592 | 184504 | `7a59cb1a0d9136725c9ebcbe8d671586cac67c8c2cc1e804d69a3a65861251d1` |
| m17link-experimental | 759124 | 184512 | `dbc2453244222af06b01d6a613717e92fe5ac08ecdeeaa23adc806d505a62157` |
| daily-rx-only | 587540 | 173000 | `f3b5d58436a1cfcc987fefbb264f4a22c0fdc594c97b3ba70d37f9a1693bce3f` |
| daily-rx-only-novoice | 549220 | 165016 | `2cd094d65ba8f3b5b8810718938f6262db14dd1345b8ebc430a70c9f42a17fe6` |
| m17link-c1a-ramfft | 686620 | 185352 | `e7daade553d5c2b5a811aea725dc49e611e129861079c087120345e1c7782394` |
| m17link-msg-long | 683524 | 186624 | `6fba9827db101e8119771694d250f1b85e5b25e3a0edaacc00884c4bf6e21173` |

Also built, 0 warnings (not release profiles): m17link-daily-5b `5fc35c40…`, m17link-experimental-5b `d41194f8…`,
baseline `e7d96f11…`, lab-rx-only `d0bca607…`, m17-voice `1160178e…`, m17-voice-packet `a11eb9c9…`,
m17-full-exp `fe6722b9…`, daily `0929df36…`, daily-no-kiss `ff63e813…`, daily-aprs `784ada10…`.

### Against the Phase 12.1 baseline (integration 751804 B flash / 184200 B RAM, 84ef3207…)

| Change | Flash | RAM |
|---|---|---|
| reason-specific Messenger results (12.2) | +3336 | +104 |
| CSMA diagnostics record and view section (12.2, `CONFIG_M17LINK_CSMA_DIAG`) | +3360 | +152 |
| retry hint on reason toasts (f5119a5; toast buffer 64 → 112 B) | +92 | +48 |
| **total, integration** | **+6788** | **+304** |

With the diagnostics switched off and the reasons absent, the tree reproduces the baseline image byte for byte
(84ef3207…, checked during development). The RX-only images do not contain the Messenger or the diagnostics; their
sizes are unchanged.

## Stacks (static worst case, RadioFoundry `stack-check`)

| Task | Phase 12.1 | daily | integration | experimental |
|---|---|---|---|---|
| ui (gate: ≥ 384 B free) | 392 | 416 | 416 | 404 |
| host | 904 | 904 | 904 | 904 |
| radio | 680 | 680 | 680 | 680 |
| audio | 1620 | 1620 | 1620 | 1620 |
| dmrrf (least free) | 76 | 76 | 76 | 76 |

"Every task fits" in all three profiles. No RTOS stack size was changed. The UI margin improved because the
apps start-up moved out of the poll path (`apps_start()`, noinline) while adding the `why` op had first cost 4 B
(392 → 388, found by the stack check and fixed). Preflight (`m17link_preflight.py --rxtx --release-only` and
`check_fw_report.py`): exit 0 for all three.

## Host-side

| Check | Result |
|---|---|
| RadioFoundry host tests with the overlays (`make`, `run-ui`, `run`) | see STATUS for the final run; `make` and `run-ui` exit 0, 0 warnings |
| C unit tests (CTest) | 13/13 |
| Python (`tests/` without the gateway, which needs FastAPI) | see STATUS |
| Clean campaign, 100 messages | 100/100 byte-exact; p50/p95/p99 51.5/52.2/53.0 ms; 18.6× real time; 5.2 % of one core; 144 MB peak RSS |
| Mock-chat pass, 100 messages | 100/100 byte-exact in order, 4.5 s |
| Noise endurance | 60 simulated minutes, 0 messages, 16× real time |

Decoder latency is measured from the IQ block that completed a message to the callback; it is not radio-to-phone
latency. CPU and memory are this container's; Windows numbers come from the CI `bench` artifact.

## Reproducing the hashes (WSL 2, Ubuntu 24.04, or Linux)

```bash
git clone https://github.com/Shahar373/DM32-M17-Link.git && cd DM32-M17-Link
```

```bash
git checkout --detach f5119a5b56204722249de4be4f4fa64cf75575eb
```

```bash
firmware/scripts/fetch_toolchain.sh && firmware/scripts/fetch_radiofoundry.sh
```

```bash
firmware/scripts/build_profiles.sh
```

```bash
firmware/scripts/build_profiles.sh m17link-c1a-ramfft m17link-msg-long
```

```bash
sha256sum firmware/_work/pr/build/m17link-*/rfoundry_dm32.bin
```

The images are in `firmware/_work/pr/build/m17link-<profile>/` (the integration profile is
`m17link-m17link-integration`). Build at exactly that commit: the commit time is part of the image. A tree that
already carries another overlay set must be reset first, as the script says. `wsl_build_kit.sh --commit SHA` does the
same steps for the daily and experimental profiles with stack check and preflight, and never flashes.
