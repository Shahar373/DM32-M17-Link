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
15. **Open observation, decoder.** Two real SMS messages arrived once each. The same session counted 15 syncs, four CRC failures and three 1600 frames. No evidence of four lost messages. Reproduce with noise and spaced SMS fixtures before attributing a cause.
16. **Open, radio BUSY.** The VHF attempt timed out. Separate idle RSSI samples cannot establish the exact blocking condition. Capture per-request reasons in host tests. Keep the existing channel checks.
17. **Open, radio UI.** A generic failure naming ALL obscures BUSY. Show the reason for the current request and test both languages.
18. **Resolved, Messenger callsign.** The [Phase 12.1 fix](CALLSIGN_FIX_12_1.md) was confirmed on a DM32 after reboot with a stored callsign and empty override. Physical host TNC validation remains open.
