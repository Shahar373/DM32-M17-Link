<!-- SPDX-License-Identifier: MIT -->
# LRD: owners, compatibility, gates, risks, tasks

S7, 2026-12-28. The research sessions are always written **LRD-S1, LRD-S2, LRD-S3**; S1 to S8 are FP3.1's.

## Owners

| Part of a future LRD | Writes | Consulted |
|---|---|---|
| Hardware study, laboratory image, its host tool: `research/lrd/hardware/` | **LRD-S1** | S3 |
| Waveform, codes, reference receiver, text model: `research/lrd/signal-lab/` | **LRD-S2** | LRD-S1 |
| Independent review of both: `research/lrd/independent-review/` | **LRD-S3** | nobody writes there but it |
| Port of the receiver and burst into the firmware, session in the RF arbiter, memory, timing, host interface | **S3** | LRD-S1, LRD-S2 as reference |
| Refusing or accepting images by capability, laboratory image kept out | **S1** | S3 |
| Settings, capability display, diagnostics in Studio | **S2** | S3 |
| Bearer in the gateway's message service, receipts, Telegram, serial | **S4** | S3 |
| When to change the mode: study only | **S5** | LRD-S2 |
| Positions over LRD, link metrics, privacy switches | **S6** (stopped today; a new session or S7 takes it over in writing) | S4 |
| Contracts, gates, merges, this folder | **S7** | all |
| Review of the product's implementation | **S8** | separate from LRD-S3 |

**Conflicts found**

| | Handling |
|---|---|
| OC-1 `research/lrd/**` fell to S7 by the last rule, so the check called LRD-S1's own files foreign | corrected: three rules in [ownership.json](../ownership.json), one writer per folder |
| OC-2 LRD-S1 has a firmware patch (`hooks.patch`) on files that S3 owns | accepted **only** as a laboratory overlay inside its own folder. Anything that shall enter `firmware/` is S3's commit |
| OC-3 S5 and LRD-S2 both touch "which mode when" | LRD-S2 says at which level a mode works; S5 studies the switching. Neither writes production code |
| OC-4 LRD-S3 and S8 are both "independent review" | LRD-S3 judges the science and the measurement plan, S8 the product. Neither takes corrections into its own hands |
| OC-5 S6's session is stopped, with four commits never pushed | no LRD task starts there before the owner decides |

## Compatibility (planned behaviour, nothing implemented)

| Firmware | Gateway / Studio of today | with LRD later |
|---|---|---|
| FP3, FP3.1 | as now | LRD shown as "not available on this radio"; M17, HD and texts as now |
| Dedicated with LRD, switched off | as now; the new bit is ignored | available, off |
| Dedicated with LRD, switched on | works; an LRD message that comes in must still be readable as an ordinary received text | full |
| `fp3-full` | as now | never offered: no room |
| Laboratory image | silent device | silent device, refused by the updater |
| LRD radio to a radio without LRD | the other hears nothing. The sender must see "not confirmed" and may choose M17 | the same |

## Stages and gates

| Stage | Content | Depends on LRD |
|---|---|---|
| **FP3.1** | as planned | **no** |
| **FP3.1 LAB** | receive-only recordings with the isolated image | – |
| **FP3.2 research** | one waveform as an experimental modem behind a switch; sharing of memory; host tests; two radios on a cable | – |
| **FP3.2 or later** | optional product function | – |

A stage starts only when the gates before it have passed. Numbers are S7's proposal, to be confirmed **before** the measurement they judge.

| Gate | Passed when |
|---|---|
| **G0 review**, before LAB | LRD-S3 reproduces the main curves of both studies within 1 dB with code of its own, and has no open objection of high rank. One waveform or a rule for choosing it is named |
| **G1 permission** | the laboratory image by hash, one radio, receive only, approved by the owner; HW-G2, backup and way back done |
| **G2 the deciding recording** (HARDWARE) | a held carrier at about 25 dB-Hz through cable and attenuator, 60 s, on **each** radio: the line of 30 ms and longer within 2 dB of the model; discriminator limit costs below 1 dB; scale known to 5 %. More than 3 dB behind: LRD-M ends; LRD-L or nothing |
| **G3 feasibility**, before a prototype merges | flash and RAM under the 85 % line with every part counted; stack floors kept; pool exclusion proven; finder and M17 modem together under 30 % in the busiest half, **measured on a radio**; M17, HD voice and data tests equal with the finder on; with the switch off, byte-identical images |
| **G4 exchange** (cable, dummy load; a separate approval to transmit) | 50 messages at each of 5 levels: 90 % confirmed in 30 s within 3 dB of the simulation; **no** false confirmation; a repeat shown once; inhibit ends a burst within one block; the operator can end a burst within a stated time, measured; after every way out the normal receiver is back, 200 of 200, also after a restart in the middle |
| **G5 product** | HD voice regression: no lost call and the same frame loss as without LRD, side by side; existing data the same; in 24 h on noise and on foreign traffic no false message; mode recognised in 99 % of the bursts above its threshold, none shown wrongly; old programs with new firmware and the reverse; the four location switches hold; two builds byte-identical; S8's review; owner's decision |
| **G6 range claims** | field comparison with M17 at the same place and minute. Until then "15 to 25 dB" is always followed by "simulated" |

## Risks

| ID | Risk | Rank | Handling |
|---|---|---|---|
| LR-R1 | The receiver removes a held tone, or the discriminator saturates: LRD-M does not exist | H | G2 before any firmware work |
| LR-R2 | 25 s without PTT, and deaf | H | key and pauses; G4; LRD off by default, per channel |
| LR-R3 | RAM: the parts nobody counted | H | pool sharing; full count in G3; the line stays |
| LR-R4 | Processor time never measured | H | G3 on a radio |
| LR-R5 | The finder or an altered register disturbs M17 or HD | H | no register change while only listening; side-by-side regression |
| LR-R6 | The laboratory image is taken for a product, or the way back fails | H | the image names itself; G1 |
| LR-R7 | Two studies, two waveforms: a port of the wrong one | M | G0 |
| LR-R8 | One try in 30 s: "not confirmed" will be common at the edge | M | say it plainly in the interface; `DELIVERY_UNKNOWN` |
| LR-R9 | Unseen collisions; 25 s of a busy channel | M | own channel; no beacons at first |
| LR-R10 | Two radios with different text models or pair numbers | M | version in the format; refuse; number set by hand on both |
| LR-R11 | Heat and battery over a 25 s burst at present power | M | HARDWARE only; no higher power |
| LR-R12 | Licence of the text model (Tatoeba, CC BY 2.0) and rules for the band | M | attribution; owner checks before G4 |
| LR-R13 | Simulated gain quoted as range | M | G6 |
| LR-R14 | LRD draws people from FP3.1's open points | M | no FP3.1 task below has a date before the release |

## Tasks

**Now, for the research sessions.** LRD-S1: LR-3 and LR-4 of [LAB_PROFILE](LAB_PROFILE.md); LR-1 and LR-2 are closed. LRD-S2: cost of pauses in the burst; the same code with K = 7; add what is not counted to the RAM table. LRD-S3: G0, and folder `research/lrd/independent-review/`.

**After the FP3.1 release, for its sessions.** None is a release task.

| Session | Task | Done when |
|---|---|---|
| S1 | Refuse a laboratory image with a clear message | a test with a manifest of such an image |
| S2 | Unknown link mode and unknown capability bit in Studio | shown as unknown, nothing offered |
| S3 | a) Paper design of an ended-by-key burst and one way out with read-back. b) Test that HD DATA and a second user can never both hold the pool. c) Low-water marks of heap and stacks in engineering | reviewed by S7; tests in `tests/fp31_firmware` |
| S4 | Unknown link mode; a received text from an unknown bearer; a silent device on the port | tests in the simulator |
| S5 | A rule with few changes for M17 → LRD-M → LRD-L, with the negative result as the baseline | simulation, in its folder |
| S6 | List of fields a position over LRD would carry, against the four switches | waits for OC-5 |
| S7 | Candidate text of the optional contract extension, after G2 | one revision, additive |

## Left for FP3.2

The modem, the waveform's choice, the contract extension, the pool sharing, automatic mode choice, beacons, gateway and Telegram over LRD, any screen. **Nothing of it appears in FP3.1, not even as a disabled control.**

## Blockers

1. The deciding property is unmeasured (G2), and the way to it needs FP3.1's own hardware blockers settled.
2. Independent review not finished (G0). 3. Two waveforms. 4. No way yet to end a 25 s burst with PTT.
