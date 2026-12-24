<!-- SPDX-License-Identifier: MIT -->
# Recoverable and unrecoverable situations

"Recoverable" means in simulation; none of it has been tried on a radio.

| Situation | Job result | Recoverable? | How |
|---|---|---|---|
| Wrong radio, wrong chip, other bootloader, other data format, bad package, codec missing or changed, port busy | aborted | nothing to recover | radio not written |
| Cable or power lost before writing | aborted | yes | power-cycle |
| Cable or power lost during write or read-back | unknown | expected yes | recover; needs the boot ROM and the cable |
| The radio reports a write error; read-back differs | failed | expected yes | recover |
| Updater or Pi process dies before writing | aborted | yes | start again |
| Updater or Pi process dies after writing began | unknown | expected yes | recover |
| Written and verified, radio does not start | failed (`radio_did_not_start`) | usually | install a previous version |
| Boot ROM does not answer | aborted or unknown | not by this tool | check cable and power; otherwise hardware |
| Bootloader damaged | refused (`revision_mismatch`) | not by this tool | the updater never writes it |
| Codec slot lost and no kit or recovery image | refused | **no**, by this tool | codec material is private; the FP3 kit's first install |
| Backup folder lost | — | **no** | calibration and stock image exist only there; keep a copy |
| Data flash changed by firmware or settings lost | — | **no** | no restore mechanism; CPS channels only |
| Calibration area damaged | — | **no**, by this tool | never written by any path here |

## Fault injection (`tests/fp31_updater`, simulated radio of the pinned tool)

Covered: wrong radio, unregistered, ambiguous identity, other chip, other bootloader, wrong board, corrupt package
(several kinds), artifact changed on disk, missing/damaged/other codec, maker firmware, port contention, modified or
missing tool; cable unplugged, silent, power loss and torn write at the stages before and after writing; write error;
failed read-back; radio never answers; cancel before and during writing; process crash and restart; torn journal line;
recovery without the application; post-restart check; radio does not start; stale or foreign web requests.

Not covered: real electrical behaviour, partially erased sector patterns of real flash, USB re-enumeration under another
port name, a Windows or Pi power cut with a real file system, a real gateway lease (it does not exist yet).

**Same-cable swap:** identification and writing are one boot-ROM session, so swapping radios needs a power loss that
ends the session. The port number is never used as identity.
