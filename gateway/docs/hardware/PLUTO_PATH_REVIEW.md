# ADALM-PLUTO radio path: code review and hardware validation checklist

**Scope.** The `pluto` backend of the vehicle gateway (RX + TX half duplex on one Pluto, the target Raspberry Pi 5 +
ADALM-PLUTO Rev.C setup), the shared M17 modem, the SDR decoder and native core it uses, and the TX part of
`split_sdr`. Reviewed at commit `eacd1df` (branch `feature/gateway`). Line numbers refer to that commit. Other
sessions had uncommitted changes to `scheduler.py`, `txgate.py`, `config/__init__.py`, `api/__init__.py` and
`core/*.py` while this review ran. The Pluto, modem, split-SDR, base and decoder files had none.

**Status after the stabilization round.** Several findings below were fixed after this review; see §16. The body
of the review is kept as written, against `eacd1df`.

**Evidence labels.** HOST = run on this x86_64 development container. SYNTHETIC = IQ produced by the repository's
own modulator. Nothing in this document is HARDWARE: no Pluto, SDR or radio was connected, opened or probed, and
`pyadi-iio`/`libiio` are not installed here. Statements about pyadi-iio, libiio or AD9363 behaviour that come from
general knowledge, not from this repository, are marked *(external, not verified)*.

**Operator context** (branch `claude/rc1-hw-validation-docs`, `docs/phase27a/OPERATOR_HARDWARE_RESULTS.md`): one
DM32 → RSP1B → Python decoder delivery and one Pluto → DM32 delivery, using the operator's own scripts and not this
code. One Pluto needed **+3600 Hz** TX correction on one day. That value is not a default here (`tx_freq_correction_hz
= 0`). This gateway's Pluto code has **never** run against a real Pluto.

## 0. Summary

| # | Item | Implemented for real HW? | Exercised by | Main gap |
|---|---|---|---|---|
| 1 | Hardware discovery | Partly: fixed URI from config, no scan | fake `adi` | no Rev.C / AD9363 check; default URI differs from the example |
| 2 | IQ acquisition | Yes (pyadi `rx()` in a thread) | fake `adi`, SYNTHETIC IQ | dtype/scale assumed; unlocked concurrent libiio use |
| 3 | Buffer management | Minimal | fake | no overflow detection → silent sample loss |
| 4 | Sample rates | Yes (1 MS/s → 48 kS/s in C) | SYNTHETIC, HOST | no config bounds; AD9363 minimum rate; `rx_rf_bandwidth` 200 kHz vs 100 kHz offset |
| 5 | Frequency correction | Yes, per unit, RX and TX separately | fake (TX only) | the decoder measures the offset but the value is thrown away |
| 6 | M17 demodulation | Yes: native C core | SYNTHETIC | none found in software. On air: not verified |
| 7 | Packet decoding | Yes | SYNTHETIC | DM32 interoperability of *this* encoder not verified |
| 8 | Hebrew payload | Yes, UTF-8 both ways, 821 B max | SYNTHETIC | `\r` rejected on RX |
| 9 | Disconnect recovery | Yes (reconnect loop, backoff) | fake + HOST script | Telegram alert per attempt; stop() can block the event loop |
| 10 | Half-duplex | Software blanking only | fake (TX); blank counter | no post-TX guard on `pluto`; no own-callsign filter; no TX watchdog |
| TX | Burst TX | Yes (non-cyclic buffer) | fake `adi` | 30 s voice needs about 620 MB → over the unit's `MemoryMax=600M`; LO power-down never exercised |

## 1. Hardware discovery

**(a) Code.** `radio/pluto/__init__.py`: `load_adi()` L39-44, `PlutoDevice.open()` L57-85 (`adi.Pluto(self.p.uri)`
L60, identity from context attributes `hw_serial`, `fw_version`, `hw_model` L78-85). URI: `config/__init__.py`
`PlutoCfg.uri = "ip:192.168.2.1"` L59. `config/example.toml` L30 sets `uri = "usb:"`. Range check
`AD9364_MIN_HZ, AD9364_MAX_HZ = 70 MHz, 6 GHz` L36, checked in `__init__` L141-143 and `configure` L295-298.

**(b) Status.** Real code path through pyadi-iio. There is no scan or enumeration: the gateway opens exactly the
configured URI.
- pyadi-iio missing → `RadioError("pyadi-iio is not installed")`, state `unavailable`, and the reader thread exits
  without retrying (L225-229).
- Device absent → `adi.Pluto()` raises → `RadioError("cannot open Pluto at …")` → state `reconnecting`, with backoff
  from 2 s up to 60 s (`reconnect_backoff_s`, `reconnect_backoff_max_s`, config L99-100). The gateway keeps running
  (`core/gateway.py` L113-116).
- Rev.C specifics: **none in code.** The model string is only displayed.

**(c) Tests.** `tests/unit/test_backends.py::test_pluto_receives_text` (asserts the URI is passed),
`test_pluto_without_adi_is_unavailable`, `test_pluto_rejects_frequency_outside_ad9364`;
`tests/integration/test_hardware_unavailable.py::test_pluto_missing_gateway_keeps_running`. All use a fake or
missing `adi` module.

**(d) Risks.**
- A stock Rev.C has an **AD9363**, and its firmware normally limits the LO to 325 MHz–3.8 GHz *(external, not
  verified)*. The code accepts 70 MHz–6 GHz, so a 144 MHz setting passes validation and then fails at `open()`
  with a generic exception. The result is an endless `reconnecting` loop instead of a clear configuration error.
  433.475 MHz is inside both ranges.
- The two URIs behave differently. `ip:192.168.2.1` needs the Pluto's USB-Ethernet gadget to be up on the Pi. The
  ZTE F30 Pro LTE modem is also a USB network device, so the operator must check addressing and routing. `usb:`
  needs udev rules that give the `plugdev` group (unit L17-18) access to the device. `check-deps.sh` checks that
  `libiio` is present but does not check the udev rules.
- If several IIO USB devices are attached, `usb:` takes the first one. No serial number is pinned.

**(e) HW check.** Checklist steps 1–3.

## 2. IQ acquisition

**(a) Code.** Reader thread `PlutoBackend._run()` L204-237, started in `start()` L170-174 (daemon thread
`pluto-rx`). Read: `PlutoDevice.read()` L118-119 → `self.sdr.rx()`. Scaling L221:
`np.asarray(z, complex64) / 2**11` (`RX_FULL_SCALE`, L34). Frames go back to asyncio through
`run_coroutine_threadsafe` (`_emit` L188-190).

**(b) Status.** Real pyadi call, run only against `FakePluto.rx()` (`tests/fixtures/vgw_fakes.py` L150-156), which
returns `complex64` chunks. The real `rx()` return dtype and range (12-bit samples in int16, about ±2048) are
assumed *(external, not verified)*. The FM discriminator does not depend on amplitude, so a wrong scale only affects
`level_dbfs`, not decoding.

**(c) Tests.** `test_pluto_receives_text` (Hebrew SMS, IQ scaled by `RX_FULL_SCALE`, fed through the fake `rx()`).

**(d) Risks.**
- **Unlocked concurrent libiio use.** `read()` is called without `self._lock`, while `transmit()` holds the lock and
  calls `tx()` / attribute writes from another thread (L269-274), and `configure()` writes the LOs (L313-319).
  Whether pyadi/libiio allows concurrent RX refill and TX push on one context is *not verified*.
- The RX loop is Python holding the GIL. Event-loop work and TX IQ generation (`asyncio.to_thread`) compete with
  it, and nothing detects a resulting overrun (see §3).
- `level_dbfs` (L223-224) is the power of the whole 1 MHz band, not the channel. Per-message levels come from the
  decoder's in-channel meter instead (`decoder.py` `ChannelLevel` L169-222).

**(e) HW check.** Steps 3–5.

## 3. Buffer management

**(a) Code.** `rx_buffer_size = int(sample_rate * 0.05)` L75, which is 50 000 samples = 50 ms at 1 MS/s (200 kB of
int16 IQ). The number of kernel buffers is not set, so the libiio default applies (4 in libiio 0.x, *external, not
verified*). RX buffers are destroyed in `close()` L127-130. TX: `tx_cyclic_buffer = False` L66, one buffer per burst,
destroyed in `tx_idle()` L102-110.

**(b) Status.** Implemented minimally. No overflow or underflow handling exists. pyadi's `rx()` reports no
overflow, and the code never calls `demod.dec.discontinuity()` for a gap. `discontinuity()` exists in
`decoder.py` L269-272.

**(c) Tests.** None for buffering. The fake has no timing.

**(d) Risks.**
- **Silent sample loss.** If processing stalls for longer than the kernel queue (about 4 × 50 ms = 200 ms,
  assumed), samples are dropped and the decoder stitches across the gap. A packet that spans the gap fails its CRC,
  so nothing wrong is delivered, but the loss is invisible: no counter reports it.
- Latency from air to decoder is at least one buffer (50 ms) plus whatever is queued (up to about 200 ms, assumed),
  plus decode time. `rx_time` is the decode wall-clock time, not the air time.
- The split-SDR backend does get a `gap` flag from its sources (`sdr/m17link_sdr/sources.py` `Block.gap` L47) but
  ignores it as well (`split_sdr/__init__.py` L126-132).
- HOST per-block cost at 1 MS/s: p50 4.7 ms, p99 5.1 ms per 50 ms block (`m17link_sdr bench`, see §11).

**(e) HW check.** Step 4 (CPU headroom), step 6 (a long RX run with a counter comparison).

## 4. Sample rates

**(a) Code.** `PlutoCfg.sample_rate = 1_000_000` (config L60), applied at L64. `lo_offset_hz = 100_000` (L67):
RX LO = channel − 100 kHz (L88-89), and the modem tunes +100 kHz digitally. Analog bandwidths are hard-coded:
`rx_rf_bandwidth = tx_rf_bandwidth = 200_000` (L65, L70).
Decoder chain, in `core/src/m17_iq.c` `m17_iq_rx_new()` L76-109 and `m17_iq_rx_feed()` L136-161:
1. NCO tuning.
2. Stage 1: windowed-sinc FIR, decimation ⌊1e6/192e3⌋ = 5 → 200 kS/s, cutoff 50 kHz, 81 taps.
3. Stage 2: decimation ⌊200e3/48e3⌋ = 4 → 50 kS/s, cutoff 8 kHz, 101 taps.
4. FM discriminator (Hz).
5. Catmull-Rom resampling to 48 kS/s (L121-134).
6. `m17_rx` at 10 samples/symbol (4800 Bd).

`Decoder` rejects rates below 48 kS/s and offsets beyond `rate/2 − 7 kHz` (`decoder.py` L235-239).
TX: the C core makes 48 kS/s baseband (deviation in Hz, sps 10, RRC). `fm_iq()` linearly interpolates it to
`sample_rate` with `np.interp` (`modem.py` L68-82), then `m17_fm_iq` produces IQ at 0 Hz offset.

**(b) Status.** Implemented. Exercised with SYNTHETIC IQ at 1 MS/s / 100 kHz offset (Pluto unit tests) and
250 kS/s / 50 kHz offset (modem tests).

**(c) Tests.** `test_modem.py` (all cases at 250 kS/s), `test_backends.py` Pluto tests (1 MS/s), plus HOST runs in §11
(521 kS/s, 1 MS/s and 2 MS/s all decode 5/5).

**(d) Risks.**
- `sample_rate` and `lo_offset_hz` have **no bounds** in `PlutoCfg`. An invalid pair (for example 250 kS/s with a
  100 kHz offset, or a rate below the AD9363 minimum of about 521 kS/s without a FIR, *external*) is only found
  inside the reader thread: `Decoder` raises `ValueError` in `_make_modem()` L196-202, or the driver raises in
  `open()`. Both are generic exceptions, which give an endless `reconnecting` loop that reopens the device every
  backoff period. Validation belongs in the config model.
- `rx_rf_bandwidth = 200 kHz` with the channel at +100 kHz. If the attribute is the total (two-sided) analog
  bandwidth (±100 kHz), the channel sits at the analog filter edge *(external, not verified)*. Measure in-channel
  level against offset, or use `lo_offset_hz` ≈ 50 kHz / a wider `rx_rf_bandwidth` (the latter needs a code change:
  it is not configurable).
- pyadi may load a FIR filter itself at low rates *(external, not verified)*.

**(e) HW check.** Step 5 (in-channel level and decode at the default rate), optional step 5b with
`lo_offset_hz = 50000`.

## 5. Frequency correction

**(a) Code.** `PlutoCfg.tx_freq_correction_hz = 0`, `rx_freq_correction_hz = 0` (config L65-66, with a comment that
+3600 is not a default). `rx_lo_hz = frequency − lo_offset + rx_correction` (L87-89).
`tx_lo_hz = frequency + tx_correction` (L91-93). Changed at run time by `configure()` L307-319 (±50 kHz limit,
in memory only, lost at restart) through `POST /api/v1/radio/config` (api L233). Split SDR: TX correction only
(`split_sdr` L206-213); RX through `split_sdr.rx_ppm` (Soapy only).

**Sign convention.** Both values are added to the programmed LO. If the Pluto's reference runs low, so that its
real LO is X Hz below the programmed one, a correct signal appears X Hz high, and both corrections should be **+X**.
RX and TX share one oscillator, so the two values should be about equal at one frequency. The operator's +3600 Hz
TX correction means that unit's LO ran about 3.6 kHz (8.3 ppm at 433 MHz) low on that day.

**(b) Status.** Implemented for real hardware. Only the TX value is checked by a test. The RX value is applied in
code but no test sets it.

**(c) Tests.** `test_pluto_configure_bounds` (TX ±50 kHz bound, `tx_lo` moves by +3600), `test_pluto_receives_text`
(`rx_lo` with zero correction).

**(d) Risks / findings.**
- **The receiver already measures the carrier offset, and the gateway discards it.** The C core reports each
  frame's discriminator DC as `offset` in Hz in every event (`core/src/m17_rx.c` L219, `m17link/core.py`
  `event_to_dict` L238-241). `M17Demodulator._event()` (`modem.py` L182-209) ignores it. HOST SYNTHETIC check: a
  true carrier error of +3600 Hz was reported as a median of +3575 Hz, −2500 Hz as −2518 Hz, and 0 as −17 Hz.
  Exposing a running median of `offset` in `health()` would let the operator measure each unit's correction from
  any DM32 transmission, without extra equipment. Recommended code change, not made here (out of scope).
- HOST SYNTHETIC decode tolerance at 1 MS/s with a weak noise floor: errors from −7 kHz to +7 kHz decode, while
  +8 kHz and +10 kHz do not (8 kHz channel filter, `m17_iq.c` L82). Uncorrected RX is therefore unlikely to fail at
  3.6 kHz. **TX** correction is what matters, because the DM32's own receiver tolerance is unknown and the operator
  needed it.
- The correction drifts with temperature (a vehicle). No tracking is implemented.

**(e) HW check.** Step 5 (read the RX offset estimate, see the note there), step 9 (measure the TX carrier).

## 6. M17 demodulation

**(a) Code.** `M17Demodulator` (`modem.py` L142-251) wraps `m17link_sdr.decoder.Decoder` (L229-519). That uses
`m17link.core.IqReceiver` (`host/sdk/python/m17link/core.py` L364-415), a ctypes binding to `libm17link`:
`m17_iq_rx_*` (`core/src/m17_iq.c`) and `m17_rx_*` (`core/src/m17_rx.c`, matched filter, per-sync least-squares
fit of gain and DC, symbol timing re-acquired at every sync). It is **native C**, not Python DSP.

**(b) Status.** Implemented. The same decoder is the Phase 12 SDR receiver, which received DM32 traffic through an
RSP1A in Phase 12.1 (per the operator docs). It has never been fed by a Pluto in this code.

**(c) Tests.** `test_modem.py` (text and voice loopback, with noise), `test_backends.py`, plus the decoder's own
suites under `tests/` and `sdr/` (not re-run here).

**(d) Risks.** CPU on the Pi 5 has not been measured (HOST figures in §11). `channel_busy()` uses the decoder's
`_rf_on` flag (`pluto` L240-246, `decoder.py` L303-307: in-channel energy ≥ 10 dB above the median bin). With the
RX AGC in `slow_attack` the floor moves, so the busy threshold behaves differently than in synthetic tests.

**(e) HW check.** Steps 4–6.

## 7. Packet decoding

**(a) Code.** `Decoder._event()` L315-350 (LSF CRC, the packet's own session LSF, packet CRC) and `_packet()`
L440-489. SMS: `body[0] == 0x05`, exactly one NUL at the end, strict UTF-8 (L456-464). Also VD text and location
inside RAW packets, and META GNSS. Encrypted traffic is rejected (L450-452), as is packet data under a stream LSF
(L447-449). Duplicates are suppressed within 0.25 s (L352-361). TX: `sms_payload()` (`modem.py` L58-65) =
`0x05 + UTF-8 + 0x00`. LSF TYPE for a packet is `CAN<<7`, for a stream `1 | dt<<1 | CAN<<7` (L51-55).
`synth_packet_baseband` comes from the C core.

**(b) Status.** Implemented. The **encoder in this repository** has never been received by a DM32. Only the
operator's own lab encoder has (PL-4 in `HARDWARE_VALIDATION_MATRIX.md`).

**(c) Tests.** `test_modem.py::test_text_loopback_byte_exact`, `test_one_packet_edge_821_passes_822_refused`,
`test_nul_refused`; `test_pluto_transmit_one_buffer_with_attenuation` (the TX buffer decodes back to the text).

**(d) Risks.** The LSF TYPE and CAN values must match what RC1 accepts. `can` defaults to 0 (config `RadioCfg.can`).

**(e) HW check.** Step 6 (RX from a DM32), step 10 (a DM32 receives the gateway's packet).

## 8. Hebrew payload handling

**(a) Code.** TX: `sms_payload()` encodes UTF-8 and refuses NUL and anything over 821 bytes (`modem.py` L58-65,
`PACKET_DATA_MAX = 823` L32). Messaging refuses control characters and anything over `messaging.max_text_bytes`
(default 800, hard maximum 821; config L108, `core/messages.py` L107-111 at HEAD). RX: `strict_utf8()`
(`decoder.py` L57-64) refuses invalid UTF-8 and any control character other than `\t` and `\n`.

**(b) Status.** Implemented both ways. Verified with SYNTHETIC IQ only: Hebrew, mixed Hebrew/English, emoji,
800 B and 821 B.

**(c) Tests.** `test_modem.py` text cases and the 800/821/822 edges; `test_pluto_receives_text`
("שלום מהפלוטו"); `test_pluto_transmit_one_buffer_with_attenuation` ("שלום מהשער").

**(d) Risks.**
- A DM32 message containing `\r` would be **rejected** as invalid text, not delivered.
- 821 bytes is about 410 Hebrew letters. Longer Telegram text is refused rather than split.
- The DM32 display limits and how it renders long Hebrew texts are unknown. The KI-14 notification bug is on the
  radio side.

**(e) HW check.** Steps 6 and 10 with the strings listed there.

## 9. Device disconnect recovery

**(a) Code.** `_run()` L204-237: any exception from `open()`/`read()` → state `reconnecting` with the error text →
`dev.close()` under the lock → wait for the backoff (doubling up to `reconnect_backoff_max_s`) → reopen and rebuild
the modem (`_make_modem` L196-202). The `RadioError` "not installed" ends the thread. State changes reach the
scheduler through `set_state()` (`base.py` L159-170), and `RadioScheduler.check()` refuses TX unless the state is
`connected`/`rx`/`tx` (scheduler L109-116 at HEAD). `core/gateway.py::_radio_state` (L173-178 at HEAD) logs every
`reconnecting`/`unavailable`/`error` and sends a Telegram notification for each. `POST /api/v1/radio/reconnect` runs
`stop()` + `start()`.

**(b) Status.** Implemented. HOST check with the fake device (script in §11): a 2 s simulated unplug, where `rx()`
and `adi.Pluto()` raised `OSError`, gave `connected → reconnecting ×4 → connected`. A Hebrew text was received after
the reconnect and `counters.reconnects` was 3. The real libiio exceptions and timeouts on USB unplug or network loss
*were not verified*.

**(c) Tests.** No unit test injects a disconnect into the Pluto backend. `test_api_sim.py` covers reconnect for the
simulator backend only.

**(d) Risks.**
- **Alert flood.** Each failed attempt sets `reconnecting` with a detail string, which notifies listeners even when
  the state is unchanged (`base.py` L160). With the Pluto absent that is one Telegram notification per attempt,
  about 60 per hour at the 60 s backoff ceiling.
- **Shutdown can block.** `stop()` waits 5 s for the thread, then takes `self._lock` **synchronously on the event
  loop** (L182-183). If the thread is still inside `dev.open()` (which holds the lock, L210-211) or blocked in
  `rx()`, the loop stalls. Against `TimeoutStopSec=20` and `WatchdogSec=60` (unit L27-29) this leads to a SIGKILL or
  a watchdog restart. Also, `dev.close()` can destroy the RX buffer while `rx()` is still running in the other
  thread.
- `counters["reconnects"]` only counts `RadioError` failures, not the first generic failure (L226).
- Race: `transmit()`'s `finally` sets `connected` (L286) after the reader thread may already have queued
  `reconnecting`. This fails safe, because `tx_burst` on a closed device raises and is reported as a TX error.
- In `split_sdr` the TX side is opened once at `start()` (L89-93) and is never reopened if the Pluto disappears
  later: `tx_state` stays `"open"` and every TX fails.

**(e) HW check.** Step 7.

## 10. Half-duplex switching

**(a) Code.**
- `transmit()` L258-287 sets `_txing` before keying and clears it after `tx_idle()`. While it is set the reader
  thread replaces each buffer with `demod.blank(n)` (L218-220). `blank()` calls `Decoder.discontinuity("tx")`
  (`modem.py` L228-231), which **rebuilds** the C receiver on every blanked buffer. HOST: 400 rebuilds, the
  equivalent of 20 s of TX, took 19 ms.
- TX on: `tx_burst()` L112-116 powers the TX LO up and sets `tx_attenuation_db`.
- TX off: `tx_idle()` L102-110 destroys the TX buffer, sets −89.75 dB, and powers the LO down through
  `_ctrl.find_channel("altvoltage1", True).attrs["powerdown"]` (L95-100, exceptions swallowed). `tx_idle()` also runs
  in `open()` (L67) and `close()` (L124).
- Timing: `sleep(dur + 0.05)` after `tx()` returns (L272).
- Scheduler: one job at a time, minimum gap `min_tx_gap_s`, waits up to `channel_clear_timeout_s` for a clear
  channel (scheduler L185-195 at HEAD).

**(b) Status.** Software blanking is implemented and tested on a fake. The TX LO power-down is **never exercised**:
`FakePluto` has no `_ctrl`, so `_tx_lo_power()` silently does nothing in every test.

**(c) Tests.** `test_pluto_transmit_one_buffer_with_attenuation` (attenuation history `[-30, -89.75]`, one buffer);
`test_modem.py::test_blanking_counts_samples`. Nothing tests that RX buffers are blanked during TX, or what
happens after.

**(d) Risks.**
- **No post-TX guard on `pluto`.** `split_sdr` waits 0.1 s before un-blanking (L190). `pluto` does not. RX buffers
  that were captured during the last part of the burst but read after `_txing.clear()` are fed to the decoder: up
  to the kernel queue depth, about 200 ms assumed. A packet tail without its LSF cannot become a message
  (`decoder.py` L441-445), so the self-decode risk is low, but it is not zero.
- **No own-callsign filter.** `messages.inbound()` (`core/messages.py` L182 at HEAD) and `_dispatch()` accept frames
  whose `src` is the gateway's own callsign. If blanking ever misses, the gateway records its own transmission as
  an inbound message and forwards it to Telegram.
- **LO power-down order.** `open()` calls `tx_idle()` (LO down) **before** writing `tx_lo` (L67-68), and
  `configure()` writes `tx_lo` while idle (L317). Whether a frequency write powers the synthesizer back up is
  *not verified (external)*. Checklist step 2 measures it.
- **RX AGC after TX.** The default `rx_gain_mode = "slow_attack"` (config L62) is pulled down by the gateway's own
  strong signal and recovers slowly, so the receiver may be deaf just after each TX. Use `manual` gain during
  validation.
- **Timing assumption.** `sleep(dur + 0.05)` assumes `tx()` returns when the DMA starts. If `tx()` returns earlier,
  for example before a large buffer has finished uploading over USB 2.0 (a 30 s voice burst is 120 MB of int16 IQ),
  `tx_idle()` can cut off the end of the burst. If it returns later, the attenuation and LO stay up for longer.
  *Not verified.*

**(e) HW check.** Steps 2, 8, 9, 11.

## 11. TX path

**(a) Code.**
- `_iq_for()` L248-256: modulator → 50 ms zero pad on each side → × `TX_SCALE` (2¹⁴ × 0.5, L33).
- `transmit()` L258-287: a refusal when `radio.tx_enabled` is false (defence in depth beside `TxGate`), and a
  refusal unless the state is `connected`/`rx`.
- `tx_burst()` makes one non-cyclic `tx()` (L66, L112-116), then `tx_idle()`.
- Power: `tx_attenuation_db` is in [−89.75, 0] (config L63, `configure` L300-304). Idle −89.75 dB (L35).
- Airtime limits come from the scheduler's *estimate*: `max_tx_seconds` 10.5, `max_voice_tx_seconds` 31
  (scheduler L101-107, L123-126 at HEAD). Hourly budget and arming: `TxGate`.

**(b) Status.** Implemented. Exercised only against `FakePluto.tx()`, which records the buffer.

**(c) Tests.** `test_pluto_transmit_refused_when_tx_disabled` (no buffer, attenuation never raised),
`test_pluto_transmit_one_buffer_with_attenuation`, the split SDR TX tests, and the TX gate and scheduler suites.

**(d) Risks.**
- **Memory: a 30 s voice burst cannot fit under the service limit.** HOST measurement, peak RSS of IQ generation
  plus the int16 copy at 1 MS/s:

  | Voice length | Peak RSS |
  |---|---|
  | 5 s | 132 MB |
  | 10 s | 230 MB |
  | 30 s | **623 MB** |
  | 30 s at 521 kS/s | 348 MB |

  `m17link-vgw.service` sets `MemoryHigh=400M` and `MemoryMax=600M` (L59-60). On top of the gateway's own
  footprint, a 30 s voice message (`voice.max_seconds = 30`, the default) would OOM-kill the service. Generation
  happens before keying (`_iq_for` runs before `_txing.set()`), so the kill would not leave the transmitter on, but
  the message fails and systemd restarts the service. Fixes: stream the IQ in chunks, lower `sample_rate` for TX,
  or cap voice TX length. Not changed here.
- **Nothing bounds a stuck TX.**
  - `scheduler._one()` awaits `backend.transmit()` with no timeout (L207 at HEAD).
  - `_go()` holds `self._lock` across `tx()`.
  - If `tx()` or `tx_idle()` blocks, `_txing` stays set and RX is blanked indefinitely.
  - The non-cyclic buffer means the modulated data stops on its own *(external: the DAC output after underflow is
    assumed to be zero)*. However, the LO and the −30 dB attenuation stay on until `tx_idle()` runs, or until a
    systemd watchdog restart (≤ 60 s) calls `open()` → `tx_idle()`.
- If the process dies between `tx_burst` and `tx_idle`, the Pluto keeps its attenuation and LO state until the next
  `open()`.
- The actual IQ duration `dur` is never compared against `max_tx_seconds`. Only the scheduler's byte-based estimate
  is checked.
- An admin can set 0 dB attenuation (maximum power) at run time over the API. There is no separate power ceiling.

**(e) HW check.** Steps 9–11.

## 12. Raspberry Pi 5 + Pluto setup risks

| Risk | Where | Note |
|---|---|---|
| `pyadi-iio` not installed by the installer | `check-deps.sh` L21, L26 | the operator must run `venv/bin/pip install pyadi-iio`. libiio 0.x vs 1.x and pylibiio version compatibility: *not verified* |
| USB access as user `m17gw` | unit L17-18, `install.sh` L57 | needs a udev rule that puts the Pluto in group `plugdev` |
| USB power with the LTE modem on the same Pi | — | Pluto + ZTE F30 Pro on Pi 5 USB: power budget *not verified*. Consider a powered hub or the Pluto's second (power) USB port |
| Two USB network gadgets (Pluto RNDIS + LTE) | — | prefer `uri = "usb:"` (as in `example.toml`) to avoid routing conflicts |
| Service memory cap | unit L59-60 | see §11 |
| CPU | — | HOST 9.3 % of one x86 core at 1 MS/s (bench); Pi 5: *not measured*. Step 4 measures it |
| GIL contention → silent overruns | §2–3 | no detection |
| Stock AD9363 tuning range | §1 | 433 MHz is fine; 2 m is not without reconfiguring the Pluto |

## 13. Commands run in this review (HOST, SYNTHETIC)

| Command | Result |
|---|---|
| `cd gateway && python -m pytest -q tests/unit/test_backends.py tests/unit/test_modem.py` | 25 passed (5.5 s). This ran on the working tree with other sessions' uncommitted changes |
| `cd gateway && python -m pytest -q tests/unit -k "pluto or split or modem or blank"` | 22 passed, 161 deselected |
| `PYTHONPATH=sdr:host/sdk/python python -m m17link_sdr bench --seconds 10` | 250 kS/s: 4.5 % of one core, p99 2.95 ms per 50 ms block; 1 MS/s: 9.3 %, p99 5.12 ms; 2 MS/s: 13.9 %, p99 8.38 ms; 11/11 messages at each rate |
| scratch script: `M17Demodulator` on 20 s of SYNTHETIC IQ with noise, 50 ms blocks | 521 kS/s: 4.7 %; 1 MS/s: 6.6 %; 2 MS/s: 11.0 % of one core; 5/5 decoded each |
| scratch script: carrier error sweep at 1 MS/s / 100 kHz offset | decodes from −7 kHz to +7 kHz; fails at +8 and +10 kHz |
| scratch script: core event `offset` vs true error | +3600 → +3575 Hz, −2500 → −2518 Hz, 0 → −17 Hz |
| scratch script: TX IQ generation | 821-byte SMS: 1.44 s on air, 1.44 M samples, 11.5 MB, 98 ms; 30 s voice: 241 MB complex64, 3.2 s |
| scratch script: peak RSS per voice length | 5 s 132 MB, 10 s 230 MB, 30 s 623 MB (1 MS/s); 30 s 348 MB (521 kS/s) |
| scratch script: fake-`adi` disconnect (`OSError` for 2 s) | `connected → reconnecting → connected`, text received after the reconnect, `reconnects = 3` |
| `python -m m17link_vgw --help`, `check-config --help` | subcommands `run, sim, check-config, token, backup, migrate` confirmed |

The scratch scripts are not in the repository.

## 14. Hardware validation checklist (operator)

Every step is performed by the operator, on their own equipment, under their licence. Steps 1–8 keep
**`tx_enabled = false`**. With that setting the gateway refuses TX in both the TX gate and the backend (L259-260),
and arming is refused (`txgate.arm`). Steps 9–11 transmit. They require the operator's explicit decision, a dummy
load on the Pluto TX port, and the operator's own callsign in `[gateway] callsign`. Save every output under a dated
folder, for example `~/pluto-validation/<date>/`.

Paths below assume an installed release:
- `APP=/opt/m17link-gateway/current`
- `CFG=/etc/m17link-gateway/vehicle-gateway.toml`
- `PY=$APP/venv/bin/python`
- `TOKEN` = an admin token from `sudo -u m17gw $PY -m m17link_vgw token create admin --role admin --config $CFG`.

Commands marked *(external)* come from libiio-utils, which `check-deps.sh` proposes to install. Their syntax was not
verified in this session.

### Step 0: Configuration only, no device opened

- **Preconditions.** Release installed. The Pluto may be unplugged.
- **Config.** Edit `$CFG`:

  ```toml
  [radio]
  backend = "pluto"
  tx_enabled = false

  [radio.pluto]
  uri = "usb:"
  sample_rate = 1000000
  lo_offset_hz = 100000
  rx_gain_mode = "manual"
  rx_gain_db = 40.0
  tx_attenuation_db = -89.75
  tx_freq_correction_hz = 0
  rx_freq_correction_hz = 0
  ```

  `frequency_hz` is the operator's channel.
- **Command.** `sudo $PY -m m17link_vgw check-config --config $CFG`
- **Expected.** JSON echo with `"backend": "pluto"` and `"tx_enabled": false`, then `OK`, and no `tx_enabled`
  warning.
- **Pass/fail.** Exit code 0 and `tx_enabled` false. Anything else is a fail.
- **Evidence.** The output, saved to `00_check_config.txt`.

### Step 1: Host inventory, read-only

- **Preconditions.** Pluto plugged into the Pi 5 (a powered hub is recommended). The gateway service is stopped:
  `sudo $APP/deployment/raspberry-pi/stop.sh`.
- **Commands.**
  - `$APP/deployment/raspberry-pi/inspect.sh`
  - `$APP/deployment/raspberry-pi/check-deps.sh`
  - `lsusb | grep -i 0456:b673`
  - `ip -br addr`
  - `ip route`
- **Expected.** `inspect.sh` lists `0456:b673` (ADALM-PLUTO, the ID the script knows). `check-deps.sh` reports
  libiio. The routes show which interface carries the default route: it must be the LTE modem, not the Pluto.
- **Pass/fail.** The Pluto is enumerated, and the default route is not via the Pluto's `192.168.2.x` interface.
- **Evidence.** All outputs, saved to `01_inventory.txt`.

### Step 2: Pluto identity and idle TX state, read-only (no gateway yet)

- **Preconditions.** Step 1 passed. The TX port has a 50 Ω dummy load fitted.
- **Commands** *(external)*.
  - `iio_info -s` (scan)
  - `iio_info -u usb: | grep -Ei "hw_model|hw_serial|fw_version|altvoltage1|powerdown|hardwaregain"`
- **Expected.** `hw_model` names Rev.C and the AD9363, and the serial and firmware are shown.
- **Pass/fail.** The device answers. Record the serial for the per-unit corrections.
- **Evidence.** Saved to `02_iio_info.txt`.

### Step 3: Install pyadi-iio and check access as the service user

- **Commands.**
  - `sudo $APP/venv/bin/pip install pyadi-iio`
  - `sudo -u m17gw $PY -c "import adi; print(adi.__version__)"`
- **Expected.** A version is printed and there is no ImportError.
- **Pass/fail.** The import works as `m17gw`. If the import fails, the gateway would show `unavailable` with
  "pyadi-iio is not installed".
- **Evidence.** Saved to `03_pyadi.txt`.

### Step 4: Decoder CPU headroom on the Pi 5 (SYNTHETIC, no device)

- **Command.**

  ```sh
  sudo -u m17gw env M17LINK_LIB=$APP/lib/libm17link.so PYTHONPATH=$APP/vendor \
    $PY -m m17link_sdr bench --seconds 20 --json
  ```

  The library and vendor paths are the ones the systemd unit uses (L20-21).
- **Expected.** All messages decoded at each rate, and `cpu_share_of_one_core_percent` recorded for 1 MS/s.
- **Pass/fail.** At 1 MS/s, below 50 % of one core, and the block p99 well below 50 ms. Otherwise use a lower
  `sample_rate`.
- **Evidence.** The JSON, saved to `04_bench.json`, plus `vcgencmd measure_temp` before and after.

### Step 5: Gateway RX-only start, idle emission check

- **Preconditions.** Steps 0–3 passed, `tx_enabled = false`, and the dummy load is still fitted. For the emission
  check, a separate receiver (the operator's RSP1B or a DM32 on the channel) is near the dummy load.
- **Commands.**
  - `sudo $APP/deployment/raspberry-pi/start.sh`
  - `$APP/deployment/raspberry-pi/status.sh`
  - `curl -s -H "Authorization: Bearer $TOKEN" http://127.0.0.1:8480/api/v1/radio | python3 -m json.tool`
- **Expected in `/api/v1/radio`.**
  - `health.state` = `connected`.
  - `identity` shows a serial and firmware.
  - `health.rx_lo` = frequency − 100000 and `health.tx_lo` = frequency.
  - `tx_check.reason` = `tx_disabled`.
  - `health.modem` counters grow over time.
  - `health.level_dbfs` is a number.
- **Expected on the external receiver.** No carrier on `frequency_hz` or the TX LO while the gateway is idle. This
  verifies that `tx_idle()` at `open()` holds even though `tx_lo` is written after the LO power-down (§10).
- **Pass/fail.** State `connected` for 10 min without `reconnecting` in the journal, and no idle carrier above the
  noise floor of the external receiver.
- **Evidence.**
  - The JSON at start and after 10 min (`05_radio_t0.json`, `05_radio_t10.json`).
  - The output of `journalctl -u m17link-vgw -n 200`.
  - A spectrum screenshot.

### Step 6: Receive a DM32 SMS, Hebrew

- **Preconditions.** Step 5 running. The operator transmits from the DM32 (stock RC1) on the channel at low power,
  at a short distance or into an attenuator.
- **Messages to send.**
  - `שלום, בדיקה 1`
  - `OK / בדיקה 2 ✔`
  - one message of about 400 Hebrew letters
- **Check.** `curl -s -H "Authorization: Bearer $TOKEN" "http://127.0.0.1:8480/api/v1/messages?direction=in&limit=10"`
- **Expected.** Each message appears once with `station_id` = the DM32's callsign and the text byte-exact. Telegram
  stays in `mock` mode.
- **Pass/fail.** 3/3 received, intact. Repeat 20 times to get a loss figure. On failure, record
  `health.modem` and try `rx_gain_db` 30/50 dB.
- **Frequency offset.** Record `health.modem.carrier_offset_hz` and `carrier_offset_frames` (added after this
  review, §16): the median carrier offset of the last 64 good frames, in Hz. It combines the DM32's error and this
  Pluto's RX LO error. It is shown only; the gateway never changes a correction by itself. Compare it with the
  external receiver if one is available.
- **Evidence.** The JSON (`06_rx.json`), the DM32 screen photo, and the RX/decode counters before and after.

### Step 7: Disconnect and recovery (RX-only)

- **Steps.** With step 5 running:
  1. Unplug the Pluto USB for 30 s, then plug it back in.
  2. Then run `sudo $APP/deployment/raspberry-pi/stop.sh` while the Pluto is unplugged, and time it.
- **Expected.**
  - The state goes `reconnecting` (with an error text), then `connected` within the backoff period after
    replugging.
  - `health.counters.reconnects` increases, and a DM32 SMS is received again afterwards.
  - The stop completes in under 20 s.
- **Pass/fail.**
  - The gateway recovers without a service restart.
  - There is no `watchdog` or `SIGKILL` in the journal.
  - Count the Telegram (mock) radio alerts during the 30 s: expected one "radio down" alert and one "connected
    again" alert per outage (changed after this review, §16), not one per attempt.
- **Evidence.** `journalctl -u m17link-vgw --since "-10 min"` saved to `07_disconnect.txt`, with the times of unplug
  and replug.

### Step 8: Optional receive variants

- **5b.** `lo_offset_hz = 50000`. Restart and repeat step 6. Compare `level_dbfs`/`above_floor_db` for the same DM32
  setting. This tests the 200 kHz analog bandwidth question (§4).
- **AGC.** `rx_gain_mode = "slow_attack"` vs `manual`. Repeat step 6.
- **Evidence.** `08_variants.txt`.

### TX steps

**Stop here unless the licence holder has decided to transmit.** Steps 9–11 need:
- `tx_enabled = true` in `$CFG` (then `check-config` prints the TX warning) and a service restart;
- an admin arming at run time;
- the dummy load (with an inline attenuator if a receiver is coupled);
- the operator's own callsign in `[gateway] callsign`.

Keep `POST /api/v1/radio/inhibit?on=true` ready as the abort. Unplugging the Pluto also stops RF.

### Step 9: TX one short SMS into the dummy load at minimum power

- **Config.** `tx_attenuation_db = -80.0`, then −70 and −60 only if the external receiver cannot see the signal.
  `max_tx_per_hour` stays at its default.
- **Commands.**

  ```sh
  curl -s -X POST -H "Authorization: Bearer $TOKEN" http://127.0.0.1:8480/api/v1/radio/arm
  curl -s -X POST -H "Authorization: Bearer $TOKEN" -H "Content-Type: application/json" \
    -d '{"station":"<TEST CALL>","text":"TEST 1"}' http://127.0.0.1:8480/api/v1/messages
  ```

  Afterwards: `curl -s -X POST -H "Authorization: Bearer $TOKEN" http://127.0.0.1:8480/api/v1/radio/disarm`.
- **Expected.**
  - One burst of about 0.3–0.4 s on the external receiver (`TEST 1` is a 1-frame packet: about 0.16 s on air, plus
    the 2 × 50 ms pads).
  - The carrier is gone after the burst, so the LO power-down works.
  - `/api/v1/radio` → `scheduler.last_result.ok = true`, evidence `iq_sent`.
- **Measurements.** The burst's carrier error in Hz. Set `tx_freq_correction_hz` to cancel it:

  ```sh
  curl -s -X POST -H "Authorization: Bearer $TOKEN" -H "Content-Type: application/json" \
    -d '{"values":{"tx_freq_correction_hz":<N>}}' http://127.0.0.1:8480/api/v1/radio/config
  ```

  Repeat. Then write the value into `$CFG` (the API value is lost at restart). Set `rx_freq_correction_hz` to the
  same value: one oscillator drives both (§5).
- **Pass/fail.**
  - Burst duration within ±50 ms of the expectation.
  - No emission between bursts.
  - The correction is recorded together with the unit serial and the temperature.
- **Evidence.** Spectrum and waterfall captures, the `/api/v1/radio` JSON, and the journal lines (`09_tx.txt`).

### Step 10: A DM32 receives the gateway's SMS (dummy load, near-field leakage only)

- **Preconditions.** Step 9 passed and the correction is set. The DM32 is near the dummy load.
- **Message.** `שלום מהשער / test 2` to the DM32's callsign.
- **Expected.** The message appears in the DM32's M17 Messages, from the gateway callsign, with the text intact. The
  KI-14 home-screen notification bug is expected.
- **Pass/fail.** 10/10 received. Record the attenuation needed.
- **Evidence.** A DM32 screen photo, and `/api/v1/messages?direction=out&limit=10` (`10_dm32_rx.json`).

### Step 11: Half-duplex and self-decode check

- **Preconditions.** Steps 9–10 passed. An RX antenna, or a coupler to the RX port, is fitted so that the gateway
  can hear its own TX leakage.
- **Steps.** Send 5 SMS and one short voice message (≤ 5 s, because of §11 memory) from the web UI. During and after
  them, have the DM32 send an SMS about 1 s after each gateway burst.
- **Expected.**
  - `health.modem.blanked_samples` grows during TX.
  - **No** inbound message from the gateway's own callsign appears in `/api/v1/messages?direction=in`.
  - The DM32's SMS sent 1 s after a burst is received. This checks AGC recovery and the missing post-TX guard (§10).
- **Pass/fail.**
  - Zero self-decodes.
  - The DM32 messages are received.
  - The service RSS (from `systemctl status m17link-vgw`) stays below `MemoryHigh` (400 MB).
- **Evidence.** The JSON, the journal, and `systemctl status` output (`11_half_duplex.txt`).

**After all TX steps,** set `tx_enabled = false` again unless the licence holder decides otherwise, then restart:
`sudo systemctl restart m17link-vgw`.

## 15. Recommended code changes (not made in this review)

1. Expose a running median of the core's per-frame `offset` (Hz) in `M17Demodulator.counters()` / `health()`, so
   each unit's RX and TX correction can be measured from DM32 traffic.
2. Validate in `PlutoCfg` that `sample_rate` is within the AD9363's supported range and that `|lo_offset_hz|` is at
   most `sample_rate/2 − 7000`. Raise `RadioError` for configuration errors so the backend goes to `error` instead
   of reconnecting forever.
3. Add a post-TX guard (blank for about 4 buffers after `tx_idle()`) on `pluto`, and drop RX frames whose `src` is
   the gateway's own callsign for a few seconds after a TX.
4. Put a timeout around `backend.transmit()` in the scheduler, and a watchdog that calls `tx_idle()`.
5. Stream TX IQ in chunks, or cap voice TX at the configured rate, so that a burst fits under `MemoryMax`.
6. Rate-limit the "Radio reconnecting" Telegram alert. Do not take `_lock` synchronously in `stop()`.
7. Detect RX overruns (a wall-clock vs sample-count check) and call `discontinuity()`. Count them.
8. Test with the fake `adi`: a disconnect, LO power-down (give `FakePluto` a `_ctrl`), blanking of RX during TX, and
   RX frequency correction.

## 16. Changes made after this review (stabilization round, HOST-tested)

| Finding | Change | Test |
|---|---|---|
| 30 s voice needs about 620 MB of IQ, over `MemoryMax=600M` (TX) | The IQ is built in one preallocated complex64 buffer in 1 M-sample chunks (`modem.fm_iq(out=...)`). New `radio.pluto.max_tx_iq_mb` (default 256): a larger burst is refused before anything keys. HOST: 30 s voice at 1 MS/s, 242 MB of IQ, peak RSS 392 MB including an approximation of pyadi's int16 copy (5 s: 97 MB, 10 s: 151 MB) | `test_pluto_transmit_one_buffer_with_attenuation` |
| No timeout on a stuck transmission (§10, rec. 4) | Scheduler TX watchdog: a call not returned after its airtime + 10 s is reported failed, TX is disarmed and blocked (`tx_stuck`, error alert) until the call returns. The watchdog does not call `tx_idle()` itself: the backend's own `finally` does that when the call ends. | `test_queue_policy.py`, `test_stabilization.py` |
| `transmit` raises on unsupported kinds (K14) | Every refusal is a failed result; nothing keys | `test_backends.py` |
| No config bounds (rec. 2) | `sample_rate` 521 000…61 440 000 S/s, `lo_offset_hz` ±1 MHz, and \|offset\| + 12.5 kHz within 80 % of sample_rate/2 (config error at load). The AD9363 frequency range check is still not done. | `check-config` |
| Carrier offset discarded (§5, rec. 1) | `health.modem.carrier_offset_hz` / `carrier_offset_frames`: running median, measurement only. SYNTHETIC: +3600 Hz read as +3554 Hz, −2500 Hz as −2529 Hz, 0 as −24 Hz | `test_carrier_offset_is_measured_not_applied` |
| No post-TX guard on `pluto`, no own-callsign filter (§10, rec. 3) | RX blanked for 0.2 s after each burst (`POST_TX_GUARD_S`); frames whose source is the gateway's own callsign are dropped on physical backends (`counters.rx_own`) | `test_backends.py` |
| Telegram alert per reconnect attempt (§9, rec. 6) | One alert when the radio goes down, one when it is back | integration tests |
| Two programs could open the same Pluto (K17) | The gateway takes the shared M17Link device lock for the Pluto URI before opening it, and waits while another program holds it | `test_devlocks.py` |

Still open (not changed): RX overrun detection (rec. 7), `stop()` taking the lock on the event loop (rec. 6),
`rx_rf_bandwidth` fixed at 200 kHz, the LO power-down path untested with a fake `_ctrl` (rec. 8), the AD9363 range
check, and pyadi-iio not installed by the installer (the runbook installs it explicitly). None of these is HARDWARE
verified; nothing here changes the checklist's rule that steps 9–11 need the operator's own decision.
