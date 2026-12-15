# Messenger simulator (Phase 19A)

**SIMULATION only.** This tool runs the radio's own messaging screens (`core/m17link/m17link_ui.c` with overlay 0900)
in RadioFoundry's host simulator (uiSim) and drives them with scripted key presses. The messages are synthetic. It opens
no serial port, connects to no radio and transmits nothing. A "send" is the messenger's send through the
simulator's fake radio, and `expect:m17a_sends` counts it.

| Command | What it does |
|---|---|
| `python3 messenger_sim.py list` | Lists the demo scenarios: empty, one, five, twenty, full, long-he, long-en, mixed, failed, pending, uncertain, delivered, favorite, no-time, unknown-contact and quick-replies. |
| `python3 messenger_sim.py demo five --lang he` | Runs one scenario and writes `firmware/_work/messenger-demo/five-he.png`. |
| `python3 messenger_sim.py flows` | Runs the 44 assertion flows (83 runs: all in English, 39 also in Hebrew). Each flow checks that no packet was sent and that the layout check found nothing. `tests/messenger-ui` runs this. |
| `python3 messenger_sim.py gallery` | Writes the 24 screens (before and after, EN and HE, plus two themes) to `docs/development/ui-previews/phase19a/`, together with `results.json`, `index.html` and `gallery.pdf`. |

On Windows, `RUN_MESSENGER_DEMO.bat` runs the same commands through WSL. Without WSL it opens the gallery that is
already in the repository.

## Preparing the tree (once)

The simulator is built from a RadioFoundry tree that already has the overlays applied:

```sh
firmware/scripts/fetch_radiofoundry.sh
firmware/scripts/fetch_toolchain.sh
firmware/scripts/build_profiles.sh m17link-lean     # applies firmware/overlays/*.patch (0900 included) to firmware/_work/pr
```

`--tree` or `M17LINK_FW_TREE` selects another tree. A git worktree of RadioFoundry needs
`RFOUNDRY_THIRD_PARTY=<a full checkout>/third_party` to build the firmware. The simulator does not need it.

## How it is built

- The simulator gets the m17link-lean profile's switches, the same ones `tools/memory/menu_audit.sh` uses.
- M17 contacts are on (`M17L_CONTACTS=1`), so the synthetic contact "Paddy" (MM9PDY) has a name.
- "Before" builds use `M17L_MSG_V2=0`, which is the Phase 16.2 messenger. "After" builds use `M17L_MSG_V2=1`.

The concept images (A and C) are drawn with PIL and marked NOT IMPLEMENTED. They are not the radio's UI.
