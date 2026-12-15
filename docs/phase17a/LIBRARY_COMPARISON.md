# Phase 17A: AES-256-CTR library comparison

Checked 2026-12-15 from primary sources (project sites, release pages, licence files, advisories) and, for the four
built libraries, from source at the pinned commits in `research/phase17a/bench/libs.lock`. "VERIFIED" = read in the
source or on the project's own page; "REPORTED" = from the project's page as fetched by this session's web research,
not re-read in source; "UNSURE" = not confirmed.

No custom AES implementation is proposed.

## 1. Ranked result

| Rank | Library | Verdict |
|---|---|---|
| **1** | **BearSSL `aes_ct` (MIT)** | Strongest candidate **for the radio**, with conditions: constant-time bitsliced AES, 2.3 KB, MIT, small enough to review line by line (≈ 670 lines). Conditions: last tagged release is 0.6 (2018, "beta"), one principal maintainer, no formal advisory process; ≈ 0.7 KB stack; 32-bit CTR counter in its API |
| **2** | **Mbed TLS 3.6 LTS / TF-PSA-Crypto 1.1 LTS (Apache-2.0 OR GPL-2.0-or-later)** | Strongest **maintenance and security process** (LTS branches, advisories, CVEs, Trusted Firmware governance). Its built-in AES is table-based and documented as not protected against timing attacks; ROM tables on flash-executing devices are the subject of an advisory (§3). 3.6 LTS ends 28 March 2027; 4.x / TF-PSA-Crypto removes `mbedtls/aes.h` in favour of the PSA API, whose code size was not measured |
| 3 | RadioFoundry's in-tree AES-256 (`core/dmr/dmrAes.c`, MIT) | Already in the integration image (760 B). Written from FIPS 197 by the upstream authors, table-based, "not hardened against timing" by its own spec, not independently reviewed, not in lean. Not recommended as the primary path; useful as a size reference |
| – | wolfCrypt 5.9.4 | Technically capable (CTR, small tables 2.9 KB) but **GPL-3.0** since 5.8.2 (or a commercial licence): incompatible with this MIT project's distribution model without a paid licence; its constant-time bitsliced option needs 123 KB of RAM on this target |
| – | tiny-AES-c | Smallest (1.0 KB) and passes the vectors, but no security process, not constant-time, not a vetted library: reference point only |
| – | TinyCrypt (Intel) | Archived 5 Mar 2024; **AES-128 only** |
| – | libsodium | AES only as AES-256-GCM with AES-NI/ARMv8 crypto; no AES-CTR; nothing usable on the CK803S |
| – | Monocypher | No AES |
| – | Oberon ocrypto / Oberon PSA Crypto | Separate commercial licence; Nordic fork licensed for Nordic chips only |
| – | libtomcrypt | Unlicense, has `LTC_CTR_MODE`, `LTC_NO_TABLES`; last release v1.18.2 (2018, UNSURE); not built in this session |

**Host side (Studio, Home Station, SDR receiver):** pyca/`cryptography` (Apache-2.0 OR BSD-3-Clause; 51.0.1 released
4 Dec 2026, REPORTED; 50.0.1 used here), `Cipher(algorithms.AES256(key), modes.CTR(counter_block))`. It uses the
platform's OpenSSL, constant-time AES-NI on x86 and ARMv8 crypto on the Raspberry Pi 5 (INFERRED; not measured on a Pi).

**Recommendation.** Use BearSSL `aes_ct` on the radio and pyca/`cryptography` on hosts, **only after** an
independent reviewer accepts the BearSSL maintenance situation. Mbed TLS (ROM + FEWER tables) is the fallback, if
the owner and the reviewer judge that a better security process outweighs constant-time behaviour. That trade-off is
reasonable either way, because on this radio a physical attacker can read the key directly (SECURITY_LIMITATIONS
L6), so a timing side channel is a secondary risk. It is still worth avoiding when the constant-time option costs only
≈ 0.5 KB of extra stack.

## 2. Criteria table

| Criterion | BearSSL `aes_ct` | Mbed TLS 3.6.8 (ROM+FEWER) | wolfCrypt 5.9.4 (small) | tiny-AES-c |
|---|---|---|---|---|
| AES-256-CTR | `br_aes_ct_ctr_init/run` (VERIFIED) | `mbedtls_aes_crypt_ctr` (VERIFIED) | `wc_AesCtrEncrypt` (VERIFIED) | `AES_CTR_xcrypt_buffer` (VERIFIED) |
| KAT FIPS 197 C.3, SP 800-38A F.5.5/F.5.6 (this session) | PASS | PASS | PASS | PASS |
| Cross-check vs pyca, 200 synthetic cases | 200/200; 32-bit carry refused by adapter | 200/200; carry matches | 200/200; carry matches | 200/200; carry matches |
| ck803s flash / static RAM (MEASURED-BUILD) | 2,278 / 248 | 3,552 / 280 | 2,896 / 300 | 993 / 256 |
| Deepest static stack (by hand) | ≈ 720 B | ≈ 212 B | ≈ 236 B | ≈ 112 B |
| Constant time | **Yes** (bitsliced; bearssl.org/constanttime.html) | **No** (tables; advisory §3) | Small tables: reduced, not constant; bitsliced: yes but 123 KB RAM | No (S-box lookups) |
| Licence | MIT | Apache-2.0 OR GPL-2.0-or-later | GPL-3.0 (or commercial) | Unlicense |
| Licence fit with this MIT repository and its firmware images | Good | Good (choose Apache-2.0; NOTICE obligations) | **Poor**: firmware would become GPL-3.0 | Good |
| Maintenance | Git commits to 2026-04-06; last release 0.6 (2018-08-14) | LTS 3.6 to 2027-03-28; 4.1 LTS to ≥ 2029-03 | Releases every few months; 5.9.4 on 2026-09-25 | No releases; README-level project |
| Security process | Informal | Advisories, CVEs, SECURITY.md | Vulnerability page, CVEs | None |
| AES-related advisory history | None found (UNSURE) | Timing of built-in AES with ROM tables (2026-11 advisory, REPORTED); Spectre-PHT on HW AES; AESNI detection race (CVE-2025-52496) | CVE-2024-1543 (T-table side channel), RISC-V cache timing (5.6.2) | – |
| Excluding unrelated code | Per-file; only 4 sources + codec helpers needed | Config macros (`MBEDTLS_AES_C`, `MBEDTLS_CIPHER_MODE_CTR`, `MBEDTLS_AES_ROM_TABLES`, `MBEDTLS_AES_FEWER_TABLES`, `MBEDTLS_BLOCK_CIPHER_NO_DECRYPT`) | `user_settings.h` (`WOLFSSL_AES_COUNTER`, `NO_AES_CBC`, …); pulls `malloc/realloc/strlen` symbols | Macros `AES256 CTR CBC ECB` |
| Dependencies | `memcpy/memmove` | `memcpy/memset`, `free` symbol (unused path) | `malloc/realloc/free/memcmp/strlen` symbols | `memcpy/memmove` |
| Compiler compatibility (csky-elf-gcc 14.2.0, ck803s, soft float) | Builds, no change | Builds, no change | Builds, no change | Builds, no change |
| Suitability for independent review | **High** (≈ 670 lines in the 4 files needed) | Medium (`aes.c` 2,356 lines, many config branches) | Medium-low (`aes.c` 22,241 lines) | High, but nothing to rely on |
| Official vectors in its own tests | UNSURE | Self-test uses RFC 3686 **AES-128** CTR vectors only (REPORTED) | SP 800-38A `ctr256` vectors (REPORTED) | SP 800-38A F.5.5 (REPORTED) |

## 3. Notes and unresolved questions

- **Mbed TLS timing advisory (2026-11, "AES ROM tables").** Reported by this session's web research from
  `mbed-tls.readthedocs.io/en/latest/security-advisories/mbedtls-security-advisory-2026-11-aes-rom-tables/`:
  the built-in block ciphers are not protected against timing attacks, and devices that execute code from flash
  with `MBEDTLS_AES_ROM_TABLES` can leak the key to an external timing observer; no fix, workarounds only. The
  exact CVE identifier given there (CVE-2026-115492) should be re-read before it is quoted elsewhere. This is
  directly relevant: the DM-32UV executes from SPI flash through a cache.
- **BearSSL counter width.** Its CTR API takes a 96-bit IV and a 32-bit counter. A design using BearSSL on the radio
  and pyca on hosts must define the counter block as 96-bit nonce ‖ 32-bit block counter and keep every message's
  block count far below 2^32 (trivially true for ≤ 823 B). Then both conventions agree (§BENCHMARK_RESULTS 3).
- **Mbed TLS 4.x / PSA.** Not measured. If a long-lived LTS is required past March 2027, the PSA cipher path's code
  and RAM cost on ck803s must be measured before choosing it.
- **Licensing questions (unresolved).**
  1. Mbed TLS under Apache-2.0: a NOTICE/attribution entry in `THIRD_PARTY_NOTICES.md` and the image notices; no
     conflict with MIT expected. To be confirmed by the owner.
  2. wolfCrypt: GPL-3.0 would apply to any firmware image that links it. The image already contains LGPL-2.1 Codec 2
     parts handled by a relink kit; adding GPL-3.0 would change the distribution terms of the whole image. Not
     recommended without legal advice or a commercial licence.
  3. BearSSL: MIT, no conflict.
- **Export control.** Including a cryptographic library in published firmware may matter for export rules
  (REGULATORY_REVIEW §4); this is independent of which library is chosen.
