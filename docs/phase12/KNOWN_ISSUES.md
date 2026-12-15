<!-- SPDX-License-Identifier: MIT -->
# Phase 12 known issues and limits

1. **Partial live coverage.** The [operator run](VALIDATION_AND_NEXT_HE.md) verified RSP1A SMS via SDRconnect API 1.0.4 and Telegram on Windows. Live VD, other devices, backlog behavior and reconnect remain unverified.
2. The level is uncalibrated dBFS of the IQ SDRconnect delivers. Gain settings change it. It is not dBm, RSSI or SNR.
3. A message sent with "Ask for receipts" makes the DM32 wait for a receipt. The receiver never sends one.
4. Hebrew can look reversed in the Windows console (no bidi). Telegram and the CSV log hold the correct logical
   order.
5. The direct SoapySDR (sdrplay or plutosdr) route is implemented but not run against hardware or real bindings.
   Error text comes from `SoapySDR.errToStr` if the binding has it.
6. With `control = true`, the receiver changes SDRconnect's sample rate and centre frequency, and does not restore
   them on exit. It stops the device stream on exit only if it started it.
7. A gap (SDRconnect drop, USB overflow) discards the transmission in progress. Nothing is guessed across a gap.
8. The Windows token-file ACL check reads the DACL as SDDL (`icacls /save`) and the user SID (`whoami /user`), which
   do not depend on the display language. It was tested on the CI runner (English Windows Server) only.
9. The SDRconnect stand-in used by the tests cannot be told apart from real SDRconnect over the socket, so a session
   against it is labelled LIVE unless the label is set explicitly (the tests and `offline-test` set SYNTHETIC). Do
   not point a real Telegram configuration at a stand-in.
10. During development one run of the existing `tests/sdk` + `tests/integration` suite failed once with a single
    failure whose test name was not captured. Two later full reruns passed (440 and 442 tests). The cause is not
    identified; it is reported here rather than hidden by reruns.
11. Two Windows-only test failures were found by Windows CI and fixed in the test stand-in and the ACL check: the CI
    account is the built-in Administrator (SDDL alias `LA`), and the stand-in sent property changes on a
    non-blocking socket, which can raise `BlockingIOError` with Windows' smaller send buffers.
12. SDRconnect's API 1.0.3 reports receivers by display name only. Selecting by serial works only when SDRconnect
    visibly switches receivers or the display name contains the serial; otherwise the receiver stops with an
    explanation instead of assuming. The operator observed RSP1A with a serial suffix. Confirm the RSP1B display name separately.
13. How real SDRconnect behaves when the active receiver is switched or unplugged (whether the IQ stream stops,
    whether `active_device` is pushed, which settings the new receiver starts with) is not documented. The receiver
    handles the documented events, re-applies its rate and centre, re-enables the IQ stream and restarts the device
    stream if `started` goes false; the stand-in models one plausible behaviour. Verify in the field.
14. The RSP1A and RSP1B LNA ranges shown by the stand-in are made up. The real ranges come from SDRconnect
    (`lna_state_min`/`lna_state_max`) and depend on the band.
15. **Explained, decoder counters (Phase 12.3).** 15 syncs, 6 packet candidates (2 valid, 4 CRC failures) and three
    1600 frames are candidate counts: in 60 simulated minutes of noise alone the decoder makes 237 sync locks, 23
    packet candidates and 79 stream frames, and no message ([SDR_DECODER_AUDIT.md](SDR_DECODER_AUDIT.md)). They are
    not evidence of lost messages. Not proven for that session: no physical IQ of it exists, and the SYNTHETIC case
    `experiment_two_msgs_SYNTHETIC` is inspired by it, not a reproduction of its counters.
16. **Open, radio BUSY on VHF (Phase 12.2: now measurable).** The radio now records, per request, which condition held
    in each channel sample ([CSMA_DIAGNOSTICS.md](CSMA_DIAGNOSTICS.md); `view --section m17_csma`,
    `tools/diagnostics/m17_packet_report.py`). The host simulation with RSSI −78 / noise 105 gives
    `why=rssi_above_line`. Whether the operator's radio says the same is BLOCKED_BY_HARDWARE. The channel checks are
    unchanged; any change to the busy line is a separate, explicit decision after that reading.
17. **Resolved in simulation, radio UI (Phase 12.2).** The Messenger now names the reason a send failed, in the
    toast, the Sent list and the message detail, in English and Hebrew, and says that broadcast messages get no
    receipt. Verified in uiSim at 240x320 (`run-m17l-reasons`); not yet seen on the radio.
18. **Resolved, Messenger callsign.** The [Phase 12.1 fix](CALLSIGN_FIX_12_1.md) was confirmed on a DM32 after reboot with a stored callsign and empty override. Physical host TNC validation remains open.
19. **Fixed, SDR sender attribution (Phase 12.3).** A packet whose own LSF was lost could be reported under the
    previous station's callsign. Now a packet is attributed only to the LSF of its own transmission, or dropped and
    counted (`packet_no_session_lsf`). Found and verified on SYNTHETIC IQ; no field report of a wrong sender exists.
20. **Limits of the synthetic campaigns (Phase 12.4).** Gaussian noise, synthetic CFO, clipping, gaps and bursts are
    not every real interference condition. Losses appeared at amplitude 0.004 (11/20), 2 % lost samples (15/20) and
    5 noise bursts per second (19/20); no wrong or invented message at any level
    ([REGRESSION_CAMPAIGN.md](REGRESSION_CAMPAIGN.md)).
21. **Upstream not updated.** RadioFoundry main moved 21 commits; PR 1593 did not. The PR conflicts with the new main
    in 39 files and nothing upstream touches M17; the pin stays ([UPSTREAM_REVIEW_12_4.md](UPSTREAM_REVIEW_12_4.md)).
22. **Build identity and hashes.** `build_profiles.sh` embeds the M17Link HEAD commit time (`RFOUNDRY_GIT_TIME`), so
    an image's SHA-256 depends on the commit it was built at, even when no firmware source changed. A CI image of a
    later docs-only commit therefore has a different hash from the same firmware built at the firmware commit. The
    reproduction procedure names the commit ([PERFORMANCE_REPORT_12_4.md](PERFORMANCE_REPORT_12_4.md)).
23. **Fixed, Hebrew toast cut off (found in Phase 12.4).** On the 240x320 screen a toast has two lines. The Hebrew
    refusal toast "לא נשלחה: המכשיר סירב (יוצאות > שליחה חוזרת)" (Phase 11) was cut at the second line, and so was
    every new reason toast with that hint. The hint is now "(יוצאות > שוב)" and fits for every reason (uiSim,
    `he_refuse_not_now.png` and an expectation on the full text). The English hint was not cut and is unchanged.
