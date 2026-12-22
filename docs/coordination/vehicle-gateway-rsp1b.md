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

## FP2.1 hand-off (branch `feature/fp21-dm32-gateway-readiness`, from `ee7e340`)

- Done (HOST, SIMULATION): DM32 failure handling, identity check, shared serial lock directory, wire ids kept across
  restarts, readiness endpoint, preflight, DM32 profile and unit, [bring-up guide](../../gateway/docs/hardware/DM32_BRINGUP.md)
  (frontend requirements at its end). No firmware or frontend file changed.
- Not verified: anything with a DM32 on a Pi; any TX.
- Contracts, additive: `TxResult.ambiguous`, `RadioBackend.data_path()`, `GET /api/v1/readiness`, `preflight` command,
  `identity_problem` in DM32 health.
- Next step: the operator follows the bring-up guide when the second DM32 arrives.
