# SPDX-License-Identifier: MIT
# The voice quality harness's c2fx tool, built from the pinned c2fx (the source lists come from its own c2fx.mk).
#   make C2FX=/path/to/third_party/c2fx        (default: $RFOUNDRY_THIRD_PARTY/c2fx)
C2FX ?= $(RFOUNDRY_THIRD_PARTY)/c2fx
include $(C2FX)/c2fx.mk
SRCS := $(addprefix $(C2FX)/,$(C2FX_SRCS_DECODER) $(C2FX_SRCS_ENCODER) $(C2FX_SRCS_DSP))
OUT ?= ../../build/voice_quality
$(OUT)/c2fx_tool: c2fx_tool.c $(SRCS)
	@mkdir -p $(OUT)
	$(CC) -std=c99 -O2 -Wall -Wextra -I$(C2FX)/include $(addprefix -I$(C2FX)/,$(C2FX_INCLUDE_DIRS)) -o $@ c2fx_tool.c $(SRCS)
