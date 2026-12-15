# Phase 17A isolated AES-256-CTR benchmarks (research only)

**Not part of any firmware, SDK, Studio or Gateway build. No radio frame, packet format or transport is modelled.**
Keys are published test keys (FIPS 197, SP 800-38A) or fixed synthetic patterns; no production key exists.

| File | What |
|---|---|
| `libs.lock` | pinned library sources (commit, licence) |
| `fetch_libs.sh` | clones them into `_work/src` (ignored) |
| `adapter.h`, `adapt_*.c` | one 3-function adapter per library (init, ctr, wipe) |
| `bench.c` | `kat` (FIPS 197 C.3, SP 800-38A F.5.5/F.5.6, partial block, in place), `xcheck`, `bench` |
| `config/` | Mbed TLS configs (default, ROM tables, ROM + fewer tables) and wolfCrypt settings |
| `build.sh host` / `build.sh csky` | x86-64 executables / ck803s partial links (`ld -r --gc-sections`) |
| `xcheck.py` | 200 synthetic cases + a 32-bit-carry case against pyca/cryptography |
| `size_report.py` | sizes and `-fstack-usage` from the ck803s objects |
| `results/` | the outputs used in `docs/phase17a/BENCHMARK_RESULTS.md` |

Reproduce:

```bash
sh fetch_libs.sh
sh build.sh host && python3 xcheck.py && for v in _work/host/*; do $v kat; $v bench 31; done
M17LINK_FW_WORK=/tmp/fw sh ../../../firmware/scripts/fetch_toolchain.sh
CSKY_BIN=/tmp/fw/toolchain/opt/csky-elf/bin sh build.sh csky && python3 size_report.py "$CSKY_BIN"
```

Classification: x86-64 timings are **HOST** measurements and say nothing about the DM-32UV's speed. ck803s figures
are **BUILD-SIZE EVIDENCE** (cross-compiled, never executed).
