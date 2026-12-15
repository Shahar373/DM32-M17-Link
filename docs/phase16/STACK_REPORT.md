# Phase 16C: stack report

Source: RadioFoundry's static stack checker (`make stack-check`) on the Phase 16 build of every gated profile
(HEAD `75e34ac`, firmware sources unchanged since `616306c`). "Free" is what remains of each task's stack after the
deepest call chain, the port's 68 B overhead and a **128 B safety margin**. It is a static worst case, not a
measurement on the radio. Method and the Phase 15A table: [docs/memory/STACK_REPORT.md](../memory/STACK_REPORT.md).

## 1. Free bytes per task

| Task | Stack | integration | lean | lean-net | daily | experimental | msg-long | daily-rx-only | daily-rx-only-novoice |
|---|---|---|---|---|---|---|---|---|---|
| start | 2,560 | 640 | 696 | 696 | 640 | 640 | 640 | 640 | 728 |
| host | 3,008 | 904 | 1228 | 904 | 904 | 904 | 904 | 1016 | 1016 |
| input | 1,024 | 396 | 396 | 396 | 396 | 396 | 396 | 396 | 396 |
| radio | 3,104 | 680 | 736 | 736 | 680 | 680 | 680 | 680 | 732 |
| ui | 2,064 | 416 | 416 | 416 | 416 | 404 | 412 | 428 | 428 |
| audio | 6,144 | 1620 | 1620 | 1620 | 1620 | 1620 | 1620 | 1620 | 1620 |
| dmr | 2,048 | 708 | 708 | 708 | 708 | 708 | 708 | 708 | 716 |
| dmrrf | 1,024 | 76 | 116 | 116 | 76 | 76 | 76 | 456 | 456 |
| gps | 1,536 | 988 | 988 | 988 | 988 | 988 | 988 | 988 | 988 |
| prvTimerTask | 1,024 | 532 | 532 | 532 | 532 | 532 | 532 | 532 | 532 |
| prvIdleTask | 576 | 120 | 120 | 120 | 120 | 120 | 120 | 120 | 120 |
| start-up | 2,048 | 1544 | 1544 | 1544 | 1544 | 1544 | 1544 | 1544 | 1544 |
| irq | 2,048 | 1496 | 1496 | 1496 | 1496 | 1496 | 1496 | 1496 | 1496 |

`m17link-lean-net` with one TCP connection (the Phase 16 profile): identical except `host` 912
([data](data/memory/lean-net-tcp1-stack.txt)). Every task fits in every profile.

## 2. The UI task: 416 B against the 384 B gate

- The Phase 11.11 CI gate requires at least 384 B free in the `ui` task of the Hebrew profiles. Phase 16 measures
  416 B in integration, lean, lean-net and daily. Phase 15A measured 392 B for integration on its own branch; the
  24 B difference comes from the merged Session 1 code and was not traced to a single function. The Phase 16
  location fix formats into a static buffer, so it adds no UI stack. Experimental
  is the tightest at 404 B, then msg-long at 412 B.
- 416 B is a **static** worst case. It covers the deepest chain the checker can see. It cannot see every
  function-pointer path. The only physical reading so far is one heap value (6,776 B free), not a task high-water
  mark.
- **Decision: no stack size was changed.** Enlarging the UI stack would cost heap with no evidence that it is
  needed. Shrinking it is not supported by evidence either. Neither the check nor its margin was weakened.

## 3. dmrrf: 76 B in integration

The least headroom anywhere. The deepest chain is the upstream crash path
(`vApplicationStackOverflowHook > crash_rtos > soft_capture > crash_commit`). The crash report is a required
feature, and the code is upstream's. In lean and lean-net the chain is one frame shallower (116 B) because DMR
privacy is off. Not changed; listed for hardware high-water measurement.

## 4. New regression gate (evidence-based thresholds)

`tools/fwmatrix/stack_gate.py` with `firmware/stack_floors.json`, generated from this measurement:

- floor = measured free − 32 B per task and profile (32 B of slack for compiler noise; a larger regression fails);
- the `ui` floor never drops below 384 B (the existing gate) where the measurement is at least 384 B;
- CI runs it for daily, integration, experimental, lean and lean-net after "every task fits".

Selected floors: integration / daily / experimental ui 384, dmrrf 44; lean / lean-net ui 384, dmrrf 84;
daily-rx-only(-novoice) ui 396, dmrrf 424. A floor may only be lowered in a PR that explains the new chain.

## 5. Hardware plan (NOT VERIFIED)

Read `view --section tasks` (high-water marks) on lean and integration over two power cycles, while stressing:
Hebrew editor with a long message, the Stations screen with a position, a DMR emergency, and a crash-report
dump. A stack changes only if the high-water mark plus 128 B stays below the new size in every run.
