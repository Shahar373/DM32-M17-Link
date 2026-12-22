# Hand-off: receive-only RSP1B vehicle gateway

- Branch: `integration/vehicle-gateway-rsp1b` (from `integration/field-preview-2` @ `dba1767`); no PR, no merge.
- Done (HOST, SYNTHETIC IQ, mock Telegram): `SoapySDRKwargs.get` fix; backend `rsp1b`; forwarding filters; voice
  opt-in, WAV download; `record-voice`; web application receive-only state; sample profile, optional user unit,
  [guide](../../gateway/docs/hardware/RSP1B_RX_ONLY.md).
- Not done / not verified: nothing ran on the Pi or with an SDR; no live voice or location off the air; the web
  application changes were type-checked and built, not viewed in a browser.
- Tests: `gateway/tests`, `tests/sdr`, `tests/system`, `tests/home_station`, one process each
  (`PYTHONPATH=gateway/vgw` for `gateway/tests`). No firmware build (no firmware change).
- Contracts changed, backward compatible: `VoiceAssembler(on_start=, max_s=)`; capability `rx_only`; status
  `radio.rx_only`; `GET /api/v1/voice/{id}/audio?format=wav`; config `[radio.rsp1b]`, `location.telegram_sources`,
  `telegram.routes.chat_id_file`.
- Hardware checks: the list at the end of the guide.
- Next step: the operator runs sections 3 to 6 of the guide on `oldsdr`.
