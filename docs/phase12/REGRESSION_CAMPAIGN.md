# Offline regression campaign — Phase 12.4

Status: IMPLEMENTED, SIMULATION_VERIFIED. Everything here runs on SYNTHETIC IQ with fixed seeds. No SDR, no RF, no
Telegram. A synthetic campaign is not a field test, and Gaussian noise is not every real interference condition.

## Run it

```
python -m m17link_sdr campaign --offline --count 100            (TEST_CAMPAIGN.bat on Windows)
python -m m17link_sdr campaign --offline --impairment noise      (noise, weak, cfo, clip, gaps, bursts)
python -m m17link_sdr campaign --offline --endurance-minutes 60
    --seed N   --output DIR   (campaign.json + campaign.txt)
```

Code: `sdr/m17link_sdr/offline_campaign.py`. Tests: `tests/sdr/test_offline_campaign.py`. The old mode that analyses
recorded sessions (`campaign SESSION...`) is unchanged; with neither sessions nor `--offline` it exits 2.

## Clean set: 100 messages, acceptance 100/100

Composition: 25 English, 25 Hebrew, 20 mixed Hebrew/English, 10 numeric, 10 punctuation, 10 boundary length (1 byte
up to the 80-byte limit, Hebrew counted in UTF-8 bytes). They alternate between M17 SMS packets and M17Link VD packets,
from the fixture callsign N0CALL. Set fingerprint `8aa07e7f9c15b4d7` (seed 1).

Acceptance: every message received, byte-exact, in order, no duplicates, no unexpected message, sender correct.

| Result (seed 1) | |
|---|---|
| received / correct | 100 / 100 |
| byte-exact in order | yes |
| duplicates / unexpected | 0 / 0 |
| latency p50 / p95 / p99 | 51.5 / 52.2 / 53.0 ms |
| speed | 18.6× real time, 5.2 % of one core |
| peak RSS | 144 MB (Python + NumPy + libm17link) |
| candidates | 106 sync locks, 100 packets, 4 stream frames |

Latency is measured from the start of the IQ block that completed the message to the callback, plus the 50 ms block
the decoder waits for; it is decoder latency on this machine, not end-to-end radio-to-phone latency.

## The same 100 through the whole chain into a mock chat

The clean campaign then sends the same set through the chain the live receiver uses: `ReceiverRun` (decoder, source
allow-list, duplicate filter) and the Telegram bridge, into `MockBotApi`, the offline stand-in for Telegram
(`offline_campaign.mock_chat`; skip with `--no-mock-chat`). The check reads what reached the mock chat.

| Result | |
|---|---|
| in the mock chat / correct | 100 / 100 |
| byte-exact in order | yes |
| duplicates / unexpected / not forwarded | 0 / 0 / 0 |
| time | 4.5 s |

The source here is `SyntheticSource` (fixed signal, no seed). The command prints `OVERALL: PASS` only when both passes
pass, and exits 1 otherwise. This proves the software chain, not the RF path or the real Telegram service.

## Impairments (20 messages per level, seed 2)

Losses at a level are findings, not test failures. A wrong or invented message would be a defect; there were none.

| Impairment | Levels → correct of 20 |
|---|---|
| noise (σ) | 0.003, 0.01, 0.03, 0.06, 0.1 → 20 each |
| weak (amplitude) | 0.1, 0.03, 0.015, 0.008 → 20 each; **0.004 → 11** |
| CFO | ±1, ±3, ±6 kHz → 20 each |
| clipping at int16 | ×1, ×2.5, ×5 → 20 each |
| lost samples | 0.1 % → 20, 0.5 % → 20, **2 % → 15** |
| noise bursts | 0.5/s → 20, 2/s → 20, **5/s → 19** |

Unexpected messages: 0 at every level. The amplitude and noise numbers are relative to the synthetic signal; they are
not dBm and not a calibrated SNR.

## Endurance: 60 simulated minutes of noise

0 messages. Candidates: 237 sync locks, 23 packet frames, 79 stream frames. 16× real time. This is the measurement
behind "a failed CRC is not a lost message": noise alone makes candidates every minute, and none of them passes.

Raw outputs: `docs/phase12/results_12_4/campaign/` (each `campaign.json` holds the seed, set fingerprint, metrics and
the full result).
