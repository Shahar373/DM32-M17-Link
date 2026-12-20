# SDR round 8: finalization and cross-backend semantics

Labels: HOST, SIMULATION, SYNTHETIC. Nothing here used hardware, RF, Telegram or firmware. RX 1.0 MS/s and TX 1.2 MS/s unchanged; coherent
reception stays experimental. Hardware performance: **Not verified**.

## 1. Merge readiness of PR #58 and the Gateway dependency

* Gateway PR #23 (`feature/gateway`, 03efe8f) is **not on develop**. The SDR tests that need it live in `sdr/tests/offline_integration/` and
  start only when `M17LINK_VGW_DIR` points at a `gateway/` folder; without it they SKIP (never substituted). The ordinary `sdr-modem` CI job
  therefore does not run them, and merging #58 before #23 cannot break develop (verified: #58 head a008c43 was green on all six required
  checks; the only red check was the non-required `integration` job of the data-only-voice workflow, red on develop before #58 for the strict
  XPASS of Gateway defect G-1, not touched by #58).
* **Precise dependency:** `test_3200_*` and the 3200 cases of the combined tests need Gateway >= 03efe8f (the GW-1/GW-2 fix). Against
  edb2cf6 they fail with a clear assertion; against 03efe8f they pass.
* **Not silently skipped:** the new `gateway-integration` job in `.github/workflows/sdr-modem-ci.yml` checks out `feature/gateway`, sets
  `M17LINK_REQUIRE_REAL=1` (a missing tree is an error, not a skip), runs all of `offline_integration` and fails on any skip
  (`ci_guard.py --max-skipped 0`, at least 60 tests), then runs the QA comparison below. It is `continue-on-error` (informational, not a
  required check) so a moving Gateway branch cannot block develop. The `sdr-modem` job now prints skips (`-rs`). **When #23 is merged:**
  change that job's checkout `ref` to `develop`, drop `continue-on-error`, and add it to the required checks (owner decision).
* PR #58 was merged at 86e8a4b after a refresh check (it already contained develop 5fbc3d9) and green required checks.

## 2. F2 position forwarding, GET_DEVICE, PR #59

**Review of PR #59** (`docs/protocol/INBOUND_POSITION.md`, `m17link.position_rx`; read-only, not mine, not changed):

| Point | Finding |
|---|---|
| Never fabricates | Matches SDR semantics: v1 -> `fix_time null`, `position_source null`, `fix_valid None / not_carried`; host reception time is labelled `host_clock`. Consistent with `GATEWAY_FACING_SEMANTICS.md` |
| `fix_valid` | The record says `None`; `to_event()` keeps the legacy `true` for v1 (documented in its docstring). The Gateway DM32 path does the same. Consumers must read `fix_basis` / `fix_time`, not `fix_valid` (semantics doc, topic 1) |
| Time | Has host time and sender-claimed fix time; **no field for firmware observation time**. Suggestion: a separate `radio_age_ms` + `age_basis`, if the firmware provides one |
| RX_META pairing | Waits 0.5 s for the RX_META of the same reception and pairs by order (the radio's `ref` is a wrapping u8). A late or missing RX_META is counted (`meta_missing`); a mispairing under load is not excluded. Its `rssi_dbm` is the firmware's number: **calibration meaning Not verified**, must not be compared with the SDR's `level_dbfs` |
| Voice+data streams | Claimed handled over `SimTransport` (SIMULATION). Whether the real firmware sets `RX_META.location_vd` for stream-borne positions: **Not verified** |
| Duplicates | 30 s window by VD id; the SDR path reports `vd_repeat` instead of dropping (default mode drops). Different mechanisms, same Gateway meaning |

**Written firmware answers** (firmware/integration session; now on develop: [SDR_INTERFACE_ANSWERS.md](../../docs/post-rc1/SDR_INTERFACE_ANSWERS.md); the position interface: [INBOUND_POSITION.md](../../docs/protocol/INBOUND_POSITION.md), PR #59 merged). The session says it read the source
and **executed nothing on a radio**; the RadioFoundry tree is not in this repository, so I could confirm that the document exists and what it
says, **not** the source citations behind it. Incorporated, with that label:

| Question | Answer (firmware session) | Where used |
|---|---|---|
| F2 status | A location VD is forwarded as raw bytes (RAW packet on KISS port 1 and 0, CRC-valid, unencrypted, CAN filter, host session open; `RX_META.location_vd` flags it). The roadmap wording is stale. No typed position event is planned; parsing is host-side (PR #59). The firmware sends **VD location v1 only** | semantics §1; matrix |
| Radio timestamp on a forwarded packet | **None.** Receive time must stay a host time | semantics §7 |
| `last_rx_age_ms`, `rxack_age_ms` | radio `hal_millis` capture stamp minus the clock when GET_DEVICE is answered; cable/host latency not included; `0xFFFFFFFF` unknown | semantics §7 |
| `last_rx_src` | source of the latest LSF or CRC-valid packet that reached the host tap; destination never examined; CAN-filtered; per LSF/packet, not per stream frame; only while an M17-personality host session is open (the firmware's own code comment says otherwise: wrong) | matrix |
| Zero-length stream frame | end-of-reception marker for **every** call end; lost-before-EOS = 0-byte frame without a preceding EOS (cause INFERRED); FN gaps may be frames the radio did not forward. Caveat, unconfirmed: with CAN squelch on the marker may not be sent | semantics §4 |

Consequences for this repository: the SDR receiver is unaffected (it never sees these frames), but the DM32 half of the Gateway-facing
semantics for `tail_unknown` and loss class is now defined (INFERRED, not MEASURED). The CAN-squelch caveat is a possible firmware defect
that needs a host test in the RF tree; it is the firmware session's, **not verified here**. Merge window: the firmware session merges #55, #50, #51,
#53, #56, #59, #60 one at a time; this PR (#62) changes no file they own, but `docs/INDEX.md` conflicts are possible only if it were touched
(it is not).

Three times, kept apart (full table in `GATEWAY_FACING_SEMANTICS.md` §7): **host reception time** (HOST, derived), **firmware observation
time** (MEASURED at the radio, relative age only, meaning unverified), **GPS fix time** (DECLARED by the sender; absent in VD v1 and META GNSS).

## 3. Voice finalization against Gateway 03efe8f

* **G-6 unchanged:** the airtime-bounded span and `AIR_SLACK = 12` are preserved (round-7 study: 6 fails, derived minimum 8, no hardware
  evidence to lower it). Nothing changed in `voice.py` behaviour this round.
* **Combined operation, both Codec 2 modes** (SYNTHETIC IQ-free assembler events -> real `VoiceService`, `offline_integration/test_gateway_round7.py`,
  every scenario now parametrised over **1600 and 3200**): legitimate calls 5/60/120/125 s unchanged; 140 s stream clamped at 125 s with
  `span_clamped` and `tail_unknown`; measured loss (3 dropped frames -> `loss.measured = 3`), inferred loss and lead loss kept apart; missing
  EOS -> `tail_unknown` and `measured = 0` (not "no loss"); malformed frame numbers never lengthen the record; interrupted stream followed by
  a receiver restart -> two honest records; frame-number wrap-around. Record loss metadata: `evidence.receiver` (the receiver's own record)
  and `stats.loss` (the Gateway's validated view) both present.
* **Units are explicit** (new, `sdr/m17link_sdr/voice.py::units`, test `sdr/tests/test_voice_units.py`, 7 tests): every `frames_*` count,
  every `fill` entry and `duration_s` is in **M17 stream frames** (40 ms); `codec_hex` is **Codec 2 payload bytes**. Stream frame payload:
  3200 mode 16 B = two Codec 2 frames of 8 B / 20 ms; 1600 mode 8 B = one Codec 2 frame of 8 B / 40 ms. The voice event carries a `units`
  object stating this; the former `CODEC_BYTES = {3200: 8, 1600: 8}` constant (the root of GW-1/GW-2 on the Gateway side, unused here) was
  replaced by `STREAM_FRAME_BYTES = {3200: 16, 1600: 8}` and `CODEC2_FRAME_BYTES = 8`. A dropped frame in 3200 mode is **1** lost stream
  frame, never 2.
* Small fix found by the comparison tool: `to_rx_frame_kwargs` now forwards `vd_repeat` for VD texts (the Gateway's `RxFrame` has the field and
  the DM32 path fills it; the SDR event had it but the mapping dropped it). Affects only `vd_repeats="report"` mode.

## 4. Offline corpus and the QA command

`sdr/corpus/` (18 SYNTHETIC cases, README there). New: the voice cases now record `units` and `codec_bytes`; and the system-QA command

```bash
M17LINK_VGW_DIR=<gateway/ of feature/gateway, 03efe8f or newer> PYTHONPATH=sdr:host/sdk/python python sdr/corpus/compare_backends.py
```

decodes every case through the SDR path, feeds the same wire facts to the real Gateway DM32 backend, and compares the resulting Gateway frames
field by field. It exits 1 on any difference that is not in its explained list (or when an explained difference stops occurring) and 2 when the
Gateway tree is missing (never a skip). Result at 03efe8f: **19 frames compared, 0 unexpected differences**; text, ACK (0/1/2) and position
semantics identical except the listed ones; voice has no DM32 counterpart (`rx_voice=False`). Also run as a test
(`offline_integration/test_backend_compare.py`) and in the `gateway-integration` CI job. The DM32 side is a SIMULATION of the host path
(observer dictionaries copied from the Gateway), not a real radio.

## 5. Remaining software-only blockers

1. The firmware answers are source-read only (not executed on a radio); the CAN-squelch 0-byte-frame caveat is open on their side.
2. Gateway PR #23 not on develop: the real-Gateway tests are optional until it merges (section 1).
3. The Gateway DM32 path maps no signal quality (`RX_META` -> `RxFrame.signal`), no voice, and `devstatus.py` ignores the 93-byte tail of
   `GET_DEVICE`: Gateway/firmware-owned, listed, not changed here.
4. The data-only-voice `integration` job stays red on a strict XPASS of Gateway defect G-1 (datavoice-owned).
5. Everything about USB jitter, real RF, the Pluto and the DM32 radio remains **Not verified (needs hardware)**.
