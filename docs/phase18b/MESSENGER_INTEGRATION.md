# Phase 18B.4: messenger integration simulator

**Label: SIMULATION.**
- Synthetic NOR flash in RAM. No radio, no serial port, no RF.
- The "radio" is a counter of what the application asked to send.
- Code: `research/storage/integration/msgr_sim.c` and `m17p_conv_store.{h,c}`.
- Results: `research/storage/results/phase18b/messenger.{txt,json}`.

## Run it

| Where | Command |
|---|---|
| Windows | double-click `tools/storage-analysis/RUN_MESSENGER_DEMO.bat` |
| Linux | `tools/storage-analysis/run_messenger_demo.sh` |
| Directly | `python tools/storage-analysis/run_messenger_demo.py [--kib N] [--seed S] [--quick] [--cc COMPILER]`; or the CMake target `msgr_sim` in `research/storage` |

The launchers compile the simulator with the local C compiler (gcc, clang or `--cc`) into `build/storage-demo/`. They then run it and write an HTML
summary (`run_messenger_demo.py`). Exit status 0 means every check passed.

## Part A: the 14 steps, `m17a@1.0` on M17P (128 KiB synthetic area)

| # | Step | What is checked | Result |
|---|---|---|---|
| 1 | Create several conversations | 3 stations; callsigns case-insensitive | PASS |
| 2 | Receive synthetic messages | 9 messages: Hebrew, emoji, invalid UTF-8, ISO-8859-8, 2 sent; one with unknown time; a 10 s voice clip | PASS |
| 3 | Save unread states | per-conversation unread counts; "mark unread again" | PASS |
| 4 | Add favorites | conversation, message, voice clip | PASS |
| 5 | Create a draft | Hebrew draft of 77 UTF-8 bytes; location sharing switched ON (RAM only) | PASS |
| 6 | Simulate shutdown | state digest; power removed with no shutdown call (every write is final when it returns) | PASS |
| 7 | Restart | mount + open + recover: 3,760 flash reads, est. 60 ms flash time | PASS |
| 8 | Recover conversations and draft | 10 messages, 3 conversations, draft byte-exact, clip | PASS |
| 9 | Verify ordering and metadata | favorites first, then newest; ids grow; time quality and originals kept | PASS |
| 10 | No pending external action runs | the queued message reads HELD; 100 outbox ticks → **0 transmissions**; location sharing OFF; no TX authorization stored; after an explicit "send again", exactly 1 request, for a new message | PASS |
| 11 | Delete selected messages | 3 messages (one with original bytes) and the newest voice clip | PASS |
| 12 | Recover again | deletions persisted; new ids above every earlier id (floors) | PASS |
| 13 | Interrupted storage operations | 10 operations × a cut at every program and erase, prefix and scattered tears: **276 cuts** | PASS |
| 14 | Recovery behaviour | every single-record operation left the old or the new state; multi-record operations left 82 valid intermediate states (each record old or new, no orphans); after every cut: store consistent, nothing transmitted, held count unchanged, restart idempotent | PASS |

**Note on multi-record operations** (mark a conversation read, delete a conversation, save several preference
groups):
- They are **not atomic** as a group. Each record inside them is.
- A cut leaves some records old and some new. That is the documented behaviour. A UI repeats the action, and every
  intermediate state is valid.
- A transaction record would make them atomic. It was not added, because no step needs it (KNOWN_ISSUES K18B-8).

## Part B: the Phase 19A firmware messenger on M17P

- The Phase 19A firmware code (`firmware/apps/m17l_msgr.c`, `m17l_conv.c`) is compiled **read-only, unchanged**,
  into the host build.
- It is persisted through its own interface `m17l_conv_store_t`.
- The adapter `m17p_conv_store.c` serves that interface. Each record is one M17P record of type 0x60.

| # | Step | Result |
|---|---|---|
| 1 | Receive 5 SMS (Hebrew included), send 1 packet message, favorites, filter | PASS |
| 2 | Store, power off, restart: MSGR image 280 B (max 2,171 B), CONV image 105 B | PASS |
| 3 | State recovered; the in-flight message reads FAILED (resend by hand); 60 s of polling → 0 transmissions | PASS |
| 4 | Power cut at every program and erase of an image rewrite: 32 cuts, 20 read the old image, 12 the new, 0 anything else | PASS |

The latest run: **103 checks passed, 0 failed, 276 + 32 power cuts.**

## What this shows, and what it does not

**What it shows:**
- The proposed contract and the Phase 19A interface both keep state across a power loss on the modelled flash.
- They never resume a transmission.
- A cut at any program or erase leaves a valid state.

**What it does not show:**
- That a real DM32 flash behaves like the model.
- That a region exists for it. None does.
- Anything about the radio's scheduling. Storage must run in its own task, never in the audio path (IR-18A-8).

**What Session 2 needs to decide** (IR-18B-4):
- Adopt `m17a@1.0` directly, or keep the Phase 19A whole-image records on the adapter.
- The adapter is the smaller change. The contract gives per-message records: less rewriting, and per-record
  recovery.
- Phase 19A images carry no time stamps, so conversation order after restart relies on the image order
  (KNOWN_ISSUES K18B-6).
