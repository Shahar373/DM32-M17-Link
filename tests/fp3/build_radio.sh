#!/bin/sh
# SPDX-License-Identifier: MIT
# libradio.so: one whole radio of a profile (default m17link-fp3-full) on this computer (radio_core.c). Usage:
#   M17LINK_FW_TREE=<prepared tree> sh tests/fp3/build_radio.sh [out-dir]
# The switches are the ones the profile's image is compiled with, except what only the board's hardware needs. Nothing here is flashed
set -eu
N=$(cd "$(dirname "$0")" && pwd); ROOT=$(cd "$N/../.." && pwd); T=${M17LINK_FW_TREE:-$ROOT/firmware/_work/pr}; T=$(cd "$T" && pwd); P=${RADIO_PROFILE:-m17link-fp3-full}
O=${1:-$ROOT/research/m17link-hd-voice-data/_work/native}; W=$O/radio.obj; mkdir -p "$W"; C=$T/core; H=$T/tests/host
make -s -C "$H" out/gen/tr_keys.h 2>/dev/null || python3 "$T/tools/i18n.py" --gen "$H/out/gen/lang_tables.h"
vars="$("$ROOT/firmware/scripts/build_profiles.sh" --vars "$P") ${RADIO_EXTRA:-}"	# RADIO_EXTRA: features that RadioFoundry's radio core test (the fake board) cannot do without
# shellcheck disable=SC2086
(cd "$T" && make -Bn BOARD=dm32 BUILD=build/flags CSKY_GCC_DIR=/nonexistent/ $vars 2>/dev/null) | grep -- "-c -o [^ ]*m17_air\.o\|m17_air\.c" | head -1 | tr ' ' '\n' | sed -n 's/^-D/-D/p' |
	grep -v "RFOUNDRY_\|PROFILE_NAME\|CONFIG_CRASH\|CONFIG_WATCHDOG\|CONFIG_FAULT\|TASK_STACK\|CONFIG_DISPLAY\|HRC_\|CONFIG_BATTERY_SAVE\|CONFIG_SUPPORT\|CONFIG_THERMAL\|CONFIG_SFR=\|CONFIG_HOTSPOT" | sort -u > "$W/defs"
[ -s "$W/defs" ] || { echo "no flags for $P" >&2; exit 1; }
src=$(cd "$H" && make -pn 2>/dev/null | sed -n 's/^RCM17 := //p' | head -1 | tr ' ' '\n' | grep '\.c$' | grep -v radioCoreTest | sed "s|^\.\./\.\./|$T/|; s|^sim/|$H/sim/|; s|^\([a-z]\)|$H/\1|" | grep -v ui_svc_position)
src="$src $T/third_party/c2fx/src/dsp/c2fx_exp2_tab.c $C/m17/m17Voice.c $C/air/air_softmodem.c $C/radio/m17link_tx_guard.c $C/radio/m17link_csma_diag.c $C/codeplug/m17link_chguard.c"
for d in "$C/m17hd" "$C/mbe" "$T/third_party/c2fx/src" "$T/third_party/c2fx/src/tables" "$T/m17link_codec" "$T/m17link_apps"; do src="$src $(ls "$d"/*.c 2>/dev/null || true)"; done
src="$src $C/ui/m17h_text.c"
! grep -q "^-DCONFIG_M17LINK_ROLE_AUTO=1" "$W/defs" || src="$src $C/m17link/m17link_autorole.c $C/support/sha256.c"	# FP3.1
! grep -q "^-DCONFIG_M17LINK_CPS_GATE=1" "$W/defs" || src="$src $C/cps/cps_gate.c"	# the write gate's prototype
for f in m17link_rf m17link_hd_svc kiss m17_tnc m17link_port m17link_prefs m17link_role; do src="$src $C/m17link/$f.c"; done
grep -v "^-DHAL_VOCODER" "$W/defs" | tr '\n' ' ' > "$W/flags"
fl="-std=gnu11 -O1 -g -fPIC -fgnu89-inline -w -Werror=implicit-function-declaration -D__attribute__(x)= -U_FORTIFY_SOURCE -DCONFIG_SFR=1 -DC2FX_EXTERNAL_DSP -DHAL_VOCODER_LEND_BYTES=0x3000 -DHAL_BOARD_HOST=1 -I$N/stubs -I$C -I$T -I$H -I$H/out/gen -I$H/stubs/m17_bench_rtos -I$T/hal -I$T/drivers -I$T/m17link_apps -I$C/m17hd -I$C/m17link -I$C/m17 -I$T/third_party/c2fx/include -I$T/third_party/c2fx/src -I$T/third_party/c2fx/src/dsp -I$T/third_party/c2fx/src/tables -I$T/m17link_codec"
printf '%s\n' "$N/radio_core.c" $src | sort -u | grep . | grep -v '/mbe2400\.c' > "$W/src"
export W fl; rm -f "$W"/*.o "$W/log"
xargs -P "$(nproc)" -I{} sh -c 'f=$(cat "$W/flags" | sed "s/\\\\//g"); o=$W/$(echo {} | md5sum | cut -c1-12).o; eval "cc $(echo "$fl" | sed "s/-D__attribute__(x)=/\"-D__attribute__(x)=\"/") $f -c -o $o {}" 2>>"$W/log" || echo "FAILED {}" >> "$W/log"' < "$W/src"
if grep -q "FAILED\|error" "$W/log"; then grep "error\|FAILED" "$W/log" | head -${ERRS:-40}; exit 1; fi
cc -shared -Wl,-z,defs -Wl,-Bsymbolic -o "$O/libradio.so" "$W"/*.o -lm 2>&1 | grep -o "undefined reference to.*\|multiple definition of [^;]*" | sort | uniq -c | sort -rn | head -${ERRS:-90}
[ -f "$O/libradio.so" ] && echo "built $O/libradio.so"
