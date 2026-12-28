<!-- SPDX-License-Identifier: MIT -->
# Long Range Data (LRD): readiness of the FP3.1 architecture

S7, 2026-12-28. **An assessment, not a feature.** No code, contract, profile or gate of FP3.1 changes, and FP3.1 waits for nothing here.
Read for it, not merged: LRD-S1 `dd8d7de1` (phase 1) and `f97dbd56` (phase 2, the laboratory image and its package; before it `4bd7113a`), LRD-S2 `493fc9fb`. LRD-S3 `d581fd5f` (`claude/exciting-tesla-qj1unt`).

**LRD-S3's decision, 2026-12-28:** modem in a product: no go. Into FP3.1: no go. The gain is real in simulation and rests on one unmeasured property of the receiver chip; measure that first, receive only, with the owner's consent. LRD-L should become an equal candidate.
Evidence labels: BUILD (images built by S7), SOURCE (read in the pinned firmware tree), SIMULATION, ESTIMATED. **HARDWARE: none.**

| Page | |
|---|---|
| this page | architecture, arbitration, contracts |
| [RESOURCES](RESOURCES.md) | flash, RAM, stacks today, and what may be shared |
| [LAB_PROFILE](LAB_PROFILE.md) | the receive-only laboratory image |
| [PLAN](PLAN.md) | owners, compatibility, gates, risks, follow-up tasks |

## Verdict

1. **LRD can live beside FP3.1** as an optional capability of `m17link-dedicated`. `m17link-fp3-full` has no room.
2. **The proposed 8.7 KB of RAM is credible only with sharing.** Alone it leaves 309 B below the project's line, before any acknowledgement state. With the HD DATA pool lent to it, it fits;
   the price is that a radio listens for LRD **or** receives HD DATA, never both.
3. **Nothing has to change in FP3.1 now.** The first real change is new: a long transmission that the operator can end (below).
4. **The gains (15 to 25 dB) are simulated.** One property of the radio decides whether they exist at all, and nobody has measured it: does a tone held 20 ms or more survive the receiver?

## The two research results, and where they disagree

| | LRD-S1 (hardware) | LRD-S2 (signal laboratory) |
|---|---|---|
| Common ground | 8 kHz frequency samples, no IQ; adding them up gives the phase back, within about 1 dB of IQ | the same, from a second simulator |
| First mode | 4-FSK, 80 symbols/s, deviation step 300 Hz | 4-FSK, 33 symbols/s (30 ms), step 100 Hz; LRD-L (±2 kHz chips) as the fallback |
| Code | the K = 7 decoder that the firmware has | K = 9, tail-biting: its own 4 KB of work memory |
| What decides | held tone, automatic frequency correction | the same, and that the discriminator never saturates (a limit at ±100 kHz costs 6 dB) |
| RAM | detector 3.9 to 6.6 KB, receiver 2 to 5 KB more (ESTIMATED) | 8,684 B, parts taking turns |

**One waveform has to be chosen before any firmware work**, after LRD-S3's review and the first recording. S7 does not choose it.

Limits to repeat wherever the gain is quoted: LRD-M never passes 77 % at 36 Hz Doppler (90 km/h) in simulation; the exchange takes 29.8 of the 30 s, so there is one try; both sides must know the pair's number beforehand.

## Architecture

```
 text / position ─▶ message service (id, receipts, history: the ones of today)
                         │ picks a bearer: M17 packet · HD DATA · LRD
                         ▼
               RF arbiter = radio_sm (the one owner of the RF chip today)
                ├─ voice, M17, HD: unchanged
                └─ LRD session ── codec (text model, CRC, FEC) ── burst source / soft values
                                                                       │
             modem (dmr task) ── 256 samples / 32 ms ─┬─ soft modem M17/HD (unchanged)
                                                      └─ LRD finder
```

- **LRD is one more bearer**, not a second messenger. Message id, history, receipts and the inhibit stay where they are.
- **`radio_sm` stays the only arbiter.** An LRD session asks it, as an M17 packet does. No other module may key, retune or change a filter.
- **The finder reads the samples that the M17 modem reads.** It changes no register while it only listens. If LRD-M needs the frequency correction switched off, that is a change for M17
  reception too; then it belongs to a session with a beginning and an end, or is proven harmless for M17 first (gate G3).
- **The burst is built in the radio.** The computer hands over at most one compressed payload (72 B at 576 bits), never 25 s of audio-like stream. So a lost cable or a stopped program cannot starve a burst.
- Compile-time switch, off everywhere until gate G5. Off means **byte-identical** images.

## Radio arbitration

### Priorities

| # | Activity | May interrupt | Is ended by |
|---|---|---|---|
| 0 | TX inhibit, receive-only channel, band, battery, temperature, time-out timer | every transmission | the operator, on the radio |
| 1 | Operator's voice | every wait; every reception | 0 |
| 2 | Incoming voice, M17 or HD, with a valid header | LRD search and LRD reception | its end |
| 3 | Receipt or LRD answer inside its window | nothing on the air | 0, 1; late means dropped |
| 4 | LRD burst or normal data, asked for by a person | nothing on the air | 0, 1 |
| 5 | Gateway request, telemetry, position beacon | nothing | 0 to 4; dropped or held, never forced |
| 6 | LRD search | nothing | everything |
| – | Firmware update, laboratory capture | need an idle radio and the port's lease | exclusive: nothing else runs |

One transmission at a time, one owner, no nesting. **TX inhibit is checked before the key-up and again at every block of a burst**, not only at its start.

### Operator's key during a long burst: the hard one

SOURCE (`shared_ptt.c`, `input_dm32.c`): **while the radio transmits, whatever it transmits, no new press of PTT is taken**, because its own signal in the cable can look like one. For an M17 packet that is 1.3 s, for an HD DATA burst at
most 2.6 s ([PTT_TIMING](../PTT_TIMING.md)). For an LRD burst it would be **25 s without a working PTT**, in a standalone radio too. The present cap for a data transmission is 2.5 s (4.5 s for HD) for the same reason.

What a design must offer, for S3 to choose and gate G4 to test:

1. **A key that ends a burst.** The keypad is a separate matrix and is scanned during transmission (SOURCE). A named key ends it, and the display says so for the whole burst. Not measured under the radio's own RF.
2. **Pauses in the burst**: the carrier drops for about 60 to 100 ms every few seconds, the PTT is read (20 ms low and a few scans), inhibit is read. The cost in air time, and whether the receiver keeps its phase track over a gap, is LRD-S2's to compute.
3. Bursts of at most about 2.5 s, joined by the receiver. This keeps today's rule, and costs a front per piece.

S7 recommends 1 and 2 together. **Nobody promises immediate PTT during a burst.**

LRD-S1 adds (`5c93e880`, `PHASE3_HANDOFF.md`; read, not checked by S7): the cause is one condition in `shared_ptt.c`, put there on purpose, and it must stay; a pause for PTT needs 80 to 100 ms. It also asks whether LRD may have 5,048 bytes of static RAM in `dedicated`. **Not decided now:** that is a task for S3 after the FP3.1 release.

### What a burst does to incoming voice

- The radio is **half-duplex: during its own burst (about 25 s) it hears nothing.** A call that starts then is lost until the burst ends; M17 and HD late entry may join the rest.
- While it listens for the answer (3 to 5 s) or receives a burst, the M17 detector keeps running on the same samples. A voice header ends the LRD reception; the sender then sees "not confirmed".
- For others on the channel a strong LRD burst means 25 s of a busy channel. A weak one is **invisible**: the busy check cannot see a signal 20 dB below M17. Two LRD senders can collide without knowing.
- So: LRD off by default, switched on per channel by a person, preferably on a channel without voice traffic. No beacon in LRD until its real air time and share of the channel are measured.

### Session, step by step

| Step | Rule |
|---|---|
| Start | idle, all checks of an M17 packet, a person's request or an existing permission. Receiving never opens a permission |
| Save | record filter, frequency correction, deviation, power of the normal state **before** the first change |
| Burst | hard limit in the arbiter, independent of the LRD code (planned length + 1 s, never over 30 s); the channel's time-out timer still counts |
| Answer | the receiver of a valid message for its own pair number answers once in its window, under the receipt ownership of C12. In doubt, no answer |
| Cancel | states `pending`, `confirmed`, `unconfirmed` as today. Cancelled after the key-up means `DELIVERY_UNKNOWN`, never "not sent" |
| End, on **every** path | one function: carrier off, registers written back and **read back**, normal receive, buffers wiped, pool returned. If the read-back differs: set the receiver up from zero |
| Time-out | search, reception, decoding and answer each have an own limit; running out ends in the same function |
| Restart of the radio | starts in normal receive. No burst, no answer and no permission survives. The table of seen messages is lost, so a repeat may be shown twice; it is then marked, not hidden |
| Repeats | pair number and message number, as the M17 receipts do; a repeat is answered again and shown once. No automatic resend after `DELIVERY_UNKNOWN` |

A computer's permission lapses after 30 s of silence, and one exchange lasts 30 s. The program keeps polling as it does today; if the permission lapses during a burst it asked for, the burst ends. In doubt nothing is sent.

## Contracts: what is reused and what would be added

**No revision now.** `fp31-contracts` stays at 6. Everything below is a candidate for one optional extension, and none of its names or numbers is reserved.

| Need | Existing contract | Later addition |
|---|---|---|
| Is there LRD at all | C1, C4: one capability bit; missing bit = not available, with the reason | one bit (24 to 31 are free) |
| LRD-M, LRD-L, payload sizes, deadline, text model, pair numbers | – | **one read-only record behind that bit**, version and length first, longer records accepted, as the role record of C5. Not one bit per property |
| Normal data | C10 `m17_*`, `hd_data` | – |
| Mode and automatic choice | C10: `requested`, `effective`, `reason`; `auto` is reserved | values `lrd_m`, `lrd_l`. Old readers must show them as `unknown`: to test in Studio and Gateway first |
| Compression | – | id and version of the text model **in the radio's record and in the burst's format**; an unknown one is refused, never guessed |
| Signal quality | C11: `measured`, `estimated`, `derived`, `unavailable`, with direction and age | an LRD level is `estimated` until a radio is calibrated |
| Delivery | C12, all states as they are: burst sent = `TRANSMITTED`; answer heard = `ACKNOWLEDGED`; no answer = `DELIVERY_UNKNOWN` | `bearer` and `expires_at` as additional fields |
| Who answers | C12: one owner of the receipts at a time | the LRD answer counts as a receipt |
| Busy, refused, cancelled | C6: reasons and stop states | a reason "LRD session active" |
| Laboratory | C3 lease owner `diagnostics`, C16 `lab.*` | nothing on production interfaces |
| Positions | C13: four switches, all apply | – |

Older firmware with newer programs: no bit, so the function is not shown as available; everything else as before. Newer firmware with older programs: they ignore bits they do not know (the rule of C1; to be tested for the new bit).
Nothing here writes a codeplug, and the CPS gate stays as it is.
