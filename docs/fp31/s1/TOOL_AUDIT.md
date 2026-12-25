<!-- SPDX-License-Identifier: MIT -->
# External flashing tool: audit

**Tool:** RadioFoundry `stub/stubtool.py` with its `tools/rfoundry` package and `boards/dm32`.
Source: public repository `RadioFoundry/RadioFoundry`. Licence: MIT.
Pinned commit: `a8941a69a2bf0f6846bae4a0739b6e55ff9772f4` (the FP3 kit uses the same `stubtool.py`,
SHA-256 `171f344a7d7ce517290506c7c52c16778b1050c6b269994c2f38582d6da047f7`).

**Availability.** Not vendored. The updater takes a checkout path (`--tool`, `M17LINK_RF_TOOL`) and loads it only if
all 27 files match `updater/m17link_updater/tool_pin.json` and the loaded folders hold no other `.py` file.

**Adapter.** The updater imports the tool's functions instead of running its command line, because the command line
reports only exit code 0 or 1. The protocol and the flashing logic are the tool's; nothing was rewritten.

| Capability | Used | Note |
|---|---|---|
| Boot-ROM connect over UART0, 115200, slow-cable mode | yes | needs a power-on; the ROM window is short |
| RAM stub, protocol 7 | yes | |
| Sector CRC list | yes | compare before and after |
| LZ4-checked dump | yes | backups and the full read-back |
| Write that skips unchanged sectors and verifies | yes | then the updater reads the whole flash back again |
| Raised baud rate | **no** | `baud="off"`; unverified on the CH340 cable |
| Refusal to write an app over the maker's firmware | kept | `replace_stage` is never passed |
| Data-flash write | **not available for DM32** | hence no data-flash restore |

**Failure behaviour, as the adapter maps it.** An error the radio reports, or a read-back that differs: `failed`.
A lost or silent link after writing began: `unknown`. Before any write: `aborted`, radio unchanged. No automatic retry.

**Not covered by this tool.** The first install over the maker's firmware uses a front end from DM32-Trunking, which is
not public and has no licence file; it stays with the FP3 kit's manual procedure and was not available to this session.

**Constraints for distribution.** The tool is MIT. Codec material, factory content and backups are private and stay on
the owner's computer. Publishing firmware releases stays disabled (distribution review not done);
`sources.GitHubReleases` refuses.

**Unverified:** every behaviour on real hardware through this adapter, including whether opening the port on this
cable can key the transmitter.
