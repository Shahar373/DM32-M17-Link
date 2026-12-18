<!-- SPDX-License-Identifier: MIT -->
# Feature readiness matrix

Labels: IMPLEMENTED, SIMULATION_VERIFIED, HOST_VERIFIED, PI_VERIFIED, HARDWARE_VERIFIED, BLOCKED. A feature carries every
label it has earned; a missing label means "not done", and HARDWARE_VERIFIED is **absent from every row** of this branch.

| Feature | Labels | What is missing / blocker |
|---|---|---|
| Streaming Codec 2 3200/1600 <-> M17 payloads | IMPLEMENTED, HOST_VERIFIED | none for host; real-time on a Pi unmeasured |
| Bounded playout buffer (dup/late/reorder/loss/wrap) | IMPLEMENTED, HOST_VERIFIED | firmware has its own jitter handling (upstream); this is the Gateway-side/host model |
| Telegram -> radio conversion (`to_radio`) incl. limits, clipping, silence | IMPLEMENTED, HOST_VERIFIED | wiring into Gateway (Session 2); Telegram real traffic forbidden here |
| Radio -> Telegram conversion (`to_telegram`) | IMPLEMENTED, HOST_VERIFIED | same |
| Voice over synthetic IQ (paths C, D) | SIMULATION_VERIFIED | real DM32 voice IQ recording (BLOCKED on operator) |
| Golden vectors bit-exact over IQ (path E) | SIMULATION_VERIFIED | none |
| Radio fixed-point decoder on gateway frames (path F) | HOST_VERIFIED | decoder runs on PC, not on the radio |
| **DM32 voice reception by the Gateway** | BLOCKED | physical test (HW checklist H1) |
| **Gateway voice playback on the DM32** | BLOCKED | physical test (H2); the DM32 playing M17 3200 is upstream-reported, not verified here |
| Telegram real voice conversion | BLOCKED | needs the owner's own bot; forbidden for automated sessions |
| Bounded C application layer (APL subset + DATA ONLY framing) | IMPLEMENTED, HOST_VERIFIED | not in any firmware image; C-SKY size/stack unmeasured; BLOCKED for hardware on a firmware integration |
| DATA ONLY throughput | SIMULATION_VERIFIED | hardware goodput not measured |
| Router, envelope, operator screen model, reliability contract | IMPLEMENTED, HOST_VERIFIED | UI simulator screen (firmware session), Session 1 policy |
| Standalone DATA ONLY on the DM32 | BLOCKED | needs firmware integration (not done) and hardware test |
| Pi validation package | IMPLEMENTED, HOST_VERIFIED | **PI_VERIFIED after the operator runs it** (`docs/data-only-voice/PI_INSTALL_HE.md`) |
| No stored voice on the handheld | IMPLEMENTED (decision recorded, nothing added to firmware) | - |
| End-to-end chains (Telegram OGG -> IQ -> decoded; simulated PTT -> OGG) | IMPLEMENTED, SIMULATION_VERIFIED | Gateway `VoiceService` not exercised (PR #23 open) |
| Impairment matrix (CFO, SRO, fading, burst loss, interruption, turnaround) | SIMULATION_VERIFIED | 200 us / 0.7 multipath fails (KNOWN_ISSUES 14); no real-air data |
| DATA ONLY / VD text vs the reliable-messaging contract of PR #40 (single owner, <= 3 copies, exactly-once display, late ack, deferrals) | SIMULATION_VERIFIED | PR #40 is host-tested firmware, off by default; nothing on air |
| C layer cost on C-SKY ck803s (compiled object) | HOST_VERIFIED (build) | linked-image flash / `m17_stack` margin: BLOCKED (firmware session) |
| Real Gateway adapter + synthetic IQ (3200) | SIMULATION_VERIFIED | 1600 defect G-1, dedup defect G-2 (Gateway tree) |
| Multipath limitation diagnosed | SIMULATION_VERIFIED | equaliser not built (SDR) |
| Dedicated CI (`datavoice-ci.yml`, 132 tests, skip guard, Debian 13 ARM64 job) | IMPLEMENTED | verify the first run on the PR |

See `INTEGRATION_READINESS.md` for RC2-core / RC2-next / Gateway / Pi.
