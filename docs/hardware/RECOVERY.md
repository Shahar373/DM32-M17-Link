# Recovery (this DM-32UV)

How to get the radio back if an M17Link install goes wrong. Every write here is **[APPROVAL]** (operator only, in the
session log). The routes are DM32-Trunking's; M17Link adds no write tool of its own. Sources:
DM32-Trunking `research/16`, `17`, `23`, `hardware/install-kit/` at `1d2c4734`
([knowledge transfer](DM32_TRUNKING_KNOWLEDGE_TRANSFER.md), F-INST-*, F-REC-*).

## What protects the radio whatever happens

- The **boot ROM** runs before any application. It answers the stub loader for about 48 ms after power-on, whatever
  is in the application area, so a broken M17Link image cannot lock the radio out (F-BOOT-1).
- The **bootloader** (0x0000–0xBFFF) is never written: the stub tool only allows 0xC000..0x100000 (F-BOOT-3).
- The **data flash** (codeplug, factory calibration at 0x0B3000) is never written by any of these routes (F-REC-2).
- The **backups** in `C:\dm32\backup` hold the whole program flash as it was on stock firmware.

## Decide first

| Situation | Route |
|---|---|
| 2.4 stopped with exit 2 ("STOPPED BEFORE WRITING") | Nothing was written. Read the reason. Nothing to recover |
| 2.4 stopped with exit 3 ("WRITE INTERRUPTED") | Radio off. Run the **same** install command again: it resumes (sectors already right are skipped). Shown on the emulator only (F-INST-4) |
| Installed, but HW3 shows `flash`, `cal` or `rf` different, or a reset loop | R1: back to stock |
| Installed and boots, but you want the previous state | R1 |
| Boot ROM does not answer twice in a row | Stop. Change cable (FTDI FT232R). Then retry |

## R1 — back to stock NRF-049 (route A, from your own backup)

This writes the backup's own application area (0xC000..0x100000) back: exactly the stock firmware with its codec, as
read from this radio. DM32-Trunking prepared and rehearsed it on the emulated radio; **it has never been run on this
radio** (F-REC-1).

Use DM32-Trunking's kit. It writes `C:\dm32\fw\app_from_dump.bin` (the backup's 0xC000..0x100000, made by its
`dm32-install-prep.py` during the first install and recorded in `PREP.txt`) and refuses a file whose SHA-256 differs.
If that file is missing, re-make it with the kit's offline check `Test-Dm32InstallReady.ps1` (no radio) first:

```bash
powershell -ExecutionPolicy Bypass -File C:\dm32\DM32-Trunking\hardware\install-kit\Restore-Dm32Stock.ps1 -Port COM4
```

What it runs underneath (for the log; do not type it separately):
`dm32-stubtool.py --upstream C:\dm32\RadioFoundry COM4 --board dm32 --slow-cable --baud off --write-app C:\dm32\fw\app_from_dump.bin`.

Then radio off with the knob, and compare the whole program flash with the backup (read only):

```bash
powershell -ExecutionPolicy Bypass -File C:\dm32\DM32-Trunking\hardware\install-kit\Test-Dm32Progmem.ps1 -Port COM4 -Against backup
```

Acceptance: identical. The radio starts the Baofeng firmware.

## R2 — back to a known RadioFoundry RX-only image

If you prefer the last DM32-Trunking image (FM and DMR RX known to work on this radio with it): use that project's
kit for that image (`Install-Dm32LabImage.ps1`, then `Install-Dm32CodecImage.ps1`, or `Restore-Dm32RxOnly.ps1`) and
its manifests. Their scripts check the image by the SHA-256 in their own manifests.

## R3 — fallback: the vendor update mode (route B)

Only if route A cannot work at all (for example, no cable reaches the boot ROM in time). The Baofeng bootloader
(PTT + SK1 at power-on) takes the stock file `DM32_NRF_049_20251017.bin`. It **erases the whole application area,
including the codec slot**, and does not read back. DM32-Trunking `research/16` describes it; their
`Restore-Dm32Stock.ps1 -Fallback` builds the command.

## Never

- `--boot reset`, `--force`, `--attach`, `--write-q128`, or any data-flash write.
- The generic `DM32.01.01.049.bin` (wrong file for this radio; SHA-256 starts `03107b6f`).
- `dm32_migrate.py flash` (assumes the generic file and the bootloader route).
- Repeated power cycles in the middle of a failing write: one clean retry of the same command, then stop.
