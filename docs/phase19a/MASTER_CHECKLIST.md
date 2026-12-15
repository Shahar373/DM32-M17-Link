# Phase 19A: master checklist

Labels: **HOST** (a build or test in the container), **SIMULATION** (the radio's screen code in uiSim),
**SYNTHETIC** (made-up contacts and messages), **HARDWARE** (on a radio: none in this phase). The switch is
`CONFIG_M17LINK_MSG_V2` (overlay 0900), on in the m17link-experimental profile and off everywhere else (integration,
lean, lean-net and daily).

| # | Item | State | Evidence | Where |
|---|---|---|---|---|
| 19A.1 | Audit of the existing messaging screens, with real baseline screenshots | done | SIMULATION, 13 baseline shots from develop 237bc1c | [EXISTING_UI_AUDIT.md](EXISTING_UI_AUDIT.md), `ui-previews/phase19a/baseline/` |
| 19A.2 | Conversations grouped by contact, plus "Everyone" for broadcasts | done | SIMULATION flows `open-chats`, `names`, `filters` | [CONVERSATIONS.md](CONVERSATIONS.md) |
| 19A.3 | Message information page; it shows only what was recorded ("not recorded" otherwise) | done | SIMULATION flows `open-marks-read`, `state-*`, HOST unit tests | [MESSAGE_STATES.md](MESSAGE_STATES.md) |
| 19A.4 | 8 delivery states, each shown only on evidence; SENT never as DELIVERED, DELIVERED never as READ; no new ACK | done | HOST `test_m17l_conv` (state mapping), SIMULATION flows `state-*` | [MESSAGE_STATES.md](MESSAGE_STATES.md) |
| 19A.5 | Quick replies: a manager over the 8 own slots and the 10 Hebrew built-ins, favorites first, preview; never sent without Send. The 7 synthetic defaults the brief lists are a simulator demo set (`demo quick-replies`); the firmware's default slots are part of the quick-sync contract and were not changed | done | SIMULATION flows `quick-*` (`quick-use-needs-send` ends with `m17a_sends=0`) | [QUICK_REPLIES.md](QUICK_REPLIES.md) |
| 19A.6 | Read/unread, favorites, delete, clear read, draft kept, search, filters; destructive actions confirm with Cancel first | done | SIMULATION flows `mark-unread`, `favorite-*`, `delete-*`, `clear-read*`, `search*`, `filters`, `draft-kept` | [CONVERSATIONS.md](CONVERSATIONS.md) |
| 19A.6 | No persistence claim: the local state is volatile; the storage interface is ready for Phase 18A | done (by design) | HOST memstore tests | [STORAGE_INTERFACE.md](STORAGE_INTERFACE.md), K-19A-1 |
| 19A.7 | Hebrew and RTL: every new string translated (118 keys), screens mirrored | done | SIMULATION 39 Hebrew runs, 8 `rtl-*` flows | [RTL_VALIDATION.md](RTL_VALIDATION.md) |
| 19A.7 | Hebrew keypad review and memory cost | done | review, HOST sizes | [HEBREW_INPUT.md](HEBREW_INPUT.md) |
| 19A.8 | Three design concepts, the best one built, concepts labelled; dark and light themes | done | concepts A and C drawn and marked NOT IMPLEMENTED; B built; SIMULATION themes | [DESIGN_COMPARISON.md](DESIGN_COMPARISON.md) |
| 19A.9 | Memory on lean: UI stack margin 640 B kept; 8 KiB RAM and 32 KiB flash reserves kept. V2 is not on in lean; its cost there was measured with a test build (+20,684 B flash, +712 B RAM, stack unchanged) | done | HOST builds and `make stack-check` on 5 profiles | [MEMORY_REPORT.md](MEMORY_REPORT.md) |
| — | Demo scenarios (16) and a Windows launcher | done | SIMULATION | `tools/messenger-simulator/` |
| — | 24-screen offline HTML gallery, and a PDF | done | SIMULATION, 52 images, 0 failed | `docs/development/ui-previews/phase19a/` |
| — | Tests, sanitizers, proof that no UI operation transmits | done | HOST and SIMULATION, ASan+UBSan 0 findings | [TEST_RESULTS.md](TEST_RESULTS.md) |
| — | Hebrew final report and user guide | done | — | [REPORT_HE.md](REPORT_HE.md) |
| — | Hand-off, known issues, integration requests | done | — | [HANDOFF.md](HANDOFF.md), [KNOWN_ISSUES.md](KNOWN_ISSUES.md), [INTEGRATION_REQUESTS.md](INTEGRATION_REQUESTS.md) |
| — | Anything on a radio | **not done** | not allowed in this phase | HARDWARE checklist in [HANDOFF.md](HANDOFF.md) |

## Boundaries kept

| Boundary | How it was kept |
|---|---|
| No radio, flashing or RF | Only uiSim and host builds were used. No serial port was opened. |
| No change to transmission, the modem, channel access or wire formats | No file of those was touched. The messenger store and its save image are unchanged. The one new store function, `m17l_msgr_mark_unread`, only clears a flag. |
| No new automatic transmission | No timer, retry or automatic reply. Sending is only through the existing Write screen's Send. |
| No external flash, encryption or frequency hopping | None of that code was touched. Storage is an in-memory interface. |
| Audio and Codec2 (Session 3), storage (Session 1) | Not touched. See [INTEGRATION_REQUESTS.md](INTEGRATION_REQUESTS.md). |
| `firmware/upstream.lock`, GitHub Actions, shared root docs, the SDK | Unchanged. |
| Safeguards and accessibility | The stack gate, the image checks, the tests and the menu audit all run unchanged. The existing Messages screens stay reachable (flows `legacy-*`), and the font and theme settings apply to the Chats too. |
