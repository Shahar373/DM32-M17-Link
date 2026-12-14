<!-- SPDX-License-Identifier: MIT -->
# Phase 12 known issues and limits

1. **LIVE_SDR_UNVERIFIED.** The SDRconnect route is tested only against a stand-in server written from SDRplay's
   WebSocket API 1.0.3 document and community observations: IQ at `device_sample_rate`, centred on the LO; only the
   listed rates are accepted; silent drops after about 2.5 s of backlog. Real SDRconnect may differ.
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
