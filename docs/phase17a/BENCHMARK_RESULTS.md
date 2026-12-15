# Phase 17A: benchmark results

Method and environment: [BENCHMARK_METHODOLOGY.md](BENCHMARK_METHODOLOGY.md). Raw data:
[research/phase17a/bench/results/](../../research/phase17a/bench/results/). Run date 2026-12-15.

**Classification:** §1-§3 and §5 are **HOST** (x86-64, a virtual machine). §4 is **BUILD-SIZE EVIDENCE** for the
ck803s (cross-compiled, never executed). **Nothing here was measured on a DM-32UV.**

## 1. Known-answer tests (HOST)

All 10 variants pass all 6 checks (`results/kat.txt`): FIPS 197 C.3 (AES-256 block), SP 800-38A F.5.5 (CTR-AES256
encrypt), F.5.6 (decrypt), 37-byte partial block, in place, counter restart per call.

| Vector | Key | Counter block | Expected first ciphertext block |
|---|---|---|---|
| FIPS 197 C.3 | `000102…1f` | (plaintext) `00112233…eeff` | `8ea2b7ca516745bfeafc49904b496089` |
| SP 800-38A F.5.5 | `603deb10…0914dff4` | `f0f1f2f3…fcfdfeff` | `601ec313775789a5b7a7f504bbf3d228` |

The vectors were also checked independently: pyca/cryptography (OpenSSL) produced the same outputs.

## 2. Cross-check against pyca/cryptography (HOST)

200 synthetic cases (fixed seed 17, lengths 0-823 B) plus one case whose counter crosses the 32-bit boundary
(`results/xcheck.txt`):

| Variant | Ordinary cases identical | 32-bit carry case |
|---|---|---|
| Mbed TLS (3 configs), wolfCrypt (3 configs), tiny-AES-c | 200/200 | identical (128-bit increment) |
| BearSSL (ct, small, big) | 200/200 | **refused by the adapter**: BearSSL's API increments only 32 bits |

## 3. Finding: counter conventions differ

A 128-bit counter block can be incremented over all 128 bits (SP 800-38A's "standard incrementing function" applied
to the whole block; Mbed TLS, wolfCrypt, tiny-AES-c, OpenSSL/pyca) or over the low 32 bits after a 96-bit nonce
(BearSSL; also GCM's inc32). The two agree as long as no message's block counter wraps the low 32 bits. A design must
pin the format (recommended: 96-bit per-message nonce ‖ 32-bit block counter starting at a fixed value) so that a
BearSSL radio and a pyca host always agree.

## 4. Size and static stack on ck803s (BUILD-SIZE EVIDENCE)

`results/csky_size.csv`. Bytes. "Flash" = .text + .rodata + .data. "RAM" = .data + .bss (includes the context).

| Variant | .text | .rodata | Flash | RAM | Context | Largest frame | Sum of all frames (upper bound) | Undefined (libc) |
|---|---:|---:|---:|---:|---:|---:|---:|---|
| bearssl_ct | 2,244 | 34 | 2,278 | 248 | 248 | 584 | 1,352 | memmove |
| bearssl_small | 1,070 | 320 | 1,390 | 248 | 248 | 120 | 252 | memcpy memmove |
| bearssl_big | 1,242 | 1,344 | 2,586 | 248 | 248 | 80 | 212 | memcpy memmove |
| mbedtls_default | 2,728 | 8 | 2,736 | 9,028 | 280 | 576 | 848 | free memcpy memset |
| mbedtls_rom | 2,140 | 4,400 | 6,540 | 280 | 280 | 108 | 260 | free memcpy memset |
| mbedtls_rom_fewer | 2,224 | 1,328 | 3,552 | 280 | 280 | 96 | 248 | free memcpy memset |
| tinyaes | 722 | 271 | 993 | 256 | 256 | 56 | 112 | memcpy memmove |
| wolf_default | 4,936 | 4,156 | 9,092 | 300 | 292 | 68 | 220 | malloc realloc free memcmp memcpy memset strlen |
| wolf_small | 2,580 | 316 | 2,896 | 300 | 292 | 84 | 236 | as above |
| wolf_bitsliced | 12,350 | 30 | 12,380 | 123,176 | 123,172 | 2,060 | 5,548 | as above + `__ashldi3` |

Deepest chains (by hand from the `.su` files): BearSSL ct ≈ 720 B (`br_aes_ct_ctr_run` 584 →
`br_aes_ct_bitslice_encrypt` 44 → `br_aes_ct_bitslice_Sbox` 92; key schedule ≈ 660 B); Mbed TLS ROM+FEWER ≈ 212 B
(adapter 68 → `mbedtls_aes_crypt_ctr` 48 → `mbedtls_internal_aes_encrypt` 96). Context on x86-64
(`results/host_ctx.txt`): BearSSL 256, Mbed TLS 288, wolfCrypt 304 (bitsliced 123,184), tiny-AES 256.

Cross-check against published figures: BearSSL lists 3,604 B for `aes_ct` CTR code on its own reference target
(bearssl.org/constanttime.html); our 2,278 B partial link for ck803s `-Os` is the same order. tiny-AES-c's README
gives 1,171 B for CTR-only on ARM `-Os`; ours is 993 B.

## 5. Timing (HOST, x86-64; not DM-32UV performance)

Median of 31 samples; two runs on different pinned vCPUs. Key setup in ns; CTR in ns per byte.

| Variant | Key setup (ns, median r1 / r2) | 16 B | 112 B | 823 B | 4096 B (ns/B, median r1 / r2) |
|---|---|---|---|---|---|
| `bearssl-aes_big` | 129 / 153 | 5.6 / 8.9 | 6.7 / 6.4 | 6.5 / 8.7 | 5.8 / 8.6 |
| `bearssl-aes_ct` | 804 / 1,149 | 38.8 / 35.5 | 17.4 / 17.2 | 14.8 / 14.5 | 15.5 / 14.4 |
| `bearssl-aes_small` | 114 / 116 | 35.3 / 34.3 | 41.5 / 33.6 | 41.6 / 34.4 | 31.8 / 40.2 |
| `mbedtls-3.6.8-mbedtls_ctr_default` | 87 / 86 | 6.4 / 6.3 | 6.2 / 6.1 | 6.3 / 5.5 | 6.2 / 5.4 |
| `mbedtls-3.6.8-mbedtls_ctr_rom` | 88 / 68 | 6.3 / 4.7 | 6.1 / 5.3 | 6.2 / 5.5 | 6.2 / 6.1 |
| `mbedtls-3.6.8-mbedtls_ctr_rom_fewer` | 80 / 83 | 8.0 / 7.9 | 7.7 / 7.5 | 7.8 / 7.6 | 7.1 / 7.5 |
| `tiny-aes-c` | 87 / 105 | 29.5 / 30.0 | 29.5 / 21.6 | 29.6 / 20.8 | 30.3 / 21.0 |
| `wolfcrypt-5.9.4-bitsliced` | 125,244 / 193,862 | 665.3 / 817.0 | 731.0 / 808.4 | 650.6 / 678.5 | 593.6 / 596.3 |
| `wolfcrypt-5.9.4-default` | 103 / 105 | 6.7 / 14.8 | 5.5 / 6.6 | 4.9 / 5.5 | 4.7 / 5.3 |
| `wolfcrypt-5.9.4-small` | 110 / 107 | 20.2 / 28.8 | 19.4 / 24.5 | 18.3 / 25.1 | 17.8 / 17.7 |

| Variant | point | CV run 1 % | CV run 2 % | median r2 vs r1 |
|---|---|---|---|---|
| `wolfcrypt-5.9.4-default` | ctr 16 B | 11.65 | 0.62 | +121.2 % |
| `bearssl-aes_big` | ctr 16 B | 41.38 | 24.43 | +58.3 % |
| `wolfcrypt-5.9.4-bitsliced` | key_setup 0 B | 12.60 | 31.40 | +54.8 % |
| `bearssl-aes_big` | ctr 4096 B | 9.72 | 20.34 | +48.5 % |
| `bearssl-aes_ct` | key_setup 0 B | 7.47 | 12.29 | +42.9 % |
| `wolfcrypt-5.9.4-small` | ctr 16 B | 28.50 | 3.06 | +42.5 % |

Largest run-to-run differences of the median are shown in the second table: the environment is a shared VM, so
only differences of several times are meaningful.

What the timings show (ordering only):
- Table-based AES (Mbed TLS, wolfCrypt default, BearSSL big) ≈ 5-8 ns/B; constant-time BearSSL `aes_ct` ≈ 14-17 ns/B
  on long buffers (≈ 2-3 × slower); byte-oriented implementations (tiny-AES, BearSSL small) ≈ 20-40 ns/B.
- BearSSL `aes_ct` key setup is ≈ 10 × slower than table-based setup (0.8-1.1 µs vs ≈ 0.1 µs). Expanding once per
  key load, not per message, avoids it.
- wolfCrypt's bitsliced mode is ≈ 100 × slower and its context is 123 KB: unusable here.
- At these rates every candidate handles a 112-byte message in under 2 µs on the host. On the CK803S, the absolute
  numbers are UNKNOWN (no emulator, no radio). The order-of-magnitude bound in MEMORY_FEASIBILITY §3 is an estimate.

## 6. Not measured (needs the radio or a cycle-accurate model)

AES cycles per byte on the CK803S; stack high-water during a real call; heap impact; timing variation through the XIP
cache; interaction with the audio and modem tasks; power consumption.
