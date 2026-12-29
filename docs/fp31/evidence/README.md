<!-- SPDX-License-Identifier: MIT -->
# Kept evidence

GitHub deletes the artifacts of a run after 30 days. The files here are the original downloads, unchanged. **Do not edit, repack or replace them**; a new source gets its own folder.

| Folder | Source | Runs |
|---|---|---|
| `08b38923` | candidate 2, `08b389239e9d8e097c8372f0bfbeaf17540edb17` | [51859747816](https://github.com/Shahar373/DM32-M17-Link/actions/runs/51859747816), two hours: `gateway`, `apps`. [51859754487](https://github.com/Shahar373/DM32-M17-Link/actions/runs/51859754487), 30 minutes: five suites |
| `66282144` | candidate 3 before Session 8's review, `66282144106323de48a1e575117f48908619d67c` | [52162511192](https://github.com/Shahar373/DM32-M17-Link/actions/runs/52162511192), 30 minutes: five suites. [52167652358](https://github.com/Shahar373/DM32-M17-Link/actions/runs/52167652358), two hours: `gateway`, `apps`, `sdr` |
| `bc210b37` | **candidate 3, `bc210b37b2465fcbeb29774a0993a89e472ce5f1`** | [52205670357](https://github.com/Shahar373/DM32-M17-Link/actions/runs/52205670357), 30 minutes: five suites. [52211576340](https://github.com/Shahar373/DM32-M17-Link/actions/runs/52211576340), two hours: `gateway`, `apps`, `sdr` |
| `83e6afc9` | **candidate 4, `83e6afc93886c21ca086c97ae0d1b973089e3027`** | [52393921865](https://github.com/Shahar373/DM32-M17-Link/actions/runs/52393921865), 30 minutes: five suites. [52402911549](https://github.com/Shahar373/DM32-M17-Link/actions/runs/52402911549), two hours: `gateway`, `apps`, `sdr` |

SIMULATION and SYNTHETIC, on GitHub runners. No firmware image, codec, radio dump or credential is in them. What they show, and the failed and interrupted runs before them: [VALIDATION](../VALIDATION.md#the-fourth-candidate-83e6afc9).

`SHA256SUMS` holds the digests that GitHub gave for the same artifacts:

```bash
cd docs/fp31/evidence/08b38923 && sha256sum -c SHA256SUMS
```
