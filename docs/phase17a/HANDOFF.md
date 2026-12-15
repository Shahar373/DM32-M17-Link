# Hand-off: Session 17A (AES-256-CTR preliminary research)

- **Branch and last commit:** `docs/phase17a-security-research` @ the PR's head commit (content complete at `d26db70`); based on `develop` @
  `4f939874e3fcdf3ae1a37231f41ad0f80cb16ef2`; PR: https://github.com/Shahar373/DM32-M17-Link/pull/6 → `develop` (open)
- **Done (with evidence label):**
  - Repository audit, hardware, memory, M17 2.2.0, regulatory, key management, boundaries, risks, UX concepts and
    feasibility conclusion (documents in this folder; desk research with sources in REFERENCES.md)
  - KATs: FIPS 197 C.3 and SP 800-38A F.5.5/F.5.6, partial block, in place, counter restart, for 10 variants of
    4 libraries: all pass (**HOST**, published test vectors)
  - Cross-check against pyca/`cryptography`: 200/200 synthetic cases per variant; the 32-bit-carry case shows that
    BearSSL's CTR counter is 32-bit, not 128-bit (**HOST, SYNTHETIC**)
  - Host timing, 2 runs × 31 samples: ordering only, not MCU performance (**HOST**)
  - ck803s cross-compiled sizes and static stack frames, csky-elf-gcc 14.2.0 `-Os` (**BUILD**: never run on the
    radio; not HARDWARE)
  - Offline dashboard and EN/HE UI concept gallery, every card marked "CONCEPT — NOT IMPLEMENTED"
- **Not done / blocked (and why):**
  - AES cycles/byte, stack high-water and heap low-water on the CK803S: these need the radio (forbidden) or a
    C-SKY emulator (none available)
  - Israeli amateur licence annex C and gov.il service pages: HTTP 403 to automated fetches (Q-REG-1, Q-REG-2)
  - Phase 17B design: not started, by instruction
- **Tests run and results (commands):**
  - `research/phase17a/bench/fetch_libs.sh` (pinned in `libs.lock`), then `build.sh host` and
    `build.sh csky`; for each variant, `./bench kat` and `python3 xcheck.py`: all PASS
  - `python3 size_report.py` → `results/csky_size.csv`
  - Production suites were not run: no production file changed
- **Contracts changed:** none. No protocol, frame, VD type, schema, profile or budget changed
- **Integration requests for other owners:** IR-17A-01 to IR-17A-10 ([INTEGRATION_REQUESTS.md](INTEGRATION_REQUESTS.md))
- **Hot files touched:** none (only `docs/phase17a/` and `research/phase17a/`)
- **Hardware checks needed before this can be called validated:** cycles/byte and stack high-water of the chosen
  library on the CK803S; heap under load; entropy sources; settings-record write behaviour for a counter
  reservation; RTC across power removal; DebugLink/JTAG exposure in the target profile (HARDWARE_CAPABILITIES §3)
- **Next step:** owner decisions D1, D2, D3 and D5 ([OPEN_QUESTIONS.md](OPEN_QUESTIONS.md)) and an answer to
  IR-17A-03. Only then a paper-and-host 17B design, reviewed independently before any code
