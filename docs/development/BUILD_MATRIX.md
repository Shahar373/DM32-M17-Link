# Firmware build matrix — how to build and measure

Host-only: these commands build images and read them. They never flash, open a serial port or transmit.
Results of the Phase 16 run: [docs/phase16/BUILD_REPORT.md](../phase16/BUILD_REPORT.md).
Profile definitions: [firmware/profiles.md](../../firmware/profiles.md).

## Prerequisites (once)

```bash
firmware/scripts/fetch_toolchain.sh      # C-SKY GCC 14.2.0, pinned image + layer SHA-256 (firmware/upstream.lock)
firmware/scripts/fetch_radiofoundry.sh   # RadioFoundry PR 1593 at the pinned commit 56417e3 into firmware/_work
firmware/scripts/sync_tree.sh            # apply the M17Link overlay
```

The pin in `firmware/upstream.lock` is never updated automatically. Phase 16 kept it unchanged.

## Building

| Goal | Command |
|---|---|
| One or more profiles (incremental) | `firmware/scripts/build_profiles.sh m17link-lean m17link-integration` |
| Print a profile's make variables | `firmware/scripts/build_profiles.sh --vars m17link-lean` |
| Reproducibility: wipe, build twice, compare SHA-256 | `firmware/lean/build_lean.sh --twice m17link-lean m17link-lean-net` |
| Every profile, measured, JSON + Markdown | `python tools/fwmatrix/profile_matrix.py --build --out docs/phase16/data/build_matrix.json` |
| Static stack check of one profile | `(cd firmware/_work/pr && make BOARD=dm32 BUILD=build/m17link-<p> $(../../scripts/build_profiles.sh --vars <p>) stack-check)` |
| Stack gate (CI) | `python tools/fwmatrix/stack_gate.py --floors firmware/stack_floors.json m17link-lean=stack.txt ...` |
| Memory accounting of one image | `python tools/memory/analyze_firmware.py --build <build dir> --output <dir> --label <p>` |

Profile names keep their `m17link-` prefix, and build directories add another one:
`firmware/_work/pr/build/m17link-m17link-lean`.

**Do not commit while a reproducibility build runs.** The build identity (`RFOUNDRY_GIT_TIME`) is the commit time
of `HEAD`; a commit in the middle changes the identity, so the two builds differ.

## Gated profiles

CI (job `firmware`) builds `daily-rx-only-novoice` and `daily-rx-only`, then the RX+TX profiles `m17link-daily`,
`m17link-integration`, `m17link-experimental`, `m17link-lean` and `m17link-lean-net`. It stack-checks the RX+TX ones
and enforces the per-task floors in `firmware/stack_floors.json` (`tools/fwmatrix/stack_gate.py`). Only the
`daily-rx-only-novoice` image is kept as a workflow artifact (no TX path, no stock codec bytes); no RX+TX image is
uploaded. A floor is measured free bytes minus 32 B, and the UI task never below
384 B. Floors may only be lowered with a stack report that explains why.
