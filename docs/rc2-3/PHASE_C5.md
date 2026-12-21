# RC2.3 Phase C5: the level of exactly this packet

Base: C4C (`integration/rc23-rx-quality-c5`). HOST only. **Every signal level in the tests is SYNTHETIC.** No radio, no RF, no
calibration.

A DM32 Gateway can now tell a field handheld in DT1 how strongly it heard that handheld. Before, the radio's RX_META could not
be tied to a packet (PHASE_C4.md section 6), so the level was always unknown for D1 and DT1, and for Location v1 it was paired by order.

## 1. Protocol

Wire format: [KISS_INTERFACE.md section 2.4.1](../protocol/KISS_INTERFACE.md). In short: the radio numbers every received packet (u16)
and writes the number in the packet's KISS frame and in its RX_META. The host asks for it (capability bit 14). The air format is
unchanged.

### Why not the C4 proposal (VD CRC, VD id, source tag)

| Field | Problem | Used now |
|---|---|---|
| VD CRC, VD id | A handheld that sends the same bytes twice, or restarts its id counter, repeats both | no |
| 16-bit source tag | Short, and the same for every packet of one sender | no |
| Explicit event id | Needs 5 more bytes in the packet frame, so the host must ask for it | **the identity** |
| Packet CRC, LSF CRC | Not unique, but they expose a wrong or old id | check only |

### When the radio reports a level

The receiver takes the measurement at the moment it completes the packet. The radio core refreshes its level every 25 ms, so the
sample counts only if it was made during this packet; otherwise the level is unknown.

### What the host does with it

`m17link/rx_assoc.py` gives a level to a packet only when event id, packet CRC and LSF CRC agree. Otherwise the level is unknown, with
a reason that the DM32 diagnostics count (`rx_assoc`):

| Reason | Case |
|---|---|
| `unsupported` | the packet has no event id: older firmware |
| `no_meta` | no RX_META within 0.5 s |
| `conflict` | two different packets, or two different levels, claim one id; the id is dead until it expires |
| `duplicate` | the same frame again; the Gateway passes a report on once, with its level |
| `not_measured`, `raw_only`, `stale` | no sample during the packet, not in dBm, or older than 2 s |
| `link_reset`, `overflow` | the link or the radio restarted, or more than 32 ids were open |

Reports wait at most 0.5 s for their level. Text messages and receipts never wait.

### In the Gateway

* The level is stored with its basis (`estimated` for a DM32) and the time of the measurement. Database schema 7 adds the columns;
  older rows keep an unknown basis.
* DT1 carries the last level measured on a packet **from the addressed handheld**, its age, and that handheld's tag. Older than
  1012 s, it is unknown.
* The Gateway no longer pairs Location v1 levels by order. With older firmware they are therefore unknown now.
* Asking for event ids arms nothing and transmits nothing. It is repeated every 60 s, and at once after a reconnect.

## 2. Compatibility

| Firmware | Host | Result |
|---|---|---|
| older | C5 | no bit 14: the host does not ask; reports arrive, level unknown |
| C5 | older | never asks: every frame byte-identical to the older firmware's |
| C5 | C5 | level tied to its packet |
| C5, used by a C5 host before | older, on the same cable | its first GET_INFO turns the extension off |

Other profiles do not have the extension: `m17link-preview-rc21` differs from its C4C image only in the
build's commit time (8 bytes).

## 3. Tests

| Test | Shows |
|---|---|
| `tests/unit/test_m17link_port.c` (C) | frames for older hosts unchanged, opt-in, role kept, sample window, dropped packets, wraparound, takeover, session end |
| `tests/sdk/test_rx_assoc.py` | the firmware's own bytes read in Python; either order; loss, repeats, reordering, interleaved senders, identical packets, id collision, wraparound, stale, raw, reset, 50,000 packets with at most 32 ids held; 200 random fault runs without one wrong level |
| `gateway/tests/integration/test_rc23_c5.py` | the round trip, the faults on the cable, restart and reconnect, both compatibility directions |

**Round trip.** A handheld's packet as M17 symbols → the Gateway radio's M17 receiver → its port code with a SYNTHETIC level → KISS
bytes → DM32 backend → station model → DT1 through the scheduler and TX gate → KISS → the radio's packet encoder → the handheld's
receiver. Both ends run the firmware's C code as a host process.

* FIELD is heard at −87, another handheld right after it at −61. FIELD's handheld shows −87, marked as its own.
* The other handheld receives the same transmission and takes nothing from it.
* With older firmware DT1 still arrives and says unknown.

The SDR backend is unchanged; its receive and round-trip tests pass. CI runs `test_rc23_c5.py` in the job that has the firmware tree;
that step has not run yet.

## 4. Builds

Clean tree at this commit's build identity, no warnings:

| Profile | Flash | RAM | Change from C4C |
|---|---|---|---|
| `m17link-rc23-c4` | 753,292 B (83.60 %) | 180,016 B (85.13 %) | +1,164 B / +32 B |
| `m17link-preview-rc21` | 723,524 B (80.29 %) | 178,544 B (84.44 %) | 0 / 0 |

Stack check: every task fits in both profiles, least free 120 B (`prvIdleTask`), all floors kept. This is static worst-case analysis,
not a measurement on a radio.

## 5. Limitations

* **Not calibrated.** The DM32's level is a fixed conversion of a chip register and may be wrong by tens of dB. The Gateway stores
  `estimated`, but DT1 has no field for it, so the handheld shows a plain dBm number.
* On a radio, the sample may fall after the sender's carrier has dropped, and then reads too low. The 25 ms margin is a calculation,
  not a measurement.
* Text messages do not update a station's level.
* An older host that connects within 30 s of a C5 Gateway and never sends GET_INFO would get the five extra bytes on port 1 and
  reject those packets as damaged, until it asks or 30 s pass without a valid frame.
* A restart of the radio that the host does not notice at once can leave levels unknown for up to 60 s. An id from before the restart
  still needs both CRCs to match within 2 s to be used.
* C4C's remaining packet loss (false packet sync) is unchanged.

## 6. To check on hardware

1. The level against a signal generator, over the useful range, on more than one radio.
2. When the sample falls within a one-frame packet, and how often it is unknown.
3. The extra bytes on the shared data/PTT line during normal traffic.
4. Restart and unplugging of a real radio.
