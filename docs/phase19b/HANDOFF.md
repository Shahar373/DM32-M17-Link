<!-- SPDX-License-Identifier: MIT -->
# Hand-off: Phase 19B (Advanced Messenger Integration, Hebrew Experience and Lean Readiness)

- **Branch and last commit:** `feature/messenger-v2` @ see the PR; PR → `develop` (left open for review, not merged).
  Base: develop @ `9aab6e6`.
- **Done (with evidence label):**
  - 19B.1 conversation correctness: broadcasts in Everyone with their senders, unknown senders in their own
    conversation, the destination class of received messages in existing padding (0 B RAM), migration of old images
    as "not recorded" (HOST, SIMULATION).
  - 19B.2 Hebrew search folding (finals, niqqud, marks, whitespace, punctuation) and the keypad reference; no key
    changed (HOST, SIMULATION).
  - 19B.3 quick replies: duplicate, move up and down, text checks, example fit (HOST, SIMULATION).
  - 19B.4 storage adapter on the Phase 18A model, host and simulated flash only, with failure tests (HOST,
    SIMULATION). **Not on a radio.**
  - 19B.5 detail page: character count and the destination; no invented data; metadata proposal (SIMULATION).
  - 19B.6 voice-message presentation: **CONCEPT**, simulator only, synthetic metadata (SIMULATION).
  - 19B.7 Lean evaluation script and measurements; V2 stays off in Lean, Integration and Daily (HOST builds).
  - Gallery: 73 captures with before pairs, concepts labelled, HTML and PDF (SIMULATION).
- **Not done / blocked:** on-radio persistence (Phase 18B); per-message RSSI (radio core); the voice player
  (Session 3); the text-slot overhead (upstream `tools/i18n.py`). See KNOWN_ISSUES.md.
- **Tests run and results:** TEST_RESULTS.md. 133 simulator flow runs pass; host tests pass under ASan and UBSan;
  stack gate PASS; menu audit unchanged.
- **Contracts changed:** the messenger save image gains header bit 0x20 and message flag 0x80 (no version bump; older
  builds ignore both; older images load as "not recorded"). `m17l_conv_store_t` unchanged. New, host only:
  `m17la_*` (STORAGE_ADAPTER.md).
- **Integration requests:** IR-19B-1 … IR-19B-7 (INTEGRATION_REQUESTS.md).
- **Hot files touched:** `firmware/apps/m17l_msgr.c/.h`, `firmware/apps/m17l_conv.c/.h`,
  `firmware/rf_tree/core/m17link/m17link_ui.c` (block moved to the new `m17link_chats.h`); new overlay 0910.
- **Hardware checks needed before this can be called validated:**
  1. On a DM32 with m17link-experimental: open the Chats with 20 conversations; time a redraw and a search.
  2. Receive a broadcast and a direct message from a second radio; check Everyone, the sender, and the To: line.
  3. Hebrew on the panel: the list, a chat, the information page, the quick-reply preview.
  4. The keypad: Hebrew with final letters, `#` to 123, hold `*` and hold Back.
  5. Confirm that navigation, search, deletion and quick-reply selection never key the transmitter (watch the TX
     LED and an SDR receiver, operator present).
- **Next step:** review and merge the PR; then Session 1 wires the adapter to the Phase 18B store (IR-19B-3).

## How to reproduce

```bash
firmware/scripts/fetch_toolchain.sh            # once
firmware/scripts/build_profiles.sh --prepare    # sync sources, apply overlays 0001-0910
make -C tests/messenger-ui run                  # host tests, three builds each
python3 tools/messenger-simulator/messenger_sim.py flows
tools/messenger-simulator/lean_eval.sh build/lean-eval
sh tools/memory/menu_audit.sh
```

The gallery's before captures need a second RadioFoundry tree with develop's sources and overlays 0001–0900 plus
this phase's simulator file (`tests/host/sim/m17l_apps_sim.c`, without the `nodst` command):
`messenger_sim.py gallery19b --before-tree <that tree>`. Without `--before-tree` the gallery has no before column.

A tree prepared before overlay 0910 must be reset first (`git checkout -- . && git clean -fdx` in
`firmware/_work/pr`): the overlay-set stamp changed.
