# Phase 17A: benchmark methodology

Code: [research/phase17a/bench/](../../research/phase17a/bench/). Isolated from the radio firmware and the radio
protocol: no M17 frame, packet layout or transport is modelled, nothing is linked into a product build, nothing
talks to hardware. Inputs are published test keys or synthetic patterns. No production key exists.

## 1. What was measured

| Measurement | Where | Class |
|---|---|---|
| Known-answer tests: FIPS 197 C.3 (AES-256 block via CTR on a zero block), SP 800-38A F.5.5 and F.5.6 (CTR-AES256, 4 blocks), partial final block (37 B), in-place, counter restart per call | x86-64 | HOST |
| Cross-check: 200 synthetic cases (seed 17; lengths 0-823 B incl. 0, 1, 15, 16, 17, 31, 33, 80, 98, 112, 823) + one counter crossing the 32-bit boundary, against pyca/cryptography | x86-64 | HOST |
| Timing: key setup (1,000 per sample), CTR over 16 / 112 / 823 / 4,096 B; 31 samples per point, after warm-up; min, median, max, mean, coefficient of variation; **two independent runs** on different pinned cores | x86-64 | HOST |
| Context size (`sizeof`) | x86-64 and ck803s | HOST / BUILD-SIZE |
| Code, constants, static data per variant: partial link `ld -r --gc-sections` rooted at the adapter's entry points, `-Os`, `-ffunction-sections -fdata-sections` | ck803s | BUILD-SIZE EVIDENCE |
| Static stack: GCC `-fstack-usage` per function; deepest chain added by hand from the call graph | ck803s | BUILD-SIZE EVIDENCE (static, not a high-water mark) |

Lengths: 16 B = one block; 112 B = the largest VD message; 823 B = the largest M17 packet payload; 4 KiB = generic.
These lengths are generic buffer sizes, not packet layouts.

## 2. Environment

| Item | Value |
|---|---|
| CPU | Intel Xeon @ 2.10 GHz, 4 vCPU, virtualised cloud container (no control of frequency scaling or neighbours) |
| OS | Ubuntu 24.04.5 LTS, Linux 6.18.44, x86_64 |
| Host compiler | gcc 13.3.0, `-O2 -std=c99`, generic x86-64 (no `-march`) |
| Hardware AES on host | **Not used**: Mbed TLS `MBEDTLS_AESNI_C` off, wolfSSL `WOLFSSL_AESNI` off, BearSSL `x86ni` not built |
| Pinning | `taskset -c 2` (run 1), `taskset -c 3` (run 2) |
| Reference | Python 3.13.18, pyca/cryptography 50.0.1 |
| Cross compiler | csky-elf-gcc 14.2.0 from `firmware/upstream.lock` (`CSKY_IMAGE` layer sha256 `1375ddea…`, verified by `fetch_toolchain.sh` into a scratch directory, not `firmware/_work`) |
| Cross flags | `-mcpu=ck803s -mno-high-registers -msoft-float -Os -std=c99 -ffunction-sections -fdata-sections -fstack-usage` (the firmware's CPU flags) |

## 3. Libraries and configurations

| Variant | Source | Configuration |
|---|---|---|
| `mbedtls_default` | Mbed TLS v3.6.8 `82e69999` | `MBEDTLS_AES_C`, `MBEDTLS_CIPHER_MODE_CTR` |
| `mbedtls_rom` | same | + `MBEDTLS_AES_ROM_TABLES`, `MBEDTLS_BLOCK_CIPHER_NO_DECRYPT` |
| `mbedtls_rom_fewer` | same | + `MBEDTLS_AES_FEWER_TABLES` |
| `bearssl_ct` / `_small` / `_big` | BearSSL `7bea48e5` | `br_aes_<impl>_ctr_*` |
| `wolf_default` / `_small` / `_bitsliced` | wolfSSL v5.9.4-stable `3c5eead4` | `WOLFCRYPT_ONLY`, AES-256 + `WOLFSSL_AES_COUNTER`, no CBC/RNG; `WOLFSSL_AES_SMALL_TABLES` / `WC_AES_BITSLICED` |
| `tinyaes` | tiny-AES-c `23856752` | `AES256=1 CTR=1 CBC=0 ECB=0` |

Every adapter exposes the same 128-bit big-endian counter block (SP 800-38A). BearSSL's adapter refuses a message
whose block count would carry out of the low 32 bits (its API's limit).

## 4. Limits of this method

- **x86 timings are not DM-32UV performance.** Different ISA, caches, clock, memory; the CK803S runs from SPI flash
  through a cache. Only the relative ordering on x86 is informative, and even that changes on a CPU without large
  caches.
- **The VM is noisy.** Coefficients of variation of 1-65 % within a run and up to ≈ 120 % between the two runs'
  medians at single points (BENCHMARK_RESULTS §5). Treat timings as order of magnitude.
- **Sizes are partial links**, not a firmware delta: the final image cost also depends on LTO, inlining into
  callers and the application glue. They exclude libc functions every image already links.
- **Stack figures are static** (GCC's per-function frames plus a hand-added chain). Function pointers and
  interrupts are not included. Only a radio high-water reading is authoritative.
- **No ck803s execution.** No C-SKY emulator was available in this environment; no cycle counts exist.
