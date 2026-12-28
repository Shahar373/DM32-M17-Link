<!-- SPDX-License-Identifier: MIT -->
# FP3.1 compatibility

Studied read-only: `integration/field-preview-3.1` at `8daa4ddb5f11aec2df8e5ce5aa0d7b622db7b9f8` (2026-12-27). This branch still starts from `63b7784`; nothing was merged or rebased.

## What changed since the Phase 1 baseline

45 commits. **None touches the firmware**: `git diff 63b7784 8daa4dd -- firmware` is empty, and so are `core/hddata` and `host/kiss`. The RadioFoundry pin is the same (`56417e3e`). Phase 1's figures therefore hold for FP3.1 as it is.

| Area | At `8daa4dd` | Matters here |
|---|---|---|
| CI | 29 checks, all green | the workflows changed; none is used or changed here |
| SDK | location policy, telemetry | no |
| Gateway, Home Station, Station Map | many changes | they own the port, see below |
| Release state | third host candidate, on no radio | the choice of image for a radio is open |

## Who uses the radio's serial line

| Program | Path | Rate |
|---|---|---|
| Gateway | `ExclusiveSerialTransport`, KISS plus control extension | 115200; its settings check refuses anything else |
| SDK, Studio, CPS | `m17link.transport.SerialTransport`, port lock | 115200 |
| Updater | `m17link.lease.hold_port`, then the pinned flasher | 115200 |
| **LRD capture tool** | `hold_port(port, "diagnostics", "lrd-lab")`, the contract's own owner name for such tools (`fp31.lease` v1) | 115200, higher only during a capture |

A held port is refused, never stolen. To take the radio from a running gateway, release its lease first and resume it afterwards. The laboratory image does not speak KISS or CPS: **no FP3.1 program can work with a radio that carries it**, and the image answers their requests with "refused".

## How the laboratory stays out of production

* All of it is in `research/lrd/hardware/`. A build copies it into two throwaway worktrees (`firmware-lab/build_lab.sh`).
* One switch, `CONFIG_M17LINK_LRD_LAB`, off by default. No production profile, script, workflow or package names it.
* The switch refuses to build without `RX_ONLY`, `NO_TX_PATH` and `HOST_TX_IDLE`, or with any service on that answers, reports, scans or stores by itself.
* A test checks that the overlay removes no FP3.1 line and that every added statement is behind the switch.

**Proof, BUILD.** Four FP3.1 profiles built before and after the laboratory's files were put in the tree, same fixed time: the images are the same bytes.

| Profile | Flash | RAM | sha256 |
|---|---:|---:|---|
| `m17link-fp3-full` | 764,152 | 177,280 | `9c4397b0…cadd2` |
| `m17link-dedicated` | 689,036 | 170,736 | `4282d4ed…fddb0` |
| `m17link-engineering` | 714,072 | 172,232 | `69181044…e3394d` |
| `m17link-hd-ref` | 552,276 | 164,504 | `7fc67831…a4a56` |

FP3.1's integration session (S7) rebuilt an earlier state (`06f0e5a`) from a fresh checkout with the same results and recommends this image as the laboratory way (`docs/fp31/lrd/LAB_PROFILE.md` on the integration branch, `b39083d`). The firmware sources there still equal `8daa4dd`. The build is to be pinned to the FP3.1 release once there is one.

Remaining risk to FP3.1: none from the code. If the owner puts the image on a radio, that radio is out of FP3.1's own tests until FP3.1 is put back.
