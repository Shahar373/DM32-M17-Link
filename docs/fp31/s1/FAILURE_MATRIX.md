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
| Written and verified, operator says it did not start | failed (`radio_did_not_start`) | usually | recover to the last version that worked |
| Written and verified, nobody answers, or no GET_INFO | unknown (`boot_unconfirmed`) | yes | restart, then `check`; or recover |
| The radio answers without a callsign | unknown (`identity_unconfirmed`) | yes | `check` again, or recover |
| Another callsign, a missing capability | failed (`post_check_failed`) | operator decides | check the radio and version; `check` or recover |
| Gateway below contracts 2, unreachable, refusing, wrong token, unclear answer | aborted | nothing to recover | no port opened |
| A mandatory lock folder cannot be taken (missing, not a folder, no permission) | aborted `lock_folder_unusable` | nothing to recover | no port opened; taken locks released; cable given back, result recorded |
| Another program holds the port in any of those folders | aborted `port_busy` | nothing to recover | the same |
| Gateway lost after writing began | the write finishes; gateway fact `unknown` | yes | check the gateway |
| Resume accepted, radio does not come back to the gateway | firmware done, gateway `not_restored` | no write needed | `firmware_installed` true: the screen says the installation succeeded and only offers to give the cable back |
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
recovery without the application; no restart answer; GET_INFO silent, contradicting or without a callsign; every row of
`update_outcomes.json`; every hand-over transition (unreachable, timeout after release, malformed or incomplete grant,
missing generation, lock failure, lease changed before the first write, resume refused or unknown, radio not back);
stale or foreign web requests. lock folders: `test_lock_folders.py`; installation against gateway: `test_answers.py`.
Against S4's real gateway application: `test_s4_integration.py`.

Not covered: real electrical behaviour, partially erased sector patterns of real flash, USB re-enumeration under another
port name, a Windows or Pi power cut with a real file system, a real Pi, two real users' permissions on the lock
directories (one unprivileged user against one root-owned or closed folder is tested), a real Phase 10 gateway (a process
holding its lock is). Queued messages being held (I-12) is S4's behaviour and
was not tested here.

**Same-cable swap:** identification and writing are one boot-ROM session, so swapping radios needs a power loss that
ends the session. The port number is never used as identity.
