"""What outer deviation does a DM32 send when asked for D? Integer modulation byte of the pinned driver (hrc7000_air.c scale_byte), over the calibration bytes a radio may hold.
Hz per step: 1820/b by the driver's own constant; 27.0 measured upstream at 434 MHz on one radio (m17.md line 326). -> results/deviation.json"""
import json, pathlib
import numpy as np
def step(b, D): return min(255, max(1, (b*D+910)//1820))
rows = []
for D in (100, 130, 150, 200, 300):
    v = np.array([step(b, D)*1820/b for b in range(55, 100)])
    rows.append(dict(asked_hz=D, lowest_hz=round(v.min(), 1), highest_hz=round(v.max(), 1), share_within_2pc=round(float(np.mean(abs(v/D-1) <= .02)), 2), share_within_5pc=round(float(np.mean(abs(v/D-1) <= .05)), 2),
        at_27hz_per_step=round(step(round(1820/25), D)*27.0, 1),
        loss_db_60ms_outer_tone=[round(float(-20*np.log10(np.sinc((x-D)*.06))), 2) for x in (v.min(), v.max())]))
    print(rows[-1])
pathlib.Path(__file__).resolve().parent.parent.joinpath("results/deviation.json").write_text(json.dumps(rows, indent=1))
