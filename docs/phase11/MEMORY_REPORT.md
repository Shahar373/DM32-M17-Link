# Memory report (Phase 11.11)

All figures were measured on the images that `firmware/scripts/build_profiles.sh` builds (`size` of the ELF as the build prints it: FLASH = text + data, RAM = data + bss). The stack figures come from RadioFoundry's static `make stack-check`. Nothing was measured on a radio. RAM is static RAM only; heap and task stacks are fixed regions inside it.

## Flash and static RAM, Phase 10 head → Phase 11

Before: docs/phase11/BASELINE_AUDIT.md (Phase 10 head affdf56). After: this branch, the same commands.

| Profile | Flash before | Flash after | Δ flash | RAM before | RAM after | Δ RAM |
|---|---|---|---|---|---|---|
| m17link-daily | 678,636 | 678,636 | 0 | 183,536 | 183,536 | 0 |
| m17link-integration | 722,348 | 751,132 | +28,784 | 184,032 | 184,200 | **+168** |
| m17link-experimental | 721,872 | 751,664 | +29,792 | 184,040 | 184,200 | **+160** |
| m17link-c1a | (CPU accounting build) | 682,092 | — | — | 184,032 | — |
| m17link-c1a-ramfft | 682,088 | 682,088 | 0 | 185,192 | 185,192 | 0 |
| m17link-msg-long | 678,996 | 678,996 | 0 | 186,456 | 186,456 | 0 |
| daily-rx-only | 586,992 | 586,992 | 0 | 173,000 | 173,000 | 0 |

RAM limit: 211,456 B. Integration leaves 27,256 B. The daily, c1a-ramfft, msg-long and rx-only images keep their sizes: Phase 11 is only in the profiles that turn its options on (integration, experimental).

### Where the flash went (integration)

| Change | Flash | How measured |
|---|---|---|
| Hebrew strings for every used key (overlay 0304) | +25,632 | integration with and without the 0304 table |
| Messaging: conversations, threads, receipt-aware status, drafts, two-step Delete/Restore/Discard (`CONFIG_M17LINK_MSG_UX`) | +3,744 | integration with `CONFIG_M17LINK_MSG_UX=n` (747,428 B flash, 184,032 B RAM), measured before overlay 0307 |
| Minimal splash (overlay 0303) | −780 | splash on and off |
| Link quality age column and the rest | remainder | |

Home E (experimental) costs +532 B of flash over Home D, measured as experimental minus integration on the same commit.

### Persistent RAM additions (each one reported)

The +168 B of integration is static `.bss` in `m17link_ui.c`, all of it under `CONFIG_M17LINK_MSG_UX` (with it off, RAM is 184,032 B, identical to Phase 10):

| Symbol | Bytes | Purpose |
|---|---|---|
| `d_text` | 81 | the one RAM draft (80-byte text + NUL) |
| `d_dst` | 8 | the draft's destination |
| `cv_row` | 20 | conversation list: station per row |
| `th_row` | 20 | thread: message per row |
| `th_peer` | 8 | the thread's station |
| `th_n` | 1 | rows in the thread |
| `rd_delete_ok` | 4 | the message whose Delete was selected once |
| `qa_armed` | 1 | the quick-reply action selected once |
| alignment | 25 | linker padding between the objects |
| **total** | **168** | `size` difference, MSG_UX on vs off |

Experimental is +160 B for the same symbols; its padding differs. Home E adds no static RAM: its values are computed on the UI task's stack while drawing.

No Phase 11 change allocates dynamically. No `malloc` was added; the UI paths use fixed static buffers.

The Hebrew tables, the splash badge and the glyphs are `const` in flash and cost no RAM.

### Prototypes not in any image

| Module | Size if it were linked | Guard |
|---|---|---|
| `m17l_vmsg` (voice messages, 11.8) | 978 B code (-Os), a 6,352 B store struct | `M17L_VMSG_PROTOTYPE`; build_profiles.sh fails an image that contains `m17l_vmsg_` |
| `m17l_settings` (settings record, 11.9) | 855 B code, no static RAM, 64 B of stack per save/load | `M17L_SETTINGS_PROTOTYPE`; the same check for `m17l_set_` |

Every profile's build log prints "no voice message prototype in the image: OK" and "no settings record prototype in the image: OK".

## Stack headroom (static, `make stack-check`)

Free bytes on each task's deepest path, after Phase 11:

| Task | Stack | daily | integration | experimental | c1a | c1a-ramfft | msg-long | rx-only |
|---|---|---|---|---|---|---|---|---|
| ui | 2064 | 392 | **392** | **392** | 392 | 392 | 332 | 428 |
| host | 3008 | 948 | 948 | 948 | 948 | 948 | 948 | 1016 |
| input | 1024 | 396 | 396 | 396 | 396 | 396 | 396 | 396 |
| radio | 3104 | 680 | 680 | 680 | 680 | 680 | 680 | 680 |
| audio | 6144 | 1620 | 1620 | 1620 | 1620 | 1620 | 1620 | 1620 |
| dmr | 2048 | 708 | 708 | 708 | 708 | 708 | 708 | 708 |
| start | 2560 | 640 | 640 | 640 | 640 | 640 | 640 | 640 |
| gps | — | 988 | 988 | 988 | 988 | 988 | 988 | 988 |
| irq | — | 1496 | 1496 | 1496 | 1496 | 1496 | 1496 | 1496 |

- The Phase 11 target was at least 384 B free on the UI task in integration. It is 392 B, unchanged from Phase 10: no new screen sits on the UI task's deepest path.
- msg-long stays at 332 B, as it has since Phase 9. It is an experimental profile and is not a release candidate (KNOWN_ISSUES).
- No task stack was changed, and no stack was reduced to recover memory.
- The BASELINE_AUDIT table showed "-" and 392 for some daily-rx-only tasks; the measurement above is the full stack-check of that image.

## Reproducing

```sh
firmware/scripts/build_profiles.sh m17link-daily m17link-integration m17link-experimental m17link-c1a \
    m17link-c1a-ramfft m17link-msg-long daily-rx-only
cd firmware/_work/pr && TC=$PWD/../toolchain/opt/csky-elf/bin/
for p in m17link-integration; do make -s BOARD=dm32 BUILD=build/m17link-$p CSKY_GCC_DIR=$TC \
    $(../../scripts/build_profiles.sh --vars $p) stack-check; done
../toolchain/opt/csky-elf/bin/csky-elf-nm -S --size-sort $(find build/m17link-m17link-integration -name m17link_ui.o)
```
