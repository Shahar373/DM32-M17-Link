# Phase 18B.6: memory budget (C-SKY cross-compile)

**Label: BUILD.**
- Objects compiled with the RadioFoundry toolchain `csky-elf-gcc 14.2.0`, flags
  `-mcpu=ck803s -Os -ffunction-sections -fdata-sections -msoft-float`.
- They are **not linked into any firmware image**.
- The stack figures are static frames from `-fstack-usage` / `-fcallgraph-info=su`, summed along the worst call
  path. The flash driver's own stack comes on top.
- Data: `research/storage/results/phase18b/embedded_size.json`, from `tools/storage-analysis/embedded_size.py`.
- 18A figures are from the same script, run on a temporary worktree of the 18A baseline `9aab6e6`.

## 1. Code size

| Object | 18A text | 18B text | Change | Why |
|---|---:|---:|---:|---|
| m17s (container) | 8,424 | 9,214 | +790 | `move_head`, `tail_after_garbage`, mount erase of dead sectors, blob meta rewrite, wear-levelling guard |
| m17s_model (m17m) | 5,466 | 5,620 | +154 | id saturation, floor before delete, in-place flags |
| m17a (contract, new) | – | 5,364 | +5,364 | conversations, originals, preferences, voice API, recovery |

**Linked test program** (mount, open, message add/get/state/delete/list, a setting, a quick reply, location consent,
voice begin; `-flto --gc-sections`):
- 18A: 10,102 B text.
- 18B: 10,990 B text, 104 B rodata, 720 B bss.
- **+888 B of text over 18A.**

A full messenger using m17a would add about 5 KB more (m17a's text, minus what the linker drops).

## 2. RAM

| Item | Bytes | Note |
|---|---:|---|
| `m17s_t` at 64 sectors (≤ 256 KiB with 4 KiB sectors) | 1,072 | 12 B per sector + state |
| `m17s_t` at 128 sectors (512 KiB) | 1,840 | |
| `m17m_t` / `m17a_t` | 32 / about 50 | |
| work buffer (caller's) | 1,024 recommended | GC copy and mount dedupe; 256 B minimum |
| voice append buffer (recorder's) | 1,024 (×2 recommended) | VOICE_STORAGE 5 |
| `m17m_msg_t` (one message, caller's) | 296 | |

**For a 256 KiB area:** about 1.1 KB of state, plus a 1 KB work buffer, plus 2 KB of voice buffers. The static RAM
needed is about **4.2 KB**.

## 3. Stack: worst path per entry point

| Path | 18A | 18B | Change |
|---|---:|---:|---:|
| `m17m_msg_migrate_all` | 1,716 | 1,216 | −500 |
| `m17m_msg_set_flags` | 1,456 | 1,156 | −300 |
| `m17m_loc_consent` | 1,412 | 1,088 | −324 |
| `m17m_set_put` | 1,104 | 976 | −128 |
| `m17m_msg_add` | 1,188 | 1,208 | +20 |
| `m17s_format` | 880 | 912 | +32 |
| `m17s_mount` | 732 | 760 | +28 |
| `m17s_put` / `blob_append` / `blob_commit` | – | 788 | |
| `m17s_get` | – | 368 | |

The 18A worst path, 1.7 KB, is now **1.22 KB**.

How it was reduced:
- Large buffers moved out of line into `M17S_NOINLINE` helpers, so they are not on the stack together with GC:
  `same_payload`, `verify_rec`, `msg_reencode`, `put_raw`.
- `set_flags` rewrites one byte region instead of re-encoding the message.
- Migration and location work in rounds of 16.

**m17a frames** (static, 18B; the paths are sums of frames, estimated):

| m17a function | Own frame | Estimated path |
|---|---:|---|
| `m17a_msg_rx` | 364 (624 before `put_raw` was split out) | 364 + `m17m_msg_add` 1,208 ≈ **1.57 KB** |
| `m17a_conv_list` → `m17s_iter` → `convscan_cb` | 648 + 280 + 636 | ≈ **1.6–1.9 KB** (the callback decodes a whole `m17m_msg_t`) |
| `m17a_msg_raw` | 608 | 608 + `m17s_get` 368 ≈ 1.0 KB |
| `m17a_msg_tx` | 344 | 344 + 1,208 ≈ 1.55 KB |

**Recommendation** (IR-18A-9, unchanged): one storage task with a **≥ 2.5 KB stack**. That leaves at least 600 B
for the flash driver above the worst path. `conv_list` is the m17a path to shrink first (KNOWN_ISSUES K18B-5):
decode only the header fields it needs.

## 4. Simulator-only counters

The simulator counts more than a device driver would. These counters are for analysis only. With `M17S_NO_CHECK`
the firmware build drops the consistency checker:
- page programs per page;
- bytes programmed twice;
- reprogram operations;
- time estimates.
