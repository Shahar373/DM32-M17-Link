# Request 004 (to S7)

1. `docs/fp31/UPDATE_ARCHITECTURE.md`: the state order is `LEASED → WAIT_POWER → IDENTIFIED → BACKED_UP → WRITING`
   (S1 implements this), so that identification and writing are one power-on and a swapped radio cannot be written.
2. `.gitignore`: ignore `*.bin` and updater data folders outside test fixtures.
3. `AGENTS.md` / `docs/INDEX.md`: add `updater/` and `python -m pytest -q tests/fp31_updater`.
4. Release packaging: decide whether the Pi release should carry `updater/` (today `gateway/deployment/updater/install.sh`
   runs from a repository checkout).

The state order is accepted (contracts revision 2). Items 2–4 are S7's, at the merge (UPDATER_REVIEW).
