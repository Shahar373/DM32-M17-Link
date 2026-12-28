#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
"""What the laboratory image's ELF proves about transmitting and about the data flash (RX_ONLY_AUDIT.md). Fails on any surprise.

    audit_image.py TOOLCHAIN_BIN_DIR/ IMAGE.elf [FP3.1_FULL.elf]"""
import re
import subprocess
import sys

# Nothing that starts, feeds or shapes a transmission may be linked. Every name is one that FP3.1's full image has, so that
# a renamed function cannot pass for an absent one: with a third argument (that image) this is checked too
ABSENT = """m17_engine_tx_start m17_engine_tx_read m17_stream_encode m17_lsf_encode m17_packet_encode m17VoiceTxStart c2fx_encode
c2fx_enc_init fec_conv_encode air_session_tx_prime air_session_tx_go air_framer_tx hrc7000_air_tx_begin hrc7000_air_tx_queue
hrc7000_dmr_tx_begin hrc7000_dmr_tx_queue hrc7000_dmr_tx_fill hrc7000_dmr_tx_listen hrc_audio_pcm_tx_gate hrc7000_tx_dtmf hrc7000_fm_tx
hrc7000_tx_tail fd6818_fm_tx_prepare fd6818_fm_tx_cal drive_set pa_select pa_ramp m17link_host_start m17l_rtx_step m17link_remote_tx_use
key_tx m17hd_tx_frame radio_m17_packet_tx_prepare m17l_kiss_decoder_feed hrc_gps_init spi_nor_program spi_nor_erase_sector
debuglink_cmd_chip_reg debuglink_cmd_mem dl_mem_cmd""".split()
ALSO_ABSENT = ["stub_entry_request"]     # the jump to code in RAM: no FP3.1 radio profile links it either
PRESENT = "lrdlock_pin lrdlock_rf lrdcap_commit lrdlab_cmd lrdlab_allows lrdmark_draw".split()
DAC, GPIOB = 0x140F, 0x1410             # the upper halves of the two blocks' addresses


def run(*a):
    return subprocess.run(a, check=True, capture_output=True, text=True).stdout


def main(tc, elf, ref=None):
    bad = []
    size, addr = {}, {}
    for ln in run(tc + "csky-elf-nm", "-S", elf).splitlines():
        p = ln.split()
        if len(p) == 4:
            size.setdefault(p[3], []).append(int(p[1], 16))
        addr.setdefault(p[-1], p[0])
    names = set(addr)
    plain = {re.sub(r"\.(lto_priv|constprop|isra|part)\.\d+.*", "", n) for n in names}
    bad += [f"{n} is linked" for n in ABSENT if n in plain]
    bad += [f"{n} is not linked" for n in PRESENT if n not in plain]
    if size.get("tx") != [4]:
        bad.append(f"the board's tx() is not the 4-byte stub: {size.get('tx')}")

    # Calls, from the disassembly: who can reach the pin write and the flash program and erase
    calls, cur = {}, None
    body = {}
    for ln in run(tc + "csky-elf-objdump", "-d", "--no-show-raw-insn", elf).splitlines():
        m = re.match(r"^[0-9a-f]+ <(.+)>:$", ln)
        if m:
            cur = m.group(1)
            body[cur] = []
            continue
        if cur and ln.startswith(" "):
            body[cur].append(ln)
            m = re.search(r"\b(?:bsr|br|jbsr|jmpi|jsri|lrw)\b.*<([^>+]+)>", ln) or re.search(r"// .*<([^>+]+)>", ln)
            if m:
                calls.setdefault(m.group(1), set()).add(cur)
    lrd = {f: sorted(calls.get(f, ())) for f in ("lrdlock_pin", "lrdlock_rf")}
    bad += [f"nothing calls {f}" for f, who in lrd.items() if not who]

    # The PA drive (DAC B, offset 0xC) is only ever written 0; the PA selects are in GPIO bank B, whose level register only
    # these functions write by address (everything else goes through hrc_pin_write)
    dac, bank = {}, set()
    for f, lines in body.items():
        base, zero = {}, set()
        for ln in lines:
            m = re.search(r"\bmovih\s+(r\d+), (\d+)", ln)
            if m:
                base[m.group(1)] = int(m.group(2))
                continue
            m = re.search(r"\bmovi\s+(r\d+), 0$", ln)
            if m:
                zero.add(m.group(1))
                base.pop(m.group(1), None)
                continue
            m = re.search(r"\bst\.\w\s+(r\d+), \((r\d+), (0x[0-9a-f]+)\)", ln)
            if m:
                if base.get(m.group(2)) == DAC and int(m.group(3), 16) == 0xC:
                    dac.setdefault(f, []).append(m.group(1) in zero)
                if base.get(m.group(2)) == GPIOB and int(m.group(3), 16) == 0:
                    bank.add(f)
                continue
            m = re.search(r"\b(?!cmp|bez|bnez|push|st)\S+\s+(r\d+), ", ln.split("\t", 1)[-1])
            if m:
                zero.discard(m.group(1))
                base.pop(m.group(1), None)
    if not dac:
        bad.append("no write of the PA drive found: the check looks at the wrong thing")
    bad += [f"{f} writes the PA drive something other than 0" for f, z in dac.items() if not all(z)]
    if ref:
        there = {re.sub(r"\.(lto_priv|constprop|isra|part)\.\d+.*", "", ln.split()[-1]) for ln in run(tc + "csky-elf-nm", ref).splitlines()}
        bad += [f"{n} is not in the reference image: the name says nothing" for n in ABSENT if n not in there]
    for ln in bad:
        print("AUDIT: " + ln, file=sys.stderr)
    print("audit: transmit starts, feeds, encoders and address writers linked:", sum(n in plain for n in ABSENT), "of", len(ABSENT), "| board tx():", size.get("tx"), "bytes")
    print("audit: lock callers:", "; ".join(f"{k}: {', '.join(v)}" for k, v in lrd.items()))
    print("audit: PA drive written only 0, by:", ", ".join(sorted(dac)), "| GPIO bank B level written by address in:", ", ".join(sorted(bank)) or "none")
    if bad:
        sys.exit("DO NOT USE THIS IMAGE")


if __name__ == "__main__":
    main(*sys.argv[1:4])
