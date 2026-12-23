# Host interface, transmit permission, reliable messaging, position reports

> **Status at the end of the review (fulldx 0ba6560): every finding of this page is repaired, FW-05 in the Gateway; the same tests pass there and still fail at `7261563`.** See [RELEASE_READINESS.md](../RELEASE_READINESS.md). What follows describes the older commit.

Reviewed commit `7261563` (integration/field-preview-2.1), profile `m17link-preview-rc2-fp21`. All evidence is HOST or
SIMULATION: the real C sources compiled with gcc on a PC, real gateway Python. No radio, no RF, no USB.

Run: `python -m pytest -q review/fp3` (or `--confcutdir=review/fp3` with one folder; `FP3_WT` = worktrees).
Result on this folder: **65 passed, 7 strict xfail** (72 tests, 27 s). The 7 are findings FW-01 (4 cases), FW-02, FW-03, FW-05.

Paths `core/...` are the overlaid tree `firmware/_work/pr` (RadioFoundry code at the pin plus overlays).

## Findings

### FW-01 (P2, near P1) A host packet waiting for a clear channel still goes on air after Abort, Disarm or a role change
- Where: `firmware/host_interface/m17_tnc.c:187-197` (abort and disarm stop only streams) and `:434-437` (ABORT answers OK);
  `firmware/host_interface/m17link_port.h:69` (`m17l_ops_t` has `submit_packet` and nothing that takes a packet back);
  `firmware/host_interface/m17link_role.c` `m17l_role_set`. Radio side: `core/radio/radio_sm.c:118` `M17_MSG_WAIT_MS 5000`,
  `:7450` `m17_msg_guard` does not look at the host permission (upstream code, not an overlay).
- Reproduction: `test_a_waiting_packet_is_taken_back[abort|disarm|ui|role]`: arm, submit one packet, withdraw.
- Evidence: one `submit_packet`, then zero calls to the radio in all four cases. `radio_sm.c` has no reference to the port
  or its arming, and no request type cancels a message. That the packet then really keys is code reading, not a run.
- Impact: after the operator presses Disarm or cancel, a busy channel that clears within 5 s still produces one
  transmission (at most 2.5 s). `docs/protocol/KISS_INTERFACE.md:57` promises "Cancels TX and flushes queues". Bounded to one
  packet that had been authorised. TX inhibit and a channel, zone, CAN or callsign change do stop it.
- Fix: a cancel request for the message slot, called from abort and disarm; or have `m17_msg_guard` refuse a host packet
  whose permission is gone. Until then use TX inhibit, not Disarm, as the stop control in the field test.

### FW-02 (P3) The transmit permission passes to whatever opens the port within 30 s
- Where: `m17link_port.c:622` (session ends only after 30 s of silence), `core/hostlink/hostlink.c:804-808` (TNC mode looks at
  time only, never at `connected()`).
- Reproduction: `test_a_new_program_on_the_port_does_not_inherit_the_permission`: arm, 20 s silence, GET_INFO, packet.
- Evidence: the packet is submitted (`submits == 1`).
- Impact: a restarted gateway, or another program, transmits without a new yes. `docs/post-rc1/DEVICE_ROLES.md:79` says a
  reconnection is "not armed"; true only after 30 s. The 30 s itself is documented design.
- Fix: a host session number in GET_INFO, disarm when it changes; or correct the document.

### FW-03 (P3) A burst of control requests can mute the KISS control link until the next reception
- Where: `m17link_port.c:93` sets `out_cut` when replies overflow the 1800-byte buffer; only `:572-574`, after a received
  record, clears it. `hostlink.c` reads all waiting input before it writes, so replies do pile up.
- Reproduction: `test_the_control_link_recovers_after_a_burst`, `test_burst_latch_persists_until_a_reception_and_eats_it`.
- Evidence: 15 GET_DEVICE requests in one burst are all answered; after 25 (about 250 bytes) every later request is
  unanswered for more than 10 simulated minutes, across new sessions. The next received packet is lost, the one after arrives.
- Impact: on a quiet channel the gateway sees a dead radio and reconnecting does not help. No normal host was seen to send
  such a burst, hence P3. Whether the UART buffer can hold it after a stall was not measured.
- Fix: clear `out_cut` when `m17l_port_output` has drained the buffer; drop whole replies, not parts.

### FW-04 (P3) For 30 s after the gateway host dies nobody acknowledges
- Where: `m17link_port.c:622-642`, `firmware/apps/m17l_msgr.c:1003-1004` (`ack_host_owned`).
- Reproduction: `test_dead_gateway_leaves_messages_unacknowledged`.
- Evidence: a text sent 0 or 5 s after the host's last frame ends UNKNOWN although the radio received and shows it; sent at
  11 s or later, the third attempt (about 18 s) is acknowledged. Never a false DELIVERED.
- Impact: expected UNKNOWN results when the Pi or its service restarts during the test. Not lost on the radio's own inbox.
- Fix: none needed for the test; a shorter ownership timeout than the session would close most of it.

### FW-05 (P3) The gateway stores a "not from GNSS" D1 position as a valid fix
- Where: `gateway/vgw/m17link_vgw/rc23.py:204` and `:225`; the format says otherwise (`m17l_d1.h` `FIX_OTHER`,
  `locv2d.py` `D1.fix_valid`).
- Reproduction: `test_the_gateway_keeps_not_gnss_apart[3-False]`. Evidence: `fix_valid` is True for fix 3.
- Impact: small now: this firmware never sends fix 3. A typed-in position from another device would look like a GPS fix.
- Fix: use `r.fix_valid`.

### FW-06 (P3, code reading only) The Gateway screen's "last heard" and "last receipt" stand still without a host
- Where: `firmware/rf_tree/core/m17link/m17link_rf.c:277-280, 294, 313`: the taps call the port only while a session is open.
  `m17link_port.c:271` says it is meant to work with no host on the cable.
- Impact: an old station with a growing age. Fix: call the two notes before the session test in the taps.

## Setup notes for the test (not defects)
- "Send receipts" is off by default: until it is switched on at the receiving radio, every text ends UNKNOWN after three
  transmissions (`test_receipts_off_is_the_default_and_sends_nothing`).
- Position ambiguity is applied to reports, but D1 sends accuracy "unknown", so the map shows a blurred position as a point.

## Checked and sound (by run unless noted)
- Permission: disarmed at power-up; a yes does not outlive its question; rights and a running stream end on Disarm, role,
  channel generation, callsign and the 30 s session end; Remote TX off at power-up, granted only by the radio's own keys, lapses
  after 10 min also across the clock wrap; a host cannot lift TX inhibit.
- Stuck TX: a dead host's stream ends within 100 ms, a live one at 10.2 s, also across the 32-bit wrap. The radio core has its
  own 10.5 s limit (code reading).
- KISS: partial frame then reconnect, oversize frame, damaged escapes.
- Messaging: 240 texts between three simulated radios with 0-60 % loss and random restarts: no false DELIVERED, no text shown
  twice, at most 3 tries, at most one answer per transmission heard. Broadcast and overheard texts never acknowledged. Wrong id,
  peer or destination in an acknowledgement ignored. Restarted sender, channel change, TX inhibit: nothing old goes out.
- Position privacy: nothing sent without the confirmation, not by the older sharing switch or the manual command; only to the
  confirmed station; ends on restart, channel or destination change and Off; nothing into a busy channel.
- No old fix: older than 10 s, typed-in or lost fixes are not sent.
- Units and signs, C to Python and back: about 4000 random and 81 edge positions (poles, 180 degrees, zero, -0.0000001) within
  0.65 m (D1) or 0.02 m (v1); altitude -500..7688 m, km/h to m/s, course, fix age, battery, RSSI, uptime. 20000 random or
  bit-flipped bodies: C and Python accept exactly the same ones.
- Buffers: port fuzz 3 x 250000 steps, apps fuzz 2 x 600000 steps (packets, voice slots, damaged saved images) under
  ASan and UBSan: no error, no submit while disarmed, no damaged image accepted.

## Not checked
- Nothing on a radio: cable pull, UART overrun, task timing and races between the receiver, UI and host tasks.
- `radio_sm.c`, `m17l_rf_glue.c`, `hostlink.c` and `position.c` were read, not run. Screens were read only in part.
- The link tester's timing, quick-reply sync content, settings record persistence, DATA ONLY (not in this profile).
- The gateway's own transmit gate, database and restart behaviour.
