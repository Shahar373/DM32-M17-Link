<!-- SPDX-License-Identifier: MIT -->
# The approval commit and the ST-02 program

2026-12-23. HOST, SIMULATION, SYNTHETIC and reading of source only. Nothing was connected to a radio.

## `6e6478c`: APPROVED (consistent)

- Changes against `401daee`: `candidate.json` (state, the three owner entries, one note) and `docs/field-preview-3/README.md`. No firmware, Gateway or kit code.
- `release_pins.py`: nothing missing, no disagreement; kit content hash unchanged (`6f5e2dda...`).
- `owner_build.sh` at this commit: `APPROVED`, image `b880de69...62be`, kit without `UNVERIFIED`, simulation every step as expected. The built kit's
  `approved()` is true (the simulation does not exercise it). Kit SHA-256 of this build: `64f8adcf...d3bd` (a packing differs between runs).
- The owner's words were relayed by the integration session. This review did not hear them and cannot confirm them.
- **"Radio B only" is a written rule only:** the kit will prepare and install on Radio A too.
- The licence entry is about IMBE. The image also links c2fx, whose Codec 2 table licence is unresolved (private use only, never redistribute).
- CI: `fp3-kit` success; `ci` still running at the time of writing.

## `f7185cf`: `tools/fp3-kit/st02/st02.py`: safe to run on Radio B as written in its README

| Question | Result |
|---|---|
| What it writes | RAM only: `0x18003E38-0x18004F90` and `0x18007B50-0x18007EF0`. One call site (`Ram.fill`), constant addresses, no option changes them |
| Are those ranges free | Yes **in image `b880de69`**: between the codec's table window and `__modem_bss_start`, and from `__modem_bss_end` to the crash words (linker map) |
| Flash, data flash, settings | No write. `mem write` is a plain store. Choosing an HD mode in its steps is not kept over a restart |
| PTT, transmission | Sends no key, PTT or transmit command: version, memory read and write, program flash read, chip info, one normal restart, one status view |
| Restart | Mode 0 (normal), needs the chip's token, refused while transmitting |
| The debug tool | The unmodified RadioFoundry file, checked by SHA-256 |
| Tests | 10 of 10 pass with RadioFoundry present (9 skip without it) |

Before running: dummy load on, TX inhibit on (the program does not check it; opening a serial port may move the control lines next to PTT). Use
exactly the Radio B merged file of `5ea1b0d`. **Switch the radio off and on afterwards**: the pattern survives a restart.

**P3, recommended:** the program accepts any `-MERGED-RADIO-` file that the radio runs, but its two ranges are right only for this image. Refuse
unless the file's application is `b880de69...`.

**What it can reach today:** `idle`, `hd_selftest`, `soft_reset`, and FM and DMR from signals already on the air. The M17 and HD reception parts need a
transmitter nobody has approved (Radio A runs FP2 and has no HD), so the verdict stays `PARTIAL`. By the two-radio plan that means **no setting and no
CPS write on Radio B yet**. The plan's HD parts and the HD transmit stage wait for each other: the owner has to decide which parts are enough, or
approve a source for them.

## `1d71e79`: the P3 is closed

`st02.py` (SHA-256 `fd7b9eda...08aa`) refuses a merged file whose first 764,152 bytes are not `b880de69...`, asks for TX inhibit on and says to switch
the radio off and on afterwards. 12 of 12 tests; kit revision unchanged. Use this version, not `f7185cf`.
