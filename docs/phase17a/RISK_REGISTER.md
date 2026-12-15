# Phase 17A: risk register

Likelihood (L) and impact (I): 1 low … 5 high. Score = L × I. Owner = who decides or acts. Detail of each security
risk: [SECURITY_LIMITATIONS.md](SECURITY_LIMITATIONS.md).

| ID | Risk | L | I | Score | Mitigation direction | Owner | Status |
|---|---|---:|---:|---:|---|---|---|
| RK1 | Counter reuse after reboot, restore, clone or factory reset | 4 | 5 | **20** | Persisted reservation (RF DMR AES pattern), sender-unique prefix, block protected TX after restore | Design + reviewer | Open |
| RK2 | Key extracted from a radio (flash readout, DebugLink READ_MEM, JTAG) | 3 | 5 | **15** | Custody; re-key on loss; restricted DebugLink in protected profile; RAM-only key option | Owner (D3, D4) | Open |
| RK3 | Encrypted operation not permitted on the intended band | 4 | 5 | **20** | Written confirmation before any on-air use; protection off by default; TX rule unchanged | Owner (D2) | Open |
| RK4 | Location or text altered in transit (malleability) | 2 | 4 | 8 | D1: add a MAC / AEAD | Owner (D1) | Open |
| RK5 | Plaintext forwarded to Telegram or exported | 3 | 3 | 9 | D6: do not forward protected content; mark exports | Owner | Open |
| RK6 | Key leaked through logs, diagnostics, crash reports, screenshots | 2 | 5 | 10 | Redaction lists; audit every diagnostic path; tests that scan outputs for key bytes | Design | Open |
| RK7 | Silent cleartext fallback | 2 | 4 | 8 | UI rule r4; refuse protected send without key | Design | Concept only |
| RK8 | Stack overflow in the calling task (UI task 416 B free) | 3 | 4 | 12 | Run crypto in a task with measured headroom; stack gate extended | Firmware session | Open |
| RK9 | Library maintenance (BearSSL releases) / timing (Mbed TLS tables) | 2 | 3 | 6 | D7 with independent reviewer; pin and vendor sources with KATs | Owner + reviewer | Open |
| RK10 | Licence incompatibility (wolfCrypt GPL-3.0) | 1 | 4 | 4 | Do not use wolfCrypt | – | Closed by recommendation |
| RK11 | Interoperability confusion: protected items shown as unknown RAW by other M17 radios; SMS 0x05 cannot carry ciphertext | 4 | 2 | 8 | Document; keep SMS for unprotected text only | Design | Open |
| RK12 | M17 spec changes (four releases in 10 weeks) | 3 | 2 | 6 | Cite exact version; keep LSF encryption bits at 0 | Design | Open |
| RK13 | Users read "[P]" as "verified sender" | 3 | 3 | 9 | Wording rules (UX_CONCEPTS §1) | Design | Concept only |
| RK14 | Key compromise is retroactive (recordings) | 3 | 4 | 12 | Accept; shorter cryptoperiod (D11) | Owner | Open |
| RK15 | Host compromise (Studio PC, Pi, SDR PC) leaks key | 2 | 5 | 10 | Minimise key copies (D8); 0600 files; passphrase-protected Studio key file | Owner | Open |
| RK16 | Phase 16.1 memory changes erode the margin | 2 | 2 | 4 | Re-check MEMORY_FEASIBILITY against 16.1 reports | Next session | Open |
