#!/bin/sh
# SPDX-License-Identifier: MIT
# Phase 5B research: per-function and per-call profile of the c2fx / c2x1600 codecs on the soft-float ARM proxy
# (Thumb-2, ARMv7-A, no FPU) under qemu-arm, one instruction per translation block. As with arm_proxy.sh these are
# instruction counts on another architecture: they rank code paths and show where the work is. They are NOT C-SKY
# cycle counts and NOT radio timings.
#
# Per call: the harness (codec_main.c, -DPROFILE_MARKS) brackets each timed codec call with two empty functions; the
# instructions between them are one call. For 1600 that is one 20 ms half, so the peak shown is the worst half seen.
# Per function: self instructions (the trace names the function of each instruction), inside timed calls only.
#
# Input: hts1a, hts2a and kristoff (Codec 2 test speech, 11 s) and the reference encoder's bit-streams of them.
# Output (PROF_OUT, default _work/arm): profile.tsv (per call) and profile-<op>.tsv (per function).
# Usage: FRAMES=100 OPS="DEC1600 ENC1600 DEC3200 ENC3200" TAG=after cross/arm_profile.sh
set -eu
HERE=$(cd "$(dirname "$0")/.." && pwd)
W=${C2R_WORK:-$HERE/_work}
N=${FRAMES:-100}
OPS=${OPS:-DEC1600 ENC1600 DEC3200 ENC3200}
TAG=${TAG:-now}
CC=${ARM_CC:-arm-linux-gnueabi-gcc}
C=$W/c2fx; OUT=${PROF_OUT:-$W/arm}; mkdir -p "$OUT"
command -v qemu-arm > /dev/null && command -v "$CC" > /dev/null || { echo "needs qemu-arm and $CC" >&2; exit 2; }
SPEECH=$OUT/speech11s.raw
cat "$W/codec2/raw/hts1a.raw" "$W/codec2/raw/hts2a.raw" "$W/codec2/raw/kristoff.raw" > "$SPEECH"
"$W/host/c2bench" enc ref 3200 "$SPEECH" "$OUT/speech.c3200" 2> /dev/null
"$W/host/c2bench" enc ref 1600 "$SPEECH" "$OUT/speech.c1600" 2> /dev/null
list() { (cd "$C" && make -s -f - print <<MK
include c2fx.mk
print:
	@echo \$($1)
MK
); }
FX="$(for s in $(list C2FX_SRCS_DECODER) $(list C2FX_SRCS_DSP) $(list C2FX_SRCS_ENCODER); do echo "$C/$s"; done) $(ls "$HERE"/c2x1600/c2x1600*.c)"
INC="-I$C/include -I$C/src -I$C/src/dsp -I$C/src/tables -I$HERE/c2x1600"
# -fno-inline-functions-called-once and no -flto: keep the larger kernels as their own functions in the profile.
FL="-static -O2 -mthumb -march=armv7-a -mfloat-abi=soft -std=gnu99 -w -DINPUT_FILES -DNDEBUG -DPROFILE_MARKS -fno-inline-functions-called-once"
[ -f "$OUT/profile.tsv" ] || printf 'tag\top\tcalls\tinsn_avg\tinsn_peak\n' > "$OUT/profile.tsv"
for op in $OPS; do
	bin=$OUT/prof-$op
	# shellcheck disable=SC2086
	"$CC" $FL -DCFG_FX1600 -DRUN_$op -DFRAMES=$N $INC -o "$bin" "$HERE/cross/codec_main.c" $FX -lm
	syms=$OUT/prof-$op.syms
	arm-linux-gnueabi-nm -n --defined-only "$bin" | awk '$2 ~ /^[tTwW]$/' > "$syms"
	# Thumb function symbols carry bit 0 set; the traced PC does not
	at() { python3 -c 'import sys
for l in open(sys.argv[1]):
    a, _, n = l.split()[:3]
    if n == sys.argv[2]: print("%x" % (int(a, 16) & ~1))' "$syms" "$1"; }
	b=$(at prof_mark_begin); e=$(at prof_mark_end)
	fifo=$OUT/prof.fifo; rm -f "$fifo"; mkfifo "$fifo"
	# Trace line: "Trace 0: 0xHOST [flags/GUEST_PC/...] name"; the name can be cut short, so count by PC.
	awk -v pcs="$OUT/prof-$op.pcs" -v tag="$TAG" -v op="$op" -v all="$OUT/profile.tsv" -v b="$b" -v e="$e" '
		$1 != "Trace" { next }
		{ split($4, a, "/"); pc = tolower(a[2]); sub(/^0+/, "", pc) }
		pc == b { if (!inside) { inside = 1; n = 0 } next }
		pc == e { if (inside) { inside = 0; calls++; tot += n; if (n > peak) peak = n } next }
		inside { n++; self[pc]++ }
		END {
			for (k in self) printf "%s\t%d\n", k, self[k] > pcs
			printf "%s\t%s\t%d\t%.0f\t%d\n", tag, op, calls, tot / calls, peak >> all
		}' < "$fifo" &
	qemu-arm -one-insn-per-tb -d exec,nochain -D "$fifo" "$bin" "$SPEECH" "$OUT/speech.c3200" "$OUT/speech.c1600" > /dev/null || true
	wait; rm -f "$fifo"
	calls=$(tail -1 "$OUT/profile.tsv" | cut -f3)
	python3 - "$syms" "$OUT/prof-$op.pcs" "$calls" > "$OUT/profile-$op.tsv" <<'PY'
import bisect, sys
addr, name = [], []
for line in open(sys.argv[1]):
    a, _, n = line.split()[:3]
    addr.append(int(a, 16) & ~1); name.append(n)
order = sorted(range(len(addr)), key=addr.__getitem__)
addr = [addr[i] for i in order]; name = [name[i] for i in order]
self = {}
for line in open(sys.argv[2]):
    pc, c = line.split()
    i = bisect.bisect_right(addr, int(pc, 16)) - 1
    f = name[i] if i >= 0 else "?"
    self[f] = self.get(f, 0) + int(c)
calls = int(sys.argv[3]); tot = sum(self.values())
print("function\tinsn_per_call\tshare")
for f, c in sorted(self.items(), key=lambda x: -x[1]):
    print(f"{f}\t{c / calls:.0f}\t{c / tot:.4f}")
PY
	tail -1 "$OUT/profile.tsv"
done
