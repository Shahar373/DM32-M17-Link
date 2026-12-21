<!-- SPDX-License-Identifier: MIT -->
# Field Preview 2: known issues

Evidence so far is HOST, SIMULATION, SYNTHETIC and BUILD. **Nothing in FP2 has run on a radio.**

## Must be settled on the bench

| Item | State |
|---|---|
| F-13: radio stays "receiving" after keying over a call | Fixed in simulation. Acceptance C6 decides |
| TX inhibit | Every path is refused in simulation. No emission has been measured (A9, B1, C7) |
| TX inhibit after a restart | It is a stored radio setting. Persistence is not verified on hardware (A10) |
| KI-14: Hebrew banner on the home screen | Correct in the simulator. Needs a photo of the real screen (C1) |
| F-05: packet reception | No loss on a clean synthetic channel. The real receive chain is not verified (C3) |
| Stack and heap | Static analysis only. The idle task has the least room, 120 bytes (A13) |
| Rollback R1 | Rehearsed on a simulated radio only, never run on this radio |
| Install front end `dm32-stubtool.py` | It belongs to DM32-Trunking and is not in this kit or repository. The rehearsal uses RadioFoundry's own write path at `56417e3e`, not the front end and not the `a8941a69` revision used for the install |

## Limits of this version

- **Not supported by design:** DATA ONLY (APL) reception, network services (PPP, HTTP, Web Control, SNMP, TFTP, mDNS, DMR IP gateway),
  P25, NXDN, VOX, band scope, hotspot. The radio does not receive or acknowledge DATA ONLY texts from Studio or the Gateway tools.
- **F-17:** replying from a banner replaces an unfinished draft. The recipient shown is always the real one.
- **F-18:** a new text asks for a receipt, but receipts are not sent until you turn them on. Two radios on defaults show "Unconfirmed".
- **F-11:** message ids start at a random 16-bit number after power-up, so a repeat of a recent id is unlikely but possible.
- **F-06:** a text marked "Unknown" may have gone out. It is not sent again automatically.
- **G-5d:** a text sent without a wire id that arrives by both voice+data and packet can appear twice.
- The inbox and all sharing settings are lost at power-off.
- RSSI in reports is an uncalibrated estimate, shown with `~`.
- Calibration arithmetic in the pinned RadioFoundry can overflow for unusual PA tables (F-CAL-1). Check transmit power on a
  dummy load before using an antenna.
- TX inhibit does not cut a transmission that is already on the air.

## Licence

The image links c2fx (on-radio Codec 2), whose table licence is unresolved. `M17Link-FP2.bin` and the kit are for the owner's own
evaluation: do not publish or pass them on. The merged image also holds the vendor's codec and must never leave your PC.
