## Summary

<!-- What changes and why, in two or three sentences. -->

## Target branch

- [ ] `develop` (normal work; `feature/`, `fix/`, `refactor/`, `docs/`, `claude/*`)
- [ ] `main` (only from `release/` or `hotfix/`)

## Components touched

- [ ] core / KISS / SDK
- [ ] firmware (profile: ___)
- [ ] gateway
- [ ] SDR receiver
- [ ] Station Map
- [ ] Home Station
- [ ] Studio / CPS / OnAir plugin
- [ ] CI / tools / docs only

## Evidence

<!-- Commands you ran and their result. Mark every result with what it is: HOST, SIMULATION, SYNTHETIC, HARDWARE.
     Never present a simulated or synthetic result as a hardware result. -->

| Check | Command | Result |
|---|---|---|
| | | |

## Safety checklist

- [ ] No new transmit path, and no transmit path without the operator's explicit authorization
- [ ] No safety check removed or weakened (TX guard, RX-only profiles, airband/broadcast-FM TX block, consent)
- [ ] No credentials, tokens, keys, private captures or personal data in the diff
- [ ] No change to the RadioFoundry pin (`firmware/upstream.lock`) unless that is the purpose of this PR
- [ ] Location data: sharing still off after reboot; no export without confirmation
- [ ] Firmware: stack gate passes (`tools/fwmatrix/stack_gate.py`); memory change explained

## Hardware validation

- [ ] Not needed
- [ ] Needed: listed in `docs/release/HARDWARE_VALIDATION_MATRIX.md` as NOT VERIFIED
