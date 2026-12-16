<!-- SPDX-License-Identifier: MIT -->
# Phase 19B: master checklist

Labels: HOST (built and run on the host), SIMULATION (RadioFoundry's UI simulator or simulated flash), HARDWARE (a
radio). **Nothing in this phase is HARDWARE.**

| # | Item | State | Evidence | Doc |
|---|---|---|---|---|
| 19B.1 | Broadcasts in Everyone, each message keeps its sender | done | HOST 72 checks; SIMULATION flows `19b-bcast-*` | CONVERSATION_MODEL.md |
| 19B.1 | Direct messages grouped by station; a channel or route change adds no conversation | done | HOST `test_repeated_contact_and_channels` | CONVERSATION_MODEL.md |
| 19B.1 | Missing destination shown honestly; old records readable | done | HOST migration test; flows `19b-nodst*` | BROADCAST_HANDLING.md |
| 19B.1 | Tests: broadcast in/out, direct, unknown sender, unknown destination, repeated contact, channels, deleted alias, missing stamp, duplicates, ordering | done | `test_phase19b_conv.c` | CONVERSATION_MODEL.md |
| 19B.1 | Over-air protocol unchanged | done | no change to packet code; local byte in padding | BROADCAST_HANDLING.md |
| 19B.2 | Fold ך ם ן ף ץ for comparison only | done | HOST 67 checks; flows `19b-search-final-*` | HEBREW_SEARCH.md |
| 19B.2 | Niqqud, mixed text, numbers, callsigns, whitespace, case, punctuation, lines, Unicode edges | done | `test_phase19b_search.c` | HEBREW_SEARCH.md |
| 19B.2 | Keypad review; full reference; no unrelated key change | done (no key changed) | SIMULATION; code review | HEBREW_KEYPAD.md |
| 19B.3 | Create, preview, edit, duplicate, delete, reorder, favorites, empty slots, limits, invalid text | done | HOST 74/84 checks; flows `19b-quick-*` | QUICK_REPLIES.md |
| 19B.3 | Choosing a reply never transmits | done | every flow checks `m17a_sends` | QUICK_REPLIES.md |
| 19B.3 | Hebrew and English examples; screen fit | done (8/10 HE, 9/10 EN fit 24 B) | HOST; gallery 20–26 | QUICK_REPLIES.md |
| 19B.4 | Adapter on the Phase 18A model (host/simulator only) | done | HOST+SIMULATION 1,366 / 1,606 checks | STORAGE_ADAPTER.md |
| 19B.4 | Restart, migration, partial, corrupt, unavailable, full, interrupted | done | `test_phase19b_store.c` | STORAGE_ADAPTER.md |
| 19B.4 | Pending messages HELD after a restart, never resent | done | `test_held` | STORAGE_ADAPTER.md |
| 19B.4 | Interface contract and Phase 18B dependencies | done | — | STORAGE_ADAPTER.md |
| 19B.4 | On-radio persistence | **not done (not claimed)** | — | KNOWN_ISSUES K-19B-1 |
| 19B.5 | Detail from stored fields only; no range; no current RF on old messages | done | flows `19b-*-info`, `19b-detail-chars` | MESSAGE_METADATA.md |
| 19B.5 | Proposal for per-message quality metadata | done (proposal) | — | MESSAGE_METADATA.md |
| 19B.6 | Voice presentation with synthetic metadata (icon, duration, direction, play, stop, unavailable, incomplete, codec) | done, **CONCEPT** | flows `19b-voice-*` | VOICE_UI_PROPOSAL.md |
| 19B.6 | Requirements for Session 3 | done | — | VOICE_UI_PROPOSAL.md |
| 19B.7 | Isolated evaluation script; Lean default unchanged | done | `lean_eval.sh` | LEAN_EVALUATION.md |
| 19B.7 | Lean, Lean+V2, experimental, integration: flash, RAM, stack, symbols, menus, rendering | done | HOST builds; stack gate PASS | LEAN_EVALUATION.md, MEMORY_REPORT.md |
| 19B.7 | Translation-table overhead with V2 off | investigated: about 352 B, not zero | symbol diff | MEMORY_REPORT.md |
| Visual | 35 screens EN+HE, light theme, before/after, concepts marked, HTML + PDF | done (73 captures, all checks passed; 54 with a before capture; 6 concept) | SIMULATION | `docs/development/ui-previews/phase19b/` |
| Tests | V2 tests, 19A flows, Hebrew, grouping, storage, quick replies, memory and stack, firmware builds, menu audit, sanitizers | done | TEST_RESULTS.md | TEST_RESULTS.md |
| Safety | Navigation, deletion, search, restore and quick-reply selection never send | done | every flow and gallery capture checks `m17a_sends` | TEST_RESULTS.md |
| Defaults | V2 not on by default in Lean, Integration or Daily | kept | `build_profiles.sh` unchanged | LEAN_EVALUATION.md |
| Docs | the 16 documents and the Hebrew user guide | done | this folder | — |
