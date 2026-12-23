#!/bin/sh
# SPDX-License-Identifier: MIT
# BUILD: how much flash, RAM and stack the laboratory's HD functions need in an image WITH a transmitter. The project's build refuses that combination;
# this lifts the refusal in the review's own worktree, builds, prints the figures, deletes the image and puts the file back. NEVER for a radio.
# Needs setup.sh --build. About 3 minutes.
set -eu
H=$(cd "$(dirname "$0")/.." && pwd); T=${FP3_WT:-$H/_wt}/hdlab; P=$T/firmware/_work/pr
cd "$P"; cp config/features.mk config/features.mk.review
trap 'mv "$P/config/features.mk.review" "$P/config/features.mk"; rm -rf "$P/build/review-not-for-a-radio"' EXIT
python3 - <<'PY'
s = open("config/features.mk").read()
for a, b in (("ifneq ($(CONFIG_M17LINK_RF_LOCK)$(CONFIG_M17_VOICE)$(CONFIG_M17_STATIC_CODEC),yyy)", "ifneq ($(CONFIG_M17_VOICE)$(CONFIG_M17_STATIC_CODEC),yy)"),
             ("$(CONFIG_M17LINK_HD_RX)$(CONFIG_M17LINK_RF_LOCK)$(CONFIG_M17LINK_KISS)$(CONFIG_M17LINK_APPS)$(CONFIG_M17LINK_SHARED_POOL)$(CONFIG_M17LINK_RC23),yyyyyy",
              "$(CONFIG_M17LINK_HD_RX)$(CONFIG_M17LINK_KISS)$(CONFIG_M17LINK_APPS)$(CONFIG_M17LINK_SHARED_POOL)$(CONFIG_M17LINK_RC23),yyyyy")):
    assert s.count(a) == 1
    s = s.replace(a, b)
open("config/features.mk", "w").write(s)
PY
V=$(sh "$T/firmware/scripts/build_profiles.sh" --vars m17link-fp3-hd-lab | sed 's/CONFIG_M17LINK_RF_LOCK=y//; s/M17LINK_PROFILE=m17link-fp3-hd-lab/M17LINK_PROFILE=review-not-for-a-radio/')
# shellcheck disable=SC2086
for g in "" stack-check; do make -s BOARD=dm32 BUILD=build/review-not-for-a-radio CSKY_GCC_DIR="$T/firmware/_work/toolchain/opt/csky-elf/bin/" $V $g 2>&1 | grep -E "FLASH:|RAM:|error|^  [a-zA-Z-]+ +(ok|FAIL)|every task" || true; done
