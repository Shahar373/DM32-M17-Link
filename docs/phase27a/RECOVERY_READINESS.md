# Recovery readiness (SOURCE REVIEW; HARDWARE NOT VERIFIED)

| # | Item | State | Evidence |
|---|---|---|---|
| R-1 | Boot ROM answers ~48 ms after power-on regardless of the application | documented | DM32-Trunking F-BOOT-1 (RECOVERY.md) |
| R-2 | Bootloader never written | enforced by the stub tool range | F-BOOT-3 |
| R-3 | Data flash and calibration never written | true for RC1 (no new storage) | SOURCE REVIEW |
| R-4 | Two identical backups (1 MiB program, 16 MiB data) + cal_page.bin + SHA256SUMS.txt | recorded | dm32_identity.json; **to be re-verified by the owner** (B1–B3) |
| R-5 | Stock file DM32_NRF_049_20251017.bin, 873,964 B, SHA-256 aff6b4dc…52dd | recorded | to be re-checked (C1) |
| R-6 | Route R1 (restore from the radio's own backup, read-back compare) | rehearsed on the emulator only, **never run on this radio** (F-REC-1) | RECOVERY.md |
| R-7 | Route R3 (vendor bootloader) | fallback only; erases the codec slot, no read-back | RECOVERY.md |
| R-8 | Interrupted write | resumes with the same command (emulator only, F-INST-4) | RECOVERY.md |
| R-9 | Package contains no flashing tool | true (`make_package.py` asserts it) | HOST |

**Readiness verdict:** ready on paper, with two open risks the owner must accept or close before installing: the
installed firmware is unknown (A2) and R1 has never been run on this radio. Hebrew summary: package/RECOVERY_HE.md.
