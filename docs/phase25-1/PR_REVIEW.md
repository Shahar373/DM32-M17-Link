# Phase 25.1: review of the four incoming pull requests

Reviewed by the Phase 25.1 integration session on 2026-12-16. Each PR was read from its diff and source, and its
tests were re-run from a clean worktree of the exact head. Evidence labels: SOURCE REVIEW, HOST, SIMULATION,
SYNTHETIC, BUILD, CI. Nothing in this review touched a radio, an SDR, a serial port, a microphone or real flash.

| PR | Phase | Head reviewed | Base | CI at handoff | Review result |
|---|---|---|---|---|---|
| #14 | 18B persistent storage (research) | `b1b31f3` | `develop` @ `9aab6e6` | all jobs green (CI) | merge; 2 harness/store fixes and the contract alignment in the integration PR |
| #13 | 19B Messenger V2 | `ed894b8` | `develop` @ `9aab6e6` | all jobs green (CI) | merge; 3 adapter defects fixed in the integration PR |
| #12 | 22B audio diagnostics, Codec 2 research | `2ce7f65` | `develop` @ `9aab6e6` | all jobs green (CI) | merge; click cause corrected in docs, header hardening |
| #11 | 25A Home E.3 | `6bc8d07` | `develop` @ `9aab6e6` | all jobs green (CI) | merge; frequency-entry defect and "(status)" fixed in the integration PR |

No PR had a review or an unresolved review comment. None of them changes `main`, `firmware/upstream.lock`,
`firmware/stack_floors.json` or a profile default.

## PR #14: Phase 18B storage

**Tests re-run (HOST, SIMULATION):** `ctest` under ASan + UBSan 15/15; the bounded campaign with seed 1604 (powercut
2000: 2005 cuts, 0 lost, 0 duplicates, 0 phantoms; restarts 1000; corrupt 500: 0 wrong data; ops 10000 at 64 KiB:
0 errors); `pytest tests/storage` 40 passed, 0 skipped. The 19B adapter's tests also pass against the 18B library.

**Confirmed:**

| # | Finding | Severity | Evidence | Disposition |
|---|---|---|---|---|
| S1 | `m17s_put` scans the area twice (`m17s_find`, then `put_rec`'s own lookup) | performance | SOURCE REVIEW; ~19 % faster adds at 256 KiB after the fix (SIMULATION) | **fixed** (blob-meta refusal moved into `put_rec`) |
| S2 | the endurance harness verifies every voice id ever issued after each recording: quadratic; why the 500k run did not finish | harness | gprof: 581,406 `voice_get` calls in 1,389 verifies at 10k ops (SIMULATION) | **fixed**; output byte-identical at 10k/20k/40k ops |
| S3 | the record sequence number can wrap: once a CRC-valid header holds 0xFFFFFFFF, `next_seq` stays 0 and later reads return stale data | medium, low likelihood (2^32 writes or a forged header) | experiment `seqwrap.c`: 3185 wrong reads from 0xFFFFFFF0 (SIMULATION); present since 18A | **open**: IR-25.1-S1 (saturate or go read-only near the limit) |
| S4 | the 19B adapter and m17a disagree on conversation flag 0x02 (DIRECT vs MUTED) and on id reuse | contract | SOURCE REVIEW | **fixed**: one contract `m17a@1.1` ([STORAGE_INTEGRATION.md](STORAGE_INTEGRATION.md)) |
| S5 | image type 0x60 missing from the contract's type table | doc | SOURCE REVIEW | **fixed** |
| S6 | `ci.yml` calls `analyze_backup.bat`, the file is `ANALYZE_BACKUP.bat` (works only because Windows ignores case) | low | SOURCE REVIEW | **fixed** |

Also checked by SOURCE REVIEW: torn-write recovery, head moves, mount-time erase of dead sectors, id saturation,
floor-before-delete order, unknown types kept, newer major read-only, foreign geometry fail-safe. **No physical flash
region is selected**; IR-18A-2 (owner approval of an area) is still open. Case-insensitive collisions: develop had one
(`analyze_backup.bat` / `ANALYZE_BACKUP.bat`); PR #14 removes the lower-case file; the integrated tree has none.

## PR #13: Phase 19B Messenger V2

**Tests re-run:** `make -C tests/messenger-ui run`: m17l_conv 254/262/254, conversations 72×3, search 67×3, quick
replies 74/84/74, storage adapter 1366/1606/1366, 0 failed (HOST). With the pinned tree prepared:
`M17LINK_REQUIRE_SIM=1 pytest tests/messenger-ui` 2 passed; `messenger_sim.py flows` 133 PASS, 0 FAIL (SIMULATION);
`tests/memory/test_profile_feature_switches.py` 14 passed.

**Verified (SOURCE REVIEW + HOST):** broadcasts grouped under Everyone from the decoded destination only, sender kept;
unknown sender gets its own conversation with no reply; save image backward compatible (new `dst` byte sits in
padding, `sizeof(m17l_msg_t)` unchanged on host and C-SKY; older images load "not recorded"); Hebrew final letters,
niqqud, bidi marks and mixed text in search; quick-reply duplicate and move-down bounds; no automatic send or retry
(a pending message returns HELD then FAILED "uncertain after a restart"; 20 s of polling sends nothing); the voice
concept is behind a macro only the simulator sets; `CONFIG_M17LINK_MSG_V2` stays off in lean, lean-net, integration
and daily.

| # | Finding | Severity | Disposition |
|---|---|---|---|
| M1 | an old image's "not recorded" destination became "one station" after one adapter save/load (`m17l_m17m.c:189`) | medium | **fixed** + regression test |
| M2 | favorites and aliases lost for conversation ids ≥ 272 (scan limited to 16..271) | low/medium | **fixed** (scan to the stored maximum) + test |
| M3 | received messages reloaded as SENT instead of DELIVERED | low | **fixed** + test |
| M4 | `m17link_chats.h` header claimed a byte-identical move; the file carries the 19B changes | doc | **fixed** |
| M5 | `favclr_t.drop[16]` clears at most 16 stale favorites per save (converges over saves) | minor | documented (KI-25.1-6) |
| M6 | the UI keeps one draft; the adapter's 8 draft slots are not wired to the UI | scope | documented: drafts persist in the adapter model only |

## PR #12: Phase 22B audio diagnostics

**Tests re-run (HOST):** `pytest tests/audio-lab` with `AUDIOLAB_REQUIRE_FULL=1`: 207 passed, 0 failed, 0 skipped,
mode FULL; `audiolab selftest --require-full` 13/13; `licence_check.py` reproduces its JSON byte for byte. New in
Phase 25.1: a fuzz harness (ASan + UBSan) with shared codec memory, guard bytes and 16 pool sizes: 640k calls, about
1,700 complete playbacks, 0 errors.

**Verified (SOURCE REVIEW):** no transmit dependency (only codec symbols undefined); no heap in `m17l_adiag.c`; with
the switch off the object is empty; no microphone access by new code (the lab's consent gates unchanged); not in any
firmware profile or overlay; pool arithmetic bounded; one codec active at a time.

| # | Finding | Severity | Disposition |
|---|---|---|---|
| A1 | the 1600 start-up click is caused by the **encoder's all-zero first frame** (`c2x1600.c:402`), not the decoder's initial state as IR-22B-3 says | medium (diagnosis) | **documented** with numbers ([AUDIO_REVIEW.md](AUDIO_REVIEW.md)); codec unchanged |
| A2 | `m17l_adiag_init` trusts a non-zeroed context | low | **documented** in the header (static contexts on the radio are zeroed) |
| A3 | `exit` does not re-initialise the borrowed codec memory | low (integration) | **documented** (IR-22B-1(d)) |
| A4 | no compile-time size check | nit | **fixed**: `_Static_assert` 408 B / 56 B on 32-bit (verified with csky-elf-gcc) |
| A5 | Phase 22A's "re-checked 3200 encoder equality" overstates; 22B's 61.4 % / 49.7 % with a one-frame shift is right | doc | **reconciled** ([AUDIO_REVIEW.md](AUDIO_REVIEW.md)) |

## PR #11: Phase 25A Home E.3

**Tests re-run:** fresh checkout `pytest tests/home-e3` 2 passed, 26 skipped (the test ignored `M17LINK_FW_TREE`);
with a prepared tree 28 passed; meter unit test 3868 checks, 0 failed (`-Wall -Wextra -Werror`); `make
run-m17l-home-e3` OK (SIMULATION). Lean + E.3 image: flash 647,200 B, RAM 164,584 B, UI free 640 B (BUILD, matches
the PR's `build_eval.tsv`).

| # | Finding | Severity | Disposition |
|---|---|---|---|
| H1 | while an M17 stream is received, E.3 hides the frequency the operator is typing (`m17l_home_e3_rx` ignores `s->entry`) | medium | **fixed** + regression case `entry_during_rx` (fails before, passes after) |
| H2 | "Last heard" counts only status/location/battery/telemetry reports, not texts or voice; renders show "Nobody yet" beside "12 new" | medium (inherited from design E) | **open**: KI-25.1-1 (rename or feed from the call source; owner/UI decision) |
| H3 | "(status)" untranslated | low | **fixed** with the existing key `M17A_MI_T_STATUS`: no new key, other images unchanged; lean+E.3 +60 B flash |
| H4 | VFO name row always left-aligned in Hebrew; "TX" meter label untranslated; codec label shows the radio's TX codec, not the received stream's | low | **open**: KI-25.1-2 |
| H5 | render "04 voice 3200" is byte-identical to "01 idle" | render | **noted**; the Phase 25.1 gallery shows receive at V 3200 explicitly |
| H6 | `tests/home-e3` not in CI; skipped silently without a tree | CI gap | **fixed** (messenger-ui job, `M17LINK_REQUIRE_SIM=1`) |

E.3 is selected only with `CONFIG_M17LINK_HOME=6`; no profile selects it (daily: no home; integration, lean,
lean-net: 4; experimental: 5). It reads the shared `m17l_msgr` store and compiles with `CONFIG_M17LINK_MSG_V2=y`.
