# Network services retained in the daily image

All of these are RadioFoundry features. M17Link keeps them in `daily` (`print-config`: `DMR_IP_GATEWAY NET_TCP
NET_HTTP NET_WEBCTL NET_RIGCTL MDNS TFTP TFTP_IDDB SNMP NET_PPP DEBUGLINK CPS_OPENFW CPS_FAST`, all `y`) and changes none
of them. The radio reaches the host over PPP on the programming cable. The DM32 has no USB network personality.

## Management model

```
host (Windows, Linux)                         DM32 (daily)
  pppd / Windows dial-up  --- PPP, UART ---   PPP (LCP/IPCP, MRU 584)
  12.x.y.z <-> host 13.x.y.z                  IP gateway: routes 12/13/225.x.y.z onto DMR data
  HTTP client      -> TCP 80                  status server, front panel (host-only PTT, see WEB_CONTROL.md)
  SNMP manager     -> UDP 161                 agent: read community, optional write community, traps to the host
  TFTP client      -> UDP 69                  codeplug.bin, iddb.bin, info.txt (checked, staged, committed)
  mDNS             -> UDP 5353                the radio's .local name and services
  rigctl client    -> TCP 4532                Hamlib rigctld subset (PTT from the host only)
  Debug Link, CPS, KISS over UDP 3334         the serial protocols, when PPP carries the link
```

## Access control and legacy authentication limits

| Service | Authentication | Limits (documented, not changed) |
|---|---|---|
| SNMP v1/v2c | community strings, in clear text on the wire; the radio stores only a hash | read community "public" by default; write community off by default (SET refused for everyone); RF writes need `rfoundryAgentRfWrite` too. No SNMPv3 |
| TFTP | none (the protocol has none) | the codeplug is checked before it is committed, writes are staged, power cuts are tested (`tftpTest`), and `codeplug_write` can be turned off |
| HTTP | none | origin checks, `/ws` and PTT from the host only, one client |
| rigctld | none | connections from beyond the host are reset; PTT is bounded like the panel's |
| mDNS | none | announces only |
| PPP | no PAP or CHAP (Configure-Rejected) | the link is the serial cable itself |
| DMR IP gateway | the DMR network's own rules | no registration or impersonation is added by this project |

**Use these services on an isolated network only:** the cable-attached host, or a lab LAN with no route to untrusted
networks. Do not forward their ports, and do not bridge PPP onto a shared LAN. This project does not weaken any of
these controls, and adds no service of its own on the radio. The host status page (`m17link.webstatus`) binds to
loopback.

## Codeplug integrity

Codeplug changes go through the CPS path (`cps_client.py`, Studio's CPS tab) or TFTP. Both check the image, stage it,
and commit it only when it is complete. Studio's CPS tab takes a backup before any write and verifies the image after
it. Power cuts in the middle of a commit leave either the old codeplug or the new one; this is tested (`tftpTest`:
29 cuts; `cpsFastTest`: 39 staged-write cuts).

## Host regression results (this overlay, 2026-12-12; host simulation, not hardware)

| Test | Result |
|---|---|
| `pppTest` (scripted peers and fuzz) | 434,795 checks, 3,000 fuzzed sessions: PASSED |
| `ipGatewayTest`, `ipGatewayTest16`, `ipGatewayTestShared`, `ipGatewayTestAir440` | PASSED; 20,000 fuzzed frames each |
| `hostlinkNetTest` | 93 checks, PASSED |
| `tcpTest` | 95 checks, 0 failures |
| `netSvcTest` (HTTP, rigctld, KISS TCP and others over the TCP stack) | 12,891 checks, 0 failures |
| `wsTest`, `httpAssetsTest*` | 0 failures; assets match their sources |
| `snmpTest`, `snmpAgentTest` | 250 and 42 checks, 0 failures |
| `tftpTest` | 1,886 checks, 20,000 fuzzed packets: PASSED |
| `mdnsTest` | 99 checks, PASSED |
| `cpsTest`, `cpsFastTest`, `cpsClientTest`, `cpsFastClientTest` | PASSED (766 checks in cpsFastTest) |
| `hostlinkModeTest` (new: KISS, PPP, CPS and Debug Link on one UART) | 419 checks, PASSED |

These run in RadioFoundry's host harness with overlays 0001 and 0002 applied (`make -C tests/host`, all targets,
rc 0). They show that M17Link left these services working in simulation. They are not hardware verification.
