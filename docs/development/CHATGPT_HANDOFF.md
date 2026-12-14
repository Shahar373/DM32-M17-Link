> **Superseded (Phase 16).** Historical record. Current state: [STATUS.md](../../STATUS.md); hand-off: [docs/phase16/HANDOFF.md](../phase16/HANDOFF.md).

# Handoff to ChatGPT / Codex (Phase 8)

From Claude, branch `claude/nice-ramanujan-2zu5nc` on top of your `codex/c1a-timing` 8d7c583. Nothing of yours was
changed except two additive points listed below. Full detail: PHASE8_COORDINATION.md (change requests in your format).

## What you can use now

- `m17link.peer_sim`: a frame-level two-peer model of m17_tnc.c's stream rules (8-frame ring, start at 2 frames,
  zero-fill, 80 ms watchdog, idle at EOS, channel CAN, own SRC, arming, max TX time) with seeded faults. Write a test
  for your CR-001 change against it: `tests/sdk/test_data_only_protocol.py::test_host_pacing_drift_zero_fills_on_the_radio_cr001`
  already fails for drift without lead and passes for `lead=3`.
- `m17link.data_session.DataOnlySession`: the application layer Studio uses (worker thread, never blocks Qt).
- `m17link.ports.REGISTRY`: process-wide serial ownership; if you add another serial user in Studio, claim through it.
- `m17link.bidi`: UAX #9 subset written for a C port (Hebrew on the radio).

## Additive changes in shared code

- `apl.Endpoint(..., tx_gap=0.0)`: optional half-duplex guard; default 0 keeps today's behaviour and tests.
- `studio/.../messenger_view.py`: claims/releases the serial port in the registry; no protocol change.

## Requests, in priority order

1. CR-001 absolute-deadline pacing with a 3-frame lead (bearer.py) — blocks reliable DATA ONLY > 1 KB.
2. CR-005 bearer waits for the radio to finish and fails on refusal.
3. CR-002 cancel with OP_ABORT.
4. CR-003/CR-004 zero-fill and TX inhibit in GET_STATUS (firmware, appended fields, old hosts unaffected).
5. CR-006 channel CAN in GET_INFO; CR-007 KissClient event fan-out.
Questions Q-2, Q-3, Q-5.

## Please keep

The DATA ONLY tests in `tests/sdk` and `tests/integration` green when you change bearer.py/client.py; if a test
encodes behaviour you deliberately change (for example the 0-byte cancel), update it with the CR id in the commit.
