# Device roles (experimental, post-RC1)

Status: **EXPERIMENTAL**, profile `m17link-preview-reliable-roles` only. Evidence labels: HOST (unit tests), SIMULATION (uiSim on the
real port and role module with synthetic host frames), BUILD (C-SKY link). **Not verified on a radio.**

One firmware image offers three roles. Handheld is the default. A role is a label with consequences for screens and telemetry;
**it never authorizes transmission, never arms host TX and never changes a safety gate.**

| Role | Meaning |
|---|---|
| HANDHELD | The portable radio a field operator carries. Default after every power-up. |
| GATEWAY | The DM32 on the CH340 programming cable to a Raspberry Pi 5 (M17 KISS Host Link). |
| PC / TERMINAL | The DM32 on a computer for Studio, diagnostics, controlled tests. |

## 1. Audit of what exists (nothing duplicated)

| Question | Finding (source) |
|---|---|
| Tools > M17 Host Link | The Tools row "M17 host link" (`T_M17LINK`, overlay 0002) opens `m17link`: host connected, port mode (KISS/PPP/CPS/hotspot), host TX off/asked/ARMED, RX/TX counters, refused, drops, streams. Its *Answer the host* / *Disarm* row is the only way to arm. Kept as is. |
| `CONFIG_M17LINK_KISS` | Builds `core/m17link` (TNC, port, binding). On in every `m17link-*` profile (9 profile lines in `build_profiles.sh`). Needs M17 and the host link. |
| KISS personalities | M17 KISS (default) and APRS KISS (only when `CONFIG_APRS` is built; the operator picks on the Host Link screen). One protocol on the serial port at a time (`hostlink_mode`). |
| Session and capabilities | A session opens at the first valid KISS frame and ends after `M17L_SESSION_MS` = 30 s of host silence (RX may be held up to `M17L_HOLD_MAX_MS` = 300 s, `CONFIG_M17LINK_RX_HOLD`). `GET_INFO` returns capability bits (bit 10 gateway metadata, 11 session hold, 12 reliable) and takes the host's declared role (`M17L_ROLE_GATEWAY`, only with `CONFIG_M17LINK_GW_META`). |
| RX / TX ownership | RX goes to the host ring only while a session is open. Host TX: `TX_ARM_REQUEST`, then the operator's yes on the radio's own keys (`m17link_tx_guard` refuses injected keys), then the radio's own checks (TX inhibit, channel, TOT, CSMA). Rights end on: channel/zone/codeplug change, callsign change, 30 s without host, `TX_DISARM`, the Disarm row. |
| PTT and UART | The DM32 host data line is also the PTT line (`SESSION_HOLD_AND_PTT_LINE.md`): the radio never needs the host to write during a call. Local PTT stays the radio's own path and is untouched here. |
| Local vs host delivery | The on-radio messenger (`m17l_apps`) and the host ring are separate consumers of the same RX. With a gateway host the host owns receipts and the radio sends none (`RELIABLE_MESSAGING.md` 8.4, #45). Unchanged. |
| Persistent configuration | The only radio-side record is `m17l_settings` (`m17l_store`), a **host-test prototype** (`M17L_SETTINGS_PROTOTYPE`, asserted absent from images by `build_profiles.sh`). No approved flash range exists for M17Link settings in Preview, and "no new persistent storage in Preview" is a standing rule. |

## 2. Design

* `firmware/host_interface/m17link_role.[ch]` (pure C, host-tested): `m17l_role_t`, `m17l_role_set`, `m17l_role_status`.
* Port additions, read-only (`M17L_ROLE`): the source and time of the latest received LSF (sequence-counted, safe on a 32-bit CPU),
  and the capability word.
* UI: `m17link_role_ui.[ch]`: **M17 > Device role** (row 10 of the M17 screen) with the three roles and a *Gateway status* row;
  the status screen is also reachable from there. Overlay `1680`, switch `CONFIG_M17LINK_ROLE` (default `n`, needs KISS).
* Role changes come from the radio's own keys only (`ui_svc_m17link_local`), as arming does.
* **Volatile.** The role lives in RAM and is Handheld after every power-up. *Gap:* there is no approved storage to persist it
  (section 1). A persistent role needs an approved region or the codeplug owner's agreement; until then it is deliberately not stored.

### What a role change does

| Event | Result |
|---|---|
| Select the role already held | nothing |
| Any other role | host TX rights dropped, a pending question withdrawn, a host stream in flight aborted (`m17l_port_abort`), counters kept. **Nothing is armed.** |
| Role change with the operator's yes already given | the yes is not carried over |
| A later poll, PING or host frame | never re-arms |
| Role vs. disconnect | the role survives a host disconnect (it is the operator's choice); authorization never does |

## 3. Gateway status screen (first stage)

Only values the firmware has. A value without a source reads **UNKNOWN** (dim), never a default.

| Row | Source | UNKNOWN when |
|---|---|---|
| Role | `m17l_role_t` | never |
| Host TX (authorization) | port: armed / question pending / TX inhibit / no session | never (it is computed from the port) |
| Host | `m17l_port_session`, `m17l_port_held` | no port in the build |
| Host role | what the host declared in `GET_INFO` | build without `CONFIG_M17LINK_GW_META`; no host |
| Capabilities | `cfg.capabilities` word (hex) | no port |
| Channel | radio report: busy / receiving / clear | build without gateway metadata |
| Last heard | source of the latest LSF and its age | nothing heard yet ("None yet") |
| RX / TX | port counters (calls, packets, streams) | no port |
| Errors | ring drops, untrusted frames, TX rejected/refused, stream aborts, protocol violations | no port |

Not shown, because the firmware has no such value: RSSI (only inside `RX_META`, per reception; no live value), host software
version, voice stream availability, GPS validity. They are specified as protocol fields in `docs/protocol/GATEWAY_SESSION_V1.md`
(separate PR) and stay *unavailable* here.

## 4. Safety behavior and tests

`tests/unit/test_m17link_role.c` (HOST, 47 checks, real port and TNC) and `make -C tests/host run-m17l-role` (SIMULATION, 17 screens
incl. Hebrew):

| Scenario | Checked |
|---|---|
| Default | Handheld; invalid role refused and nothing changes; no port: every field UNKNOWN |
| Selecting a role | no session, no arming, no TX, no stream, from any state |
| Host disconnect, process crash, Pi reboot, cable removed | all look like silence: after 30 s session and rights end; the role stays |
| Reconnection | new session, **not armed**, nothing transmitted |
| Role switch while armed / asked / streaming | rights gone, question withdrawn, stream aborted, late frames go nowhere, never re-armed |
| Loss of host authorization | host `TX_DISARM` and the operator's Disarm both end it |
| Garbage / half frames on the cable | no arm, no TX |
| Channel change | disarms in every role (existing rule, unchanged) |
| Radio TX inhibit | status shows *Blocked* |
| Injected (non-local) keys | role not changed (SIMULATION) |
| Local PTT | not modeled by the port. The radio core owns it and this change does not touch it. **Not verified**; it is on the hardware list. |

## 5. Cost (BUILD, C-SKY, real link)

| | Flash B | RAM B |
|---|---|---|
| `m17link-preview-reliable` | 706,376 | 176,696 |
| `m17link-preview-reliable-roles` | 710,040 (+3,664) | 176,808 (+112) |

Per-task free stack identical; stack gate `ok` with the reliable floors; no task, queue or heap added.

## 6. Not verified

Any hardware behavior (UART removal, PTT line, power cycles), start-up timing, real heap margin, and a host-side consumer of
the role (the role is not yet on the wire; see `GATEWAY_SESSION_V1.md`).

## Phase 2: what a role changes

A role still never authorizes transmission and is still volatile (HANDHELD after every power-up). Phase 2 adds consequences for the **status** and the **receipt owner**, without a second host mechanism: everything reads the existing Host Link session and the host's `GET_INFO` role declaration.

| Role | Behavior | State |
|---|---|---|
| HANDHELD | Local operation unchanged: local messages, PTT, audio, position policy. If a host that declared the gateway role is attached, the status screen shows "Degraded: role mismatch" (the host owns receipts while the label says handheld) | BUILD + SIMULATION |
| GATEWAY | Status rows Host, Link, Host role, Receipts, Capabilities, Channel, Last heard, RX, TX, Errors. Explicit states: Disconnected, Connected, Degraded (role mismatch, TX inhibit, no channel data), Disconnected / RX held. Unavailable values read UNKNOWN | BUILD + SIMULATION |
| PC / TERMINAL | Local interface retained. Same rows, with the host authorization row (Host TX: Off, Asked, ARMED, Blocked) | BUILD + SIMULATION |

**Receipt owner (one acknowledger).** The rule is unchanged and stays one rule: while a host session is open and the host declared the gateway role, the host acknowledges addressed messages and the radio only shows them. The Receipts row shows who owns them. When the session ends (30 s without the host: crash, Pi reboot, cable out) the radio owns them again on the same poll, `host_role_lost` counts it, and no authorization returns. A message in flight when the host leaves is acknowledged by the radio at the sender's next repeat as a duplicate and shown once (`test_m17l_reliable`, `test_host_owner_leaves_midflight`).

**Link states** (computed in `m17l_role_status`, never from the role alone): no session is Disconnected; a session whose host and role disagree, or with TX inhibit on, or a Gateway role without a channel report, is Degraded (with the reason); a session open only to hold a reception is "RX held"; otherwise Connected.

**Not done:** configurable local audio monitoring. It needs a hook in the radio's audio path, and its effect cannot be verified without hardware; it is in the persistent-settings proposal as a preference to add once the audio owner agrees on the hook. No role is stored (see `PERSISTENT_SETTINGS_AUDIT.md`).

Screenshots, all three roles in English and Hebrew (simulator): `device-roles/matrix_<role>_<en|he>_<down|host>.png`.
