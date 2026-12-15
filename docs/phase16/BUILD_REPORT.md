# Phase 16B — build report

Every number on this page comes from a host build: the pinned toolchain in a development container. Nothing was
flashed. RadioFoundry pin unchanged: main `606f3fe`, PR 1593 `56417e3` (`firmware/upstream.lock`). Compiler:
`csky-elf-gcc (GCC) 14.2.0`. Flash region 901,120 B, RAM 211,456 B.

## 1. Full matrix (run 1)

Command:

```bash
python tools/fwmatrix/profile_matrix.py --build --json docs/phase16/data/build_matrix_run1.json
```

Repository commit `75e34ac`, with 3 tracked files modified at the time: application sources, none of them firmware inputs. Data: [build_matrix_run1.json](data/build_matrix_run1.json).

The stack columns show free bytes after the deepest static call chain and the 128 B margin (`make stack-check`).

| Profile | Built | Warnings | Flash B | Flash % | RAM B | RAM % | RAM free | Stack fits | UI free | dmrrf free |
|---|---|---|---|---|---|---|---|---|---|---|
| `m17link-lean` | yes | 0 | 642,520 | 71.30 | 164,632 | 77.86 | 46,824 | yes | 416 | 116 |
| `m17link-lean-net` | yes | 0 | 670,604 | 74.42 | 174,168 | 82.37 | 37,288 | yes | 416 | 116 |
| `m17link-integration` | yes | 0 | 758,716 | 84.20 | 184,520 | 87.26 | 26,936 | yes | 416 | 76 |
| `m17link-daily` | yes | 0 | 683,320 | 75.83 | 183,720 | 86.88 | 27,736 | yes | 416 | 76 |
| `m17link-experimental` | yes | 0 | 759,248 | 84.26 | 184,528 | 87.27 | 26,928 | yes | 404 | 76 |
| `m17link-c1a` | yes | 0 | 686,780 | 76.21 | 184,208 | 87.11 | 27,248 | yes | 416 | 76 |
| `m17link-c1a-ramfft` | yes | 0 | 686,776 | 76.21 | 185,368 | 87.66 | 26,088 | yes | 416 | 76 |
| `m17link-msg-long` | yes | 0 | 683,680 | 75.87 | 186,640 | 88.26 | 24,816 | yes | 412 | 76 |
| `daily-rx-only` | yes | 0 | 587,540 | 65.20 | 173,000 | 81.81 | 38,456 | yes | 428 | 456 |
| `daily-rx-only-novoice` | yes | 0 | 549,220 | 60.95 | 165,016 | 78.04 | 46,440 | yes | 428 | 456 |
| `daily` | yes | 0 | 597,592 | 66.32 | 173,344 | 81.98 | 38,112 | yes | 428 | 452 |
| `daily-no-kiss` | yes | 0 | 582,880 | 64.68 | 166,704 | 78.84 | 44,752 | yes | 428 | 452 |
| `daily-aprs` | yes | 0 | 635,044 | 70.47 | 179,648 | 84.96 | 31,808 | yes | 488 | 452 |
| `baseline` | yes | 0 | 795,924 | 88.33 | 188,632 | 89.21 | 22,824 | yes | 184 | 452 |
| `lab-rx-only` | yes | 0 | 797,348 | 88.48 | 185,936 | 87.93 | 25,520 | yes | 396 | 456 |
| `m17-voice` | yes | 0 | 813,420 | 90.27 | 192,064 | 90.83 | 19,392 | yes | 180 | 452 |
| `m17-voice-packet` | yes | 0 | 824,548 | 91.50 | 194,136 | 91.81 | 17,320 | yes | 396 | 452 |
| `m17-full-exp` | yes | 0 | 865,932 | 96.10 | 199,912 | 94.54 | 11,544 | yes | 396 | 452 |
| `m17link-daily-5b` | yes | 0 | 597,816 | 66.34 | 173,472 | 82.04 | 37,984 | yes | 428 | 452 |
| `m17link-experimental-5b` | yes | 0 | 648,348 | 71.95 | 179,864 | 85.06 | 31,592 | yes | 404 | 452 |

- **20/20 built, 0 warnings, 0 errors.** Every task's stack fits in every profile.
- `baseline` and `m17-voice` have 184 B and 180 B UI free. They are lab trees: upstream RadioFoundry PR 1593 with M17 compiled out, or without the M17Link overlays. The 384 B UI gate (Phase 11.11) and the regression floors apply to the M17Link profiles only, so these two are not gated. Their UI stack was not investigated in Phase 16; they are not candidates for a radio.
- `firmware/stack_floors.json` gates seven profiles: daily-rx-only, daily-rx-only-novoice, m17link-daily, m17link-experimental, m17link-integration, m17link-lean, m17link-lean-net ([STACK_REPORT.md](STACK_REPORT.md)).
- The `lean-net` row above is still the two-connection build. The Phase 16 profile (`TCP_CONNS=1`, commit `ae22a1f`) measures:
  - flash 670,080 B (74.36 %), RAM 172,688 B (81.67 %): −524 B flash and −1,480 B RAM;
  - `host` stack free 912 B (was 904), every other task unchanged.

## 2. Reproducibility

`firmware/lean/build_lean.sh --twice <profiles>` builds each profile, cleans the build directory, builds it again
and compares the SHA-256 of the two images. Records: [data/reproducibility/](data/reproducibility/m17link-lean.txt).

The image hash depends on the repository commit and on its commit time (`RFOUNDRY_GIT_TIME`). So images from
different commits differ by design (for example, run 1 above against the records below). Within one commit, both
builds must be identical.

### Final run: clean checkout of `cdc5df2`

Command, run with no uncommitted or modified tracked files and with no commit during the build:

```bash
firmware/lean/build_lean.sh --twice m17link-lean m17link-lean-net m17link-integration daily-rx-only-novoice
```

| Profile | Modified tracked files | Flash B (%) | RAM B (%) | SHA-256 (both builds) | Reproducible |
|---|---|---|---|---|---|
| m17link-lean | 0 | 642,520 (71.30) | 164,632 (77.86) | `706ced635d78a731…` | yes |
| m17link-lean-net (1 TCP) | 0 | 670,080 (74.36) | 172,688 (81.67) | `b3a5799f528a87b6…` | yes |
| m17link-integration | 0 | 758,716 (84.20) | 184,520 (87.26) | `a90330e5894cacb5…` | yes |
| daily-rx-only-novoice | 0 | 549,220 (60.95) | 165,016 (78.04) | `8d68a162c7df02c1…` | yes |

The full hashes, make variables and toolchain are in the record files. Sizes match run 1 to the byte, except lean-net, which changed by design (one TCP connection).

`m17link-daily.txt` is an earlier record (`78cac42`, 7 modified tracked files, all application sources). It shows the
same reproducibility, but it is not a clean-checkout record.

These are reproducible builds of a commit on the integration branch. They are **not** release candidates: a
candidate is built from the release commit on `release/*` ([RELEASE_PROCESS.md](../development/RELEASE_PROCESS.md)),
and no image is published.

## 3. Not verified

- None of these images was flashed in Phase 16. Hardware state: [HARDWARE_CHECKLIST.md](HARDWARE_CHECKLIST.md).
- The weekly workflow `long.yml` repeats the reproducibility check on a GitHub runner, from a clean checkout.
