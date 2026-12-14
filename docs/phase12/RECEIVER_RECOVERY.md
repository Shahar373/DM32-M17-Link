# Receiver recovery — Phase 12.4

Status: IMPLEMENTED, SIMULATION_VERIFIED (`tests/sdr/test_receiver_recovery.py`, 18 test cases: 15 scenarios plus one
noise scenario at 3 seeds). SYNTHETIC IQ, fixed seeds. Each scenario runs once; a failure is a finding and is never
retried until it passes.

The rule for every scenario (`ok()` in the test): the clean message sent after the disturbance decodes byte for
byte exactly once, and no text other than the two test texts ever comes out, so the disturbance itself produces
nothing wrong or invented. Whether the message *before* a disturbance survives is not required: a disturbance may
legitimately cost it.

| # | Disturbance | Also checked |
|---|---|---|
| 1 | discontinuity inside a packet (half a packet, then a gap) | the half packet is not reported |
| 2 | retune, same sample rate | the decoder is rebuilt (`decoder_rebuilds ≥ 1`) |
| 3 | retune to another sample rate (250 k → 1 M) | |
| 4 | empty IQ blocks | |
| 5 | tiny blocks (a few samples each) | |
| 6 | long silence, then a message | |
| 7 | noise burst inside a packet | |
| 8 | ADC saturation, then a message | |
| 9 | NaN and Inf samples | 101 non-finite samples zeroed and counted; the level stays finite |
| 10 | large DC offset | |
| 11 | frequency jump between transmissions | |
| 12 | a cut transmission followed at once by a full one | |
| 13 | back-to-back transmissions without a gap | |
| 14 | flush in the middle, then continue | |
| 15 | many discontinuities in a row | 100 discontinuities counted |
| 16 | noise between messages (seeds 11, 12, 13) | noise never makes a message |

Found and fixed while writing these: NaN/Inf samples went straight into the filters. `Decoder.feed` now zeroes them
and counts `nonfinite_samples`.

Not covered here: USB disconnects, SDRconnect restarts and driver errors on real hardware. A dropped connection to
the stand-in SDRconnect is covered by earlier tests (`tests/sdr/test_sdr_devices.py`
`test_lost_connection_is_retried_and_reception_resumes`, `tests/sdr/test_sdr_receiver.py`
`test_server_side_drop_and_retune_are_detected`), but no physical device was unplugged.
