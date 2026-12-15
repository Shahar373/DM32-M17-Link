# Phase 17A: feasibility conclusion

The owner's preference for AES-256-CTR is treated as a requirement, not as evidence that the design requirements are
met. Labels: **MEASURED** (this session, host or build), **REPOSITORY** (recorded earlier), **ESTIMATED**,
**UNKNOWN**.

| # | Question | Answer |
|---|---|---|
| 1 | Is AES-256-CTR supported by suitable existing embedded libraries? | **Yes.** BearSSL (`aes_ct`), Mbed TLS 3.6 LTS and wolfCrypt implement it; all build unmodified for ck803s and pass FIPS 197 C.3 and SP 800-38A F.5.5/F.5.6 (MEASURED, host). wolfCrypt is excluded on licence (GPL-3.0) |
| 2 | Which hardware capabilities are confirmed? | C-SKY CK803S toolchain target (builds and runs); flash chips and their full readability (operator backups); 901,120 B app flash / 211,456 B app RAM (linker script). From RF documents (not re-measured): 168 MHz, 288 KB SRAM, RTC with coin cell, DebugLink `READ_MEM` over all SRAM |
| 3 | Which remain unknown? | Hardware AES (none documented), hardware RNG (none documented), usable entropy, eFuse function, JTAG reachability, AES speed and stack high-water on the radio, RTC behaviour across power removal (HARDWARE_CAPABILITIES §3) |
| 4 | Is the memory budget likely sufficient? | **Yes for flash and static RAM** in lean, lean-net and integration, with the 32 KiB / 8 KiB reserve untouched. **Stack/heap headroom is the real constraint** and is unmeasured on hardware |
| 5 | Expected RAM and flash costs | Library 1.4-3.6 KB flash, 248-280 B RAM (MEASURED-BUILD); whole feature ≈ 6-11 KB flash, ≈ 0.4-0.5 KB static RAM, plus ≈ 0.2-0.7 KB of stack on the calling task, possibly ≈ 1 KB from the heap (ESTIMATED) |
| 6 | Measured vs estimated | Measured: library code/constants/context/static frames on ck803s; host KATs, cross-check, timings. Estimated: application glue, UI, provisioning, task-stack headroom, CPU time on the radio. Repository: RF AES core 760 B (Phase 15A) |
| 7 | Strongest library candidate | **BearSSL `aes_ct`** (MIT, constant-time, 2.3 KB, ≈ 670 lines to review), conditional on an independent reviewer accepting its maintenance status; **Mbed TLS 3.6/4.x LTS** (ROM + FEWER tables) as the alternative with a stronger security process but table-based timing behaviour. Host: pyca/`cryptography` |
| 8 | Risks from confidentiality-only protection | No integrity (positions can be shifted without the key), no sender authentication, no replay protection, no wrong-key detection, metadata and length visible, no forward secrecy (SECURITY_LIMITATIONS) |
| 9 | Risks that undermine confidentiality itself | Counter reuse (reboot, restore, clone, factory reset); key extraction from any radio or host; plaintext leaving via Telegram/exports/logs; silent fallback to cleartext; implementation defects (counter width, buffers) |
| 10 | Problems from a single shared key | One lost device compromises everyone and all recorded history; every member can impersonate every other; re-keying needs every device by cable; disjoint counter spaces must be managed for all senders |
| 11 | Unresolved practical questions | OPEN_QUESTIONS Q1-Q14: task placement, counter persistence and restore detection, sender prefix, indicator format for old firmware, key check value, Telegram behaviour, profiles |
| 12 | What needs physical hardware validation | Cycles/byte, stack high-water and heap under load, entropy sources, settings-store write behaviour for the counter, RTC behaviour, DebugLink/JTAG exposure, timing through the XIP cache |
| 13 | What needs regulatory confirmation | Whether any licence category the owner holds or can obtain permits enciphered text/data, on which frequencies; whether payload-level encryption under an LSF that says "none" is acceptable; export of firmware with AES (REGULATORY_REVIEW §5) |
| 14 | What needs independent cryptographic review | The counter/nonce scheme across devices and restores; the CTR-only decision vs a MAC; the key provisioning path; the library choice; the UI wording; any key check value |
| 15 | Is the project ready for a subsequent design phase? | **Yes, for a paper-and-host design phase (17B design), under conditions. No, for implementation on a radio or any on-air use.** Conditions: owner decisions D1-D3 and D5; IR-17A-03 answered; design output reviewed independently before code |

## Objections raised (supported by evidence)

1. **The repository states two policies.** `PHASE17_SECURITY_DESIGN.md` forbids unauthenticated modes; the owner
   chose CTR. One must be amended (D10).
2. **Integrity is cheap and its absence matters most for GPS.** CTR malleability lets an outsider move a protected
   position without the key; a CMAC costs ≈ 276 B of code (repository measurement) and 8-16 B per message (D1).
3. **Without a random source and without persistence today, counter uniqueness is not yet achievable on the
   radio.** It becomes achievable only with a persisted reservation (the RF DMR AES pattern) and restore detection.
   Until then, protected transmission must not be enabled.
4. **M17's own AES does not fit this objective.** It covers streams only, consumes META and sets LSF bits the
   project refuses. The only spec-consistent route is application-level protection inside payloads, which then
   cannot use standard SMS (0x05) and is invisible as text to other M17 radios.
5. **On Israeli amateur frequencies the evidence says encryption is not permitted.** No on-air work before written
   confirmation of a licence category that allows it.

## Overall

**Technically feasible on the DM-32UV from a code-size and RAM point of view (MEASURED + ESTIMATED), with no
hardware acceleration needed.** The feasibility of the *confidentiality objective* depends on two system properties
that are not yet solved, counter uniqueness and key custody, and on a regulatory permission that is not yet
established. Proceed to a design phase that addresses these first; do not begin implementation.
