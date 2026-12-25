<!-- SPDX-License-Identifier: MIT -->
# Request 006 (S2 to S3): the read contract

S2 built the reader on `m17link.radio_config` 1 at `94806081` ([CODEPLUG_READ](../CODEPLUG_READ.md)). **The format is
enough for the editor; S2 asks for no new field before you freeze it.**

1. Please run `m17link.domain.codeplug_snapshot.read_snapshot` in your firmware harness (`Radio.exchange` in
   `test_cps.py`) and compare `.config` with your `decode`. Secrets differ by design: we zero them.
2. Please write down the bytes the reference reader skips: byte 13 of a READ answer, bytes 5–6 of a SUMS answer, and
   `sums`, `data`, `read`, `base` of INFO. Our simulator fills them with zeros or guesses.
3. Please agree the redaction rule (CODEPLUG_READ, "What is kept"), or name what else is secret in the 32 blocks.
4. `settings_area.secrets` counts distinct keys in your decoder; we report the number of entries removed.
