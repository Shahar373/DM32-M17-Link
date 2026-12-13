# Session 1 status (Studio, Python SDK, host KISS, DATA ONLY, APL, messaging, simulation)

Branch `claude/nice-ramanujan-2zu5nc`, based on `codex/c1a-timing`. Draft PR Shahar373/DM32-M17-Link#1 (not merged).
Nothing below is hardware-verified. Every result comes from simulation or from the firmware's C code compiled on the
host.

## Change requests

| CR | What | State | Where |
|---|---|---|---|
| CR-001 | absolute-deadline stream pacing with a small lead | done (host) | `m17link.pacing`, `docs/development/PACING_CR001.md` |
| CR-002 | cancel with OP_ABORT, not a 0-byte frame | done (host); the firmware has OP_ABORT | `bearer._abort`, `tests/sdk/test_cr002_*` |
| CR-003/004/006 | zero_fill, TX inhibit, channel CAN in status/info | done by Session 2 as status v2; host reads them | `kiss.parse_status`, `HOST_FIRMWARE_API_PROPOSAL.md` |
| CR-005 | completion from the radio, failure on refusal | done (host) on v1 (estimated), ext v1 (`tx_completed`) and v2 (`result_seq` + `last_result`) | `bearer._await_completion`, `_v2_result` |
| CR-007 | shared radio connection, TX lease, event fan-out | done (opt-in in Studio) | `studio/m17link_studio/shared_link.py` |

## Session 2 requests to Session 1

| # | Request | State |
|---|---|---|
| S1-1 | read GET_STATUS v2 bytes 12–16 | done: `last_result`, `result_seq`, `queued`, `capacity`, `valid` |
| S1-2 | unknown when the `valid` bit is clear or 0xFF / 0xFFFFFFFF | done for zero_fill, inhibit, queue, channel activity, channel_can |
| S1-3 | wait for `on_air` = 0 and a new `result_seq` | done: before a stream (idle wait, else "still on air") and after (completion) |
| S1-4 | DATA ONLY CAN = the radio's `channel_can` | done: `DataOnly(can=None)`; the radio wins, the log says so |
| S1-5 | simulator: TX inhibit allows arming, refuses TX with 2 | done |
| S1-6 | simulator: watchdog resolution 80–100 ms | done (20 ms poll) |
| S1-7 | label each status value with its source | done in the DATA ONLY tab (TX inhibit, last TX result). The Messenger and Files tabs show no radio status fields |

Also aligned: encrypted LSF → 6, early stream → 7, CAN mismatch → 10, queue full → 11, results 1–8. See
`HOST_FIRMWARE_API_PROPOSAL.md` §5.

## Session 3 requests to Session 1

| # | Request | State |
|---|---|---|
| S1-1 | review the two `bidi.py` fixes | reviewed and accepted verbatim. 0 mismatches in 20,000 random Hebrew/Latin/digit/bracket lines against python-bidi 0.6.12. Two limitations reported back (see `SESSION1_REQUESTS.md`). The file is byte-identical on both branches |
| S1-2 | quick replies in the Q-3 format, limit in UTF-8 bytes | done: `m17link.quick_replies` (v1 document, firmware 24 B × 8, proposed 48 B × 12) and Studio's Quick replies tab (byte counter, refuses to save what does not fit). Nothing is sent to the radio until S2-3 |
| S1-3 | five message states as the radio shows them | open. The SDK messenger already has queued/submitted/sending/sent/delivered/failed and never shows delivered without a receipt. The mapping to the radio's five names is not done |
| S1-4 | Hebrew contact names need a codeplug change | not Session 1 (codeplug format is firmware); noted |
| S1-5 | final logo | not Session 1; open for Shahar |

## Other work this cycle

- **APL file transfer in Studio** (Messenger → Files): sizes 1/3/4/10/25/50/100 KB, resume, the link lost and found again,
  time-scaled simulation that reports simulated and real time apart. Screenshot: `docs/ui-ux/studio/files_tab.png`.
- **Adaptive transport research** (`docs/development/ADAPTIVE_TRANSPORT.md`): the packet bearer carries 25 B per 40 ms
  frame against 16 B for the stream, so the stream wins only when the overhead per transmission exceeds about 0.76–0.79 s
  (no loss) or 1.5–1.7 s (0.1 % loss). The policy is experimental and the manual choice stays.
- **Fault campaign** (`docs/development/FAULT_CAMPAIGN.md`): 1000 transfers, 16 faults. Successful 556, rejected 186,
  detected corrupt 173, **undetected corrupt 0**, timeouts 23, cancelled 62, zero-fill 0, queue overflows 0, watchdog
  stops 91, violations 0.
- **DATA ONLY receiver**: an exact duplicate frame (same number, same payload) is dropped, not fatal. A repeated number
  with other content is still rejected.
- **Codec2**: built from source (`tools/scripts/build_codec2.sh`); the three tests that were skipped for want of it run
  now.

## Tests

See `SESSION1_HANDOFF.md` for the commands and the last full run.
