# IP over M17: research notes and the simulation (`m17link.ipnet`)

**Status: SIMULATION only.** The code moves IPv4/UDP between in-process nodes, and through the simulated KISS TNC.
It has not run over the air. It claims no interoperability with any other M17 IP implementation, and it is not a
replacement for RadioFoundry's DMR IP gateway, which stays as it is.

## What the M17 specification gives

M17 2.2.0 (pinned commit `02ea095`) reserves packet protocol identifier **0x04 for IPv4** (and 0x03 for 6LoWPAN) in its
table of reserved packet protocols. It defines nothing else about IP: no address mapping, no ARP or neighbour discovery,
no routing, and no rules for MTU or fragmentation. One M17 packet carries 823 B of data, including the type specifier,
so **the link MTU for IPv4 is 822 B**.

## What this project proposes (ours, tested only against itself)

| Topic | Choice | Why |
|---|---|---|
| Framing | One IPv4 packet per M17 packet of type 0x04, nothing added | the spec's identifier; the packet CRC-16 covers it |
| MTU | 822 B | 823 B less the type byte |
| Fragmentation | Standard IPv4 fragmentation (RFC 791) at the sender. Reassembly with a 30 s timeout, 32 datagrams and 256 KiB at most, and overlapping fragments that disagree drop the datagram. Routers forward fragments without reassembling them | no new mechanism; any IP stack understands it |
| Addresses | A private network (default 10.0.0.0/8). Each callsign gets an explicit address, or one derived from its 48-bit M17 address; a collision is refused, never shared | M17 has no address resolution; a static plan needs no extra air traffic |
| Link-layer destination | The M17 destination callsign is the next hop's callsign, and the network broadcast address maps to `@ALL` | the radio already filters by destination |
| Routing | A static table: prefix to next-hop callsign. A node with `forward=True` decrements TTL and re-sends | enough for a repeater-style relay; no routing protocol on a 5 kbit/s channel |
| Integrity | IPv4 header checksum, UDP checksum, and the M17 packet CRC-16 | standard |

## Overhead (model from the M17 frame timing; not a hardware measurement)

| UDP payload | M17 packets | IP + UDP header bytes | Air time | UDP goodput |
|---|---|---|---|---|
| 20 B | 1 | 28 | 0.24 s | 667 bit/s |
| 140 B | 1 | 28 | 0.40 s | 2,800 bit/s |
| 794 B (one full packet) | 1 | 28 | 1.44 s | 4,411 bit/s |
| 2,000 B | 3 | 68 | 3.72 s | 4,301 bit/s |
| 10,000 B | 13 | 268 | 18.1 s | 4,415 bit/s |

On the DMR IP gateway, the PPP MRU is 584 B (UDP payload up to 556 B), and the radio drops IP fragments arriving from
the host. On M17, the MTU is 822 B and fragments are allowed.

## Interfaces, PPP and KISS: what is not done

- **No OS network interface.** `IpNode` is an in-process stack: UDP sockets, a route table, TTL, forwarding. Nothing on
  the host can route through it, which keeps the simulation out of real networks.
- **A real interface (TUN, or PPP over the KISS port)** would need the radio to carry type-0x04 packets from the host,
  which it already does through KISS port 1. It would also need a host daemon that bridges a TUN device to the TNC.
  That bridge is a small piece of work on top of `IpNode`, and it is deliberately left for after hardware validation.
  The DM32 already uses its one serial port for PPP to the DMR gateway, CPS, KISS or the Debug Link, one at a time
  (see `docs/architecture/HOSTLINK_MODES.md`), so an M17 IP bridge would be one more host-side user of the KISS
  personality, not a new firmware mode.
- No TCP tuning. TCP over a 5 kbit/s half-duplex link with 1.5 s packets needs large timeouts, and it is not tested.
  UDP is what is tested.
- No ICMP, apart from the TTL and no-route counters.

## Tests

`tests/sdk/test_ipnet.py` covers:

- checksums against RFC 1071 and a known header, and the UDP checksum against a second implementation
- bit-flip detection over every bit of a packet
- fragmentation into 822 B packets, and reassembly in any order with duplicates
- timeout, eviction and overlap conflicts
- the address plan and its collision refusal
- UDP between two nodes, with fragmentation
- routing through a forwarding node, and TTL expiry
- whole-datagram loss on a lossy channel
- IPv4 carried as M17 packet type 0x04 through the simulated KISS TNC and the real M17 encoder and decoder
