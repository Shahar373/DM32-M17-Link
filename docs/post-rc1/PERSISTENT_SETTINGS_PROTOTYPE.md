# Persistent settings: host-only prototype (simulated RFKV)

Approved scope (owner, Round 7): the RFKV architecture and the proposed 16-byte record are approved **for design, documentation and host simulation only**, `device_role` included. This prototype writes **no physical flash**, allocates **no flash range** and is **linked into no firmware image** (the image check "no settings record prototype in the image" still applies). It uses the existing RFKV mechanism only, as modeled in `research/storage/settings/rfkv_sim.c`.

Labels: HOST + SIMULATION (`research/storage/settings`, test `tests/storage/c/test_m17set.c`, run with ASan/UBSan). Nothing is HARDWARE.

## 1. The record (version 1, 16 bytes, little endian)

| Offset | Field | Valid | Default |
|---|---|---|---|
| 0 | `rec_version` = 1 | 1 (0 never existed; larger = newer) | whole record ignored |
| 1 | `device_role` | 0 HANDHELD, 1 GATEWAY, 2 PC | 0 |
| 2 | `display_flags` | bit 0 Hebrew home layout, bit 1 compact status | 0 |
| 3 | `gps_report_mode` | 0 off, 1 manual, 2 automatic | 0 off |
| 4 | `boot_sound` | 0 off, 1 melody D | per profile (RC2: 1) |
| 5 | `gw_monitor` (Gateway audio monitoring) | 0 muted while a host owns the channel, 1 monitor | 1 |
| 6 | `crc16` | CRC-16/CCITT-FALSE over bytes 0-5 and 8-15 | mismatch: whole record ignored |
| 8 | reserved (8 bytes) | 0 | kept as found on rewrite |

Golden vector (role GATEWAY, display 3, GPS manual, boot off, monitor off): `010103010000be4a0000000000000000`. A longer version-1 record (appended fields) is read as version 1; its reserved bytes and tail are written back unchanged.

**Never stored**: TX authorization (armed, asked, the operator's yes), host sessions, pending transmissions, receipt ownership, counters. The persisted type holds exactly five bytes of preferences (a compile-time `_Static_assert` in the test). A restored role is a label: the existing gates (30 s host timeout, operator confirmation, TX gates) decide what it may do. This is the same rule as Preview today.

## 2. Behavior (all tested)

| Rule | Mechanism |
|---|---|
| Loading never writes | `m17set_load` only reads; the op counter of the simulated flash does not move |
| Missing, corrupt, wrong length, CRC mismatch, version 0 | defaults; the next **confirmed** change writes a fresh record |
| Out-of-range field | that field falls back to its default, the others are used |
| Newer record version | defaults for this run, and **nothing is written over it**, even by a confirmed change; only an explicit confirmed reset replaces it. Rolling back to this firmware and changing a setting can never destroy a newer firmware's record silently |
| Foreign, damaged or newer RFKV area | never written (RFKV rule); the module reports STORE_UNUSABLE |
| Explicit confirmation | `m17set_change(..., confirmed)`; `false` is refused. A host command, a timer or a restored value is never a confirmation |
| No write for unchanged values | same value: no change; a change reverted before the debounce: the encoded record equals the stored one, no write; 100 flushes of nothing: no write |
| Debounce and retry | 2 s after the last change; after a failed write the value in force stays, the record stays dirty, retry after 10 s |
| GPS | a stored "automatic" (2) is kept but the effective mode after a restart is MANUAL until the operator confirms automatic in this power-up. An old stored value never starts location sharing |
| Shared sector | every other owner's entry (including an unknown future key) is kept byte for byte and in place; the module adds exactly one entry and rewrites it in place |
| Power loss | the simulated flash applies the real journal sequence (erase J1, program J1, check, erase journal header, program it, erase target, program target, verify, done flag), with a power cut injected at **every** operation; a cut erase leaves noise, a cut page program leaves a random prefix. Result at all 38 cut points: valid area, other owners intact, the old or the new record, never neither (19 / 19) |

## 3. Migration and rollback

| Case | Result |
|---|---|
| RC1 or earlier (no key) | defaults; first confirmed change writes the record |
| This firmware, older/other record versions | version 1 only exists; version 0 is damage (defaults) |
| A later firmware appends fields (same version 1, longer) | read as version 1; reserved bytes and tail survive a rewrite (tested) |
| A later firmware changes the layout (version 2) | this firmware: defaults, record untouched, writes refused until an explicit reset |
| Back to RC1 or stock | they never read the key; RadioFoundry's own keys are byte-identical (tested). A CPS write that erases the area reads as defaults |

A migration (v1 to v2) is not implemented: no v2 exists. The rule it will follow is "read old, write new only on a confirmed change, keep unknown bytes".

## 4. Cost of one write (impact of the ~400 ms erase)

Evidence from the RadioFoundry sources of the pin `56417e3e` (STATIC ANALYSIS, not measured on a radio):

* `codeplug_kv_write` reads the 4 KB sector into the shared buffer, edits it, and calls `storage_sector_write` only if the sector changed (an identical sector is skipped).
* `storage_sector_write` (this board has no `replace` hook) does, under `storage_lock`: erase J1, program J1 (4 KB), CRC check, erase journal header, program it, erase target, program target, verify, program done flag = **3 sector erases + 34 page programs**.
* `spi_nor_erase_sector` and `spi_nor_program` poll the status with `hal_delay_ms(1)` (a task delay: the CPU is **not** spinning, other tasks run), but `flash_spi0.c` holds its flash mutex across the whole erase (`take()` ... `give()`), and `storage_lock` across the whole sequence.
* With the planning maxima (400 ms per erase, 3 ms per page) one write holds the flash for up to **3 x 400 + 34 x 3 = about 1.3 s**. The erase poll limit in the driver is 1,000 ms per erase. A typical sector erase of this class of chip is far shorter, but that is a datasheet claim, not a measurement here.
* **Radio task**: `radio_task > ... > channel_read > codeplug_channel > codeplug_kv_get > check_flash > rd` takes the flash mutex (stack-gate call graph). A channel or codeplug read during a write waits until the sequence ends: up to about 1.3 s of a stalled radio state machine. The same holds for `dmrrf` (`rf_task_fn > scan_usable > channel_read`) and any reader of the codeplug.
* **Audio task**: the call graph `audio_task > block > ambeVoiceAudioBlock > conceal > decode` contains no storage or flash call; the codec runs from internal flash. It is not expected to wait on the mutex, but this is static analysis: **not verified on hardware**.

### 4.1 Lock duration and write scheduling (simulation, round 8)

`research/storage/settings/lock_sim.py` (tests: `tests/storage/test_lock_sim.py`) simulates one write against readers that need the
storage lock. Label: SIMULATION. The write is the figure above (3 x 400 + 34 x 3 = 1302 ms, planning maxima, not measured). The reader
periods are **assumptions** (radio 20 ms, dmrrf 40 ms, UI 50 ms, position 1 s, 1 ms hold each); audio has no storage call in its
static call graph and is modelled as never waiting. The output shows how the stall depends on the policy, not what a radio does.

| Policy | Write starts / done (ms) | Max reader stall | Notes |
|---|---:|---:|---|
| blocking (the write at the 2 s debounce) | 2,000 / 3,302 | **1,302 ms** for radio, dmrrf, UI and position | the whole hold |
| idle-deferred (waits until no call is active) | 6,000 / 7,302 with a call over 1.5-6 s | 1,302 ms | the start moves past the call (4,000 ms deferred) but a reader that arrives later still waits: deferral chooses *when*, it does not shorten the hold |
| phase-split (lock released between the three erase phases) | 2,000 / 3,301 | **433 ms** | **not available**: it needs `storage_sector_write` in the upstream flash driver to release the lock between J1, header and target and stay power-loss safe; no change is made or proposed upstream here |

Sensitivity of the blocking hold to the erase time: 50 ms -> 252 ms, 100 -> 402, 200 -> 702, 400 -> 1,302, the driver's poll limit of
1,000 -> 3,102. A hardware measurement of the real erase time (owner present, backup first) decides which row applies.

Non-blocking persistence, as far as this prototype can go without a driver change: the value in force changes at once and the write is a
separate step (`m17set_flush`) that the UI task calls only at idle (rule 1); a failed write leaves the value in force and the record
dirty with a 10 s retry; never a write from the host link. Interaction with the UI task: the UI stays responsive unless it reads flash
during the hold; with the radio task the exposure is the table above.

Rules that follow (part of the design, enforced by the API where possible):

1. Write only from the UI task context, at idle: never while PTT, TX, RX, a scan or a stream is active; defer the flush until then (the caller of `m17set_flush`).
2. Never from the host link, never periodically, never at power-up or role change by itself: only after the operator's confirmed change, debounced.
3. Show "Saving" in the UI, since the UI stays responsive (it only waits if it reads flash).
4. Hardware check before any enablement: measure the real erase times and the longest radio-task stall with a write at the worst time (HARDWARE, owner present, one radio, backup first).

Wear: one write per confirmed operator change (3 erases of J1, journal header and target each; the journal sectors wear three times as fast as the target). At 10 changes a day that is 3,650 writes a year: the 100,000-cycle planning figure is not exhausted for decades, and the journal sectors are shared with everything that uses `storage_sector_write`.

## 5. Not done

* No key number (see `RFKV_KEY_REQUEST.md`: prepared, not sent, nothing allocated). The placeholder `0xFFF0` exists only in the prototype.
* No firmware integration, no UI, no physical write, no hardware test.
* The simulated header format is this prototype's own: it models behavior (the journal sequence, whole-sector rewrite, keys skipped and kept), not the exact bytes of RFKV.
