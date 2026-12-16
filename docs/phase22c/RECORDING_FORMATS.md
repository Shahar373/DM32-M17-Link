<!-- SPDX-License-Identifier: MIT -->
# Phase 22C: recording formats

| Mode | Menu | Stored as | Bytes per second | 8 KB pool | 16 KB | 64 KB | Playback |
|---|---|---|---|---|---|---|---|
| Original, 16-bit PCM | Original recording (when it fits) | the encoder's input, bit-exact | 16,000 | not offered (less than 1 s) | 1.0 s | 4.1 s | as recorded |
| Original, A-law | Original recording | ITU-T G.711 A-law of the encoder's input | 8,000 | 1.0 s | 2.0 s | 8.2 s | decoded A-law (error at most about 3 % of the sample) |
| Codec 2 3200 | Codec 2 3200 | 8-byte frames per 20 ms, encoded live | 400 | 10.0 s (cap) | 10.0 s | 10.0 s | 3200 decoder |
| Codec 2 1600 | Codec 2 1600 | 8-byte frames per 40 ms, encoded live | 200 | 10.0 s (cap) | 10.0 s | 10.0 s | 1600 decoder, optional start-up click fix |

The table is ARITHMETIC (`adiag.capacity_ms`, checked against the C by the tests). Codec takes stop at 10 s by
design (`MAX_MS`), not because the pool is full.

"Original" is the signal the encoder would receive: after the 120 Hz high-pass filter and the production limiter at
the production gain. It is not the raw ADC. The meter shows the raw peak as well ("Raw peak").

The screen always names the format: "Mode: Original (A-law, 8 bit)", "Mode: Codec 2 1600". If the pool cannot hold
1 s of a mode, the menu row shows 0.0 s and selecting it gives "Not enough memory for this mode."

Levels are in dBFS (0 dBFS = full scale of a 16-bit sample). They are not sound pressure: the screens and the docs
never give SPL.
