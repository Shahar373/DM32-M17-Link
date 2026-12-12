# M17Link application layer (`m17link.apl`)

A host-to-host layer for text, binary datagrams and files over any bearer (see `docs/architecture/TRANSPORT.md`).
It runs on the host only. The M17 air protocol is unchanged: every fragment is an ordinary M17 packet (type 0x00 RAW
by default) or stream datagram, so other M17 equipment sees valid frames, and only M17Link peers read the messages.
Nothing is encrypted, and nothing bypasses encryption.

Status: **SIMULATION-tested** (`tests/sdk/test_apl.py`, over simulated links with loss, duplication, corruption and
fuzzed input). It has not been run between two radios.

## Wire format

All integers are big-endian. Byte 0 is `version << 4 | type`, and the version is 1.

| Type | Layout |
|---|---|
| DATA | `v|1  flags  id:u16  idx:u16  count:u16` + (fragment 0 only: `kind:u8 total:u32 crc32:u32 nlen:u8 name`) + chunk |
| ACK | `v|2  flags  id:u16  count:u16  bitmap[ceil(count/8)]`. Flags: COMPLETE, REJECTED, UNKNOWN |
| CANCEL | `v|3  0  id:u16` |
| QUERY | `v|4  0  id:u16`. The receiver answers with an ACK |

DATA flags: ACK_MODE (the sender wants acknowledgements) and ACK_REQ (answer now; set on the last fragment of each
round). Kinds: 1 text (UTF-8), 2 binary, 3 file (with a name of up to 64 bytes).

## Behaviour

- **Fragmentation.** Fragments are sized to the bearer MTU: 814 B of data per M17 packet, or 796 B in the first
  fragment, plus its name. A message has at most `(MTU - 6) * 8` fragments, so that its ACK bitmap fits one packet
  (6,528 on M17 packet). The default message limit is 1 MiB.
- **Integrity.** There is a CRC-32 over the whole message, on top of each packet's CRC-16. On a CRC-32 failure the
  receiver discards the message, and in confirmed mode it answers with an empty bitmap, so the sender sends everything
  again.
- **Duplicates.** Within a message, a repeated fragment is ignored. A message that has already been delivered (the last
  256 `(source, id)` pairs) is never delivered twice; the receiver only confirms it again.
- **Confirmed mode.** After each round the receiver answers with a selective bitmap, and the sender re-sends only the
  missing fragments. With no answer, the sender sends a short QUERY each `ack_timeout`, up to `max_retries` times, and
  then reports FAILED.
- **Resume.** `resume()` on a FAILED message sends a QUERY and continues from the bitmap it gets back. The receiver
  keeps partial messages for `partial_ttl` (600 s), so a link that comes back later loses nothing. If the receiver has
  already delivered the message, one QUERY settles it.
- **Cancel.** The sender stops, sends CANCEL, and the receiver frees the partial.
- **Unconfirmed mode.** Nothing is ever sent back. Fragments can be repeated (`repeats`), and the sender ends in
  SENT_UNCONFIRMED, never DELIVERED. This mode is for broadcasts (`@ALL` refuses confirmed mode) and for listeners
  that cannot transmit. An endpoint with `rx_only=True`, or on a bearer that cannot transmit, never answers, whatever
  the sender asked for. **A receive-only SDR cannot acknowledge, and this layer never assumes that it can.**
- **Bounded storage.** The receiver holds at most 16 partial messages and 4 MiB in total (both configurable). The
  oldest partial is evicted first, and a message too big for the store is REJECTED. Control replies wait in a
  64-entry queue. Malformed input is counted and dropped. A stale partial with the same id but a different fragment
  count is replaced; it does not block the new message.

## Overhead (model from the M17 frame timing, not a hardware measurement)

| Message | Fragments | Bytes on the wire | Air time (with the ACK) | Application goodput | Header overhead |
|---|---|---|---|---|---|
| 20 B | 1 | 38 | 0.36 s | 444 bit/s | 90 % |
| 140 B | 1 | 158 | 0.56 s | 2,000 bit/s | 12.9 % |
| 822 B | 2 | 848 | 1.80 s | 3,653 bit/s | 3.2 % |
| 2,000 B | 3 | 2,034 | 3.80 s | 4,211 bit/s | 1.7 % |
| 10,000 B | 13 | 10,114 | 18.0 s | 4,444 bit/s | 1.1 % |
| 100,000 B | 123 | 100,994 | 177 s | 4,517 bit/s | 1.0 % |

The packet layer moves at most 5,000 bit/s (25 B per 40 ms frame). The rest of the gap is per-transmission preamble,
LSF and EOT (120 ms), plus the acknowledgement. The `Stats` object reports measured wire and application bytes, so
`overhead()` gives the real figure for any run, retries included.
