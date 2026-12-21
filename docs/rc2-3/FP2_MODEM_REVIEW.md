# Field Preview 2: M17 packet receiver and C5 review

Branch `fix/fp2-modem-stability`, from `integration/rc23-rx-quality-c5` @ `cffba8a`. Everything here is HOST or
SYNTHETIC. No radio was flashed or keyed, and nothing below has been verified on hardware.

## 1. F-05: valid packets lost on a clean channel

### Causes

All three are in the receiver. The transmitted packets are correct, and nothing on the air changes.

1. **An early false sync ended the packet.** The last symbols of a frame, alone or with the start of the next one, can
   read as a sync up to 14 symbols before the real sync, inside the slot window. The FEC limit refused that frame, but
   `packet_head()` then closed the packet, so the real frame found none open.
2. **The real frame was sliced at a false sync's levels.** Any chance sync, also of another kind, sets the framer's level
   and offset. When it was refused, the framer replayed the symbols behind it as they had been sliced at those levels,
   and the real frame in there failed FEC. This is what the reviewer's change alone leaves.
3. **A false end marker.** Sixteen data symbols read as both end words just before the next slot and closed an unfinished
   packet. Seen once (400 B).

### Fix (overlay 1702)

- A sync that comes before the frame's slot and fails is refused without ending the packet. At or after the slot it ends
  the packet, as before. The same holds for an end marker while the packet is unfinished.
- The framer keeps M17's soft values as they came in. After a refused sync it slices the symbols behind it again, at the
  levels of the last real frame when that began at most three frames ago, else at the nominal ones.
- Slot window, sync distances, FEC limit, CRC and timeouts are unchanged. P25 and NXDN do not set the new mode flag and
  keep their path.

### Clean-channel result

`tools/rc23/pkt_rx_sweep.sh`, seed 0x4D313701, random valid packets back to back, sender and CAN random. 4000 packets per
row, 1000 for 400 B and 821 B. "Lead" is the reviewer's change alone.

| Packet | Frames | C5 lost | Lead lost | Fixed lost |
|---|---:|---:|---:|---:|
| Receipt 11 B, GWS1 14 B, DT1 20 B | 1 | 0 | 0 | 0 |
| D1 20 B | 1 | 2 | 0 | 0 |
| Text 1 to 18 B | 1 | 0 | 0 | 0 |
| Text 20 / 21 / 22 B | 1 | 2 / 17 / 17 | 0 | 0 |
| Text 23 / 47 B | 2 | 17 / 25 | 3 / 3 | 0 |
| Text 48 / 60 B | 3 | 35 / 28 | 2 / 3 | 0 |
| Text 100 B | 5 | 57 | 4 | 0 |
| Text 172 B | 7 | 94 | 14 | 0 |
| Text 200 B | 9 | 117 | 12 | 0 |
| Text 400 B (of 1000) | 17 | 39 | 5 | 0 |
| Text 821 B, the longest (of 1000) | 33 | 97 | 11 | 0 |
| **All 78,000** | | **547** | **57** | **0** |

Of the 547, 546 were FEC refusals and 1 a false end marker; none failed CRC. No receiver delivered a wrong payload. A
second sweep of the final code with another seed (0x17021702, 78,000 packets) also lost none.

### Impaired channel

Packets delivered. Level is the soft value of an inner symbol (nominal 32), offset the tuning error in the same units.

| Case (7-frame text) | C5 | Fixed |
|---|---:|---:|
| Noise setting 14, two seeds, of 6000 | 4843 / 4775 | 4948 / 4895 |
| Noise setting 16, two seeds, of 6000 | 2355 / 2330 | 2388 / 2369 |
| Level 32, offset 40, of 2000 | 452 | 2000 |
| Level 24, offset -15, of 2000 | 456 | 2000 |
| Level 24, offset 20, of 2000 | 450 | 2000 |

With -14 to +14 symbols missing or added between two frames, at least 398 of 400 arrive at each step (C5: 387).

### Regression tests

`m17PacketRxTest` (overlay 1702) sweeps every packet kind up to 821 B and allows no loss. It pins five packets that C5
always lost (two for cause 1, two for cause 2, one for cause 3) and adds level and offset
errors, symbol slips, and multi-frame packets with a noisy, missing or cut-off frame: none is delivered, and the next
packet arrives. The pinned packets, the sweep and the level test fail on the C5 receiver.

Also passing: M17 engine (362 checks) and voice (248), framer, tap, soft modem, receive work budget, P25 and NXDN.
`m17PacketRxTest` passes under ASan and UBSan.

## 2. C5 CI failure

`gateway/tests/conftest.py` imports `m17link_vgw`, which the `messenger-ui` job never installed. The suite's
`pytest.ini` also needs `pytest-asyncio`. The job now installs both, as `gateway-ci.yml` does. In a fresh virtual
environment without `PYTHONPATH`, the old commands gave the same `ModuleNotFoundError`; the new ones pass 4 and 7 tests.
No test was changed or skipped. The GitHub run itself was not awaited.

## 3. C5 verification

| Item | Result |
|---|---|
| Frame-length bounds | **One defect, fixed** (below). The longest port 1 frame with its event id is 861 bytes, at most 1,724 when every byte is escaped, in a 1,800-byte buffer; hosts take 1,024 |
| Event id wrap | 0xFFFF to 0 tested in C; the host forgets an id after 2 s |
| Reconnect, restart | ids off when the session ends; the host drops what waits and asks again |
| Queue saturation | a dropped packet still uses its id, so survivors keep their own level; host table bounded at 32 |
| Ambiguous measurement | conflict, duplicate, stale, missing or raw: UNKNOWN with the reason |
| Old host, new firmware | gets the older frames byte for byte once it sends GET_INFO |
| New host, old firmware | no level, reports still arrive |
| RSSI age and provenance | taken only from a sample inside the packet; age and basis "estimated" (uncalibrated) are passed on |
| TX authorization | no C5 line touches arming, permission or submission; `ROLE_KEEP` leaves the declared role as it is |

**Defect: a cut port 0 frame.** A long RAW packet goes out on ports 1 and 0. If many of its bytes need escaping, both do
not fit the output buffer, and the port 0 frame was cut. Port 0 has no CRC, so the host saw a shorter packet. This is older
than C5, whose event id made the limit 5 bytes nearer. The port 0 copy is now left out whole and counted with the
ring drops. Port 1, which the Gateway uses, was never cut.

## 4. Firmware cost

Clean builds at `a80df69`, no compiler warnings. Stack figures are static analysis, not measured.

| | `m17link-rc23-c4` | `m17link-preview-rc21` |
|---|---:|---:|
| Flash | 753,648 B (+356) | 723,884 B (+360) |
| RAM | 180,016 B (0) | 178,544 B (0) |
| `dmr` task free stack | 688 B (-20) | 688 B (-20) |
| Every other task | unchanged | unchanged |
| Least free (idle task) | 120 B (unchanged) | 120 B (unchanged) |
| Stack gate | ok | ok |

## 5. What remains

- Noise still loses packets, slightly fewer than before. M17 packets have no repeat of their own.
- A false stream sync inside a packet whose LICH also decodes would still reset the packet. Estimated at about 5 in 10^8
  frames; never seen.
- A host program that takes over the cable within a session that asked for event ids, and never sends GET_INFO, sees the
  5-byte tail on port 1 until that session ends.
- The real receive chain (discriminator, clock drift, fading) is not verified: only a controlled hardware test can.
