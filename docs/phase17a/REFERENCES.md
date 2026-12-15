# Phase 17A: references

Accessed 2026-12-15 unless stated. "Read in source" = opened at the pinned commit in this session.

## Standards (NIST, ITU, M17)

| Ref | Document | Date / version | Link |
|---|---|---|---|
| S1 | NIST FIPS 197, Advanced Encryption Standard (AES), FIPS 197-upd1 (editorial update) | 2001; upd1 9 May 2023 | https://csrc.nist.gov/pubs/fips/197/final (DOI 10.6028/NIST.FIPS.197-upd1) |
| S2 | NIST SP 800-38A, Recommendation for Block Cipher Modes of Operation (CTR §6.5, counter blocks App. B, vectors F.5.5/F.5.6) | Dec 2001 | https://csrc.nist.gov/pubs/sp/800/38/a/final |
| S3 | NIST decision to revise SP 800-38A | Apr 2023 | https://csrc.nist.gov/News/2023/decision-to-revise-nist-sp-800-38a |
| S4 | NIST SP 800-38A Rev. 1 initial public draft (reported; page returned 503 when fetched) | 9 Dec 2026, comments to 29 Jan 2027 | https://csrc.nist.gov/news/2026/nist-releases-sp-800-38ar1-ipd-for-comments |
| S5 | NIST SP 800-38B (CMAC), SP 800-38C (CCM), SP 800-38D (GCM) | 2005-2007 | https://csrc.nist.gov/publications/sp800 |
| S6 | NIST SP 800-57 Part 1 Rev. 5, Recommendation for Key Management | May 2020 | https://csrc.nist.gov/pubs/sp/800/57/pt1/r5/final |
| S7 | M17 Protocol Specification Part I: Air Interface v2.2.0 | 9 Dec 2026 | https://spec.m17project.org/files/M17_spec.pdf ; source https://github.com/M17-Project/M17_spec |
| S8 | ITU-R WP5A, ITU-R texts relating to the amateur services (RR 25.2A) 5A/TEMP/141 | 21 May 2026 | https://www.itu.int/dms_pub/itu-r/oth/0a/06/R0A060000670001MSWE.docx |

## Libraries

| Ref | Item | Link |
|---|---|---|
| L1 | Mbed TLS v3.6.8 (source read; BRANCHES.md: 3.6 LTS to March 2027, 4.1 LTS to March 2029) | https://github.com/Mbed-TLS/mbedtls (commit 82e69999) |
| L2 | Mbed TLS security advisories index; 2026-11 AES ROM tables advisory (reported) | https://mbed-tls.readthedocs.io/en/latest/security-advisories/ |
| L3 | TF-PSA-Crypto 1.0 migration guide (aes.h removed) | https://github.com/Mbed-TLS/TF-PSA-Crypto/blob/development/docs/1.0-migration-guide.md |
| L4 | BearSSL (source read, commit 7bea48e5); constant-time notes and sizes | https://bearssl.org/ ; https://bearssl.org/constanttime.html |
| L5 | wolfSSL v5.9.4-stable (source and LICENSING read: GPL-3.0); vulnerabilities page | https://github.com/wolfSSL/wolfssl ; https://www.wolfssl.com/docs/security-vulnerabilities/ |
| L6 | tiny-AES-c (source read, commit 23856752) | https://github.com/kokke/tiny-AES-c |
| L7 | TinyCrypt (archived 5 Mar 2024, AES-128 only) | https://github.com/intel/tinycrypt |
| L8 | libsodium AES-256-GCM (hardware only) | https://doc.libsodium.org/secret-key_cryptography/aead/aes-256-gcm |
| L9 | Monocypher | https://monocypher.org/ |
| L10 | Oberon PSA Crypto (Nordic fork licence) | https://github.com/nrfconnect/sdk-oberon-psa-crypto |
| L11 | libtomcrypt | https://github.com/libtom/libtomcrypt |
| L12 | pyca/cryptography (AES256, CTR) | https://cryptography.io/en/latest/hazmat/primitives/symmetric-encryption/ ; https://pypi.org/project/cryptography/ |

## Regulatory (Israel)

| Ref | Item | Link |
|---|---|---|
| G1 | MoC amateur examination sample questions, grade C | https://www.gov.il/BlobFolder/service/radio-amateurs-certificates/he/RadioAmateur_Sample%20questions%20in%20the%20examination%20of%20the%20Ministry%20of%20Communications%20for%20a%20third-degree%20radio%20amateur.pdf |
| G2 | תקנות הטלגרף האלחוטי (רשיונות, תעודות ואגרות), תשמ"ז-1987 | https://he.wikisource.org/wiki/תקנות_הטלגרף_האלחוטי_(רשיונות,_תעודות_ואגרות) ; https://www.nevo.co.il/law_html/law01/164_010.htm |
| G3 | פקודת הטלגרף האלחוטי [נוסח חדש], תשל"ב-1972 | https://he.wikisource.org/wiki/פקודת_הטלגרף_האלחוטי |
| G4 | תקנות הטלגרף האלחוטי (אישורי התאמה), תשפ"א-2021 (PMR446 item 43) | https://www.nevo.co.il/law_html/law01/502_483.htm |
| G5 | Private wireless licence service page (403 to the fetcher) | https://www.gov.il/he/service/request-private-wireless-connection |
| G6 | Shibolet: revocation of the Encryption Order (26 Nov 2025) | https://www.shibolet.com/en/revocation-of-the-encryption-order/ |
| G7 | Pearl Cohen: new encryption regime (27 Nov 2025) | https://www.pearlcohen.com/israel-begins-transition-to-a-new-regime-regulating-encryption/ |

## Repository and upstream sources (read-only)

| Ref | Item |
|---|---|
| R1 | `docs/planning/PHASE17_SECURITY_DESIGN.md`, `docs/architecture/FUTURE_CAPABILITIES.md`, `ROADMAP.md` |
| R2 | `docs/hardware/HARDWARE_PROFILE.md`, `docs/hardware/dm32_identity.json`, `firmware/upstream.lock` |
| R3 | `docs/phase16/MEMORY_REPORT.md`, `docs/phase16/STACK_REPORT.md`, `docs/memory/FUTURE_FEATURE_BUDGET.md`, `firmware/memory/budgets.json`, `docs/memory/EXTERNAL_FLASH.md` |
| R4 | `firmware/host_interface/m17_tnc.c`, `firmware/host_interface/m17link_port.c`, `core/src/m17_rx.c`, `sdr/m17link_sdr/decoder.py`, `host/sdk/python/m17link/{bearer,cps}.py` |
| R5 | `docs/protocol/M17LINK_VD.md`, `docs/architecture/MESSENGER.md`, `docs/architecture/DATA_FLOW.md` |
| R6 | `docs/home-station/SECURITY.md`, `docs/station-map/PRIVACY.md` |
| R7 | RadioFoundry `606f3fe3`: `docs/spec/hardware-dm32.md`, `docs/spec/modem-hrc7000.md`, `docs/spec/debuglink.md`, `docs/spec/dmr-voice.md` §5.1, `core/dmr/dmrAes.c`, `core/settings/settings.h`, `platform/hrc7000/mem_window.h`, `config/features.mk`, `boards/dm32/memory.ld` |
