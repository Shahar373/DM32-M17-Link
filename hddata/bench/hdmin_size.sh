#!/bin/sh
# SPDX-License-Identifier: MIT
# Size of the handheld code for the DM32's CPU (C-SKY CK803S). Compiles one file; builds no firmware. $CSKY: prefix of the tool chain.
cd "$(dirname "$0")/../.." || exit 1
T=${CSKY:-firmware/_work/toolchain/opt/csky-elf/bin/csky-elf}
command -v "$T-gcc" >/dev/null || { echo "no C-SKY compiler (firmware/scripts fetch it)"; exit 77; }
D=$(mktemp -d)
printf '#include "m17l_hdmin.h"\nchar rx[sizeof(hdm_rx_t)], tx[sizeof(hdm_tx_t)], scratch[sizeof(hdm_scratch_t)];\n' > "$D/s.c"
"$T-gcc" -mcpu=ck803s -Os -std=c99 -Wall -Wextra -Werror -ffunction-sections -fstack-usage -Ihddata/c -c hddata/c/m17l_hdmin.c -o "$D/h.o" || exit 1
"$T-gcc" -mcpu=ck803s -Os -Ihddata/c -c "$D/s.c" -o "$D/s.o" || exit 1
"$T-gcc" --version | head -1
"$T-size" "$D/h.o"
"$T-nm" -S --size-sort "$D/s.o"
"$T-nm" -S --size-sort "$D/h.o" | tail -12
echo "stack per function (bytes):"; sort -t"$(printf '\t')" -k2 -nr "$D"/h.su | head -8
