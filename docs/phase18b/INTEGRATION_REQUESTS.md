# Phase 18B integration requests

This session owns only:
- `research/storage/`
- `tests/storage/`
- `tools/storage-analysis/`
- `docs/phase18b/`
- `docs/development/ui-previews/phase18b/`

Everything below needs another owner. **Open 18A requests stay open.** IR-18A-1 … IR-18A-12 are in
[../phase18a/INTEGRATION_REQUESTS.md](../phase18a/INTEGRATION_REQUESTS.md). Where 18B changes one, it is restated
here.

| # | To | Request | Why | Blocks persistence on a radio? |
|---|---|---|---|---|
| IR-18B-1 | CI owner (`.github/`) | Restates IR-18A-1 with 18B targets: `cmake -S research/storage -B b -DM17S_SANITIZE=ON && cmake --build b && ctest --test-dir b` (now 15 tests, including `m17b_*` and `msgr_sim_quick`) and `python -m pytest -q tests/storage` in its own process (37 tests) | Keeps the store, contract, simulator and analyzer tested on every PR; today they run only locally | no |
| IR-18B-2 | Owner + RadioFoundry maintainers | Restates IR-18A-2 with the 18B recommendation: a **256 KB application area at 0xEC0000–0xEFFFFF**, by adding `apps_addr/apps_size` to `hal_flash_map_t`, **lowering `openfw_end` to 0xEC0000**, and listing the range in `board.toml` | No reserved range is free (RESERVED_SPACE_AUDIT); a carve-out below `openfw_end` would be overwritten by an ID-database upload | **yes** |
| IR-18B-3 | RadioFoundry maintainers | Decide the DM32 top megabyte: is the native codeplug 1 MiB, and will DM32 get a TFTP/CPS-fast staging area there (other boards use 0xF00000, 256 KB)? Document it in `hardware-dm32.md` | Two upstream features point at 0xF00000 on DM32; strategy rank 2 depends on it | no (only rank 2) |
| IR-18B-4 | Session 2 (Messenger V2) | Review `m17a@1.0` ([STORAGE_CONTRACT.md](STORAGE_CONTRACT.md)) and choose: adopt it, or keep Phase 19A image records on the adapter `m17p_conv_store` (MESSENGER_INTEGRATION). Either way: honour HELD, never auto-resend, handle `FULL` / `RDONLY` / `FOREIGN` as in STORAGE_CONTRACT 6 | Session 2 owns the messaging UI and `firmware/apps/m17l_*` | no |
| IR-18B-5 | RadioFoundry maintainers | Add JEDEC **EF 70 18** (W25Q128JV-IM/JM) to `board.toml` `flash_jedec`, if that variant can be fitted | Datasheet: the -IM/JM parts report 0x70 as the memory type | no |
| IR-18B-6 | Owner (or anyone with Puya contact) | Obtain the "PY25Q serial flash application note" on multiple programs within a page | The only vendor statement on NOP (FLASH_DATASHEETS 3) points to it | before a radio uses the store |
| IR-18B-7 | Session 3 (audio) | Restates IR-18A-8: confirm Codec 2 frame bytes (1600: 8 B / 40 ms; 3200: 8 B / 20 ms), and agree that the recorder fills two 1 KiB RAM buffers in the audio path and the storage task appends them (VOICE_STORAGE 5) | Erase and GC must never run in the audio path | no |
| IR-18B-8 | Firmware owner | Restates IR-18A-9: one storage task, ≥ 2.5 KB stack (worst path now 1.22 KB in m17m, about 1.9 KB in m17a `conv_list`), 1 KB work buffer, area ≤ 256 KiB without a RAM index (PERFORMANCE 2) | MEMORY_BUDGET | no |
| IR-18B-9 | Docs owner | Link `docs/phase18b/` from `docs/INDEX.md`; STATUS.md: "Phase 18B: storage contract m17a@1.0, messenger integration simulator, analyzer v2; SIMULATION only; no physical area approved" | Root docs are outside this session | no |
| IR-18B-10 | Release owner (`docs/release/`) | Restates IR-18A-12: in `HARDWARE_VALIDATION_MATRIX.md`, "Persistent storage (M17P, m17a@1.0): NOT VERIFIED on hardware; see docs/phase18b/HARDWARE_VALIDATION_PLAN.md" | PR template asks for it | no |
| IR-18B-11 | Memory docs owner | Restates IR-18A-11 (withdraw the Phase 16.1 R1 candidate 0x70B000), and add: "the top megabyte of DM32 is not 'unused': native codeplug and likely staging" | Other boards' comments call it unused (RESERVED_SPACE_AUDIT G1) | no |
