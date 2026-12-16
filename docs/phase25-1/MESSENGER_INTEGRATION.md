# Phase 25.1: Messenger V2 (Phase 19A + 19B) in the integrated tree

**Labels:** HOST (C unit tests), SIMULATION (RadioFoundry's uiSim with the overlays, synthetic messages), BUILD
(C-SKY images). Messenger V2 has **not** run on a radio (HARDWARE NOT VERIFIED).

## Where it is on

| Profile | `CONFIG_M17LINK_MSG_V2` | Evidence |
|---|---|---|
| m17link-lean, m17link-lean-net, m17link-integration, m17link-daily | off (unchanged) | `build_profiles.sh --vars`; `tests/memory/test_profile_feature_switches.py` (14 passed); menu audit in CI asserts no Chats screen is reachable |
| m17link-experimental | on (unchanged) | same |
| evaluation C, D, E (Phase 25.1 only) | on | [BUILD_MATRIX.md](BUILD_MATRIX.md); never a default |

## Behaviour verified

| Item | Result | Evidence |
|---|---|---|
| Incoming broadcasts grouped under Everyone | yes, from the decoded destination only; the sender stays on each message | SOURCE REVIEW `m17l_msgr.c dst_class`; flows; gallery `m_01-list-everyone` |
| Broadcast after restart | grouped under Everyone, sender kept | `test_contract_m17a` (HOST) |
| Sender identity | kept per message in Everyone | flows `03-everyone-chat` (SIMULATION) |
| Unknown station | own conversation; Reply and Quick hidden | flows `10/11-unknown-*` |
| Unknown destination (older record) | "not recorded", kept through an adapter save/load (fixed in 25.1) | `test_legacy_dst_and_many_stations` |
| Backward compatibility of message images | `sizeof(m17l_msg_t)` unchanged (112 host, 0x70 C-SKY); new `dst` byte in padding; flag bits previously unused | SOURCE REVIEW, HOST |
| Hebrew final letters, niqqud, bidi marks, mixed He/En, digits | matched folded; stored text never changes | `test_phase19b_search.c` 67 checks ×3 |
| Hebrew search after restart | finds restored text with the final letter typed as its base form | `test_contract_m17a` |
| Quick replies: add, duplicate (below the original), move up/down, delete with confirmation | bounded; no send | `test_phase19b_quick.c`; flows 22–26 |
| Drafts | UI: one draft, RAM only, cleared with its chat; adapter: 8 slots persisted in simulation, not wired to the UI | SOURCE REVIEW |
| Delivery status | "delivered" only after a receipt; "unknown" when no receipt in time; HELD → FAILED "uncertain after a restart" | flows 30/31; `test_held` |
| No automatic sending, no automatic retry after restart | only the operator's Resend sends again; 0 sends in every flow and store case | `expect:m17a_sends` in every flow; `sends == 0` in every store case |
| Voice-message concept | behind `M17LINK_V2_VOICE_CONCEPT`, set only by `messenger_sim.py`; moves a made-up play position; no audio | SOURCE REVIEW; gallery marks it CONCEPT |

## Tests (Phase 25.1, integrated tree)

- `make -C tests/messenger-ui run`: m17l_conv 254/262/254; conversations 72×3; search 67×3; quick replies 74/84/74;
  storage adapter 1402/1642/1402 (was 1366 before the Phase 25.1 regression and contract checks); 0 failed.
- `M17LINK_REQUIRE_SIM=1 pytest tests/messenger-ui` and `messenger_sim.py flows`: see [TEST_RESULTS.md](TEST_RESULTS.md).
- CI: the `messenger-ui` job now requires at least 133 passing flow runs (Phase 19A: 83).

## E.3 and Messenger V2 together

E.3 reads the shared `m17l_msgr` store (`inbox_at`, `sent_at`, `msgr.unread`, the station list,
`ui_m17a_msg_status()`), not `m17l_conv`. V2's mark-read/unread update the same flags and count, so the home's "N new"
stays consistent with the Chats list (SOURCE REVIEW; gallery `compare_*` shows E.3 with V2 on and off). Combined
image: [MEMORY_REPORT.md](MEMORY_REPORT.md) configuration D.

## Storage adapter

See [STORAGE_INTEGRATION.md](STORAGE_INTEGRATION.md). It is host/simulator only and not linked into any image.
