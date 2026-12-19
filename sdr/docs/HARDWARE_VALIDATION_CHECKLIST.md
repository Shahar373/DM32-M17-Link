# Consolidated SDR hardware validation checklist / רשימת אימות חומרה מאוחדת

**Status: everything below is NOT VERIFIED / PENDING.** The Pluto's USB connector is damaged; no item here is to be
attempted until it is repaired and the operator approves a supervised session. Baseline configuration stays **RX 1.0 MS/s,
TX 1.2 MS/s**; the coherent receiver stays experimental (not an option in production). Evidence labels: HARDWARE only
after a physical run with the stated logs; never from simulation. Matrix rows: [HARDWARE_VALIDATION_MATRIX.md](HARDWARE_VALIDATION_MATRIX.md).

| # | Check (English) | בדיקה (עברית) | Procedure / tool | Pass criterion | Status |
|---|---|---|---|---|---|
| 0 | Repair USB; Pluto enumerates, `iio_info` and pyadi-iio 0.0.17 open it | תיקון USB; ה-Pluto מזוהה | operator | stable enumeration over 10 reconnects | PENDING |
| 1 | Baseline RX 1.0 / TX 1.2 re-confirmed (capability layers) | אימות בסיס RX 1.0 / TX 1.2 | `m17link_sdr` capability report, [RATE_1_0_VS_1_2.md](RATE_1_0_VS_1_2.md) | rates accepted; no ValueError (min 521 kS/s) | PENDING |
| 2 | Noise-floor estimator A/B: wide vs passband, AGC vs manual 40 dB | השוואת אומדן רצפת רעש | `floor_validate` modes wide_agc/passband_agc/passband_manual/local_manual/local_agc, [FLOOR_VALIDATE_HE.md](../pi/FLOOR_VALIDATE_HE.md) | idle share ≥ 95 % on an empty channel in passband mode; busy transitions logged; CSV/JSON kept | PENDING |
| 3 | Occupied-channel detection (a real DM32/other signal 6–10 dB over noise) | זיהוי ערוץ תפוס | floor_validate with a known DM32 TX by a second operator, supervised | ≥ 6/6 bursts flagged busy; UNKNOWN never reads as IDLE | PENDING |
| 4 | Time `sample_rate` writes; TX at 1.0 MS/s; RX at 1.2 MS/s | מדידת זמני החלפת קצב; TX ב-1.0; RX ב-1.2 | lab script with `time.perf_counter` around each write (no RF for the RX-only part) | numbers recorded; decision on a single rate only if both directions pass | PENDING |
| 5 | TX switching time split (1669 ms − 1100 ms sleeps − ~202 ms airtime) | פירוק זמן ה-TX | instrumented lab script (supervised, dummy load or attenuator) | each phase measured separately | PENDING |
| 6 | DM32 IQ recordings N0, P1, P2, V1–V4, T1, L1, F1 | הקלטות IQ של ה-DM32 | [DM32_IQ_RECORDING_REQUIREMENTS.md](DM32_IQ_RECORDING_REQUIREMENTS.md) incl. the real voice call V3/V4 (IR-S4-4) | acceptance rules there; hashes only in git | PENDING |
| 7 | Pi offline benchmark on ARM64 with those recordings | מדד אופליין על ה-Pi | `sdr/pi/offline_bench.py`, [OFFLINE_BENCH_HE.md](../pi/OFFLINE_BENCH_HE.md) | baseline and modem agree; labels FILE_REPLAY_PI | PENDING |
| 8 | Pi 1-hour live RX run (SDR-PL-10) with RSS/lag logging | ריצת RX של שעה על ה-Pi | [PI5_STAGE_A.md](PI5_STAGE_A.md) procedure | no RSS growth, lag ≤ the earlier 0.363 s bound, 0 gaps | PENDING |
| 9 | Continuous half-duplex with the **production Gateway** (LBT, acks, retries, duplicates) | חצי-דופלקס רציף עם ה-Gateway האמיתי | Gateway session's scenario, supervised, attenuated | delivery acks; bounded retries; no TX on UNKNOWN; long-run stability (the earlier lab bridge demo is not this) | PENDING |
| 10 | Real voice call through SDR → Gateway voice engine | שיחת קול אמיתית דרך ה-SDR | V3/V4 recording replayed through `voice.VoiceAssembler`, then live | ≥ 95 % trusted frames, 0 wrong trusted frames | PENDING |
| 11 | PR #39 IR-S4-5 (data-only-voice Pi validation) | אימות Pi ל-PR #39 | data-only-voice session's checklist | per that PR | PENDING (owner) |
| 12 | Coherent receiver real-signal model fit | התאמת מקלט קוהרנטי לאות אמיתי | `characterize` on V1/P1 recordings (analysis only) | decides only whether research continues; it stays non-default | PENDING |

Hard rules for every row: no transmission without operator supervision and an attenuator/dummy load; no change to
radio settings; permanent calibration is never written automatically; TX correction (+3600 Hz seen once) is a
measurement, not a default.
