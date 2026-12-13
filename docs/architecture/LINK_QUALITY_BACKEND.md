# Link quality backend (radio side)

Owner: Session 2 (firmware). Consumer: Session 3 (radio UI), the debug link and the Windows kit. Code:
`firmware/apps/m17l_lq.[ch]` (pure C, host-tested), instance and taps in `firmware/rf_tree/m17link_apps/m17l_rf_glue.c`
and `firmware/rf_tree/core/m17link/m17link_rf.c`. Built with `CONFIG_M17LINK_APPS` (daily, experimental, c1a,
msg-long); not in RX-only images (no apps). Status: implemented, host-tested, built; **no hardware data yet**.

## 1. What it measures, and what it does not

Only values this radio's M17 receiver produces. No score, no "bars" formula, **no distance** (never from RSSI), no SNR,
no BER claim.

| Field | Source | Meaning | Unavailable |
|---|---|---|---|
| `src`, `M17L_LQ_F_SRC` | the LSF (CRC checked by the receiver) or the LSF rebuilt from six LICH chunks | who transmitted | flag clear: frames before any LSF |
| `M17L_LQ_F_LATE` | order of events | the source came after frames were counted (late entry) | |
| `rssi_min/max`, `m17l_lq_rssi_avg` | the radio view's `rssi_dbm`, sampled with each frame | dBm as the radio reports it | `M17L_LQ_RSSI_NONE` (the view says 0) |
| `frames` | stream frames reaching the decoder | | |
| `frames_bad` | `m17_stream_decode` < 0 | payload Viterbi failure | |
| `lich_bad` | LICH Golay failure (or the receiver's `lich_bad`) | | |
| `fn_missing` | frame-number steps of 2..255 between decoded frames | frames never received or never synced | a larger jump is a resync, not counted |
| `bits_corrected` | `fec_conv_decode`: coded bits (non-zero soft value) whose sign disagrees with the re-encoded decoded path | channel bit errors the FEC fixed | |
| `m17l_lq_cbr_ppm` | `bits_corrected / (272 × decoded frames)` | **corrected-bit ratio**, an estimate of the raw channel error rate that holds only while the decodes are right | `UINT32_MAX`: no decoded frame |
| `packets`, `M17L_LQ_F_PACKET` | M17 packets that passed their CRC | | packet CRC failures have no trustworthy source: counted only by the receiver's own `pkt_stats`, not per station |

Counters never wrap. When a transmission reaches 65,535 frames (44 min) or 65,535 RSSI samples, every counter of
that transmission is halved together (frames, frames_bad, lich_bad, fn_missing, bits_corrected, RSSI sum and
count), and `M17L_LQ_F_SCALED` is set (Phase 9.7). The ratios stay consistent to within 0.02 % across a halving and
keep following the link: older frames weigh less at each halving. Before Phase 9.7 the counters froze at 65,535, so a
link that got worse after 44 minutes still showed its first 44 minutes. After a halving the counts are weights, not
frames received: the debug link reports `lq.scaled=1`, and the radio's Link quality screen still prints the counts
(its percentages are right; marking the counts as scaled on that screen is open, see KNOWN_ISSUES). Totals across
transmissions (`transmissions`, `unattributed`, `packets`) saturate at UINT32_MAX and per-station counts at 65,535.

## 2. Attribution and transitions

- An LSF with a new source while a transmission is open ends it (not EOS) and opens the new one.
- Frames without an LSF open a transmission with the source unknown; a later LICH LSF names it and sets `F_LATE`.
- The end-of-stream frame (`fn` bit 15, decoded) ends it with `F_EOS`; a loss of signal (`m17link_tap_end`) ends it
  without; a silence of more than 1 s (`M17L_LQ_GAP_MS`) ends it at the next event.
- A transmission that ends with no source is counted in `unattributed` and given to no station.
- `m17l_lq_active`: open and its last frame at most 500 ms old (readers compute it; they never write).

## 3. Memory

| | Size (C-SKY) |
|---|---:|
| one transmission summary `m17l_lq_tx_t` | 40 B |
| one station `m17l_lq_station_t` | 56 B |
| collector, 8 stations (`M17L_LQ_STATIONS`, override at build) | 476 B (`lq` symbol) |
| daily image cost | +480 B RAM, +2,240 B flash |
| stacks | receiver (`dmr`) task 708 B free, same as RX-only without the collector; UI 428 B free, unchanged |

The cache keeps the 8 most recently heard stations; the one heard longest ago makes room.

## 4. Concurrency

One writer: the M17 receiver's task (the soft modem's `dmr` task, through the taps). Readers: any task. The writer
bumps a sequence count around each change (odd while writing); readers copy and retry when it changed (at most 16
tries; a reader then gets `false`, never a torn copy). One core, so a compiler barrier is enough. No lock, no
interrupt masking, nothing blocks the receiver.

## 5. API for Session 3 (no DSP internals)

```c
#include "m17l_rf_apps.h"            // CONFIG_M17LINK_APPS
const m17l_lq_t *q = m17l_rf_lq();  // NULL until something was heard since power-on
m17l_lq_tx_t cur;      m17l_lq_current(q, &cur);         // the transmission now, or the last one
m17l_lq_station_t s;   m17l_lq_heard(q, 0, &s);          // most recently heard first; i = 1, 2, ...
                       m17l_lq_station(q, src, &s);      // by address; s.last is the live one while it is open
m17l_lq_active(&cur, now_ms); m17l_lq_rssi_avg(&cur); m17l_lq_cbr_ppm(&cur);
m17l_lq_covers(&s.last, msg->at_ms);  // a message received at at_ms came in that transmission
```

Per station: `heard_ms` (last heard), `transmissions`, `packets`, `rssi_avg` and `cbr_avg_ppm` (averages over its
transmissions, weight 1/4, or NONE/0xFFFF), `last` (its last transmission). Message reception quality: the UI looks
up the message's peer and shows `last` only when `m17l_lq_covers` is true; otherwise "unavailable".

Suggested wording (the UI decides): "RSSI −93 dBm", "Frames lost 2 of 250", "FEC corrected 1.1 %", "Late entry",
"Unavailable". Not "signal quality 4/5".

## 6. Debug link / kit

`m17l_rf_health` adds: `lq.src`, `lq.active`, `lq.late`, `lq.scaled`, `lq.frames`, `lq.frames_bad`, `lq.lich_bad`,
`lq.fn_missing`, `lq.bits_corrected`, `lq.corrected_ppm`, `lq.rssi_avg_dbm`, `lq.unattributed` ("-" when
unavailable).

## 7. Tests (`test_lq` in `tests/unit/test_m17l_apps.c`)

Normal transmission with EOS; live station view while open; late entry; a new source without an end; recently-heard
order; unattributed frames; missing frame numbers, a resync jump, the 0x7FFF→1 wrap; failed decodes; the 1 s gap;
packets with and without a stream; cache eviction; saturation with consistent ratios; EOS after saturation; a reader
during a write gets no torn copy. Hardware validation (real RSSI, real fades, late entry on air) is pending.
