# Large file transfer (Phase 8.4)

Status: **design + host prototype SIMULATION_VERIFIED.** No radio has transferred a fragmented file yet.

## 1. Decision: reuse `m17link.apl`, do not add a second protocol

The brief asked for protocol version, transfer ID, name, size, content type, fragment number/total/offset/length,
fragment CRC, whole-file hash, missing-fragment detection, reassembly, timeout, resume, duplicate suppression, manual
retry, progress, cancel, storage limits, safe names and no overwrite. `m17link.apl` (docs/protocol/APP_LAYER.md)
already has almost all of it and is tested (`tests/sdk/test_apl.py`, soak tool):

| Requirement | APL today | Gap / plan |
|---|---|---|
| version, transfer id | header byte `v<<4|type`, `id:u16` | — |
| name, size, content type | first fragment: `kind`, `total:u32`, name ≤ 64 B | content type: map from `payloads` kind to `kind` byte; MIME string optional in name field — later |
| fragment number / total | `idx:u16`, `count:u16` | offset and length are implicit (`idx × frag_size`, datagram length) |
| fragment CRC | the bearer's: packet CRC-16 / DATA ONLY CRC-16 | — |
| whole-file check | CRC-32 | SHA-256 for files > 64 KB if wanted (4 B → 32 B overhead, first fragment only) |
| missing detection, selective repeat | ACK bitmap, re-send only missing | — |
| timeout, retries, resume | `ack_timeout`, `max_retries`, `resume()` via QUERY | — |
| duplicates | per-(src,id) dedup window | — |
| cancel | CANCEL message | — |
| storage limits | `max_message`, `max_partials`, `max_partial_bytes`, TTL | — |
| safe names, no overwrite | — | `payloads.safe_name()`/`write_new()` in the application (done) |
| half-duplex turnaround | **missing** | **added**: `Endpoint(tx_gap=s)` (opt-in, default 0) |

## 2. ARQ choice

- **Stop-and-wait** per fragment costs one turnaround + ACK per fragment: with a 0.3 s turnaround and a 1 KB stream
  fragment (≈ 2.7 s on air) that is ≈ 25 % overhead; with 100-byte packets it would exceed 100 %.
- **Selective repeat with one bitmap ACK per round** (APL): one turnaround per round; only missing fragments are re-sent.
  Chosen.
- **Windowing** is implicit: a round is the whole message (bounded by `max_fragments`: one ACK bitmap must fit one
  datagram). For very large files the window could be limited to N fragments per round to cap the cost of a lost ACK;
  not needed at ≤ 100 KB.

## 3. Packet mode vs DATA ONLY stream (model results)

`tools/benchmark/file_transfer.py` → `docs/development/FILE_TRANSFER_BENCHMARK.md` (SIMULATION MODEL: exact M17 air
times, independent per-frame loss, 0.3 s assumed turnaround). Selected rows (seed 1):

| 50 KB | clean | 0.5 % frame loss | 2 % frame loss |
|---|---|---|---|
| packet + APL (822 B) | 2466 bit/s | 2033 | 1281 |
| stream + APL, 1 KB fragments | 2113 | 1512 | failed (retries) |
| stream + APL, 3836 B fragments | 2818 | 823 | failed |

Reading: big stream fragments are the most efficient on a clean channel (less preamble/LSF/EOT per byte), but a
240-frame burst survives 2 % frame loss with probability 0.98^240 ≈ 0.8 %, so it collapses quickly. Packet mode's
33-frame bursts degrade gracefully. The DATA ONLY single datagram (≤ 3836 B) has no recovery at all.

**Recommendation:** adaptive fragment size from the measured loss (start at 1–2 KB on stream, drop to packet-size
fragments when a round loses > 10 %); packet mode for anything on a marginal link. Real loss is bursty, not
independent: the decision thresholds must be calibrated on hardware (Shahar H-3).

| | Packet mode | DATA ONLY stream |
|---|---|---|
| Max payload per transmission | 822 B | 3836 B (9.6 s) |
| Integrity | CRC-16 per packet (spec) | our CRC-16 over the datagram (stream frames have none) |
| Latency to first byte | ≥ 120 ms + whole packet | 80 ms + 40 ms per 16 B |
| Air efficiency | 25 B/40 ms after 120 ms overhead | 16 B/40 ms after 80 ms overhead |
| Loss recovery | lose ≤ 33 frames | lose up to 240 frames |
| Firmware memory | packet buffer (existing) | 8-frame ring, 128 B (existing) |
| Host pacing sensitivity | none (one write) | high (D-01) |

## 4. Prototype verified in simulation

`tests/sdk/test_apl_over_data_only.py`: a 2000-byte file in four 600-byte DATA ONLY datagrams through the real KISS
client, the `DataOnly` bearer and two firmware-faithful virtual radios; the second datagram is lost on air, the ACK
bitmap asks for it, it is re-sent, the file arrives byte-exact with its name. Without `tx_gap` the next fragment
collides with the previous burst's tail (evidence for CR-005).

## 5. Safety and authorization

Every APL fragment and every ACK is a transmission. They go out only while the radio is armed by its operator, and
the radio still enforces its own limits. **Open question Q-4:** the receiver's ACKs are automatic once armed. The
radio Messenger's PC client queues receipts for manual submission instead. Until Shahar decides, Studio will expose
fragmented transfers only with an explicit "this station will answer with acknowledgements" switch, off by default.
No firmware-side automatic transmission is proposed.

## 6. Storage

Host: partials bounded by `max_partial_bytes` (4 MB default) and TTL; finished files written with exclusive create.
Radio: the app flash backend is disabled (STORAGE.md), so no on-radio file store until a flash area is allocated and
verified; on-radio reception stays a host feature.
