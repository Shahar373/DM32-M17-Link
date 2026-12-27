<!-- SPDX-License-Identifier: MIT -->
# FP3.1 shared interface contracts

**Revision `fp31-contracts 6`**, 2026-12-26. Owner: the integration session (S7). Examples: [examples/](examples/), checked by
[`tests/fp31`](../../tests/fp31/test_contracts.py).

Implemented so far: C3 on the gateway side. Each contract says what **exists** (with its path) and what FP3.1 **adds**.

## Rules for every contract

1. **Additive only.** No existing field, value, bit, operation or endpoint changes meaning. The installed FP3 firmware
   (`5ea1b0d`, [host contract revision 4](../fp3/HOST_CONTRACT.md)) must keep working with every FP3.1 host program.
2. **Capability, never version strings.** A program decides by GET_INFO capability bits and HDRAW flags, never by the image
   name. Unknown bits, fields, states and reasons are ignored or shown as unknown, **never treated as success**.
3. **Absent is not zero.** A value that was not measured is `null` or missing, with its reason where it matters.
4. **Unknown is a state.** A timed-out or interrupted operation is `unknown`, never `failed` or `done`, and is not repeated
   automatically if repeating it could transmit or write.
5. JSON contracts carry `"schema": "<name>"` and `"version": <int>`. A reader refuses a higher major version; it ignores unknown keys.
6. A change to this page raises the revision, is listed at the end, and needs S7 and the owners of both sides.
7. Codes and identifiers are English and stable. Hebrew is chosen by the UI from the code ([HEBREW_UX.md](HEBREW_UX.md)).

## C1. Device identity and capabilities — `fp31.device` v1

**Exists:** KISS GET_INFO ([KISS_INTERFACE](../protocol/KISS_INTERFACE.md)): control version, capability u32, max TX s, firmware
and profile strings, status extension with the callsign-derived M17 address and CAN. Bits in
[`kiss.py`](../../host/sdk/python/m17link/kiss.py): 0–6, 8–15; [host contract](../fp3/HOST_CONTRACT.md): 16 HDRAW, 17 HDRAW_TX,
18/19 HDVOICE_RX/TX. The vehicle gateway's table is `radio/dm32/mgmt.py:capability_list`. The kit identifies a physical unit
by flash JEDEC IDs, calibration page and SHA-256 (`tools/fp3-kit/kit/fp3_kit.py identify`, `device.json`).

**Gap:** the firmware exposes **no unique hardware ID** over KISS.

**Adds:**

- `device_id`: a host-side UUID, created once per physical radio and bound to a **fingerprint** read through the boot loader
  (`program_flash_jedec`, `data_flash_jedec`, `calibration_addr`, `calibration_sha256`). A callsign is never the device ID.
- Binding states: `verified` (fingerprint read in this session), `assumed` (port and callsign match a known record),
  `unknown`. **Writing firmware or configuration requires `verified`.**
- Known records: A = `SHAHAR-1`, data flash `852018` (Puya), calibration `0x0B3000`; B = `SHAHARG1`, `ef4018` (Winbond),
  calibration `0x0A7000`. Source: owner's reports in [the kit hand-off](../fp3-kit/HANDOFF.md). Calibration hashes are private and are not committed.
- Capability bits **assigned** by S3 ([ENABLING](s3/ENABLING.md), formats and rules there): 20 `IDENT`, 21 `ROLE_AUTO`, 22 `LINK_REPORT` (never set yet).
  Bits 7 and 23 stay unused. Operations `0x0B` ROLE_GET, `0x0C` HOST_ATTACH, `0x0D` HOST_DETACH, `0x0E` IDENT, `0x0F` reserved. Refusal 13: local PTT.
  Only firmware that does it sets a bit; FP3 sets none and answers "unknown operation".
- `IDENT` names the data flash chip, and whether radio B's value is stable is **not verified**. It may confirm a binding that was read through the boot
  loader. It never permits a write by itself.

## C2. Physical radio and logical callsign

`radio` (hardware, `device_id`) and `station` (callsign, normalized by `vgw/core/stations.py:station_id`) are separate.
One radio has one configured callsign at a time; a callsign seen on air is a station, not a radio. Message identity stays as in
[GATEWAY_SESSION_V1](../protocol/GATEWAY_SESSION_V1.md). The existing check `radio/base.py:identity_problem` (the cable radio's
callsign matches the configuration) stays, and gains the `device_id` binding when known.

## C3. Serial port ownership and leases — `fp31.lease` v1

**Exists:** [`devlock.DeviceLock`](../../host/sdk/python/m17link/devlock.py): one process per port, `flock`/`msvcrt` lock file
`m17link-<key>.lock` holding `"<pid> <owner>"`, released by the OS when the owner dies. Used by both gateways' serial transport,
the Home Station and `m17link_sdr`. **Not used** by Studio's `messenger_view.py` and `quick_replies_view.py`, the SDK command-line
tools, `tools/diagnostics`, or the external flash tools.

**Adds** (the lock format and keys do not change):

- Every FP3.1 program that opens a serial port takes the `DeviceLock` **before** opening. A gateway also honours `radio.extra_lock_dirs`.
- A sidecar `m17link-<key>.lease.json` describes the holder: `owner` (`gateway` | `updater` | `cps` | `studio` | `diagnostics` | `manual`),
  `pid`, `since`, `purpose`, `yieldable`, `generation`. The **lock** is the truth; the sidecar is information only and may be stale.
- A lease is never stolen. There is no timeout that lets a second program open a held port.
- **Hand-over** (gateway → updater or CPS): the requester calls `POST /api/v1/radio/lease/release` (admin) with a purpose.
  The gateway 1) stops accepting transmissions, 2) requests a radio stop and waits for `confirmed` or `not_connected`,
  3) sends TX_DISARM, 4) closes the port, 5) releases the lock, and answers with the new `generation`. If the stop is
  `unconfirmed`, the gateway **refuses** the hand-over.
- **Return:** the updater releases the lock; the gateway takes it again only after an explicit `lease/resume` or its
  configured reconnect, then runs the start sequence (TX_DISARM, GET_INFO). Nothing that was queued for TX before the hand-over is sent.
- Without a gateway, the requester takes the lock directly. A `DeviceBusy` result names the holder.

**Revision 2, the wire form** (S4 `8dfc8063`, [EXTENSION_POINTS](s4/EXTENSION_POINTS.md)). These endpoints did not exist before, so nothing changes meaning.

- `POST …/release` needs `owner` (one of the sidecar owners except `gateway`). Without it: 422. `purpose`, `claim_within_s`, `resume_if_unclaimed` are optional.
- Every answer is a snapshot: `state`, `generation`, `owner`, `port`, `key`, `lock_dir`, `held_by`, … States: `gateway`, `releasing`, `released`,
  `held`, `returned`, `expired`, `resuming`; any other is unknown. `resume` and `cancel` need the `generation`; another number is `stale_lease`.
- **To add (S4):** `extra_lock_dirs` in the snapshot: the directories a Phase 10 gateway locks in. A gateway that has it, and the
  fixes in [UPDATER_REVIEW](UPDATER_REVIEW.md#s4), reports `contracts.fp31 = 2`.
- After `resume`, reads (PING, GET_INFO, GET_STATUS) may come before TX_DISARM. Nothing else may.

**Rules for a requester that a gateway manages (fail closed):**

1. The mode, `gateway_managed` or `direct`, is chosen before the job and stays. No failure turns the first into the second.
2. Only a 2xx answer with `state: released`, `generation`, `port`, `key` and `lock_dir` gives the cable. Everything else ends the job
   before a lock is taken or a port opened: no connection, a timeout, 401, 403, 404, 409, 422, 5xx, unreadable JSON, `contracts.fp31` below 2.
   After a timeout the hand-over may have happened: read `GET …/lease`, report it, never claim it.
3. Lock in the **returned** `lock_dir` (and each `extra_lock_dirs`) for the **returned** `port`, with the `generation` in the sidecar. Never in a default of one's own.
4. After locking and **again before the first write**, `GET …/lease` must say `held`, the same `generation`, and `held_by` = this
   process. Not within 10 s, or no answer: unlock and abort; the radio is unchanged.
5. Once writing has begun, a lost gateway does **not** stop the job: half an image is worse. The lock still protects the port. Finish the
   read-back; the gateway fact is `unknown`.
6. `resume` only after the port is closed and the locks released, with one's own `generation`, and only when C7 allows it.
7. `direct` is for a computer without a gateway. The lock decides; a held lock is `port_busy`.

Example: [lease.json](examples/lease.json).

## C4. Discovery and protocol compatibility

- Serial ports are **listed**, never probed by opening: opening can move control lines, and on this cable the data line is the
  PTT line (`vgw/preflight.py`). Identification by USB IDs (CH340 `1a86:7523`, as `home_station/discovery.py`) plus the operator's choice.
- After opening: TX_DISARM, then GET_INFO ([host contract](../fp3/HOST_CONTRACT.md)). Compatibility = `control version 1` plus
  the capability bits the program needs. A missing bit disables that function with a reason; it is not an error.
- Web API stays `/api/v1`, additive. `GET /api/v1/system` gains `contracts: {"fp31": 1}`; a client that needs a newer number says so and stops.

## C5. Radio role and manual overrides — `fp31.role` v1

**Exists:** firmware roles HANDHELD (default, and the only value after power-up), GATEWAY, PC/TERMINAL, chosen **on the radio's keys**
([`m17link_role.h`](../../firmware/host_interface/m17link_role.h)); a host cannot select one. A host declares its **host role** `gateway`
in GET_INFO (GATEWAY_META); it then owns receipts, the radio takes them back after 12 s of silence, and the role ends with the
session after 30 s. `vgw` shows `role` and `role_source` (`mgmt.py`).

**Adds:**

| Field | Values |
|---|---|
| `requested` | `auto` \| `handheld` \| `gateway` \| `terminal` \| `unknown` (revision 5: the radio has no role record, or did not answer) |
| `effective` | `handheld` \| `gateway` \| `terminal` \| `unknown` |
| `source` | `radio_key` \| `manual_setting` \| `auto` \| `default` \| `unknown` (revision 5) |
| `evidence` | list: `host_session`, `host_role_declared`, `callsign_match`, `host_heartbeat_age_s` |

- `auto` may select `gateway` only with **all of**: a live session from a host that declared the gateway role, a callsign match,
  and the radio's own setting allowing auto. **A connected cable is never enough.**
  The radio's own automatic role asks for more: HOST_ATTACH with an unused nonce, the program's three required promises, and a sign of life in the last 12 s.
- A manual choice beats auto. A choice made on the radio's keys beats every host setting.
- **Standalone is temporary (revision 5, decision S3-6).** "Standalone" on the radio (`requested` = `handheld`, by hand) holds until the radio restarts; then the
  choice is `auto` again. The radio says so: **"עצמאי עד להפעלה מחדש"**, or **"עצמאי זמני"** where the room is short. A UI that shows this choice uses the same words.
  - It is kept in RAM only. No settings write is added for it: chosen from Automatic it writes nothing. Leaving a **stored** Gateway writes the record once, as
    before, because otherwise the restart would bring Gateway back.
  - After the restart, `auto` starts without a session, an attach or a permission. It becomes `gateway` only with all the evidence above, from a session that is
    live **after** the restart. A restart never permits a transmission, and nothing that waited before it is sent.
  - `gateway` chosen by hand is kept over a restart, as before. It gives no permission either.
- Losing the evidence returns to `handheld` and drops host TX permission. Changing role ends the permission and what waits (host contract revision 3).
- Automatic role on the radio itself is new firmware (S3, bit 21). Until then `auto` exists only on the host side and shows `effective` as the radio reports it.

## C6. TX authorization, priority and cancellation — `fp31.tx` v1

**Exists and stays:** the radio's single permission (TX_ARM_REQUEST, confirmed on the radio's keys, lapses after 30 s of silence
or a channel change); "next sequence number at most 0.8 s before"; TX inhibit; receive-only channel, band, CSMA, battery,
temperature, TOT checks; the gateway's `txgate.TxGate` (`tx_enabled`, admin arm in memory, budgets) and
`radio/dm32/stop.RadioStop` (`pending` / `confirmed` / `unconfirmed` / `not_connected`). `PHYSICAL_AUTONOMY_AUTHORIZED = False`.

"Simplified permissions" (PD-05) means fewer steps in the UI. **It does not remove a check.** Any change to a check is a
safety change that needs the owner's decision and a new acceptance.

**Cancel** is always available, needs no lease of its own beyond the holder's, and is never queued behind other work: ABORT /
TX_DISARM (port 0), TX_ABORT, V_ABORT. UIs show the stop **state**, never "stopped" before `confirmed`.

**Local PTT priority** (PD-40/41), policy `ptt_priority` = `local` (default) | `host` | `dedicated_modem`:

```
IDLE ─host job─▶ HOST_PENDING ─checks+permission─▶ HOST_TX
HOST_TX ─PTT seen, or TX ends with PTT/unknown reason─▶ LOCAL_PTT      (job: interrupted, never resumed)
IDLE/HOST_PENDING ─PTT─▶ LOCAL_PTT                                     (waiting HD burst refused, reason 7; a waiting M17 packet also ends, with the general reason)
LOCAL_PTT ─release─▶ REVALIDATE ─session live, TX_DISARM→GET_INFO, status fresh, channel clear─▶ IDLE
any ─cable lost, silence, restart, sequence break─▶ UNKNOWN            (permission gone; job: delivery_unknown)
```

An **attached** program needs more on the way back: after the press it stays refused (13) until a new HOST_ATTACH with an unused nonce, and then the operator's yes again.
TX_DISARM → GET_INFO is enough only for a program that never attached.

- From REVALIDATE only **new** jobs start. An interrupted or uncertain job is never restarted by the program; the user may
  send it again as a new action.
- `host` priority cannot be offered as "the radio ignores PTT": the radio's key already wins over a waiting burst and the
  firmware owns it. Until S3 defines otherwise, `host` only means the gateway does not pause its queue.
- `dedicated_modem` (no operator at radio B) is a **stored gateway setting**, shown permanently while on.
- **Limit (not verified on hardware):** while a computer transmits, the DM32 does **not see** its operator's PTT; a held PTT
  corrupts the data and a call ends for lack of it, 0.9 to 1.1 s later in simulation (more with a longer look-ahead; a packet or burst goes on to its
  end). The held key may then need a release and a new press. Simultaneous traffic can latch the line (R17). So "immediate" local priority during host TX is
  **not available** on this cable, and nobody promises it. Every part and what needs hardware: [PTT_TIMING.md](PTT_TIMING.md).

## C7. Update progress, verification and rollback — `fp31.update` v1

States: [UPDATE_ARCHITECTURE.md](UPDATE_ARCHITECTURE.md#job-states). Example: [update_event.json](examples/update_event.json).

**Revision 2: what an update may claim.** `data.facts` is added to the update events; `verified` and `result.post_check` stay. A reader that
finds no `facts` shows them as unknown. The facts are independent, each with its own evidence: none is inferred from another, from an
exit code, from elapsed time or from a job state. While a job runs they are provisional: what would be true if it stopped now.

| Fact | Value | Means exactly |
|---|---|---|
| **Flash verified** `flash` | `verified` | the **whole program flash** was read back from the radio in the power-on session that wrote it: the application range equals the approved image, and the bootloader and codec slot are unchanged |
| | `mismatch` · `unknown` · `not_written` | read back and different · read-back missing or cut off · the first byte was never sent. Flash verified says **nothing** about starting |
| **Boot confirmed** `boot` | `confirmed` | positive evidence **after** the restart: an answer to GET_INFO on the held port (`get_info`). A person's word (`operator`) is enough only for an image without a host interface (stock) |
| | `failed` | the operator reports that the radio did not start |
| **Boot unconfirmed** `boot` | `unconfirmed` | everything else after a write: time ran out, no answer, nobody answered, the program stopped. Silence is not evidence, for or against |
| **Operational identity verified** `identity` | `verified` | that GET_INFO has every capability bit of the manifest **and** the callsign of the authorised radio; `expected_info` (firmware, profile) equals too, if the manifest has it |
| | `mismatch` · `unknown` | a value differs · no GET_INFO, or no callsign reported. A missing callsign is not a match |
| | `not_applicable` | the image has no host interface. This is **not** the physical identity, which the chips, calibration page and bootloader gave before the write (C1) |
| **Gateway successfully restored** `gateway` | `restored` | `resume` was accepted with this job's `generation`, **and then** within 60 s `GET …/lease` says `gateway` with that generation and `GET /status` says the radio is `connected` (or `rx`) and TX is **not armed** |
| | `not_restored` · `unknown` · `not_applicable` | left with the operator on purpose, refused or not connected in time · the gateway does not answer · `direct` mode. The answer to `resume` alone is no proof: it says `gateway` also when the radio is missing |
| **Recovery required** `recovery_required` | `true` | the radio was written and (`flash` is not `verified`, or `boot` is `failed`). Until a `recover` job verifies the flash, no other update of this radio starts and the gateway is not resumed automatically |

| Facts, first match | Final state | Next | Automatic `resume` |
|---|---|---|---|
| `not_written` | ABORTED | none | yes |
| flash `mismatch` | FAILED | recover | no |
| flash `unknown` | UNKNOWN | recover | no |
| boot `failed` | FAILED | recover | no |
| boot `unconfirmed` | **UNKNOWN**, error `boot_unconfirmed` | check | no |
| identity `mismatch` | FAILED | operator | no |
| identity `unknown` | UNKNOWN, error `identity_unconfirmed` | check | no |
| identity `verified` | DONE | none | yes |
| identity `not_applicable` | DONE | none | no: such a radio has nothing to say to a gateway |

**Revision 3: two answers, never one.** What to do about the **radio** (`next`) and about the **gateway** (`gateway_next`) are separate fields of
the job and of `update.gateway`. Both are additive: a reader without them behaves as in revision 2, and a managed update still needs `contracts.fp31 >= 2` only.

| `firmware_installed` | True only for DONE: flash `verified`, boot `confirmed`, identity `verified` or `not_applicable`. The gateway fact does not enter into it |
|---|---|
| `gateway_next` `none` | gateway `restored` or `not_applicable` |
| `resume` | firmware installed, gateway `not_restored`: check cable and power, then `resume` with this job's generation. **No new write** |
| `check_gateway` | gateway `unknown`: look at the gateway service. **No new write** |
| `wait_for_radio` | firmware not installed: settle `next` first |

- After `firmware_installed: true`, no UI, message or log recommends to write, recover or restore because of the gateway. It says that the firmware is installed and
  checked, and separately that the gateway is not back. `next: recover` appears only with `recovery_required: true`.
- **Revision 6: the radio is confirmed off before the port is opened** (S8-41). `WAIT_POWER` has two questions, in this order: `user_action: "radio_off"`, answered with
  `POST …/update/jobs/{id}/radio-off {"ok": true}`, and then `"power_on"`, which needs no answer. Until `ok: true` no port is opened. `false`, cancel, a restart and 10 minutes without an answer end the job
  ABORTED with nothing opened or written. An answer to another job, or when nobody asked, is refused. `check` does not ask: it needs the radio on. A page that does not know the value can start a job, and it ends unanswered.
- **The program that was there before, unknown to this computer** (S8-60, additive): `POST …/update/jobs` with kind `recover` takes `sha256: "saved"`, with the last 8 digits of that program (`saved_confirm`). The device view has `saved_confirm`,
  `saved_warning_he` and `first_update_he`; each may be null. It is offered under its own name and with the warning only, never as the last version that worked.
- A UI shows five lines, each with its own state: installation, read-back, start, identity, gateway.
- **DONE never comes from a timeout.** `check` is a job that only reads (restart prompt, TX_DISARM, GET_INFO) and can settle an `unconfirmed` or `unknown`. Until
  then another update is refused; `recover` is allowed.
- The gateway is taken back after the final state, so its fact comes in a later `update.gateway` event of the same `job_id`. It never changes the
  firmware result. A UI says "success" only for DONE with gateway `restored` or `not_applicable`; otherwise it shows both facts.
- Every row is in [update_outcomes.json](examples/update_outcomes.json). S1's tests run that file against the updater; S7's check it against this rule.
- These are statements about evidence. In a simulation they are SIMULATED, whatever their value.

## C8. Configuration revisions and channel diffs — `fp31.config` v1

**Exists:** [`cps.py`](../../host/sdk/python/m17link/cps.py): schema `m17link-cps` **v2** (`Channel`, `Codeplug` with zones, contacts,
talkgroups, scan lists), `digest()`, `validate()`, backup format `m17link-cps-backup`, `approval_token`; `write_to_radio` always raises.

**Adds:** a **revision** envelope around the unchanged v2 document: `revision_id` (UUID), `parent_id`, `digest` (from
`Codeplug.digest()`), `device_id`, `origin` (`read_from_radio` | `edited` | `imported` | `restored`), `created`, `note`. A **diff**
is between two revisions: per object kind `added`, `removed`, `changed` (field, old, new), keyed by name. A save gives the parent
revision; a different current head is refused with `conflict` (no silent last-writer-wins).

Writing a radio stays refused until S2 delivers a write path **and** the owner approves it on hardware
([ST-02](ST02_CURRENT_STATE.md)). A future write requires: `verified` binding, a lease, a fresh read whose digest equals the parent,
a backup, a shown diff, an approval token, read-back comparison.

## C9. Channel, zone, contact and scan-list relationships

As `cps.py` v2 has them today: zones and scan lists hold **channel names**; a channel's `contact` holds a contact or talkgroup
**name**. Contract: names are unique per kind; rename updates every reference in one operation; delete of a referenced object is
refused or removes the references explicitly and shows them; `scan_list.priority` is one of its channels or `null`. Radio limits
(counts, name bytes, Hebrew bytes) come from a per-device limits table that S2 extracts from the firmware with S3; no limit is guessed.

**Revision 4: what is reserved for C8 and C9, and not in use.** Debug link `0x1C` refusal reason 11 = "not authorized on the radio"; `0x1C` INFO from
offset 26 = discovery record with its own marker, version and length; in it the name encoding (0 ASCII, 1 ISO 8859-8). Not the KISS refusal list, where
11 is "stream queue full". Reading (`0x1C` operations 0, 1, 2) exists in the installed firmware by its source; every program of ours refuses to
write. Its results are the formats `m17link.radio_config` 1 (S3) and `m17link.codeplug_backup` 1 (S2); neither holds a secret, so neither can restore one.
Names that were **read** from a radio may repeat; references to them are record numbers. All rules: [CPS_ARCHITECTURE](CPS_ARCHITECTURE.md).

## C10. Link mode — `fp31.linkmode` v1

One enum for every UI and API (today there is none):
`m17_3200`, `m17_1600`, `hd_live`, `hd_data`, `fm`, `dmr`, `text_only`, `location_only`, `unknown`.
Research names map as: HD → `hd_live`; Standard → `m17_3200`; Long Range → `m17_1600` or a future mode; Robust Data → `text_only`.
The mapping is a research hypothesis, not a claim about range.

Fields: `requested` (a mode or `auto`), `effective` (a mode or `unknown`), `reason`, `since`, per direction `tx` and `rx`.
`auto` is **reserved**: no FP3.1 production code selects a mode automatically.

Voice availability (PD-60/62) is separate from mode: `voice`: `available` | `degraded` | `lost` | `unknown`;
`data`: `confirmed` (an acknowledgement newer than N s) | `unconfirmed` | `lost` | `unknown`. `voice: lost` never implies `data: confirmed`.

## C11. Link quality and freshness — `fp31.linkq` v1

**Exists:** `radio/base.py:SignalReport` (`rssi_dbm`, `rssi_basis` `calibrated`|`estimated`|`null`, `measured_at`, `snr_db`,
`above_floor_db`, `fec_corrected`), `ChannelState.age_s`, `m17link/telemetry/linkq.py`, `m17link.telemetry.v1`.

**Adds:** every metric is `{value, unit, kind, direction, source, measured_at}` with `kind` = `measured` | `estimated` | `derived` |
`unavailable` (with `why`), and `direction` = `inbound` (what **we** heard from them) | `outbound` (what **they** reported about us).
`outbound` comes only from the peer's report; it is never copied from `inbound`. A metric older than its `max_age_s` is shown as stale
and is not used for a decision. Example: [linkq.json](examples/linkq.json).

## C12. Delivery status

**Exists and is the contract:** the vehicle gateway's states and transitions in
[`core/messages.py`](../../gateway/vgw/m17link_vgw/core/messages.py): `CREATED`, `QUEUED`, `TRANSMITTING`, `TRANSMITTED`,
`ACKNOWLEDGED`, `FAILED`, `EXPIRED`, `CANCELLED`, `DELIVERY_UNKNOWN`, `RECEIVED`. `TRANSMITTED` is not delivery;
only `ACKNOWLEDGED` is. `DELIVERY_UNKNOWN` is never resent automatically. The Phase 10 gateway's different names are not used
in FP3.1 work.

**Who sends the receipt of a received standard M17 message (revision 5, decision S3-3).** There is one owner at a time, decided in the radio:

| Situation | Owner |
|---|---|
| A program that declares the gateway role, heard in the last 12 s, and not put aside by the operator's PTT | the computer |
| The operator's own PTT took the priority, until the program attaches again | **the radio** |
| No such program, silence, restart, another program | the radio |

After the operator's PTT the radio may send its own receipt only when **all** of this is true:

1. the message is valid and addressed to this radio;
2. the radio owns the receipts at the moment the receipt goes out, not only when the message came;
3. the computer sends none for the same message: its transmissions are refused with reason 13 until it attaches again, and the gateway does not queue
   the refused receipt for later;
4. the operator's PTT is released;
5. TX inhibit, receive-only channel, busy channel, battery, temperature and every other check pass, as for any transmission;
6. the receipt still helps: it starts at most 18 s after the latest copy of the message, the longest that a sender waits. A late one is dropped, never kept for a later call;
7. nothing of the computer's interrupted or older transmissions goes out with it or after it.

When the computer becomes the owner again, a radio receipt that has not started is withdrawn; one on the air is finished. In a doubt **no** receipt is sent:
the sender asks again, and a missing receipt is `DELIVERY_UNKNOWN`, never a wrong `ACKNOWLEDGED`. The receipt is the radio's own; it gives the computer no
permission. A repeated copy of a message may be answered again, by whoever owns the receipts then.

The hold after the operator's PTT exists for an **attached** program only. A program that declared the role and never attached (FP3's gateway, and today's) is not refused after a
PTT and goes on answering, as in FP3: owner and permission still agree, and one side answers.

**Automatic and today's gateway.** The gateway (`vgw`) declares its role but does not send HOST_ATTACH, so a radio in Automatic stays "עצמאי" with it; "שער" by hand works
as before. The two rules do not meet yet: the attach needs a declared role and drops the permission, and the gateway declares its role only while it has the
permission, so that receipts never go silent. A direction, **approved in principle and not implemented** (D-1): the radio owns the receipts whenever the program has no
valid permission to transmit. It waits for Session 8 and will be a revision of its own: [D1_DIRECTION](D1_DIRECTION.md).

## C13. GPS validity, age and privacy

**Exists:** `m17link.location.v1` ([schema](../../station_map/m17link_station_map/schema/m17link.location.v1.schema.json),
parity test `tests/integration/test_location_parity.py`), `vgw/location` (valid / stale / lost / missing, future times refused),
per-station `allow_location`, `[location] sharing_enabled` off by default.

**Adds:** `fp31.location-policy` 1, four independent switches: local display (on), stored history, external sharing, coordinates in
files (all three off until a person switches them on). Rules, owners and acceptance: [LOCATION_POLICY](LOCATION_POLICY.md). Every view
shows age; `stale` is never drawn as current; a coordinate that is withheld says so and is never shown as "no position".
Additive in the vehicle gateway: `location_policy` in `/api/v1/status`; `allow_location: false` or `position_withheld` in an answer that has no coordinate for that
reason; the header `X-Location-Withheld` on a file. Whoever does not know them sees no position, as before.

## C14. Store & Forward, expiry and deduplication

**Exists:** `messaging.ttl_s`, `dedup_key` / `dedup_window_s`, `request_id`, held-after-restart with explicit release, `tg_outbox`;
HD DATA store and ARQ. **FP3.1 adds no new delivery mechanism.** Pi Store & Forward triggered by presence is FP3.3; its contract
keeps these fields and adds `expires_at` (absolute) and never sends an item whose earlier attempt is `DELIVERY_UNKNOWN`.
Recorded voice is not part of the voice-loss fallback (PD-61).

## C15. Authenticated Web operations

**Exists** (`vgw/security`): roles `viewer` / `admin`, token login to cookie `m17gw_session` or Bearer, `X-CSRF-Token`, rate
limits, CSP, loopback behind Tailscale Serve, port 8480.

**Adds:** every new route declares its role; every state-changing route needs `admin`, CSRF and an audit event; a route that can
lead to RF also needs the arm and TX gate; firmware install and configuration write need a second explicit confirmation naming
`device_id` and the digest (form: [UPDATE_ARCHITECTURE](UPDATE_ARCHITECTURE.md#confirmation)). Every WebSocket checks the `Origin` header: today the two audio sockets do (`_ws_user`), the event
socket `/api/v1/ws` did not; since S4's `8dfc8063` it does. A client without `Origin` (not a browser) still needs a login.
No new web server or port. `m17link/webstatus.py` defaults to 8017, which collides with the Phase 10 gateway.

## C16. Events and diagnostics — `fp31.event` v1

**Exists:** `vgw/events`: `Event{seq, ts, type, data}`, `TYPES` catalogue, ring replay; DB `events`; `/diagnostics/export`; `security.redact`.

**Adds:** the same envelope for the updater and Studio, with `source` inside `data`; new types are prefixed by area
(`update.*`, `lease.*`, `config.*`, `role.*`, `linkq.*`, `lab.*`); errors are `{code, detail, retryable, outcome}` with
`outcome` = `not_started` | `failed` | `unknown`. Diagnostic bundles carry no token, key, codec material, firmware image,
radio dump or precise location unless the user ticks it.

## Database and configuration compatibility

The vehicle gateway's DB is schema **7** and refuses a newer one; FP3 stayed at 7 to stay compatible with FP2.1. A migration to 8
makes a rollback of the gateway need the pre-upgrade database. **Only S4 adds migrations**, in order, with a stated rollback.
A new TOML section is refused by older programs: state it in the upgrade notes.

## Revisions

| Revision | Date | Change |
|---|---|---|
| 1 | 2026-12-24 | first |
| 2 | 2026-12-24 | C3: wire form of the lease, `extra_lock_dirs`, fail-closed rules for a requester. C7: `facts`, final states, `check` job, `update.gateway`. C15: form of the confirmation. All additions |
| 3 | 2026-12-24 | C7: `firmware_installed` and `gateway_next`, five status lines. Additions; the managed minimum stays `contracts.fp31 >= 2` |
| 4 | 2026-12-25 | C8, C9: reservations for the CPS and the round-trip rule for equal names. Nothing on the wire is in use; no program has to report 4 |
| 5 | 2026-12-25 | C5: Standalone is temporary (S3-6). C12: one owner of the receipts after the operator's PTT (S3-3). C6: the time until a call ends, corrected. No field, code or value changes; no program has to report 5 |
| 6 | 2026-12-26 | C7: the question `radio_off` before the port is opened (S8-41). C13: four location switches (S8-22, the coordinator's decision). Storing history needs an opt-in now: a change of behaviour. No schema change; no program has to report 6 |
