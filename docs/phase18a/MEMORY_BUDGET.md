# Phase 18A.8: memory budget on the C-SKY target

**Label: BUILD.** Cross-compiled with the pinned toolchain (`csky-elf-gcc` 14.2.0, fetched by
`firmware/scripts/fetch_toolchain.sh` into a scratch folder, digest verified) with RadioFoundry's flags
`-mcpu=ck803s -mlittle-endian -mno-high-registers -msoft-float -Os -ffunction-sections -fdata-sections -fno-common`
and `-DM17S_NO_CHECK`. **Not linked into the firmware**; no firmware image was built or published. Reproduce:
`python3 tools/storage-analysis/embedded_size.py --toolchain <csky-elf>/bin` → `research/storage/results/embedded_size.json`.

## 1. Object sizes (every function kept)

| Object | text | rodata | data | bss |
|---|---:|---:|---:|---:|
| `m17s.o` (container) | 8,424 | 286 | 0 | 0 |
| `m17s_model.o` (data model) | 5,466 | 3 | 0 | 152 |

No heap (`malloc` is never called). The only static data is the 152-byte scratch of `m17m_held_count` (bss, linked only if it is called); all other state lives in structures the caller owns.

## 2. Linked cost (LTO, `--gc-sections`)

A small program that uses mount, open, message add/get/state/delete/list, one setting, a quick reply, location
consent and voice begin, against the same program without the store:

| | text | rodata | data | bss |
|---|---:|---:|---:|---:|
| delta | **10,102** | **104** | 0 | **716** |

bss 716 = `m17s_t` with a 32-sector table (684 B) + `m17m_t` (32 B). The caller also provides a work buffer
(≥ 512 B; 1 KB in this program, 4 KB in the campaigns).

## 3. State sizes

| Structure | Bytes |
|---|---:|
| `m17s_t`, `M17S_MAX_SECTORS` 32 / 64 / 128 | 684 / 1,068 / 1,836 |
| per sector | 12 |
| `m17m_t` | 32 |
| `m17m_msg_t` (one message in hand, 255-byte text) | 296 |

## 4. Stack (worst path from `-fcallgraph-info=su`, static frames, -Os)

| Entry | Bytes | Path (callbacks resolved from their caller) |
|---|---:|---|
| `m17m_msg_migrate_all` | 1,716 | → `m17s_put` → `put_rec` → `gc_one` → `walk` → `gc_copy` → `append` … |
| `m17m_msg_set_flags` | 1,456 | → `m17s_put` → GC … |
| `m17m_loc_consent` | 1,412 | → `m17m_set_u8` → `m17m_set_put` → `m17s_put` → GC … |
| `m17m_msg_add` | 1,188 | → `m17m_msg_del` (retention) → `m17s_put` → GC … |
| `m17m_set_put` | 1,104 | |
| `m17m_held_count` | 512 | → `m17s_iter` → `walk` → `held_msg_cb` → `m17s_read` |
| `m17m_open` | 412 | → `m17s_get` → `m17s_find` → `walk` |
| `m17s_put` | 788 | → GC copy |
| `m17s_mount` | 732 | |
| `m17s_get` | 364 | |

The flash driver's own frames (through `m17s_dev_t`) come on top.

## 5. Against the lean-profile budget

From Phase 16.1: lean build uses 643,304 of 901,120 B flash (257,816 B left) and 164,584 of 211,456 B RAM (46,872 B
left). The reserve to keep is 32 KiB flash and 8 KiB RAM.

| Resource | Store needs | Available above the reserve | Verdict |
|---|---:|---:|---|
| Flash (code + rodata) | 10,206 B | 257,816 − 32,768 = 225,048 B | fits (4.5% of the room) |
| RAM, static (32 sectors) | 716 B (+152 B if `m17m_held_count` is linked) | 46,872 − 8,192 = 38,680 B | fits |
| RAM, work buffer | 1,024–4,096 B | | fits |
| RAM, storage task stack | ≥ 2,560 B recommended (1,716 + driver + margin) | | fits, if a task is allowed |
| RAM total (32 sectors, 1 KB work, 2.5 KB stack) | about 4.3 KB | 38,680 B | fits |
| RAM at 2 MiB / 4 MiB areas with 4 KB sectors | index 6.4 / 12.6 KB | | **does not fit the spirit of the reserve**: use larger logical sectors |

## 6. Integration risks

1. A storage task is needed (stack, priority below audio). Without one, the worst stack lands on the UI task.
2. Garbage collection and erases block the SPI bus; the audio path must never wait on storage (IR-18A-8).
3. The flash shim must keep RadioFoundry's write floor and protect list; the store only sees offsets.
4. `M17S_NO_CHECK` removes the consistency checker from firmware builds (it stays in host tests).
5. Candidate interfaces: `m17s_dev_t` (read/prog/erase on an approved area) and `m17m_*` (MESSAGING_INTERFACE.md).
