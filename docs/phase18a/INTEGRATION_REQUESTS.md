# Phase 18A: integration requests

This session wrote only `research/storage/`, `tests/storage/`, `docs/phase18a/` and `tools/storage-analysis/`.
Everything below needs another owner. None of it is a request to flash, transmit or touch a radio.

| # | To | Request | Why | Blocking? |
|---|---|---|---|---|
| IR-18A-1 | Integration and CI (`.github/`) | Add a job: `cmake -S research/storage -B b -DM17S_SANITIZE=ON && cmake --build b && ctest --test-dir b`, and `python -m pytest -q tests/storage` in its own process | Keep the store and analyzer tested on every PR | no |
| IR-18A-2 | Owner + RadioFoundry maintainers | Decide whether M17Link may have an application area, e.g. RadioFoundry adds `apps_addr/apps_size` to `hal_flash_map_t`, lowers `openfw_end`, and lists the area in `board.toml`'s protect list (candidate 2 in FLASH_OWNERSHIP: top of ID database area 2, 64 KB–1 MB) | No range is free today; a range must be granted upstream, not taken | yes, for persistence on a radio |
| IR-18A-3 | RadioFoundry maintainers | Reserve RFKV key numbers for M17Link settings (a few hundred bytes), or agree that M17Link settings stay in the M17Link area | The RFKV area keeps unknown keys and is the documented place for small settings | no (settings can live in the store) |
| IR-18A-4 | RadioFoundry maintainers | Clarify: (a) the flash image 0x10000–0x2FFFF and 0x90000–0x9AFFF on the HR_C7000 mapping; (b) whether voice prompts at 0x7AF400 are read; (c) the satellite store when `CONFIG_SATELLITE_TLE=n` | Three POTENTIALLY USED ranges in FLASH_OWNERSHIP | no |
| IR-18A-5 | RadioFoundry maintainers | Fix the stale trap in `hardware-dm32.md` 16 item 11 (Puya rejected); add the 0x14A000 and 0x176000 gaps and the 0x278000 overlap to the stock table | Documentation contradictions found here | no |
| IR-18A-6 | Hardware owner (later, with consent) | Answer the NOP question and measure erase/program times on the fitted part, per [HARDWARE_VALIDATION_PLAN.md](HARDWARE_VALIDATION_PLAN.md); datasheet first, no radio needed for the datasheet step | Up to 29 programs per page were seen in simulation | before a radio uses the store |
| IR-18A-7 | Session 2 (messaging UI) | Review [MESSAGING_INTERFACE.md](MESSAGING_INTERFACE.md) (`m17m@0.1`); confirm HELD handling and the 255-byte limit | Phase 19A contract | no |
| IR-18A-8 | Session 3 (audio, Codec 2) | Confirm Codec 2 1600 frame size (8 bytes / 40 ms) and agree a scheduling rule: no erase while a voice frame is due; storage runs `m17s_gc_step` only in idle time | A 4 KB erase blocks the SPI bus 45–400 ms | no |
| IR-18A-9 | Firmware owner | When integrating: run storage in one task with ≥ 2.5 KB stack (worst path 1.7 KB plus the driver), give it a 1–4 KB work buffer, keep `M17S_MAX_SECTORS` ≤ 64 (≤ 1 KB index) or use larger logical sectors for big areas | [MEMORY_BUDGET.md](MEMORY_BUDGET.md) | no |
| IR-18A-10 | Docs owner | Link `docs/phase18a/` from `docs/INDEX.md`, and update STATUS.md: "Phase 18A: research store and analyzer, SIMULATION only; no physical area approved" | Shared root docs are outside this session | no |
| IR-18A-11 | Memory docs owner (`docs/memory`) | Withdraw the Phase 16.1 R1 candidate 0x70B000–0x70DFFF in `docs/phase16-1/EXTERNAL_FLASH_AUDIT.md`: RadioFoundry reserves it for the EEPROM image's growth (`codeplug-settings.md` 25–26) | Correction found here | no |
| IR-18A-12 | Release owner (`docs/release/`) | Add to `HARDWARE_VALIDATION_MATRIX.md`: "Persistent storage (research store `M17P`): NOT VERIFIED on hardware; see docs/phase18a/HARDWARE_VALIDATION_PLAN.md" | The PR template asks for it; the file is outside this session | no |
