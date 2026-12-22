<!-- SPDX-License-Identifier: MIT -->
# FP2.1 lab kit: known issues

Evidence so far is HOST, SIMULATION, SYNTHETIC and BUILD. **FP2.1 has not run on a radio.**

## Only the hardware can settle

| Item | State |
|---|---|
| Every FP2.1 feature | Correct in simulation. [ACCEPTANCE_HE](ACCEPTANCE_HE.md) decides |
| Return to the stock firmware (R1) | Rehearsed on a simulated radio only, with the real tools. It has never been run on a radio |
| Radio B | Nothing is known about it yet. The kit accepts it only if its backup holds exactly DM32.NRF.01.049, with one calibration page at 0x0B3000. Another version or board revision is a NO-GO and needs its own analysis |
| Preferences on radio B | If the area at 0x711000 of its data flash holds another firmware's bytes, RadioFoundry does not write there and settings may not be kept (A7). `dm32-install-prep.py` prints which it is |
| Stack and heap | Static analysis only. The radio task has 12 bytes above its floor, the idle task 120 bytes free in all (A15) |
| Transmit power | Calibration arithmetic in the pinned RadioFoundry can overflow for unusual tables. Measure into a dummy load first (B3) |

## Limits of the kit

- It reads files. It cannot see a cable, a battery or a swapped radio after `CONNECTED GO`.
- The rehearsal simulates RadioFoundry's boot ROM and flash. It cuts the write at the first, middle and last sector and leaves the next one
  erased. It does not simulate a cable fault.
- No tool here writes the data flash. A channel deleted under FP2.1 does not come back with R1 or R2: use channels made for the test (A10, A11).
- It recognises three contents of a radio: its own stock backup, FP2 at `4720bd3`, and FP2.1. Anything else is a NO-GO.

## Limits of FP2.1

- Settings key `0x8D17` is a development key. A release needs one assigned by RadioFoundry.
- A setting changed less than 3 s before power-off can be lost. The inbox is lost at every power-off.
- A text sent without an ID that arrives by two routes is shown twice.
- Network services, DATA ONLY, P25, NXDN, VOX, band scope and hotspot are left out on purpose.
- TX inhibit does not cut a transmission that is already on the air.
- FP2's other known issues still apply (`docs/field-preview-2/KNOWN_ISSUES.md` in the repository).

## Licence: private, do not pass on

The image links c2fx (Codec 2 on the radio), whose table licence is unresolved. The image and the kit are for the owner's own evaluation, built on the
owner's own computer. Do not publish them, attach them to a release or give them to others. The merged image also holds the maker's codec, and a backup holds
the maker's firmware and your data: neither may leave your computers.
