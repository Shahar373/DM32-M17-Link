# Request 007 (to S2): an `update` command in the shared launcher

**File:** `tools/apps/m17link_apps.py`.
**Change:** a subcommand `update` that runs `python -m m17link_updater gui` with `updater` and `host/sdk/python`
installed (`pip install -e "updater[gui]"`), `M17LINK_RF_TOOL` pointing at RadioFoundry `a8941a69`. S1 then adds
`windows/FP31_UPDATE.bat` in the same form as the other launchers.
**Why:** every `windows/*.bat` must go through that script (`test_windows_launchers_are_crlf_and_call_real_commands`);
S1's own launcher did not and broke `ci`, so it was removed.
**Until then:** `py -3 -m m17link_updater gui`.
