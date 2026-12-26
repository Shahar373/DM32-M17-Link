<!-- SPDX-License-Identifier: MIT -->
# Evidence of Session 8

HOST, SIMULATION and SYNTHETIC only. Written for the review; not part of the product and not run by CI. No device data, no recordings, no real names.

| Folder | What | Format |
|---|---|---|
| `test_d1_receipts.py`, `test_break_in.py`, `test_permission_inheritance.py` | 66 tests on whole simulated radios. They record what the candidate **does**, faults included, and pass on it | tests |
| `gateway/` | Telegram, consent, lab statistics, maps | `.txt` |
| `cps/` | digest, simulated write, staging, approval token | `.txt` |
| `serial/` | port ownership between real processes on pseudo-terminals | `.txt` |
| `updater/` | updater against a simulated radio | `.txt` |

The `.txt` files are the scripts as they were run; the ending keeps them out of pytest and lint. Remove it to run them. They hold placeholders for paths: `S8_BASE` (a scratch folder with the environment and the
pinned flasher), `S8_COPY` (a **copy** of the candidate), `S8_WORK`; `cps/h.py` reads the environment variable `S8_ROOT`.
`serial/ns.sh` needs root, and makes its own `/run` and `/tmp` so that nothing of the computer is touched. **Run nothing here with a real port connected.**

## The three tests

Needs a prepared firmware tree of the candidate, the core library and `tests/fp3/build_radio.sh` for `m17link-dedicated`:

```bash
export M17LINK_FW_TREE=<tree>/firmware/_work/pr M17LINK_LIB=<build>/core/libm17link.so M17LINK_RADIO_LIB=<out>/libradio.so
```

```bash
PYTHONPATH=<candidate>/host/sdk/python:<candidate>/hddata python -m pytest -q docs/fp31/s8/evidence -p no:cacheprovider
```
