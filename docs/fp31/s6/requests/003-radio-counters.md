<!-- SPDX-License-Identifier: MIT -->
# 003 (to S3, with S4 for the event): per-transmission receive counters from the radio

**Change wanted:** at the end of each received transmission, report over the existing KISS/USB link: transmission id,
frames expected and received (from sequence numbers), longest run of missing frames, CRC failures, sync losses and the
effective mode. Anything the radio cannot count is left out, not sent as zero.

**Why:** without it, live voice loss, CRC and sync history are `unavailable` in the lab, and field voice range must
rely on word scoring and the SDR.

**Contract:** C11 (`fp31.linkq` metric kinds); a new event would be `lab.rx_stats` (C16), registered by S4.

**Test that shows it:** a simulator transmission with a known dropped frame yields a `voice` record with
`frames_expected`, `frames_received` and `max_consecutive_loss`.

**Added 2026-12-24 (reconciliation):** also wanted, per transmission in **both** directions and readable after the fact:
a sender transmission counter, a power-on session number (so a restart is visible), the receiver's copy of the sender's
counter, and totals since power-on (sent, received, failed) that an operator can read off the screen. No detailed log
on the radio is assumed. Until then the field sheet's `seq` column is used.
