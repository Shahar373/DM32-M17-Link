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

# Phase 19B: one more test program per area, each built the same three ways (P19B lists them)
P19B := phase19b_conv phase19b_search phase19b_quick
P19B_BINS := $(foreach t,$(P19B),$(OUT)/$(t)_san $(OUT)/$(t)_long $(OUT)/$(t)_o2)

# Phase 19B.4: the storage adapter on the Phase 18A record model (SIMULATION; research/storage/lib, read only)
SL := $(ROOT)/research/storage/lib
SA := $(ROOT)/tools/messenger-simulator/storage_adapter
STORE_SRCS := $(SA)/m17l_m17m.c $(SL)/m17s.c $(SL)/m17s_model.c $(SL)/m17s_sim.c $(ROOT)/research/storage/integration/m17a.c
STORE_CF := -I $(SL) -I $(SA) -I $(ROOT)/research/storage/integration
STORE_BINS := $(OUT)/store_san $(OUT)/store_long $(OUT)/store_o2

run: $(OUT)/conv_san $(OUT)/conv_long $(OUT)/conv_o2 $(P19B_BINS) $(STORE_BINS)
	$(OUT)/conv_san
	$(OUT)/conv_long
	$(OUT)/conv_o2
	@for b in $(P19B_BINS) $(STORE_BINS); do echo $$b; $$b || exit 1; done

$(OUT)/store_san: test_phase19b_store.c $(SRCS) $(STORE_SRCS) $(SA)/m17l_m17m.h
	@mkdir -p $(OUT)
	@$(CC) $(CFLAGS) $(STORE_CF) $(SAN) $< $(SRCS) $(STORE_SRCS) -o $@
$(OUT)/store_long: test_phase19b_store.c $(SRCS) $(STORE_SRCS) $(SA)/m17l_m17m.h
	@mkdir -p $(OUT)
	@$(CC) $(CFLAGS) $(STORE_CF) $(SAN) $(LONG) $< $(SRCS) $(STORE_SRCS) -o $@
$(OUT)/store_o2: test_phase19b_store.c $(SRCS) $(STORE_SRCS) $(SA)/m17l_m17m.h
	@mkdir -p $(OUT)
	@$(CC) $(CFLAGS) $(STORE_CF) -O2 $< $(SRCS) $(STORE_SRCS) -o $@

$(OUT)/%_san: test_%.c $(SRCS) $(A)/m17l_conv.h
	@mkdir -p $(OUT)
	@$(CC) $(CFLAGS) $(SAN) $< $(SRCS) -o $@
$(OUT)/%_long: test_%.c $(SRCS) $(A)/m17l_conv.h
	@mkdir -p $(OUT)
	@$(CC) $(CFLAGS) $(SAN) $(LONG) $< $(SRCS) -o $@
$(OUT)/%_o2: test_%.c $(SRCS) $(A)/m17l_conv.h
	@mkdir -p $(OUT)
	@$(CC) $(CFLAGS) -O2 $< $(SRCS) -o $@

$(OUT)/conv_san: test_m17l_conv.c $(SRCS) $(A)/m17l_conv.h
	@mkdir -p $(OUT)
	@$(CC) $(CFLAGS) $(SAN) test_m17l_conv.c $(SRCS) -o $@
$(OUT)/conv_long: test_m17l_conv.c $(SRCS) $(A)/m17l_conv.h
	@mkdir -p $(OUT)
	@$(CC) $(CFLAGS) $(SAN) $(LONG) test_m17l_conv.c $(SRCS) -o $@
$(OUT)/conv_o2: test_m17l_conv.c $(SRCS) $(A)/m17l_conv.h
	@mkdir -p $(OUT)
	@$(CC) $(CFLAGS) -O2 test_m17l_conv.c $(SRCS) -o $@

.PHONY: run

# HOST timing of a Chats redraw's work at the store's maximum (not the radio's time)
bench: bench_m17l_conv.c $(SRCS) $(A)/m17l_conv.h
	@mkdir -p $(OUT)
	@$(CC) $(CFLAGS) -Os bench_m17l_conv.c $(SRCS) -o $(OUT)/conv_bench
	$(OUT)/conv_bench

.PHONY: bench
