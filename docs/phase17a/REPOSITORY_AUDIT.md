# Phase 17A: repository audit (read-only)

Baseline: `develop` at `4f939874e3fcdf3ae1a37231f41ad0f80cb16ef2` ("Merge Phase 16 integration (PR #3) into develop"),
the expected historical baseline `4f93987`. `origin/develop` had not moved when this audit was written. RadioFoundry was
read at the pinned `RF_MAIN_SHA` `606f3fe3…` (`firmware/upstream.lock`), in a scratch clone outside this repository.
No production file was modified.

Confidence labels: **CONFIRMED** (read in source at the cited line), **DOC** (stated in a project document, not
re-derived), **INFERRED**.

## 1. Architecture (current)

| Component | Where | Role | Content it handles |
|---|---|---|---|
| DM-32UV firmware | `firmware/` overlays on RadioFoundry + PR 1593 | M17 voice/packet, KISS TNC, Messages app, VD | text, location (VD), quick replies, receipts |
| Host SDK | `host/sdk/python/m17link/` | KISS, VD, messenger, CPS model, location | same, host side |
| Studio | `studio/` (PySide6) | desktop CPS editor (writing to a radio **not implemented**, `cps.py` docstring), messenger, SDR monitor | codeplug JSON, messages |
| SDR receiver | `sdr/m17link_sdr/` | receive-only decoder, Telegram notifier | decoded SMS/VD text, location events |
| Gateway | `gateway/` (FastAPI + SQLite) | radio ↔ Telegram/web, TX authorization | message queue, contacts, positions |
| Home Station | `home_station/` (Pi, FastAPI + SQLite) | dashboard of SDR sessions and gateway | messages, positions, exports, backups |
| Station Map | `station_map/` | positions with consent rules | positions, history (off by default for real stations) |
| Telegram | external (Bot API) | notification sink | forwarded message text |

Data flow per hop: `docs/architecture/DATA_FLOW.md` (DOC).

## 2. Firmware facts relevant to encryption

| Fact | Evidence | Label |
|---|---|---|
| CPU: C-SKY CK803S in the HR_C7000 SoC at 168 MHz; built `-mcpu=ck803s -mno-high-registers -msoft-float` | `docs/hardware/HARDWARE_PROFILE.md`; RF `docs/spec/hardware-dm32.md` §1, §1.1 | CONFIRMED (source and documents) |
| Toolchain csky-elf-gcc 14.2.0 from a pinned image, layer digest checked | `firmware/upstream.lock`, `firmware/scripts/fetch_toolchain.sh`; fetched and verified in this session | CONFIRMED |
| App flash 901,120 B; app RAM 211,456 B (binding limit) | `docs/phase16/MEMORY_REPORT.md:4`; RF `boards/dm32/memory.ld` | CONFIRMED |
| The TNC refuses any host LSF with encryption bits `(p[13] & 0x18)` | `firmware/host_interface/m17_tnc.c:244-267` | CONFIRMED |
| The port layer refuses encryption, signed bit, META ≠ 0 | `firmware/host_interface/m17link_port.c:101-132` | CONFIRMED |
| Core RX discards packet mode with encryption type ≠ None ("spec 3.1.2") | `core/src/m17_rx.c:359-364` | CONFIRMED |
| SDR decoder rejects encrypted transmissions: "never decrypted, never forwarded" | `sdr/m17link_sdr/decoder.py:450-451` | CONFIRMED |
| SDK bearer builds a plain LSF: "no encryption, no signature, META zero" | `host/sdk/python/m17link/bearer.py:65` | CONFIRMED |
| Messages are kept in RAM only (`M17L_APPS_NO_PERSIST=1`); persistence code exists, host-tested only | `docs/architecture/MESSENGER.md` §4 | DOC |
| VD: magic, type (1 text … 8 echo), flags, id, optional dst, len ≤ 98, body, CRC-16 (poly 0x5935); ≤ 112 B | `docs/protocol/M17LINK_VD.md` §1 | DOC + vectors |
| Location VD body: `lat_e7 lon_e7 alt_m flags` (11 B); format B 16 B, off in every image | same §1, §1.1 | DOC |
| Location may also appear as LSF META GNSS (decoded by host) | `M17LINK_VD.md` §1.1; `sdr/m17link_sdr/decoder.py:421` | CONFIRMED |
| Free stack: UI task 416 B (gate 384), radio 680-736 B, host 904-1,228 B | `docs/phase16/STACK_REPORT.md` §1 | DOC (static) |
| Heap free: one physical reading, 6,776 B | `STATUS.md`, `STACK_REPORT.md` | DOC (HARDWARE, single reading) |

## 3. Existing cryptographic code and dependencies

| Item | Where | Notes | Label |
|---|---|---|---|
| RadioFoundry AES-256 core (FIPS 197, S-box table) for DMR voice privacy, OFB mode | RF `core/dmr/dmrAes.c`, `CONFIG_DMR_AES` | Linked in integration, **not in lean** ("privacy/AES" removed, `firmware/lean/README.md`). Its own spec says "not hardened against timing" (RF `docs/spec/dmr-voice.md` §5.1.2) | CONFIRMED |
| Measured cost of that core on ck803s: AES 760 B (encrypt 328 + key setup 176 + S-box 256), expanded key 240 B, stack 80 B | `docs/memory/FUTURE_FEATURE_BUDGET.md` §5, `firmware/memory/budgets.json` H1 | DOC (MEASURED there) |
| SHA-256 (~984 B) linked in every image | RF `core/support/sha256.c`; FUTURE_FEATURE_BUDGET §5 | CONFIRMED / DOC |
| DMR AES IV management: one persisted MI reservation (`settings_t.aes_mi_res`), seed = CBC-MAC(key; flash UID, own ID, uptime) | RF `core/dmr/dmrAes.c:285-305`, `core/settings/settings.h:262-264`, `docs/spec/dmr-voice.md` §5.1.1 | CONFIRMED. **The closest in-tree precedent for DR1-DR3** |
| DMR traffic keys stored as codeplug records (`CODEPLUG_KEY_TRAFFIC`) in data flash, unencrypted | RF `core/ui/ui_svc_storage.c:815-835` | CONFIRMED (format); "unencrypted" INFERRED from the record layout (header + 32 key bytes) |
| Host: token hashing PBKDF2-SHA256 (gateway, Home Station); Telegram token in 0600 files | `docs/home-station/SECURITY.md` | DOC |
| Python `cryptography` package | available in this container (50.0.1); not a declared dependency of any component | CONFIRMED |
| No AES-CTR, no key store, no key provisioning anywhere in this repository | grep over `core host firmware gateway sdr studio home_station station_map` | CONFIRMED |

## 4. Diagnostics and debugging that touch secrets

| Path | What it exposes | Label |
|---|---|---|
| DebugLink `READ_MEM` over UART0 (programming cable) | any bytes of main SRAM 0x10000-0x57FFF and program flash, 1-1000 B per request, **no authentication** on the cable | CONFIRMED: RF `platform/hrc7000/mem_window.h:21-40`, `docs/spec/debuglink.md` §3.10. DebugLink is in lean and integration (`firmware/lean/README.md`) |
| DebugLink default | `CONFIG_DEBUGLINK ?= $(CONFIG_HOSTLINK)` | CONFIRMED: RF `config/features.mk:148` |
| Crash record | 272 B in modem SRAM 0x18007EF0; reported over UART | CONFIRMED (location); contents vs key material not analysed |
| Full flash readout | the operator holds two identical reads of the 1 MB program flash and 16 MB data flash | CONFIRMED: `docs/hardware/dm32_identity.json` "backups" |
| Studio/Home Station diagnostics ZIP | "without secrets" (Phase 12.4) | DOC |
| JTAG pins PTA0-4 kept as JTAG by the IO mux | RF `docs/spec/hardware-dm32.md` §5, §5.1 | DOC (upstream) |

## 5. Existing privacy and trust controls

- TX authorization: host-originated TX needs local arming and Remote TX permission; nothing auto-authorizes
  (`docs/architecture/TX_AUTHORIZATION.md`).
- Location: sharing off after every reboot; Station Map history off by default for real stations; export needs a
  confirmation; consent states (`docs/station-map/PRIVACY.md`).
- Home Station: loopback bind by default, token roles, expiring tokens, secrets 0600, never in DB/logs/backups
  (`docs/home-station/SECURITY.md`).
- Telegram: only allow-listed callsigns, one private chat; synthetic messages never reach a real chat.

None of these encrypts content; they control access and exposure.

## 6. Studio configuration capabilities

`m17link.cps` models a versioned codeplug (schema 2) with channels, zones, contacts, talkgroups and scan lists;
backups carry a SHA-256 digest. **Writing to a radio is not implemented** (`write_to_radio()` always refuses).
There is therefore **no existing channel through which Studio could deliver a key to a radio**. R6 (key
administration in Studio) needs a new, separately approved provisioning path; see
[KEY_MANAGEMENT_REVIEW.md](KEY_MANAGEMENT_REVIEW.md) and [INTEGRATION_REQUESTS.md](INTEGRATION_REQUESTS.md) IR-17A-05.

## 7. Persistent storage assumptions

- Data flash: writes only at ≥ 0x700000 inside RadioFoundry's areas (settings ring 0x711000-0x718FFF with CRC-32
  records, codeplug/RFKV at 0x70E000) (`docs/memory/EXTERNAL_FLASH.md` §2). M17Link's own store is disabled.
- Nothing on the radio is encrypted at rest. The SPI NOR is an external chip readable by a programmer or through the
  firmware.
- Host: SQLite files with 0600 modes; Station Map and Home Station databases are plain SQLite.

## 8. Parallel sessions

Phase 16.1 (firmware) and 16.2 (applications, CI) run in parallel. This session wrote only `docs/phase17a/` and
`research/phase17a/`. Memory figures above are the Phase 16 baseline and may change in 16.1.
