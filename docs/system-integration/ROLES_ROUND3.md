<!-- SPDX-License-Identifier: MIT -->
# Device Roles: what exists, what was tested, what is not available (round 3)

**Status of the architecture: NOT AVAILABLE in any head of the composite** (`tests/system_integration/test_roles.py::
test_device_roles_architecture_presence` greps firmware, gateway, host, sdr and docs for `DeviceRole` / `device_role` and finds nothing; the
test SKIPS with an explicit message the day something appears, so these tests are extended instead of going stale). Nothing below is
certified for a future Device Roles design. What is tested is the **host role declared over KISS** (`GET_INFO` argument `ROLE_NONE` /
`ROLE_GATEWAY`, capability `GATEWAY_META` bit 10) and the authorisation chain around it, with the real firmware KISS port (host build)
and the real Gateway `Dm32SerialBackend`. Labels: HOST (firmware C on the host) / SIMULATION. No hardware.

| Role in the brief | What exists in the tree | Tested (all PASS, HOST / SIMULATION) |
|---|---|---|
| Handheld (field) | the radio's own messenger, no host | field handheld = firmware messenger host build; acknowledges, repeats its own messages (PATH A/B tests) |
| Gateway | host declares `ROLE_GATEWAY`; radio then sends **no receipt** itself (`ack_host_owned`) and the host must acknowledge | `test_gateway_role_declaration_changes_who_acks_and_never_authorises_tx`: role echoed, nobody acks, no TX armed |
| PC / Terminal | host declares no role | `test_pc_terminal_no_role_declared...`: radio keeps acknowledging, host TX held until the keypad confirmation |
| Switching roles | `GET_INFO` can be repeated with another role | `test_switching_roles_back_and_forth_never_arms`: NONE<->GATEWAY twice, the radio follows, nothing armed, nothing aired |
| Host disconnect | firmware session lapses 30 s after the last host frame (and drops the arming) | `test_host_disconnect_session_lapse...`: after the lapse nothing is aired; a present operator alone arms nothing; a human Gateway re-arm + keypad confirmation is needed |
| Pi restart | Gateway process loses its own arming | `test_pi_restart_gateway_arming_is_lost...`: queued message waits (radio may still be armed) until `arm_tx` |
| Serial reconnection | adapter reconnects by itself | `test_serial_reconnection...`: short unplug continues; long unplug (session lapse) needs a human again |
| Lost authorisation | radio reboot forgets arming | `test_lost_authorisation_radio_reboot_forgets_arming` |
| Unsupported firmware (RC1-like: no channel report, no RELIABLE, no GATEWAY_META) | Gateway treats unknown channel as not clear | `test_unsupported_firmware_without_channel_report...`: held, `wait_reason=channel_unknown`, nothing aired |
| Missing capability reporting | no TX_PACKET bit | `test_missing_capability_bits_receive_only_radio...`: held, `device_inhibited`, nothing aired |

**Invariant verified in every row: no role change, reconnection, restart or lapse transmits.** Each scenario asserts that the radio aired
nothing between the event and the human action (operator confirmation on the radio **and** `arm_tx` on the Gateway where the
event dropped them).

## Findings
* **G-5 (owner Gateway, `radio/dm32`)**: the Gateway neither consumes capability bit 12 (`RELIABLE`) nor declares the gateway role
  (`host_role` stays 0), so `reliable_owner` is "none": a Gateway text lost on the air is sent **once**, never repeated by the radio
  (RELIABLE_MESSAGING.md section 8.4) nor by the Gateway; a late receipt after a Gateway restart is not applied on PATH B. Honest states
  (TRANSMITTED, never "delivered"). The day the Gateway declares the gateway role it must also acknowledge field texts itself (otherwise
  nobody does: the role test shows the radio goes silent). Strict xfail: `test_b_lost_air_packet_is_repeated_by_the_gateway_q1_gateway_half`.
* **Usability, by design**: after a session lapse (> 30 s without a host frame: Pi hiccup, unplugged cable) the radio is disarmed and the
  Gateway shows "waiting for the radio operator"; recovery needs a human `arm_tx` on the Gateway and the keypad confirmation. Safe, but a
  vehicle deployment must document it for the operator.
* **F-3**: closed, #46/#45 and #42 now merge without conflicts.

## Round 4 update
Device Roles are now tested with the REAL firmware code (#50 `m17link_role.c`, #51 GET_DEVICE, #53 identity record) in `tests/system_integration/test_roles_real.py`
and `test_get_device.py`; the role-only reference model above is kept as a regression. See ACCEPTANCE_REPORT_HE.md sections 5-6.
