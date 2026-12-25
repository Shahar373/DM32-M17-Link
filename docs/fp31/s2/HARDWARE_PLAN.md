<!-- SPDX-License-Identifier: MIT -->
# S2 hardware acceptance plan

Adds to [HARDWARE_ACCEPTANCE.md](../HARDWARE_ACCEPTANCE.md). Nothing below was run. No step here transmits.

| ID | Step | Needs | Pass |
|---|---|---|---|
| S2-W1 | Clean Windows 10/11 without Python: install, start offline, Hebrew RTL, save and load a file, uninstall | a Windows computer | works; data folder kept |
| S2-W2 | Close the window; start twice; restart after a forced kill | same | one instance; no orphan process; lock released |
| S2-R1 | Device page with the cable in: ports are listed, never opened | radio, dummy load, TX inhibit on | radio never keys |
| S2-R2 | Compare a manual copy of radio A's and B's channel lists with what Studio holds | owner | differences explained |
| S2-R2a | Compare the limits with the radio's own screens: name of 16 bytes, 80 channels in a zone, power level names | radio | as `limits.py` says, or the file is corrected |
| S2-R3 | Read the configuration from the radio | CPS-H1 to H3 (S3), a serial transport under the lease, radio idle and TX disarmed; the reader itself exists ([CODEPLUG_READ](CODEPLUG_READ.md)) | read equals the radio's menus |
| S2-R4 | Write one channel name; read back; power cycle; read again | **read and write protocol, verified identity, ST-02 passed**, radio B first | equal; active channel and calibration unchanged |
| S2-R5 | Interrupt a write (cable pulled) | S2-R4 | reported `unknown` or `failed`, never `done`; recovery from the backup |
| S2-G1 | Web CPS on the Pi: admin edits, viewer cannot; serial lease hand-over | requests 002, 003, S4 lease API | refused without a lease |
