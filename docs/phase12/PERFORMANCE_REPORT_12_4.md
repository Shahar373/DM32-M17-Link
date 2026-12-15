# Performance and build report — Phase 12.2 to 12.4

All numbers measured in this development container (Linux x86-64). Nothing was flashed or transmitted. None of the
images below is HARDWARE_VERIFIED.

## Which commit the hashes belong to

Every image below was built from **a6470c2586fa2965042c1f2bf6f4aab3fecae192** (the last commit that changes firmware
sources in this phase), with RadioFoundry PR 1593 at `56417e3e` and the overlays of that commit, in a fresh
RadioFoundry tree. `build_profiles.sh` embeds the M17Link HEAD commit time in the image (`RFOUNDRY_GIT_TIME=1797278757`
here), so the same firmware built at a later commit has a different hash (KNOWN_ISSUES 22). The CI images of later,
docs-only commits differ from these for that reason only.

Reproducibility: at the previous firmware commit f5119a5 the images were built twice, in two independent RadioFoundry
trees, and all 15 default-profile hashes matched byte for byte. a6470c2 (one Hebrew string shorter) was built once,
in a fresh tree.

## Images (BUILD_VERIFIED, 0 warnings)

| Profile | Flash (B) | RAM (B) | SHA-256 (`rfoundry_dm32.bin`) |
|---|---|---|---|
| m17link-daily | 683164 | 183704 | `4c49a365f5c9d8361d90e6e774f44bcf59b79a2a6349e7c2daa38e8bf61f4e1f` |
| m17link-integration | 758560 | 184504 | `141da7a2f4eb207999649a7258612b5e78da9704ff8ff774c955c60781355a75` |
| m17link-experimental | 759092 | 184512 | `fd575fab20637b104526de723af051e37bc2305c7440076b0506a5e35ae9602a` |
| daily-rx-only | 587540 | 173000 | `6269d5dd6d08c1851ef96da81b370d42fbf20077e09dd4680aa22c0a64015da2` |
| daily-rx-only-novoice | 549220 | 165016 | `e67c19943cfb0cb941e4f121278e96539ba54ab780c9f7a382da86ea4fabd57c` |
| m17link-c1a-ramfft | 686620 | 185352 | `616cddc7677ad480ea204c461a1e5da787ecf5f8b8c785e21e7a5cfb8d89c203` |
| m17link-msg-long | 683524 | 186624 | `6e291d19d6436b1d9d08074a687b69eedb446ef1714008a2da115b953531680b` |

Also built, 0 warnings (not release profiles): m17link-daily-5b `51f2981d…`, m17link-experimental-5b `a2c01c9b…`,
baseline `def85e67…`, lab-rx-only `04f49c86…`, m17-voice `d8c60528…`, m17-voice-packet `d612de38…`,
m17-full-exp `da0c0415…`, daily `64e440d6…`, daily-no-kiss `fcf0dbc7…`, daily-aprs `cfbac5f2…`.
Images in `firmware/_work/pr/build/m17link-<profile>/` (integration: `m17link-m17link-integration`).

### Against the Phase 12.1 baseline (integration 751804 B flash / 184200 B RAM, 84ef3207…)

| Change | Flash | RAM |
|---|---|---|
| reason-specific Messenger results (12.2) | +3336 | +104 |
| CSMA diagnostics record and view section (12.2, `CONFIG_M17LINK_CSMA_DIAG`) | +3360 | +152 |
| retry hint on reason toasts (f5119a5, toast buffer 64 → 112 B) and the shorter Hebrew hint (a6470c2) | +60 | +48 |
| **total, integration** | **+6756** | **+304** |

With the diagnostics switched off and the reasons absent, the tree reproduces the baseline image byte for byte
(84ef3207…, checked during development). Sizes of the RX-only, c1a-ramfft and msg-long images are unchanged by this
phase; their hashes differ from earlier phases only through the embedded commit time.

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
| RadioFoundry host tests with the overlays (`make`, `run-ui`, `run`) | all three exit 0, 0 warnings (fresh worktree at a6470c2) |
| C unit tests (CTest) | 13/13 |
| Python (`tests/` without the gateway, which needs FastAPI) | 615 passed, 46 skipped |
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
git checkout --detach a6470c2586fa2965042c1f2bf6f4aab3fecae192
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
