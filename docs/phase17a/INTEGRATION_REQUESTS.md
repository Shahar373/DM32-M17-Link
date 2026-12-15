# Phase 17A: integration requests for other sessions (not acted on)

Phase 17A did not modify any file outside `docs/phase17a/` and `research/phase17a/`. These are requests for future,
separately approved work. None of them authorises implementation.

| ID | To | Request | Why | Priority |
|---|---|---|---|---|
| IR-17A-01 | Docs owner (root docs) | Correct `docs/architecture/FUTURE_CAPABILITIES.md` §1: "STM32F4 has no AES hardware" does not describe the DM-32UV (HR_C7000 / C-SKY CK803S). Add a pointer from `docs/planning/PHASE17_SECURITY_DESIGN.md` and `ROADMAP.md` Phase 17 to `docs/phase17a/` | Factual accuracy; one policy | Low |
| IR-17A-02 | Phase 16.1 (firmware) | On the next hardware session, record task stack high-water marks (`tasks` view) and heap low-water under load, especially for host and radio tasks | Needed to place a ≈ 0.2-0.7 KB crypto call | Medium |
| IR-17A-03 | Firmware owner + RadioFoundry interface | Confirm whether an M17Link field can be appended to RF's `settings_t` (as `aes_mi_res` was) for a counter reservation, and its write behaviour | Counter persistence (RK1) | High (before 17B) |
| IR-17A-04 | Phase 16.1 | When the M17 spec version cited in `core/src/m17_rx.c` is next touched, cite 2.2.0 §3.1.2 (packet discard rule) | Traceability | Low |
| IR-17A-05 | Studio / SDK owner | Design-only: a write-only key provisioning command with on-radio confirmation; Studio has no write path to radios today (`cps.write_to_radio` refuses) | R6 requires it | High (17B design) |
| IR-17A-06 | Firmware owner | Audit DebugLink views, `READ_MEM` windows, crash record and uiSim capture paths for key/plaintext exposure; evaluate a protected profile without `READ_MEM` on SRAM | RK2, RK6 | High |
| IR-17A-07 | Phase 16.2 (applications) | Add "network key" and any future key file pattern to the diagnostics-ZIP redaction list and its tests (Home Station, SDR, Studio) | RK6 | Medium |
| IR-17A-08 | Gateway / SDR owner | Before any protected content exists: decide Telegram behaviour (D6), default "do not forward protected content" | RK5 | Medium |
| IR-17A-09 | Repository owner | When a library is chosen, vendor it pinned with its licence in `THIRD_PARTY_NOTICES.md`, and run the SP 800-38A F.5.5/F.5.6 vectors in CTest and the firmware test harness | Supply chain, KATs | Medium (17B+) |
| IR-17A-10 | CI owner | If research/phase17a should be checked in CI: host-only job `build.sh host && xcheck.py && kat` (needs network to fetch pinned libs) | Keep research reproducible | Optional |
