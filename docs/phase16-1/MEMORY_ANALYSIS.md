<!-- SPDX-License-Identifier: MIT -->
# Memory analysis (Phase 16.1D)

**Kind: BUILD and STATIC ANALYSIS** (linker region report, `csky-elf-nm -S`, `csky-elf-size -A`, linker maps). DM32:
880 KiB program flash for the application, 211,456 B RAM. The per-profile tables are in
[MEMORY_COMPARISON.md](MEMORY_COMPARISON.md).

## 1. Reserve rule

The brief asks every daily and lean profile to keep **≥ 8 KiB RAM** and **≥ 32 KiB flash** free beyond what it uses.

| Profile | Flash used | RAM used | Flash left after the 32 KiB reserve | RAM left after the 8 KiB reserve | Rule met |
|---|---:|---:|---:|---:|---|
| m17link-lean | 643,304 | 164,584 | 225,048 | 38,680 | Yes |
| m17link-lean-net | 670,864 | 172,648 | 197,488 | 30,616 | Yes |
| m17link-integration | 759,500 | 184,448 | 108,852 | 18,816 | Yes |
| m17link-daily | 684,104 | 183,640 | 184,248 | 19,624 | Yes |
| m17link-experimental | 760,032 | 184,448 | 108,320 | 18,816 | Yes |
| daily-rx-only-novoice | 549,220 | 164,384 | 319,132 | 38,880 | Yes |
| m17-full-exp (lab) | 865,932 | 199,912 | 2,420 | 3,352 | Yes, barely (lab profile, unchanged; finding F14) |

## 2. Where the lean image's RAM goes (final)

| Section | Bytes |
|---|---:|
| `.bss` | 109,452 |
| `.ramfunc` (code run from RAM) | 10,292 |
| `.data` | 1,032 (was 1,184) |
| FreeRTOS heap `ucHeap` (inside `.bss`) | 33,696 (was 33,152; +544 for the larger stacks) |

| Object | Owner | Bytes |
|---|---|---:|
| `fb_words` | display frame buffer | 34,100 |
| `ucHeap` | FreeRTOS heap (all task stacks, queues) | 33,696 |
| `static_codec` | codec | 7,896 |
| `state` | vocoder | 7,168 |
| `port` | M17Link KISS TNC | 5,200 |
| `app` | M17Link messenger and apps | 5,024 |
| `buffer` | storage sector buffer | 4,096 |
| `sm` | DMR state machine | 2,804 |
| `eng` | M17 engine | 2,352 |
| `ring`, `req` | audio ring, debug link request | 2,048 each |

## 3. Changes in this phase

| # | Change | Flash | RAM | Profiles | Class |
|---|---|---:|---:|---|---|
| M1 | `m17link_rf.c` `station()` uses the host link task's shared `hostlink_view` instead of its own 604 B `radio_view_t`. `station()` runs only on the host task (or once in `hostlink_start`, before the task exists), so it is the same task that owns `hostlink_view` | M1 + M2 together: −152 | M1 + M2 together: −600 | every profile with the host link | A |
| M2 | `m17l_csma_diag` record `rec` from `.data` to `.bss` (its initializer only set fields that `begin()` sets; readers stop at state 0). `.data` shrinks by 152 B, and so does the flash image, which carries `.data`'s initial values | (with M1) | (with M1) | profiles with CSMA diagnostics | A |
| M3 | Stack margin (overlay 0600) | 0 | +544 | daily family, experimental | A (spends RAM on purpose) |
| M4 | `m17_stack` view section (overlay 0601) | +936 | +8 | daily family, experimental | A |
| **Net, lean** | | **+784** | **−48** | | |

M1 and M2 were measured together on lean (643,456 → 643,304 B flash, 165,184 → 164,584 B RAM, with M3 and M4 already
in). They were not measured one at a time. The RX-only images get M1 but none of M2-M4: they use 632 B less RAM and
the same flash (the matrix). The net row is the matrix's before/after difference.

## 4. Looked at and not changed

| Candidate | Finding | Class |
|---|---|---|
| Language tables (`lang_he_text` 33,978 B, `lang_en_text` 23,432 B) | The generator already drops untranslated, identical and unused keys | C |
| LTO | Link fails (newlib `_sbrk`, `_write` and other stubs undefined). The size numbers of a failed link are not valid | C |
| Other `radio_view_t` copies (604 B each) | They belong to RadioFoundry's UI and debug link tasks, which read them on their own tasks. Sharing one would need locking across tasks | B |
| Messenger store `app` 5,024 B | Its size is set by the inbox (25 messages) and sent list. Shrinking it removes messages users keep. Persisting it to flash gives persistence, not RAM (Phase 18) | D |
| KISS `port` 5,200 B | Sized for the TNC's frame queue; the Phase 15 KISS throughput tests rely on it | B |
| Frame buffer 34,100 B | RadioFoundry's display; full-screen buffer needed by the draw code | B |

## 5. Remaining capacity, in words

The lean image has about 220 KiB of flash and 38 KiB of RAM free after the reserve. Integration has about 106 KiB and
18 KiB. That is room for the Phase 17 work without removing features, if each feature stays behind its own switch.
