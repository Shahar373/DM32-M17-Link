<!-- SPDX-License-Identifier: MIT -->
# Five objectives, not one

Review of the Phase A objective, 2026-12-24. Phase A's criteria, tables and verdicts are **unchanged**; this page says how far they reach. SIMULATION.

## Did the objective favour the most robust fixed mode? Yes, by construction

AR-1 counts seconds in which at most 10 % of the frames are lost, and counts such a second the same in every mode. All modes use the same symbols, and their loss curves do not cross: the more robust
one loses fewer frames at *every* signal level. So a more robust mode can never score lower on a second, and a policy that ever leaves the most robust mode can at best tie. Phase A said so itself
("this follows from the physics") and an oracle confirmed it: +0.1 % at most. AR-2 and AR-3 then compared controllers with a bound that nobody could pass. **That test could not have
been won by any controller, however good.** It was a fair answer to objective 1 and no answer to 2 and 3.

Phase A also weighted seconds by a machine recogniser's word score. That was closer, but the controllers had been designed for objective 1: they start in long range and are slow to leave it.

## The five

| | Objective | What decides it | Best in simulation | Evidence |
|---|---|---|---|---|
| 1 | Voice frames decoded | coding strength alone | the most robust fixed mode, always | strong, by construction |
| 2 | Words understood | frames **and** codec | depends on one unknown: long range's word score over HD's (below) | **none from people** |
| 3 | Pleasant speech | codec first | HD wherever it works at all | the owner's report on HD only |
| 4 | Both directions available | the weaker direction, half-duplex news | most robust mode per direction; switching adds only risk | simulation |
| 5 | Useful information when speech is gone | a slow frame, and *knowing* that speech failed | text and position after the peer's report | simulation |

## Objective 2 as a function of the unknown

Fixed HD, fixed long range, the best choice made with the outcome known ("bound"), and an advisor whose user follows it in 4 of 5 cases. Mean over 24 scenarios, against the better of the two fixed modes
([quality_ratio.csv](../results/quality_ratio.csv)). The curves are **hypothetical**; Codec2 1600 is taken as half as good as long range.

| Long range is worth ... of HD | better fixed mode | bound | HD-first advisor | controller B |
|---|---|---|---|---|
| 40 % | HD | +6 % | −15 % | −28 % |
| 60 % | HD | +10 % | −4 % | −11 % |
| 70 % | HD | +12 % | +1 % | −3 % |
| **80 %** | equal | **+16 %** | **+7 %** | +5 % |
| 90 % | long range | +8 % | +1 % | +2 % |
| 100 % | long range | +1 % | −5 % | −1 % |

* The two fixed modes break even near **81 %**. That number is close to the test's own 80 % line, which is chance, but it means the word test decides between them.
* Only between about 70 and 90 % is there anything for a choice to win, and then a person with advice gets as much as an automatic with the same rule.
* Even there every policy is more than 5 % worse than the best fixed mode in at least three scenarios (AR-2 still fails), because news is one or two turns old.

## What carries over

| Phase A conclusion | Carries over? |
|---|---|
| Order and size of the thresholds; recognition; robust data; no distance claimed | **yes**, objective-free |
| "A fixed robust mode is at least as good as any controller" | only for objectives 1 and 4 |
| "Do not build automatic switching" | **yes for now**: no tested controller passes under any curve tried. The reason is now late news and small gain, not that nothing could be gained |
| "Controllers cannot pay in quality either" | **too strong.** The bound is +6 to +16 % for curves of 40 to 90 %. The tested controllers do not reach it |
| "Best mode is Codec2 1600" in the usable-time table | **no**: true for objective 1 only |
| "Long range by hand is the thing to build" | open until the word test; under 60 % it is the wrong thing |

Means over scenarios weigh each scenario alike. Real use does not; how often each case occurs is unknown and changes every mean on this page.
