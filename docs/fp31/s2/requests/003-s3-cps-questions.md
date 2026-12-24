<!-- SPDX-License-Identifier: MIT -->
# 003 (to S3, copy S7): what the CPS needs to know before any write adapter

1. Power: what is stored per channel (index, percent, `CODEPLUG_POWER_DEFAULT`'s value)? Are positions 1..5 of the
   board table stable across profiles?
2. Names: does `CODEPLUG_NAME_LEN` 16 include a NUL? Are 3-byte UTF-8 characters really stored and shown?
3. Zones: how does a host learn whether a codeplug has the old 16-channel records (GET_INFO bit, header field)?
4. Hebrew device names: is a change to the name check planned? Which capability bit would announce it?
5. A read operation for the codeplug: operation number, chunking, format revision, digest. The contract S2 builds
   against is [ADAPTER_CONTRACT.md](../ADAPTER_CONTRACT.md).
