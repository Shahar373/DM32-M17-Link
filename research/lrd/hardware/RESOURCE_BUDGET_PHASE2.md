<!-- SPDX-License-Identifier: MIT -->
# Resources of the laboratory image

BUILD figures: DM-32UV, FP3.1 at `8daa4dd`, the project's tool chain. Phase 1's budget for a modem inside the product ([RESOURCE_BUDGET](RESOURCE_BUDGET.md)) still holds, the firmware is the same.

| | Flash | of 901,120 | Static RAM | of 211,456 |
|---|---:|---:|---:|---:|
| `m17link-fp3-full` | 764,152 | 84.8 % | 177,280 | 83.8 % |
| `m17link-dedicated` | 689,036 | 76.5 % | 170,736 | 80.7 % |
| `m17link-hd-ref` (FP3.1's own receive-only build) | 552,276 | 61.3 % | 164,504 | 77.8 % |
| **laboratory** | **306,356** | **34.0 %** | **123,400** | **58.4 %** |
| left under the 85 % gate | 459,596 | | 56,337 | |

RAM includes the 32 KB RTOS heap. The ring comes on top and costs nothing of it: 83,456 bytes in the window the DMR voice codec would use (outside the 211,456).

**What the capture itself adds:** 2.6 KB of code, about 120 bytes of variables and 83,316 bytes of ring in use. The rest of the difference to the production images is what the profile leaves out.

| Task | Stack | Free, static analysis |
|---|---:|---:|
| host link (the whole capture command) | 3008 | 1492 |
| radio | 3104 | 1500 |
| DMR / air interface | 2048 | 720 |
| interrupts | 2048 | 1496 |
| least of all: idle | 576 | 120 |

**Time, ESTIMATE.** The interrupt copies 256 samples every 32 ms, as FP3.1's receiver does, but once into the long ring instead of the short one: well under 1 % of the processor. The CRC and UART work for 16.7 kB/s should take 1 to 3 %. The FP3.1 soft modem does not run. Not measured on a radio.

**Host.** Reading, checking and writing 20 s of samples takes about 0.1 s.
