# Hardware compatibility assessment (SOURCE REVIEW; HARDWARE NOT VERIFIED)

| Item | Source | Assessment |
|---|---|---|
| Radio | DM-32UV, original firmware DM32.NRF.01.049, RF revision A (`docs/hardware/dm32_identity.json`) | Recorded history, not re-verified in 27A |
| Installed firmware now | `installed_firmware_confirmed: false` | **Unknown**: must be read (read-only) before any install |
| Program flash | JEDEC `C8 40 14`; image at 0x0300C000..0x030E8000 (901,120 B), RC1 uses 697,356 B | fits with 203,764 B free |
| Bootloader 0x0000–0xBFFF | never written (stub tool allows 0xC000..0x100000 only) | unchanged by RC1 |
| Codec slot 0x030E8000..0x03100000 | not linked; merged at install from the owner's NRF 049 file | unchanged by RC1 |
| Data flash (codeplug, calibration page 0x0B3000) | never written by RC1 or the diagnostics | no new persistent storage in RC1 |
| RAM | 0x10000..0x43A00 (211,456 B), RC1 uses 175,888 B | fits; 27,376 B over the 8 KiB reserve |
| Clock | 24 MHz crystal → 168 MHz (`docs/spec/hardware-dm32.md`) | unchanged |
| Cable | CH340, last seen as COM4 | the port must be identified again; COM4 is not assumed |
| Audio path | the Audio Test uses the existing microphone and speaker paths through the M17 voice codec route | no new hardware access |

**Compatibility verdict:** compatible by construction with the recorded DM-32UV/NRF 049 hardware, for the same memory
map and drivers as the Lean image that was built and analysed. Not verified on the radio.
