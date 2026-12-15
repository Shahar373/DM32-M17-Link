# Phase 17A: executive summary

**Research only. Nothing was implemented, enabled, flashed or transmitted. No key was generated.**
Branch `docs/phase17a-security-research` from `develop` at `4f93987`. Hebrew report: [REPORT_HE.md](REPORT_HE.md).

## Bottom line

AES-256-CTR for text and location content **fits the DM-32UV comfortably in flash and RAM** and is available in
vetted libraries. The confidentiality goal, however, rests on two things this radio does not yet support, and on one
legal question:

1. **Counter uniqueness** across every radio, reboot, restore and clone, on a chip with **no documented random-number
   generator** and an application that **does not persist anything today**.
2. **Key custody**: the key would sit in **readable external flash and RAM** (unauthenticated DebugLink memory reads
   over the programming cable; no secure storage). Anyone holding a radio for a few minutes can obtain the network
   key, and with it every recorded message.
3. **Regulation**: on Israeli amateur frequencies, the available evidence (MoC exam material, licence conditions
   referenced there, ITU RR 25.2A) indicates encryption is **not permitted**.

Ready for a **design phase on paper and host**; **not** ready for radio implementation or on-air use.

## Key findings

| Area | Finding | Basis |
|---|---|---|
| CPU | HR_C7000 SoC, **C-SKY CK803S** @ 168 MHz (not ARM; an older note about STM32F4 does not apply) | RF source, repository |
| Hardware crypto | No AES engine, no RNG documented; ALPU-MP chip is a vendor anti-copy authenticator, not usable | RF documents |
| Library cost (ck803s) | BearSSL `aes_ct` 2,278 B flash / 248 B RAM; Mbed TLS ROM+FEWER 3,552 / 280 | MEASURED-BUILD |
| Whole feature | ≈ 6-11 KB flash, ≈ 0.5 KB RAM, + 0.2-0.7 KB stack: < 5 % of lean's spendable flash | ESTIMATED |
| Binding constraint | Task stack / heap headroom (UI task 416 B free; heap one reading 6,776 B) | Repository |
| Correctness | 10 library variants pass FIPS 197 / SP 800-38A vectors; 200/200 synthetic cases match pyca | MEASURED (host) |
| Pitfall found | BearSSL increments a 32-bit counter, others 128-bit: the counter format must be pinned | MEASURED (host) |
| M17 2.2.0 | AES only for streams; packets with encryption bits must be discarded; SMS 0x05 cannot carry ciphertext | Spec |
| Recommendation | BearSSL `aes_ct` on the radio (conditional), pyca on hosts; Mbed TLS LTS as fallback; not wolfCrypt (GPL-3.0) | LIBRARY_COMPARISON |
| Precedent | RadioFoundry's DMR AES already persists an IV reservation in its settings record: reusable pattern | RF source |

## Owner decisions requested

D1 CTR only vs CTR + MAC/AEAD · D2 legal path · D3 accept key custody limits · D4 DebugLink in protected profiles ·
D5 counter persistence · D6 Telegram/exports · D7 library · D8 who decrypts · D9 profiles · D10 amend the older
security design · D11 cryptoperiod. Details: [OPEN_QUESTIONS.md](OPEN_QUESTIONS.md).

## Documents

[MASTER_CHECKLIST](MASTER_CHECKLIST.md) · [REQUIREMENTS](REQUIREMENTS.md) · [REPOSITORY_AUDIT](REPOSITORY_AUDIT.md) ·
[AES256_CTR_RESEARCH](AES256_CTR_RESEARCH.md) · [HARDWARE_CAPABILITIES](HARDWARE_CAPABILITIES.md) ·
[MEMORY_FEASIBILITY](MEMORY_FEASIBILITY.md) · [LIBRARY_COMPARISON](LIBRARY_COMPARISON.md) ·
[BENCHMARK_METHODOLOGY](BENCHMARK_METHODOLOGY.md) · [BENCHMARK_RESULTS](BENCHMARK_RESULTS.md) ·
[SECURITY_LIMITATIONS](SECURITY_LIMITATIONS.md) · [KEY_MANAGEMENT_REVIEW](KEY_MANAGEMENT_REVIEW.md) ·
[APPLICATION_BOUNDARIES](APPLICATION_BOUNDARIES.md) · [M17_STANDARD_REVIEW](M17_STANDARD_REVIEW.md) ·
[REGULATORY_REVIEW](REGULATORY_REVIEW.md) · [UX_CONCEPTS](UX_CONCEPTS.md) · [OPEN_QUESTIONS](OPEN_QUESTIONS.md) ·
[RISK_REGISTER](RISK_REGISTER.md) · [FEASIBILITY_CONCLUSION](FEASIBILITY_CONCLUSION.md) ·
[INTEGRATION_REQUESTS](INTEGRATION_REQUESTS.md) · [REFERENCES](REFERENCES.md) · [HANDOFF](HANDOFF.md) ·
[RESEARCH_DASHBOARD.html](RESEARCH_DASHBOARD.html) · [ui-concepts/](ui-concepts/index.html)
