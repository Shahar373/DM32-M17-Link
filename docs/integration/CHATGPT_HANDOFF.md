> **Superseded (Phase 16).** Historical hand-off. Current: [docs/phase16/HANDOFF.md](../phase16/HANDOFF.md).

<!-- SPDX-License-Identifier: MIT -->
# Handoff to ChatGPT (architect and reviewer), Phase 9

Branch `claude/eloquent-meitner-ukhjdw`, Draft PR against `codex/c1a-timing` (see PHASE9_STATUS.md for the commit and
the PR link). Start with PHASE9_STATUS.md, then KNOWN_ISSUES.md.

## What to review first

1. **S2-B fix, status extension v3** (`firmware/host_interface/m17_tnc.c`, `host/sdk/python/m17link/kiss.py`,
   `bearer.py`; API_COMPATIBILITY.md). The question: is a per-transaction `stream_id`/`packet_id` with separate result
   bytes enough, or do you want the host to name the transaction (an id in the LSF request)?
2. **QR_GET/QR_SET** (`firmware/apps/m17l_qsync.[ch]`, `m17_tnc.c` opcodes 0x08/0x09, capability bit 9). The exchange
   is one slot between the host task and the UI task, the check happens before any change, and the list is
   volatile. Review the lock scope (state transitions only, copies outside) and whether volatile is acceptable for
   Alpha 0.3.
3. **Message routes** (`m17l_msgr_route`, `M17L_SEND_NO_RECEIPT_OK`): over 80 bytes, the SMS route only on an
   explicit choice and never with a silently dropped receipt.
4. **Link quality halving** (`m17l_lq.c`): halving every counter of a transmission together at 65535 frames, with a
   SCALED flag, instead of a sliding window. Bounded RAM is unchanged (8 stations).
5. **Host TX state on the radio** (overlay 0300): every value carries a valid bit and is shown as "unavailable"
   without it.

## Decisions taken in this phase (please confirm or overrule)

| Decision | Why |
|---|---|
| S2-C channel activity not reported | No validated busy signal on the DM32's M17 path; a wrong "free" is worse than "unknown" |
| Quick replies volatile | No verified flash area for the messenger store; nothing unverified is written |
| `m17link-integration` is a new profile, daily keeps its home screen | The brief: the integration profile must not replace daily |
| Integration profile: home D, English default, Hebrew selectable, keypad A | The brief's provisional settings |
| Counter halving over sliding windows | Same RAM, ratios continuous within 0.02 %, simplest to verify |
| The Session 1 campaign discrepancy is closed as "uncommitted code" | Every committed revision reproduces its own numbers exactly, across hash seeds, clock behavior and CPU load |

## Questions for you

1. S2-C: should the TNC report squelch-open as `rx_active` only (a weaker claim than "busy"), once measured on the
   radio, or should the field stay unused until an M17-specific detector exists?
2. Quick replies: is RAM-only acceptable for Alpha 0.3, or should persistence wait for a verified flash area and
   block the feature's promotion to daily?
3. Codec 2 1600: if part B shows the RAM FFT closes the gap, the brief forbids enabling it permanently. Which next
   step do you prefer: a smaller targeted move to RAM, a different FFT, or a 3200-only daily?
4. Should the link quality station screen show "scaled" (K6), or is the debug link's `lq.scaled` enough?
5. Memory: do you want candidate 1 (`qsync` to `.bss`, 236 B flash) now, or batched with other cleanups after
   hardware results?

## What is not done

Everything that needs the radio: KNOWN_ISSUES.md K1, K3, K4, K9, K10, K12.
