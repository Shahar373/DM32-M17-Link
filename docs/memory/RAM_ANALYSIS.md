<!-- SPDX-License-Identifier: MIT -->
# RAM analysis (Phase 15A)

All figures are MEASURED from the linker map of matrix rows B00 (`m17link-integration`), B18 (`m17link-lean`) and B19 (`m17link-lean-net`), with `tools/memory/analyze_firmware.py` and `compare_builds.py`. Each comparison reconciles: object changes + padding changes = region change. The RAM region is 211,456 B. Used RAM includes the 33,152 B FreeRTOS heap.

## 1. Summary

| Profile | RAM used | % | Free | Δ vs integration |
|---|---|---|---|---|
| m17link-integration (B00) | 184,200 | 87.11 | 27,256 | |
| **m17link-lean (B18)** | **164,304** | **77.70** | **47,152** | **−19,896** |
| **m17link-lean-net (B19)** | **173,848** | **82.21** | **37,608** | **−10,352** |
| lean-net with `TCP_CONNS=1` (B20b, not adopted) | 172,368 | 81.51 | 39,088 | −11,832 |

## 2. By section (bytes)

| Section | B00 | B18 | Δ | B19 | Δ |
|---|---|---|---|---|---|
| `.vectors` | 512 | 512 | 0 | 512 | 0 |
| `.ramfunc` | 10,292 | 10,292 | 0 | 10,292 | 0 |
| `.ram_lo` | 16,556 | 9,596 | −6,960 | 14,388 | −2,168 |
| `.data` | 1,260 | 1,032 | −228 | 1,044 | −216 |
| `.bss` | 122,424 | 109,716 | −12,708 | 114,452 | −7,972 |
| `.rtos_heap` | 33,152 | 33,152 | 0 | 33,152 | 0 |

The heap is unchanged on purpose ([STRUCTURAL_OPTIMIZATIONS.md](STRUCTURAL_OPTIMIZATIONS.md) §9.6).

## 3. By subsystem (Δ vs B00)

| Subsystem | B00 RAM | lean Δ | lean-net Δ |
|---|---|---|---|
| Networking | 14,024 | −14,024 | −6,633 |
| DMR | 16,442 | −2,927 | −806 |
| Radio core | 7,376 | −1,589 | −1,589 |
| UI | 53,668 | −709 | −707 |
| Messenger | 7,035 | −492 | −492 |
| Storage, HostLink, M17, Band scope | | −80 | −77 |
| everything else | | 0 | 0 |

## 4. Largest RAM items removed or shrunk in lean (B18 vs B00)

| Δ | Item | Object | Why it goes |
|---|---|---|---|
| −3,444 | `conns` (TCP, 3 connections) | core/net/tcp.o | no TCP |
| −2,048 | `ring` (DMR air queue) | core/dmr/dmrAirQueue.o | carries IP gateway data to air |
| −1,896 | `up` (PPP) | core/hostlink/hostlink_net.o | no PPP |
| −1,536, −1,080 | `buf`, `hc` (HTTP) | core/net/http.o | no HTTP |
| −764, −360, −220, −200, −180 ×2, −160 | menu tables `t.22`, `t.52`, `t.54`, `t.53`, `z.*`, `t.30` | core/ui/ui_menus.o | rows of removed services (data services, roaming, network) |
| −720 | `sm` shrinks | core/radio/radio_task.o | roaming and privacy state |
| −640, −196, −160 | `json`, `w`, `r.0` (web control) | core/net/webctl.o | no web control |
| −600 | `tx` | core/dmr/ipGateway.o | no IP gateway |
| −548, −420, −412, −324, −268, −256, −176, −88 | SNMP agent buffers | core/snmp/snmp_agent.o | no SNMP |
| −536, −201 | `out`, `rc` | core/net/rigctld.o | no rigctld |
| −492 | `app` shrinks | m17link_apps/m17l_rf_glue.o | no Band scope state |
| −412 | `st.5` | core/ui/ui_svc_radio.o | network status screen |
| −308 | `channel_keys` | core/radio/radio_aes.o | no privacy/AES |
| −288 | `dmrDataRxPacket` shrinks | core/dmr/dmrData.o | |
| −240, −240 | `radio_roamd`, `shared_roamd` | radio_sm.o, radio_task.o | no roaming |
| −144, −108 | `lrrpTriggers`, `lrrpQueue` | core/dmr/dmrDataService.o | no LRRP |
| −84 | `last_mcast` | core/net/mdns.o | no mDNS |

The full list is in `firmware/_work/memory/cmp-B18/COMPARE.md` (regenerate with `compare_builds.py`). The dashboard shows the top 100 RAM objects per profile.

## 5. Where lean RAM still goes (B18, largest)

| Bytes | Item | Removable? |
|---|---|---|
| 34,100 | UI frame buffer | no; band rendering is a UI redesign |
| 33,152 | FreeRTOS heap (task stacks) | not without hardware high-water marks |
| 7,896 | Codec 2 state | no; needed for M17 voice 3200/1600 |
| 7,168 | AMBE vocoder state | no; needed for DMR voice |
| 5,200 | M17 KISS and voice rings | no; throughput buffers |
| 5,016 | M17 apps (messenger store) | no; the user's messages |
| about 5,000 | DMR data buffers (`txBursts`, packets) | partly; upstream U1/U2 |
| 10,292 | `.ramfunc` code | no; ISRs and flash routines must run from RAM |
| 3,768 | six radio view snapshots | no; lock-free design ([STRUCTURAL_OPTIMIZATIONS.md](STRUCTURAL_OPTIMIZATIONS.md)) |

## 6. Single features (from the matrix, RAM Δ vs B00)

Largest RAM savings of a single switch:

| Row | Switch | RAM Δ |
|---|---|---|
| B15 | `DMR_IP_GATEWAY=n` (all IP) | −16,232 |
| B15a | `NET_TCP=n` | −8,080 |
| B14 | `NET_HTTP=n` | −3,736 |
| B12 | SNMP + TFTP + mDNS | −3,232 |
| B13a | `TCP_CONNS=1` | −3,152 |
| B09 | all advanced DMR | −2,952 |
| B12a | `SNMP=n` | −2,688 |
| B13 | `TCP_CONNS=2` | −1,576 |
| B05 | `DMR_ROAMING=n` | −1,384 |
| B10 | `NET_WEBCTL=n` | −1,176 |
| B06 | `DMR_PRIVACY=n` | −920 |
| B11 | `NET_RIGCTL=n` | −808 |
| B01 | `M17LINK_SCOPE=n` | −504 |

The other rows are in [BUILD_MATRIX.md](BUILD_MATRIX.md). RAM moves in 8-byte steps because of section alignment.
