<!-- SPDX-License-Identifier: MIT -->
# ST-02 on Radio B

`st02.py` runs step 1.5 of the [two-radio plan](https://github.com/shahar373/DM32-M17-Link/blob/6e6478cea31e070acafa01847e20aed1f1400095/docs/fp3/TWO_RADIO_PLAN.md#step-15-is-the-modem-sram-left-alone). It is not part of the
installation kit, and the kit's pins do not cover it. It has run only against a made-up radio (SIMULATION).

It writes a pattern into two ranges of the radio's RAM that the firmware does not use, restarts the radio once, and compares. It writes no
flash and no setting, and it asks for no transmission. Change no setting and no channel while it runs.

## What can be done when

| Part | Needs | Counts |
|---|---|---|
| `idle`, `hd_selftest`, `soft_reset` | Radio B only | yes |
| `hd_live_listen`, `hd_data_listen` | Radio B only; no signal, so no reception | no |
| `fm_rx`, `dmr_rx` | a signal already on the air | yes |
| `m17_3200_rx`, `m17_1600_rx` | an M17 transmitter; transmitting with Radio A needs its own approval | yes |
| `hd_live_rx`, `hd_data_rx` | a second HD transmitter. FP2 on Radio A has no HD; the RSP1B only receives | yes |
| `after_tx` (step h) | the transmit stage's approval | later |

Until every counting part has passed, the verdict is `PARTIAL`, and the plan's rule stands: no setting and no CPS write. Whether to allow
them earlier is the owner's decision; the program does not make it.

## Run

Before: dummy load on, and check that TX inhibit is ON. After every session, also a stopped one: switch the radio off and on.
The program refuses any application other than `b880de69...` (source `5ea1b0d`): its two ranges are right only for that image.

```powershell
py -3.12 st02.py --port COM4 --merged C:\dm32-b\fp3\M17Link-FP3-TRX-5ea1b0d-MERGED-RADIO-B.bin
py -3.12 st02.py --port COM4 --merged C:\dm32-b\fp3\M17Link-FP3-TRX-5ea1b0d-MERGED-RADIO-B.bin --parts fm_rx,dmr_rx
py -3.12 st02.py --report
```

Each part takes ten minutes. It first reads the whole program flash and compares it with `--merged`; if they differ it stops before writing
anything. Reports go to `C:\dm32-b\fp3\st02`.
