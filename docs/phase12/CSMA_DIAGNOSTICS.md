# M17 message channel access (CSMA) diagnostics — Phase 12.2

Status: IMPLEMENTED, HOST_VERIFIED, BUILD_VERIFIED. **Not HARDWARE_VERIFIED**: nobody has read the new section on a
radio yet. BLOCKED_BY_HARDWARE for the VHF question below.

## The question it answers

On the operator's radio a VHF message came back `tx_result=2` (BUSY) while the receiver reported RSSI −78/−79 dBm and
noise 104–106. On UHF, at about −110 dBm, messages went out. These are observations, not proof of a calibration
defect. The radio's channel access test for M17 messages (RadioFoundry PR 1593, `core/radio/radio_sm.c`) counts a
status sample as "signal" when any of several conditions holds; one of them is `RSSI > M17_MSG_RSSI_BUSY_DBM`
(−100 dBm with the default squelch). If the VHF receiver's idle RSSI really reads −78, every sample would be busy and
the request would end BUSY after 5 s. That is a hypothesis. Until now the radio could not say which condition held.

## What was added

| Piece | Where |
|---|---|
| Record of the most recent request's channel access | `firmware/rf_tree/core/radio/m17link_csma_diag.[ch]` |
| Hooks in the message pipeline (observe only) | `firmware/overlays/0309-m17link-csma-diagnostics.patch` (`radio_sm.c`) |
| Debug link view section `m17_csma` | `firmware/rf_tree/core/m17link/m17link_csma_view.c` |
| Host test (fake receiver, every classification) | `firmware/rf_tree/tests/host/m17lCsmaDiagTest.c` (`make run`) |
| Read-only report tool | `tools/diagnostics/m17_packet_report.py` |
| Fixtures (host simulation, labelled) | `tests/fixtures/m17_csma/` |
| Build switch | `CONFIG_M17LINK_CSMA_DIAG=y` in the m17link RX+TX profiles (`build_profiles.sh`, `DIAG`) |

What the record holds, per request: its serial; how many status samples arrived while it waited; how many were clear
and how many busy; for each condition (`not_ready`, `settle`, `noise_bad`, `noise_open`, `carrier`, `rssi_bad`,
`rssi_busy`, `locked`) how many busy samples it held in, and how many it held in alone; minimum, maximum and last RSSI
and noise beside the lines they were compared with; grants of the access test and restarts after a gap or with a grant
waiting; the radio's final reason; and one diagnostic word:

`sent`, `not_waited`, `no_samples`, `rssi_above_line`, `noise_open`, `carrier`, `locked`, `settle`, `not_ready`,
`invalid_readings`, `mixed`, `clear_no_grant`, `grant_lost`, `after_grant`, `other`.

A single condition is named only when it held in every busy sample with nothing else beside it (apart from the settle
time right after a tune, which the first sample nearly always has). Otherwise the word is `mixed` and the counters tell
the rest.

## Rules it keeps

- **Observes only.** No threshold, decision or timing of the access test changed. CSMA is not bypassed or relaxed;
  there is no force-send. A build with the switch off is byte-identical to the Phase 12.1 baseline (checked:
  integration 84ef3207…, 751804 B flash / 184200 B RAM).
- **One record, one request.** `begin()` clears the whole record and stamps the new serial in one write. Readers copy
  under a sequence count and retry a torn copy. The view prints `serial`, and `slot_serial` / `slot_matches` compare it
  with the radio's own result slot, so a previous request's record cannot be silently read as the new one's.
- **Radio task only writes.** No heap, no lock, no RTOS call, nothing that blocks, no serial output from an interrupt.
  The audio task and ISRs are untouched.
- **Old clients keep working.** `m17_csma` is a new section of the existing `view` request; nothing else in the debug
  protocol changed.

## Reading it (no transmission involved)

```
py tools\diagnostics\m17_packet_report.py --port COM4 --client C:\path\to\rfoundry_debug.py
python3 tools/diagnostics/m17_packet_report.py --from-file tests/fixtures/m17_csma/busy_rssi_host_sim.txt
python3 tools/diagnostics/m17_packet_report.py plan
```

The tool runs only `version`, `view --section m17link` and `view --section m17_csma` (`--hash` adds `support`). It never
keys the transmitter, sends a message or writes a setting. It reads the record of the *last request the operator
made*; making that request (pressing Send on the radio) is the operator's decision and is an RF transmission when the
channel is clear.

## Host simulation of the VHF report

`tests/fixtures/m17_csma/busy_rssi_host_sim.txt` is a **host simulation**, not a radio reading: the fake receiver held
RSSI −78 and noise 105. It shows what the section would say if the hypothesis is right: 143 samples, 143 busy,
`n_rssi_busy=143`, `alone_rssi=142` (the first sample also had `settle`), `why=rssi_above_line`, `result=busy`.
If the operator's radio shows the same, the RSSI line is the cause; if it shows `noise_open`, `carrier`, `locked` or
`mixed`, the hypothesis is wrong. Either way, the fix is a separate decision (see KNOWN_ISSUES).

## Cost

Integration profile, final code: see `PERFORMANCE_REPORT_12_4.md`. Measured during development: diagnostics +3360 B
flash / +152 B RAM; reason-specific messages +3336 B / +104 B.
