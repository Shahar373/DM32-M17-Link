<!-- SPDX-License-Identifier: MIT -->
# m17link-updater

Verified firmware update of an already installed M17Link DM32 over its USB cable. **Simulated only; never run against
a radio.** Read [docs/fp31/s1](../docs/fp31/s1/README.md) first.

```bash
pip install ./host/sdk/python "./updater[gui]"
```

```bash
python -m m17link_updater --tool /path/to/RadioFoundry register --label B --kit-folder /path/to/kit
```

```bash
python -m m17link_updater --tool /path/to/RadioFoundry gui
```

Private data (backups, approvals, journal) lives outside the repository: `%LOCALAPPDATA%` or `~/.local/share`
(`M17LINK_UPDATER_DATA`). Tests: `M17LINK_RF_TOOL=… python -m pytest -q tests/fp31_updater`.
