# SPDX-License-Identifier: MIT
# Phase 19A messenger view model tests (HOST). make -C tests/messenger-ui [run]
# Built three ways: the default store under ASan and UBSan, the long-message store (160 B, 12 x 48 quick replies),
# and -O2 with every warning an error.
ROOT := $(abspath ../..)
A := $(ROOT)/firmware/apps
SRCS := $(A)/m17l_conv.c $(A)/m17l_vd.c $(A)/m17l_msgr.c $(A)/m17l_quick.c $(A)/m17l_qsync.c $(A)/m17l_lq.c \
	$(A)/m17l_store.c $(A)/m17l_log.c $(A)/m17l_lt.c $(A)/m17l_scope.c $(A)/m17l_apps.c
CC ?= cc
OUT ?= $(ROOT)/build/messenger-ui
CFLAGS := -std=c11 -Wall -Wextra -Werror -I $(A)
LONG := -DM17L_MSGR_TEXT=160u -DM17L_MSGR_QUICK=12u -DM17L_MSGR_QUICK_LEN=48u
SAN := -g -fsanitize=address,undefined -fno-sanitize-recover=all

run: $(OUT)/conv_san $(OUT)/conv_long $(OUT)/conv_o2
	$(OUT)/conv_san
	$(OUT)/conv_long
	$(OUT)/conv_o2

$(OUT)/conv_san: test_m17l_conv.c $(SRCS) $(A)/m17l_conv.h
	@mkdir -p $(OUT)
	$(CC) $(CFLAGS) $(SAN) test_m17l_conv.c $(SRCS) -o $@
$(OUT)/conv_long: test_m17l_conv.c $(SRCS) $(A)/m17l_conv.h
	@mkdir -p $(OUT)
	$(CC) $(CFLAGS) $(SAN) $(LONG) test_m17l_conv.c $(SRCS) -o $@
$(OUT)/conv_o2: test_m17l_conv.c $(SRCS) $(A)/m17l_conv.h
	@mkdir -p $(OUT)
	$(CC) $(CFLAGS) -O2 test_m17l_conv.c $(SRCS) -o $@

.PHONY: run

# HOST timing of a Chats redraw's work at the store's maximum (not the radio's time)
bench: bench_m17l_conv.c $(SRCS) $(A)/m17l_conv.h
	@mkdir -p $(OUT)
	$(CC) $(CFLAGS) -Os bench_m17l_conv.c $(SRCS) -o $(OUT)/conv_bench
	$(OUT)/conv_bench

.PHONY: bench
