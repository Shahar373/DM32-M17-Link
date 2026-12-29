<!-- SPDX-License-Identifier: MIT -->
# The hardware gates and the owner's real equipment

S7, 2026-12-29, for candidate 4 (`83e6afc9`). Reviewed in substance by Session 8 before it was written ([GATES_RADIO_A_REVIEW](s8/GATES_RADIO_A_REVIEW.md)). **Approves nothing.**

The owner has a PC, the CH340 cable and both radios. **No multimeter, oscilloscope, logic analyser or dummy load.**

## Result

- **One thing has to be got before a radio goes on the cable: a dummy load.** Nothing replaces it.
- **No instrument is needed for radio A**, as long as TX inhibit stays on. The radio's own lamp shows a line that was held low, and that is exactly what matters.
- **The gateway in the vehicle still needs a measurement**, because there the inhibit is off.
- **`st02.py` cannot run** (S8-81): the installed firmware refuses the memory writes it is built on. A [reading version](bench-packages/README.md) is packed; its use on A needs Session 8's [verdict](s8/BENCH_PACKAGES_REVIEW.md) on the exact [bytes](bench-packages/RESULT.md), a full PASS of HW-G2, a fresh backup and the owner's own yes. Its three parts without a signal come before the first install, by the owner's decision; the whole ST-02 before daily use and CPS writes.

## What the earlier installation proves

By the owner's report both radios were written and verified with this CH340 cable, and they work ([BASELINE_AUDIT](BASELINE_AUDIT.md), OR-1 to OR-5). OWNER-REPORTED; no log is in the repository.

| It establishes, for **that** cable with **that** PC | It does not establish |
|---|---|
| driver, data lines and levels work | that the radio was never keyed: a short transmission may go unnoticed |
| the boot ROM can be entered, by the flasher's way of opening (DTR and RTS raised) | opening the port while the radio is **on** in its normal program |
| the application can be written and read back equal | USB unplugged, PC restarting, asleep, or the adapter without power |
| | another cable, adapter, PC, or the Raspberry Pi |
| | today's content of radio A, or which image hash is in it |

The FP3 kit and the updater pin the same flasher (RadioFoundry `a8941a69`), so the flasher's opening sequence has not changed. The gateway's and Studio's differ: both lines are lowered before the port opens.

## DTR and RTS: commanded is not measured

**The cable's transmit line (TXD) is the radio's PTT line.** DTR and RTS matter only if this cable wires them, and that is not known. TXD low is what keys, for example from an adapter without power.

| Software on the PC can show | It cannot show |
|---|---|
| which states our programs ask for, and in which order: `transport.py`, `serialflash.py` (SOURCE); a USB trace of the CH340's control transfers without a radio | the level at the plug |
| that pyserial applies DTR and RTS just after Windows has opened the port | what the driver does in between |
| that TXD can be held low on purpose (a "break") | that the plug is wired as thought |

So host tests alone reduce nothing. **Host test + radio as detector does:** with TX inhibit on, a line held low is refused and nothing is sent. **The sign is the lamp, red and green for 0.6 s, however short the press was.** A tone of 0.4 s comes with it if "TX denied tone" is on; that setting is left as it is, because changing it writes the channel data (S8-85). The words on the screen stand only while the line is low; watching them would pass a bad cable (S8-83). A lamp that changes red and green without end means a line low since power-on, and fails too. On a quiet line up to 30 ms is never a press and 40 ms always is; just after received data it takes 75 to 85 ms (SIMULATION; the tone by SOURCE). It needs two positive controls, by hand and by cable; without them "nothing happened" proves nothing. A shorter pulse is not seen, and does not key either.

`bench-drafts/line_check.py` does the host's half. **Never run on a port, not approved for use by the owner.** See [bench-drafts](bench-drafts/README.md).

## Each gate

**E** electrically necessary · **S** software can verify it · **M** needs a physical measurement · **X** needs more equipment · **P** the project's own precaution · **R** needed for a release, separable from a first controlled demonstration

| Gate | Class | For the owner now |
|---|---|---|
| The way back's file, in two places | S | no equipment; tool in the package |
| Demonstration on Windows | S | no equipment |
| Dummy load on whenever a radio is on the cable | **E, X** | to be got. Removing the antenna is no substitute |
| TX inhibit on and seen, before the backup | **E** as the second barrier, S | on the radio's screen. It is a stored setting, so it comes before the backup |
| HW-G2, first half: levels at the plug of the cable alone | M, X | **replaced for radio A** by the check below; useful if someone lends a meter |
| HW-G2, second half: no opening keys the radio | **E** | radio as detector, both controls, dummy load, inhibit on. For A enough |
| HW-G1, G2 for the gateway or any radio whose inhibit is off | **E, M, X** | voltmeter **and** logic analyser; or a three-wire 3.3 V adapter **and** the check, with the final adapter, PC and program |
| H1: identity, both memories read twice and equal | S, P | dummy load; time. The write of the data memory is not possible with our tools, so its backup is a record |
| H2: restarts, settings unchanged, no crash record | S | in the same session |
| ST-02, parts without a signal | P, S | `st02_read.py`, fit by Session 8's review: conditional GO for A after the cable's check, backups and an own yes. **Required before the first install by the owner's decision of 2026-12-29** |
| ST-02, parts with a signal | X, R | second transmitter or a signal on the air. **Before daily use, channel edits, CPS writes and release** |
| U-5: update to the same version | S, P | 0 sectors are written. A rehearsal of everything except the write |
| Way back by going back: `engineering` → `b880de69…` → `engineering` | **required on A**, S | right after the first install, own approval, 187 of 220 sectors each way |
| U-1 to U-7, U-9, U-11 | S, P | on A, in that session |
| U-8: power pulled while writing | – | deferred; not to be run |
| U-10 and S8-37: the updater on the Pi | R | not for A |
| H4, HW-G3 to G9: reception, transmission, PTT against the gateway | X, R | both radios on dummy loads; transmit approval |
| Field and range | R | later |
| LRD laboratory | X, R | not on the release's path |

Nothing electrical was given up. What changed is the instrument for one radio with the inhibit on, and the place of ST-02 (its two reasons to come first did not hold: the flasher's stub does not use the modem's memory, and a test that reads works after the install too). The owner keeps its parts without a signal in front all the same, which is the stricter way.

## Minimum equipment

| | For | Minimum | Without buying |
|---|---|---|---|
| 1 | Windows demonstration | the PC | – |
| 2 | CH340 cable | **dummy load**, the cable, the PC, a phone that films the lamp, with sound | cable alone in minutes at a radio club, repair shop or college laboratory: levels of TXD, DTR, RTS at the plug |
| 3 | Reading a radio | as 2 | on the radio's own screen, without a cable: nothing |
| 4 | Backups | as 2, 1 GB in two places | – |
| 5 | ST-02 | as 2, and the reading program after its review; signal parts: a second transmitter or a signal on the air | – |
| 6 | Rehearsal | as 2 | – |
| 7 | First engineering install | as 2, full battery, PC on mains without sleep | – |
| 8 | LRD measurements | two dummy loads, calibrated attenuators, a signal generator or known source, a measuring receiver; frequency reference | a university's RF laboratory; do not buy for this now |

**Dummy load:** 50 Ω, good to at least 500 MHz, rated above the radio's highest power (10 W or more is usual for a hand-held), connector to match **this** radio's antenna socket, looked at and not assumed.
**If the cable fails the check:** an FT232R-type 3.3 V adapter wired with GND, TXD and RXD only, then the same check. Three wires alone settle nothing, since TXD is the PTT line.
A Raspberry Pi as a logic analyser is not recommended: its inputs stand 3.3 V and the cable's level is unknown.
