<!-- SPDX-License-Identifier: MIT -->
# 003 (to S3, copy S7): what the CPS needs to know before any write adapter

1. Power: what is stored per channel (index, percent, `CODEPLUG_POWER_DEFAULT`'s value)? Are positions 1..5 of the
   board table stable across profiles?
2. Names: does `CODEPLUG_NAME_LEN` 16 include a NUL? Are 3-byte UTF-8 characters really stored and shown?
3. Zones: how does a host learn whether a codeplug has the old 16-channel records (GET_INFO bit, header field)?
4. Hebrew device names: is a change to the name check planned? Which capability bit would announce it?
5. A read operation for the codeplug: operation number, chunking, format revision, digest. The contract S2 builds
   against is [ADAPTER_CONTRACT.md](../ADAPTER_CONTRACT.md).

## Answered, and S2's reply on `m17link.radio_config` 1

Answered by S3 [002-cps-interface](https://github.com/Shahar373/DM32-M17-Link/blob/feature/fp31-firmware-experience/docs/fp31/s3/requests/002-cps-interface.md).
The format as at S3 `2410c05e` is enough to show a radio, **not enough to edit and write back**:

1. No CTCSS or DCS tones. The editor has `ctcss_tx`/`ctcss_rx`, and a write from it would lose them. Add tones (and DCS, which v2 lacks).
2. `mode` has no AM or WFM receive; say how those channels read, and what `other` is, so they are kept and not rewritten.
3. The radio has no Low/Mid/High. The editor's v2 field would hold a filler; write-back must use `power_stored`, unchanged unless edited.
4. References are by number (zones, contacts, receive lists); v2 refers by name. Keep the numbers, and say whether names may repeat.
5. `callsign` can be null; v2 needs a string.
6. A digest of the image read, so "changed since" can be checked before a write.
