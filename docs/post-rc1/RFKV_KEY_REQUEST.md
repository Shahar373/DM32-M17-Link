# Proposed RFKV key allocation request (DRAFT, not sent)

**Status: prepared for the owner. No upstream maintainer was contacted and no key number was chosen or allocated. This text may only be sent after separate approval.**

To: the RadioFoundry maintainers (via the project's usual channel).
From: the M17Link project.

## Request

One key number in the RFKV codeplug settings area (`docs/spec/codeplug-settings.md`, `core/codeplug/codeplug_kv.h`) for an M17Link preferences record.

| Item | Proposal |
|---|---|
| Name | `M17L_SETTINGS` |
| Type | RECORD, grown only by appending, version byte first |
| Size | 16 bytes in version 1 (at most 64 bytes ever, so one entry stays small in the 4 KB sector) |
| Key range | one number outside the families already defined in `codeplug_kv.h`, chosen by the maintainers; the meaning of the number never changes once assigned (the RFKV rule) |
| Writers | M17Link firmware only, only on an operator-confirmed change, through `codeplug_kv_set`; never periodically |
| Readers | M17Link firmware only. Other firmware skips the key and keeps it on rewrite (the documented unknown-key rule) |
| Contents | device role label, display flags, GPS report mode (default off), boot melody preference, Gateway monitor preference, CRC16, 8 reserved bytes. **Never** TX authorization or session state |
| Cost | one entry of 20 bytes (4-byte entry header + 16); at most one whole-sector journaled rewrite per confirmed change |
| Impact on you | one more key documented in `codeplug-settings.md`; no new flash range, no change to the storage layer |

## Evidence

* Host prototype and simulation: `research/storage/settings` and `tests/storage/c/test_m17set.c` (828 checks; power cut injected at every flash operation of a write; other owners' entries preserved byte for byte).
* Cost analysis of one write: `docs/post-rc1/PERSISTENT_SETTINGS_PROTOTYPE.md` section 4.
* Storage audit: `docs/post-rc1/PERSISTENT_SETTINGS_AUDIT.md` (RFKV area 0x70E000-0x70EFFF, no free range).

## Alternatives, if you prefer

1. A key in an M17Link-reserved sub-range that you define, so future M17Link keys need no further requests.
2. The RadioFoundry settings ring (`OSET`) as a new field of the settings record, if you want preferences there instead.

## What we will not do

Write any key before the number is assigned and a hardware check was done with the owner present. Until then every setting stays RAM-only as in Preview.
