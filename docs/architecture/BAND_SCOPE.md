# Band Scope (experimental, receive only)

*Tools > M17 host link > Band scope (RX only)*, in `m17link-experimental` only (`CONFIG_M17LINK_SCOPE`). A stepped
RSSI sweep around the VFO frequency: the receiver is retuned bin by bin, waits, reads RSSI, and the screen draws a
bar per bin with peak hold. **It never transmits.** Host-verified only; **no performance claim** is made: settle time,
RSSI accuracy, sweep speed, CPU and battery cost on the HR_C7000 receiver are all unmeasured.

## 1. State machine (`firmware/apps/m17l_scope.[ch]`)

`IDLE → TUNE → SETTLE → READ (1–8 reads averaged) → next bin … → RESTORE → IDLE`. Continuous mode starts over;
single mode stops after one sweep. Up to 96 bins (the screen uses 48), steps of at least 2.5 kHz, every bin checked
against the radio's receive range before the sweep starts. **The home frequency is always restored**: at the end,
on cancel, when the radio becomes busy, and when a retune fails (the stop reason is recorded: user, busy, tune
failure, single sweep done).

## 2. When it may run

It refuses to start, and a running sweep stops and restores, when:

| Condition | Why |
|---|---|
| transmitting (or TX denied) | it must never interfere with TX; PTT cancels it |
| a signal is being received | the operator's reception comes first |
| not in the VFO | retuning a memory channel would change what the operator chose |
| scan or dual watch running | they own the receiver's frequency |
| hotspot mode | the host link owns the receiver |

The retune goes through the VFO's own receive-only request (`radio_req_vfo_set`), the path the VFO scan uses.

## 3. Screen and keys

Bars from −130 to −50 dBm, peak hold marks, a cursor with its frequency and level. **OK** runs or stops continuous
sweeps, **1** one sweep, **#** cycles the step (6.25 / 12.5 / 25 / 100 kHz), **0** clears peaks, Up/Down or the
encoder move the cursor, **hold OK** (stopped) tunes the VFO to the cursor's frequency (receive; any later PTT has
every normal check), **BACK** cancels and leaves.

## 4. Evaluation still to do (on the radio, receive only)

| Question | How |
|---|---|
| Settle time after a retune (PLL lock + RSSI filter) | signal generator at a known level, sweep the settle value; today's 60 ms is a placeholder |
| RSSI linearity and offset per band | known levels into the antenna port, compare `rssi_dbm` |
| Bin spacing vs. IF bandwidth | two close carriers |
| Peak hold under sweep | a short burst |
| Cancel latency, VFO restore | press PTT/BACK mid-sweep; check the VFO frequency afterwards |
| Scan and dual-watch interaction | try to start the scope during each (must refuse) |
| CPU and battery | the health view's stack/watchdog figures and the battery voltage over a 10-minute sweep |

None of this has been done; nothing above is a measurement.
