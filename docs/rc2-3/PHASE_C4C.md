# RC2.3 Phase C4C: the end-marker fix in every M17 packet profile

Base: `integration/rc23-gateway-c4b` at `87583db`. Branch: `integration/rc23-rx-quality-c5`. No radio was flashed or keyed.
All packet results are HOST and SYNTHETIC: the firmware's own modulator and receiver code, compiled for the host.

## 1. Defect and impact

A one-frame packet, or the last frame of a longer one, is delivered when its end marker arrives inside a ±3 ms window. If the
payload's last two symbols are both +3, they and the start of the marker read as one end word two symbols early. The receiver
saw that the required second end word was missing and dropped the packet, although the real marker followed.

* The loss depends only on the bytes. A strong signal does not help, and a retry with the same bytes fails again.
* It affects text messages, receipts and all reports, in every profile with `CONFIG_M17_PACKET=y`, Field Preview 1 included.
* C4B fixed it only where `CONFIG_M17LINK_RC23_GWS1` was set (overlay 1699).

## 2. Change

`firmware/overlays/1700-m17link-packet-end-all.patch` removes the switch from `core/m17/m17_air.c`. A false end word is now
ignored in every profile, and the receiver keeps waiting. What still decides is unchanged:

* the packet slot window (±3 ms), so the wait ends by itself;
* a second end word directly after the first (one symbol error allowed, as before);
* the packet's CRC, and the destination checks above the receiver.

The wire format, the transmitter and the voice path are not touched. The receiver gains no state. Overlay 1699 and older
branches, tags and binaries stay as they were. **Radios running the published FP1 binary still have the defect.**

| Profiles | State |
|---|---|
| Every profile with `CONFIG_M17_PACKET=y` (all `m17link-*`, `daily*`, `lab-rx-only`, `m17-voice-packet`, `m17-full-exp`) | fixed in the source |
| `baseline`, `m17-voice` | not applicable: no packet receiver |

Built and checked: `m17link-preview-rc21` (FP1's profile, not C4) and `m17link-rc23-c4`. The other profiles share the same source
line but were not built here.

## 3. Results

6000 random packets per size on a perfect channel, one after another:

| Type byte + data | Lost before | Lost after |
|---|---|---|
| 4 and 10 B | 0 | 0 |
| 18 B | 2 | 0 |
| 20 B | 97 | 0 |
| 22 B | 146 (2.4 %) | 23 (0.4 %) |
| 23 B | 30 | 17 |
| 47 B | 38 | 18 |
| 60 B | 126 (2.1 %) | 54 (0.9 %) |
| 200 B | 637 (10.6 %) | 135 (2.3 %) |

The packets still lost have another cause, see section 5.

`m17PacketRxTest` (RadioFoundry's packet receiver test, extended by overlay 1700) does not use the C4 switch:

| Case | Coverage |
|---|---|
| Known failures | two pinned DT1 packets; DT1, D1, GWS1, receipts and text of 1-22 B; packets of 23, 47, 60 and 200 B |
| End marker | missing, early, late, second word corrupted, cut after the false word |
| Recovery | truncation at several points and silence, each followed by a valid packet that must arrive; back-to-back packets |
| No false delivery | bad CRC, and every single-bit error, are never delivered |
| Impaired | random symbol errors: 927 of 1000 delivered, 911 without the fix (limit 920) |
| Upstream cases | the existing strict end-marker and rejection tests, unchanged |

It passes, also under ASan and UBSan. Against the receiver without the fix it fails at the first pinned packet. The engine (362
checks), message receive, voice (248 checks) and receive-work tests pass as well.

CI: the receiver test is part of RadioFoundry's default host suite, and the `messenger-ui` job now also runs it by name together
with the Gateway tests that use the firmware receiver. There `M17LINK_REQUIRE_FW=1` turns a missing tree into a failure instead
of a skip. The tree comes from the existing pinned fetch; nothing is vendored. These CI steps have not run yet.

## 4. Builds

Clean trees with the same build identity as their commit, no warnings:

| Profile | Flash | RAM | Change from `87583db` |
|---|---|---|---|
| `m17link-preview-rc21` | 723,524 B (80.29 %) | 178,544 B (84.44 %) | 0 / 0 |
| `m17link-rc23-c4` | 752,128 B (83.47 %) | 179,984 B (85.12 %) | 0 / 0 |

The compiled `m17_air.o` is instruction for instruction the same in both images. It differs from the same profile built at
`87583db` in one place: `rx_head` returns where it used to branch to the end-of-packet code.

Stack check: every task fits in both profiles, least free 120 B (`prvIdleTask`), all floors kept. This is static worst-case
analysis, not a measurement on a radio.

## 5. Limitations

* **Remaining packet loss.** Data near a frame boundary can also look like a packet *sync* word inside the slot window. The
  receiver then decodes a frame from the wrong position, error correction rejects it and the packet ends. This is the whole
  remainder in the table above: about 0.4 % at 22 B, 2.3 % at 200 B, and about 1 in 2000 for D1. It too repeats for the same
  bytes. It is a separate defect and was not part of this approval.
* An impaired packet can still be lost to ordinary symbol errors.
* Nothing was tested on a radio or over the air.
* The defect is in RadioFoundry's receiver; it has not been reported upstream.
