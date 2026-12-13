<!-- SPDX-License-Identifier: MIT -->
# Session 2 handoff

For whoever continues the firmware, DSP and performance work. Read SESSION2_STATUS.md first.

## Where things are

| Thing | Path |
|---|---|
| Overlays (Session 2 range 0100-0199) | `firmware/overlays/0100-c1a-preemption-breakdown.patch`, `0101-m17link-host-stream-status.patch`, `0102-c1a-fft-ram-ab.patch` |
| Profiles | `firmware/scripts/build_profiles.sh` (`m17link-c1a`, `m17link-c1a-ramfft`), described in `firmware/profiles.md` |
| TNC and status extension | `firmware/host_interface/m17_tnc.[ch]`, `m17link_port.[ch]`, `firmware/rf_tree/core/m17link/m17link_rf.c` |
| Unit tests | `tests/unit/test_tnc.c` (81 checks), `tests/unit/test_m17link_port.c` (56) |
| Golden gate | `research/codec2/bench/golden.sh` (+ `--radio-dsp`, `--sanitize`, speech file) |
| Report tool | `tools/diagnostics/c1a_report.py` (DIAG rows), `tools/diagnostics/tnc_status.py` |
| Hardware package | `docs/development/NEXT_HARDWARE_TEST.md` |

## How to change an overlay

Overlays are diffs against the RadioFoundry tree `56417e3e` in `firmware/_work/pr`. Apply all overlays (a build does
it), edit there, then regenerate the patch with `git diff <base> -- <files>` inside `firmware/_work/pr` and write it
back to `firmware/overlays/`. A different overlay set in the same tree needs
`git -C firmware/_work/pr checkout -- . && git -C firmware/_work/pr clean -fdx` first. The image hash depends on the
repo's HEAD commit time; quote the commit with every hash.

## Checks before every commit

```bash
cmake --build build && ctest --test-dir build
```

```bash
make -C firmware/_work/pr/tests/host run
```

```bash
research/codec2/bench/golden.sh && research/codec2/bench/golden.sh --radio-dsp
```

```bash
firmware/scripts/build_profiles.sh m17link-daily daily-rx-only m17link-c1a
```

Also `python3 firmware/_work/pr/tools/rfoundry_debug.py --self-test`, `tools/check_protocol_ids.py`,
`tools/check_doc_links.py` in the RadioFoundry tree, and `make stack-check` for a profile whose stack use may change.

## Decisions waiting for the radio

1. Read NEXT_HARDWARE_TEST.md results with its section 5 table.
2. If preemption: draft a priority change, then DMR regression on the radio before keeping it.
3. If flash: move the FFT into RAM in the release profile (overlay 0102 already does it behind a switch); RAM +1.2 KB.
4. If CPU-bound: FFT work reduction, one bit-exact change at a time against the golden gate.

## Cycle 2 notes

- Link quality (`m17l_lq`) is built wherever `CONFIG_M17LINK_APPS` is on, daily included (+480 B RAM). The RF taps
  feed it even without a host session; the port only gets frames when a host session is open.
- `m17link-msg-long` (overlay 0104) changes only sizes; at default sizes the message store image stays byte-identical
  to v1, so daily images keep reading old stores.
- The quick reply record is checked by the same hex string in `tests/unit/test_quick.c` and
  `tests/tools/test_quick_replies.py`: change both or neither.
- The integration with Session 3 is a local merge in a scratch worktree; nothing of it is on any branch.

## Traps

- `hal_cycles` wraps after about 51 s: never measure across longer spans with it.
- The debug link reply holds 1,002 bytes of text. Add keys to a new section, not to a full one; the host tests print
  each section's worst size.
- C-SKY's port does not save HI/LO on a context switch: code that uses them in a task fails the build's
  `csky_hilo_check`. Do not work around the check.
- Do not reduce a stack: the idle task has 120 bytes free.
