# For the PR #44 owner: G-5b / G-5c verification and the GPS capability change (Gateway head: see PR #23)

1. Build the composite from the current `feature/gateway` (`tools/system_integration/build_composite.sh <dir>`; `export SI_TREE=<dir>`).
2. **G-5b:** `pytest tests/system_integration/test_g5.py` now XPASSes the strict test `test_handheld_texts_at_a_normal_pace…` (93 s). Delete its
   xfail marker and its line in `EXPECTED_XFAIL.txt`. Evidence and the original-vs-fixed comparison: `docs/integration/G5B_EVIDENCE.md`.
3. **GPS capability change:** the DM32 backend reports `caps.rx_location = True` when the radio advertises RX_PACKET (F2 position forwarding).
   `test_paths.py::test_b_voice_is_an_unavailable_interface…` still asserts `rx_location is False`; change that line (voice RX/TX stay False).
4. **G-5c:** copy `docs/integration/g5c_composite_witness.py` into `tests/system_integration/` (cable out with a pending receipt; HOST, ~2 min).
   Contract: `docs/integration/G5C_RECEIPT_RECOVERY.md`.
5. The endurance runner could record per-message rows (K51); the hourly budget (K50) is unchanged at 120, so a 1 message/min each way load leaves some
   Gateway texts QUEUED (`budget_reserved`).
Nothing here needs hardware; every result is HOST/SIMULATION.
