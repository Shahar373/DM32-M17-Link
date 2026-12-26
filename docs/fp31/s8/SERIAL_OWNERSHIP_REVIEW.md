<!-- SPDX-License-Identifier: MIT -->
# One program at a time on the radio's port

Session 8, 2026-12-26. Revision `08b389239e9d8e097c8372f0bfbeaf17540edb17`. HOST and SIMULATION: real processes, real `kill -9`, pseudo-terminals as the cable, a private mount namespace so that real
user numbers and real folder names could be used. No physical port. Findings in full: [FINDINGS](FINDINGS.md).

## Verdict

**The managed hand-over (gateway → updater or CPS) is sound.** It survived every order of crash and restart that was tried, and it never falls back to working alone when the gateway's answer is missing, old or wrong.
**The protection around it has holes**: the direct updater, seven tools without a lock, and a shared rule that depends on every program finding the same folder and the same name.

## Every way to a port

| Program | Lock before the port is opened | Second layer (exclusive open) | In doubt |
|---|---|---|---|
| Vehicle gateway | yes, both folders | yes | does not open |
| Phase 10 gateway | yes, its own folder | yes | does not open |
| SDK transport, SDK programs, Studio, `m17kiss`, `tnc_status` | yes, all known folders | **no** | refuses |
| CPS lease | yes; managed never becomes direct | no port code yet | ends |
| Updater, managed | the folders the gateway names | yes | ends |
| **Updater, direct** | **its own and Phase 10's, not `/run/m17link`** (S8-30) | yes, after opening | **goes on** |
| **`fw_identify`, `hw_collect`, `m17_packet_report`, `devdiag`, `fwval`, `fp3_kit read`, `st02`** | **none** (S8-31) | no | **open and write** |

SDR, Home Station, Station Map, research, C code and the Windows scripts open no port of their own.

## Findings

| ID | Severity | Short |
|---|---|---|
| **S8-30** | **P1** on a Pi | the direct updater does not see `/run/m17link` when an ordinary user starts it: two programs held one port |
| **S8-31** | **P1** on a computer with a gateway | diagnostic tools wrote 8 to 17 bytes to a port that another program held |
| S8-32 | P2 | lock identity: another user's default folder, a link outside `/dev`, a deleted lock file, or a folder made later each let two SDK programs in. Exclusive open in the SDK would close all four |
| S8-33 | P2 | the vehicle gateway **raises DTR and RTS** and lowers them after opening, at every connect. OW-6 files this under Phase 10 only; the vehicle gateway uses the same class |
| S8-34 | P2 | a short race: a process can take a lock of another process for its own |
| S8-35 | P2 | a close that fails gives the lock back although the port is still open |
| S8-36 | P2 | after a replug with a new `ttyUSB` number, a half-written radio cannot be recovered through the updater. Safe, but stuck |
| S8-37 | P2 | the shipped **`oldsdr` user unit** locks in `/tmp/m17link`. The updater's service has a private `/tmp` and cannot work with it; a command with `sudo` does not see its lock |
| S8-38 | P3 | two packages create `/run/m17link` with different owners; a power cut can forget a lease; the gateway does not try again when its lock folder could not be made at start |

## Tried and sound

| Case | Result |
|---|---|
| `kill -9` of any holder | the kernel frees the lock at once; stale files never block; the updater leaves no writer behind |
| Gateway started while the port is lent, also after `kill -9` | never opens it; the state becomes "returned" |
| A lease that runs out during a write | cannot happen: only a lease that was never taken up runs out |
| Old generation, `resume` while held, reconnect while lent | refused |
| Lock folder missing, not writable, a broken link, not readable | counts as held in the managed path and in the SDK |
| `/dev/serial/by-id/…` against `ttyUSB0` | one key |

## Tests

| Run | Passed | Skipped |
|---|---|---|
| Gateway lease, ownership, contention, devlock | 91 | 0 |
| `tests/fp31_integration` and the SDK's lock tests, all six participants | 103 | 0 |
| Updater lease and lock folders | 101 | 1 |
| Studio port guard | 7, and 1 failure: `libEGL` is missing here | 0 |

**Mutations: 15 tried, 8 caught, 7 survived.** The survivors: the key without `realpath`; the exclusive open removed from the gateway, and from the updater; DTR and RTS left up by the gateway; the SDK lowering them only
after opening; the folder's rights; the updater unit pointed at another folder. **The exclusive open is all that keeps the gateway and the direct updater apart in S8-30, and no test would notice its loss.**

The reason S8-30 was not found: every participant of the acceptance test is handed the same folders. "Another user, with the default folder", which OWNERSHIP_REVIEW itself calls the weak point, is not
tried for the updater.

## Rule until the P1s are closed

1. Diagnostics, the FP3 kit and ST-02 run **on a PC only**, with the cable moved there, never on the Pi.
2. On the Pi the updater runs managed or not at all.
3. Before any cable work: `systemctl` shows the gateway stopped, for the system unit **and** the user unit.

Not checked: a real CH340, unplugging, the real levels of DTR and RTS, systemd's groups on a Pi, COM ports on Windows (the system opens those exclusively), what a stray byte does to a real write.
