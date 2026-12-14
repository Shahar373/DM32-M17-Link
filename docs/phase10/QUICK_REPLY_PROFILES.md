<!-- SPDX-License-Identifier: MIT -->
# Quick reply profiles (host-side backup, manual restore)

Decision 3.2: the radio keeps its quick replies **in RAM only**; they are lost at power-off. The gateway and the
Studio keep named **profiles** on the host as backups. Nothing is written to a radio automatically: not on
connection, not after a restart, not on a schedule. Code: `gateway/m17link_gateway/qr_profiles.py`, routes
`/api/v1/qr/...`, dashboard: Settings -> Quick reply profiles. Format: the SDK's `m17link.quick_replies` v1 JSON
(the same file the Studio imports and exports).

## Limits

| Profile | Replies x bytes | Firmware |
|---|---|---|
| standard | 8 x 24 | the default images |
| extended | 12 x 48 | the experimental msg-long profile |

A radio that answers `QR_GET` reports its own limits; a restore is validated against what the radio says, not
against what the gateway assumes. Texts are NFC-normalized UTF-8; Hebrew counts in bytes (2 per letter).

## Operations

| Operation | Role | What happens |
|---|---|---|
| list, export, compare | viewer | `compare` shows the profile next to the radio's current list, slot by slot (same, changed, only in profile, only on radio) with both SHA-256 values |
| read the radio (`GET /qr/radio`) | viewer | `QR_GET`: the list, its SHA-256 and the radio's limits. Read only. |
| save the radio as a profile | admin | a backup of what the radio holds now. The same content twice is one profile; a changed one gets a new version. |
| import, save, delete | admin | import checks the format, the limits and the text |
| **restore to the radio** | admin | see below |

## Restore: the only write, and how it is guarded

1. The person opens **compare** and sees the difference. The page holds the profile's SHA-256 and the radio's SHA-256
   from that preview.
2. They press Restore and confirm. The request carries `confirm: true`, `expect_sha256` (the profile they saw) and
   `radio_sha256` (the radio content they saw).
3. The gateway refuses (409 `qr_refused`) if the profile changed since, if the radio's list changed since (another
   tool or a person on the radio edited it), or if the radio's limits cannot hold the profile.
4. It writes with `QR_SET`, reads back with `QR_GET`, and reports success only when the radio holds exactly the
   profile. A mismatch is reported as a failure, never as success.
5. Every step is audited (`qr.restore.start`, `done`, `failed`, `mismatch`) with who, which profile and both hashes.
6. The answer reminds that the radio keeps the list in RAM: it is gone at power-off and must be restored again.

Tested against the simulated radio (`tests/gateway/test_qr_profiles.py`): stale radio, stale profile, over the
limits, read-back mismatch, extended limits, audit trail, viewer/operator refused. Not yet run against a radio.
