<!-- SPDX-License-Identifier: MIT -->
# Runtime stack diagnostics: the `m17_stack` view section (Phase 16.1C)

**Status: BUILD and HOST tested. NOT HARDWARE VERIFIED.** The section is compiled into the RX+TX profiles and its
formatter passes a host test. Nobody has read it from a radio yet.

## 1. What it is

A read-only debug link view section, number 49, name `m17_stack`. Ask for it with RadioFoundry's client:

```bash
python3 tools/rfoundry_debug.py --port /dev/ttyUSB0 view --section m17_stack
```

It reports, for every task the firmware tracks:

- the **least free stack since boot** (FreeRTOS high-water mark, in bytes);
- the heap's current and minimum free bytes;
- the IRQ stack's least free bytes.

The figures come from RadioFoundry's own `task_stack_snapshot()`, `task_stack_heap()` and `task_stack_irq()`
(`core/app/task_stack.c`), the same source as its `tasks` section (20). `m17_stack` adds:

- a schema version;
- a validity flag;
- warning counters;
- whether the build has the Phase 16.1 stack margin;
- a stable, flat key format for tools.

It reads RAM only. It changes nothing, and it runs on the host link task when asked. It never runs on its own.

## 2. Build switch

| Switch | Default | Needs | In profiles |
|---|---|---|---|
| `CONFIG_M17LINK_STACK_DIAG` (overlay 0601) | n | `CONFIG_M17LINK_CSMA_DIAG=y`, `CONFIG_TASK_STACKS=y` (the build stops with an error otherwise) | daily, c1a, msg-long, integration, lean, lean-net, experimental (only when the build's diagnostics switch is on, the default) |

`build_profiles.sh` checks the link: with the switch on, `m17link_stack_view` must be in the image. With it off, it must
be absent.

## 3. Format (schema 1)

One `key=value` per line. Keys keep their meaning within a schema. A new key may be added without a schema change. A
changed meaning needs schema 2.

| Key | Meaning |
|---|---|
| `m17_stack.built` | 1: the section is compiled in |
| `m17_stack.schema` | 1 |
| `m17_stack.units` | `bytes` (all sizes) |
| `m17_stack.valid` | 1 if at least one task was read, none was untracked and none read zero |
| `m17_stack.count` | tasks reported (at most `TASK_STACK_MAX` = 16) |
| `m17_stack.untracked` | tasks whose high-water mark is not available |
| `m17_stack.zero` | tasks reading 0 bytes free (overflowed or not started) |
| `m17_stack.warn_below` | 128: the static checker's margin |
| `m17_stack.warn_tasks` | tasks below `warn_below` in this read |
| `m17_stack.reads` | reads since boot |
| `m17_stack.warn_reads` | reads that found at least one task below `warn_below` |
| `m17_stack.invalid_reads` | reads with `valid=0` |
| `m17_stack.margin_build` | 1 if the image has the Phase 16.1 stack margin (overlay 0600) |
| `m17_stack.min_free`, `m17_stack.min_task` | the lowest task and its free bytes |
| `stk.<task>` | free bytes per task. The name is FreeRTOS's, reduced to `[A-Za-z0-9_]` (`Tmr Svc` → `Tmr_Svc`) |
| `m17_stack.heap_free`, `m17_stack.heap_min_free` | heap now and lowest since boot |
| `m17_stack.irq_free` | IRQ stack, if the port reports it |

The widest reply, with 16 tasks and 16-character names, is 908 B. That fits the debug link's 1024 B reply
(`DL_REPLY_MAX`), and the host test checks it. If the buffer is ever too small, the reply is cut on a line boundary.

A synthetic example (labeled SYNTHETIC, not a radio reading) is in `tools/firmware-validation/data/sim_m17_stack.txt`.

## 4. How the toolkit judges it

`fwval.py stack` (Windows: `READ_STACK_USAGE.bat`) reads `m17_stack`, falls back to `tasks` if the section is not
built, and joins each task with its static figure from `data/stack_expected.json`. FreeRTOS names map to checker names
(`IDLE` → `prvIdleTask`, `Tmr_Svc` → `prvTimerTask`).

| Result | Rule |
|---|---|
| PASS | at least 128 B free, and at least what the static analysis allows: its free figure **plus its 128 B margin** (`stack_check.py` reports free space after the margin; idle: 120 + 128 = 248 B) |
| WARN | at least 128 B free, but less than the static analysis allows: the static analysis missed a path. Report it. Exit status 0 |
| FAIL | below 128 B (the margin is being used) or below 64 B; `valid=0`; a zero or untracked task; wrong units |
| BLOCKED | no port, no client, or the section is not built and `tasks` is not available |

## 5. Cost (BUILD, m17link-lean)

| | Flash | RAM | host task stack |
|---|---:|---:|---:|
| `m17_stack` section | +936 B | +8 B (counters) | the 320 B snapshot is on the host task's stack. That task's static free figure stays 1228 B, because the debug link's other sections are deeper |

## 6. Tests

| Test | Kind | Result |
|---|---|---|
| `m17lStackViewTest` (RadioFoundry host suite): 128/127 boundary, zero task, untracked, empty and NULL table, name cleaning, more than `TASK_STACK_MAX` tasks, widest reply fits, cut on a whole line | HOST | 26 checks, 0 failures; also clean under ASan and UBSan |
| `tests/firmware_validation/test_fwval.py`: the toolkit compiles the C formatter on the host and parses its real output (contract test) | HOST | pass |
| Reading on a radio | HARDWARE | **NOT VERIFIED**. See [HARDWARE_CHECKLIST.md](HARDWARE_CHECKLIST.md) A3, B1-B7 |

## 7. Limits

- A high-water mark is a lower bound on what a task has used: it shows only paths taken since boot. It cannot prove
  the worst case. The static analysis ([STACK_ANALYSIS.md](STACK_ANALYSIS.md)) is the upper bound.
- The counters are updated only when the section is read, on the host task. They are not a background monitor.
