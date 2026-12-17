# SDR modem: known issues and limits

| # | Issue | Impact | Status / next step |
|---|---|---|---|
| S1 | No hardware has run the modem layer (no Pluto, DM32 or Raspberry Pi in this session) | every number is SYNTHETIC or HOST | SDR-PL-01…15 |
| S2 | Below about CNR 6 dB (12.5 kHz) both receivers fail most packets. The modem gains about 0.5–1 dB at the 50–80 % points (6 kHz channel filter), not more | weak-signal range | the remaining loss is in the FM discriminator (non-coherent). A coherent 4FSK demodulator in the core would be the next step (integration proposal P2) |
| S3 | Flat Rayleigh fading (CNR 15 dB) loses 23–43 % of packets at 1–50 Hz Doppler (modem 23–35 %, baseline 25–43 %) | mobile reception | the core re-acquires timing per sync burst; there is no frame interleaving across M17 frames. Mostly inherent to a 40 ms frame without diversity |
| S4 | Multipath with a 200 µs echo at −3 dB: 0 % for both | a hilltop or urban echo of that size | needs an equaliser; outside the scope of this branch. 100 µs is 86–90 % |
| S5 | Dropouts inside the payload (gain → 0, CNR 20, n=50, modem): 1 ms 0.96, 2 ms 0.90, 5 ms 0.72, 10 ms 0.04, 20 ms 0.00 decoded (baseline 0.96 / 0.90 / 0.70 / 0.10 / 0.00) | USB/buffer gaps | M17 packet frames have no erasure recovery across frames. The HAL counts gaps so the cause is visible |
| S6 | AFC range ±8 kHz, limited by `rate/2 − \|offset\| − 7 kHz` | above that, the channel must be calibrated | calibration profile per device (SDR-PL-05) |
| S7 | The AFC estimates once per burst (16 ms). A carrier that drifts by kHz during one burst is not followed | thermal drift during a long voice transmission | the core's per-burst sync fit follows small residuals; not measured on hardware |
| S8 | Channel-activity thresholds (3 dB / 1.5 dB over the floor, 0.25 s to OTHER_ACTIVITY) are not tuned on air | false busy or false idle on a real channel | SDR-PL-07. The safety default is that unknown or stale means busy |
| S9 | Activity energy uses the AFC search window (±14 kHz), so a strong adjacent channel can read as OTHER_ACTIVITY (busy) | conservative: a false busy, never a false idle | a channel-only measurement can be added after SDR-PL-07 |
| S10 | `rssi_dbm` is always `None`. `level_dbfs` is relative to the sample stream's full scale, not to the antenna | no absolute power | needs a calibrated source and attenuators (SDR-PL-08) |
| S11 | `snr_db` is an estimate (spectral floor outside the channel, median over the burst). Accuracy: see RECEIVER_DSP.md (SYNTHETIC) | display and diagnostics only | — |
| S12 | libcodec2's decoder is not deterministic across instances (shared random generator), so voice is judged by bit-exactness, not PCM equality | test design | `pcm_direct_twice_snr_db` reported |
| S13 | Encrypted streams and BERT frames are not handled | — | not planned |
| S14 | pyadi-iio has no overflow counter; `read()` ignores its timeout; a reconnect blocks inside `read()` | diagnostics; RX thread latency during reconnects | HAL documents and counts; physical latency unmeasured (SDR-PL-03) |
| S15 | Pluto RX→TX→RX switching latency is unknown | half-duplex timing | SDR-PL-14 |
| S16 | Benchmarks are HOST x86_64 (4-core Xeon VM) only; ARM64 CI is defined but its results are not Raspberry Pi results | Pi capacity | SDR-PL-10 |
| S17 | Peak RSS of an endurance process is 300–400 MB (current RSS 130–340 MB). It is not yet attributed between the generator, numpy buffers and the receiver | Pi with 1 GB RAM | measure on the Pi (SDR-PL-10). Current RSS does not grow over 1 h |
| S18 | Real-time pacing in the endurance run is deadline-based. `max_lag_behind_live_s` includes the generator's time to build a segment (up to about 0.15 s), so it is an upper bound on receiver lag | interpretation | — |
| S19 | The independent reference encoder (`m17ref`) was written from the same reading of the specification as this session's review of the core | a shared misreading is possible | the existing SP5WWP cross-check in `ci.yml` is independent |
| S20 | A two-frame packet cut 6–15 ms before the end of its last frame is usually rebuilt exactly by the FEC (both receivers). The endurance generator first labelled such cuts as damage, so the real-time hour flagged 1 transmission (exact payload, valid CRC) | test design, not receiver behaviour | generator margin raised to 20 ms; PERFORMANCE.md §3.1 |
