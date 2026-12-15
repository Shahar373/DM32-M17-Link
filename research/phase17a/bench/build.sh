#!/bin/sh
# SPDX-License-Identifier: MIT
# Phase 17A research build: every library variant behind the same adapter.
#   host : x86-64 executables (KAT, cross-check, timing)            -> _work/host/<variant>
#   csky : ck803s objects, partial link with --gc-sections, sizes    -> _work/csky/<variant>.o (+ .su stack files)
# Sources come from fetch_libs.sh (pinned in libs.lock). Nothing here is part of any firmware build.
# CSKY_BIN: directory of csky-elf-gcc (firmware/scripts/fetch_toolchain.sh, digest checked against upstream.lock).
set -eu
HERE=$(cd "$(dirname "$0")" && pwd)
W=${BENCH_WORK:-$HERE/_work}
S=$W/src
MODE=${1:-host}
CSKY_BIN=${CSKY_BIN:-}

HOST_CC=${HOST_CC:-gcc}
HOST_CFLAGS="-O2 -std=c99 -Wall -Wno-unused-function"
CSKY_CFLAGS="-mcpu=ck803s -mno-high-registers -msoft-float -Os -std=c99 -ffunction-sections -fdata-sections -fstack-usage -Wall -Wno-unused-function"

variants="mbedtls_default mbedtls_rom mbedtls_rom_fewer bearssl_ct bearssl_small bearssl_big wolf_default wolf_small wolf_bitsliced tinyaes"

srcs_for() {  # prints: <defines/includes> | <source files>
	case $1 in
	mbedtls_*)
		cfg=$(echo "$1" | sed 's/^mbedtls_/mbedtls_ctr_/')
		echo "-DP17A_VARIANT=\"-$cfg\" -DMBEDTLS_CONFIG_FILE=\"$HERE/config/$cfg.h\" -I$S/mbedtls/include -I$S/mbedtls/library|$HERE/adapt_mbedtls.c $S/mbedtls/library/aes.c $S/mbedtls/library/platform_util.c"
		;;
	bearssl_*)
		impl=${1#bearssl_}
		files="$S/bearssl/src/symcipher/aes_${impl}_enc.c $S/bearssl/src/symcipher/aes_${impl}_ctr.c $S/bearssl/src/symcipher/aes_common.c"
		[ "$impl" = ct ] && files="$S/bearssl/src/symcipher/aes_ct.c $files"
		for c in dec32be enc32be dec32le enc32le ccopy; do files="$files $S/bearssl/src/codec/$c.c"; done
		echo "-DBR_IMPL=$impl -I$S/bearssl/inc -I$S/bearssl/src|$HERE/adapt_bearssl.c $files"
		;;
	wolf_*)
		v=${1#wolf_}; d=""
		[ "$v" = small ] && d="-DP17A_WOLF_SMALL"
		[ "$v" = bitsliced ] && d="-DP17A_WOLF_BITSLICED"
		echo "$d -DP17A_VARIANT=\"-$v\" -DWOLFSSL_USER_SETTINGS -I$HERE/config/wolfssl -I$S/wolfssl|$HERE/adapt_wolfcrypt.c $S/wolfssl/wolfcrypt/src/aes.c $S/wolfssl/wolfcrypt/src/memory.c $S/wolfssl/wolfcrypt/src/wc_port.c $S/wolfssl/wolfcrypt/src/error.c $S/wolfssl/wolfcrypt/src/logging.c"
		;;
	tinyaes)
		echo "-DAES256=1 -DCTR=1 -DCBC=0 -DECB=0 -I$S/tinyaes|$HERE/adapt_tinyaes.c $S/tinyaes/aes.c"
		;;
	esac
}

mkdir -p "$W/host" "$W/csky"
for v in ${VARIANTS:-$variants}; do
	spec=$(srcs_for "$v"); flags=${spec%%|*}; files=${spec#*|}
	if [ "$MODE" = host ]; then
		# shellcheck disable=SC2086
		$HOST_CC $HOST_CFLAGS -I"$HERE" $flags -o "$W/host/$v" "$HERE/bench.c" $files -lm && echo "built host/$v"
	else
		[ -x "$CSKY_BIN/csky-elf-gcc" ] || { echo "set CSKY_BIN" >&2; exit 2; }
		od="$W/csky/$v.d"; rm -rf "$od"; mkdir -p "$od"
		objs=""
		for f in $files; do
			o="$od/$(basename "$f" .c).o"
			# shellcheck disable=SC2086
			(cd "$od" && "$CSKY_BIN/csky-elf-gcc" $CSKY_CFLAGS -I"$HERE" $flags -c "$f" -o "$o")
			objs="$objs $o"
		done
		# keep only what the adapter's three entry points reach (libc memcpy/memset/memmove stay undefined: the
		# firmware already links them)
		# shellcheck disable=SC2086
		"$CSKY_BIN/csky-elf-ld" -r --gc-sections -e p17a_ctr -u p17a_init -u p17a_ctr -u p17a_wipe -u p17a_ctx_size \
			-o "$W/csky/$v.o" $objs
		echo "built csky/$v.o"
	fi
done
