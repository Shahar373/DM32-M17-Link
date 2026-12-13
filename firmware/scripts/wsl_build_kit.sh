#!/bin/sh
# SPDX-License-Identifier: MIT
# Build kit for Windows (WSL 2, Ubuntu 24.04) or any Linux: one command from a pinned commit to verified local images.
#
#   firmware/scripts/wsl_build_kit.sh --commit SHA [--branch NAME] [--relink] [--export DIR] [--install-deps]
#
# What it does, in order (docs/development/WSL_BUILD.md):
#   1. checkout   fetch NAME (default claude/stoic-goldberg-go1z0c) and check out SHA, detached; refuses a dirty tree
#                 and refuses to go on unless HEAD is exactly SHA afterwards
#   2. deps       checks the tools it needs (with --install-deps: apt-get installs them, asking sudo)
#   3. toolchain  fetch_toolchain.sh and fetch_radiofoundry.sh: pinned SHAs and sha256 from firmware/upstream.lock
#   4. build      build_profiles.sh m17link-daily m17link-experimental (TX guard, 1600 and KISS link checks)
#   5. SHA-256    SHA256SUMS.txt of both images
#   6. stack      RadioFoundry's static stack check per profile; any task that does not fit stops the kit
#   7. preflight  m17link_preflight.py --firmware DIR --release-only --rxtx: offline file checks (size below the
#                 stock-codec slot, TX guard, RX+TX profile); it reads files only
#   8. relink     with --relink: make_relink_kit.sh for m17link-daily; it must reproduce the image bit for bit
#   9. export     images, maps, SHA256SUMS, logs and BUILD_INFO.txt to DIR (default: /mnt/c/m17link/build-<sha12>
#                 under WSL, else ~/m17link-build-<sha12>)
#
# It never flashes, never opens a serial port, never talks to a radio and never transmits. Installing is the
# operator-approved procedure in docs/release/OPERATOR_VALIDATION.md, after the NRF-049 backups of
# docs/hardware/RECOVERY.md (DM32-Trunking's procedure) are made and verified.
#
# The images link c2fx, whose Codec 2 table licence is unresolved (docs/development/CODEC2_LICENCE_PATHS.md): they are
# for your own radio. Do not publish or share them.
set -eu

HERE=$(cd "$(dirname "$0")/.." && pwd)          # firmware/
ROOT=$(cd "$HERE/.." && pwd)
BRANCH=claude/stoic-goldberg-go1z0c
COMMIT=
RELINK=0
EXPORT=
INSTALL_DEPS=0
PROFILES="m17link-daily m17link-experimental"

die() { echo "wsl_build_kit: $*" >&2; exit 1; }
step() { echo; echo "==== $*"; }

while [ $# -gt 0 ]; do
	case "$1" in
	--commit) COMMIT=${2:?}; shift 2 ;;
	--branch) BRANCH=${2:?}; shift 2 ;;
	--relink) RELINK=1; shift ;;
	--export) EXPORT=${2:?}; shift 2 ;;
	--install-deps) INSTALL_DEPS=1; shift ;;
	-h|--help) sed -n '3,27p' "$0"; exit 0 ;;
	*) die "unknown argument $1 (see --help)" ;;
	esac
done
[ -n "$COMMIT" ] || die "--commit SHA is required: build only the commit that was tested (docs/development/WSL_BUILD.md)"
case "$COMMIT" in *[!0-9a-f]*) die "--commit wants a hexadecimal SHA" ;; esac
[ ${#COMMIT} -ge 12 ] || die "--commit wants at least 12 hex digits"

cd "$ROOT"
case "$ROOT" in /mnt/[a-z]/*) echo "warning: the checkout is under $ROOT (a Windows drive): builds are slow and file modes break; clone into ~" ;; esac

step "1. checkout $BRANCH at $COMMIT"
[ -z "$(git status --porcelain --untracked-files=no)" ] || die "the working tree has changes: commit or stash them first"
git fetch origin "$BRANCH"
git checkout -q --detach "$COMMIT"
HEAD=$(git rev-parse HEAD)
case "$HEAD" in "$COMMIT"*) ;; *) die "HEAD is $HEAD, not $COMMIT" ;; esac
git merge-base --is-ancestor "$HEAD" FETCH_HEAD || die "$COMMIT is not on origin/$BRANCH"
SHORT=$(echo "$HEAD" | cut -c1-12)
echo "HEAD $HEAD (on origin/$BRANCH)"

step "2. dependencies"
need="gcc make git curl python3 cmake sha256sum"
missing=
for t in $need; do command -v "$t" >/dev/null 2>&1 || missing="$missing $t"; done
if [ -n "$missing" ]; then
	if [ "$INSTALL_DEPS" = 1 ]; then
		sudo apt-get update && sudo apt-get install -y build-essential git curl python3 cmake zlib1g-dev coreutils
	else
		die "missing:$missing (run again with --install-deps, or: sudo apt-get install -y build-essential git curl python3 cmake zlib1g-dev)"
	fi
fi
echo "ok: $need"

W=${M17LINK_FW_WORK:-$HERE/_work}
TREE=${M17LINK_FW_TREE:-$W/pr}
export M17LINK_FW_WORK="$W" M17LINK_FW_TREE="$TREE"

step "3. toolchain and RadioFoundry (pinned)"
[ -x "$W/toolchain/opt/csky-elf/bin/csky-elf-gcc" ] || "$HERE/scripts/fetch_toolchain.sh"
[ -d "$TREE/.git" ] || "$HERE/scripts/fetch_radiofoundry.sh"
# a tree patched by another commit's overlays is reset (build_profiles.sh applies this commit's overlays once)
(cd "$TREE" && git checkout -q -- . && git clean -fdxq -e build/)

step "4. build $PROFILES"
LOGS=$(mktemp -d)
"$HERE/scripts/build_profiles.sh" $PROFILES 2>&1 | tee "$LOGS/build.log"
grep -q "DO NOT\|not linked\|error" "$LOGS/build.log" && die "build checks failed (see above)"

step "5. SHA-256"
: > "$LOGS/SHA256SUMS.txt"
for p in $PROFILES; do
	b="$TREE/build/m17link-$p/rfoundry_dm32.bin"
	[ -f "$b" ] || die "no image for $p"
	(cd "$(dirname "$b")" && sha256sum rfoundry_dm32.bin) | sed "s|rfoundry_dm32.bin|$p/rfoundry_dm32.bin|" >> "$LOGS/SHA256SUMS.txt"
done
cat "$LOGS/SHA256SUMS.txt"

step "6. stack check"
GT=$(git log -1 --format=%ct)
for p in $PROFILES; do
	v=$("$HERE/scripts/build_profiles.sh" --vars "$p")
	(cd "$TREE" && make -s BOARD=dm32 BUILD="build/m17link-$p" CSKY_GCC_DIR="$W/toolchain/opt/csky-elf/bin/" \
		RFOUNDRY_GIT_TIME="$GT" BUILD_SOURCE=fork BUILD_SOURCE_REPO=Shahar373/DM32-M17-Link $v stack-check) \
		> "$LOGS/stack-$p.txt" 2>&1 || { cat "$LOGS/stack-$p.txt"; die "stack check failed for $p"; }
	grep -E "^  [a-zA-Z]" "$LOGS/stack-$p.txt" | sed "s/^/$p: /"
done

step "7. offline preflight (files only)"
for p in $PROFILES; do
	python3 "$ROOT/tools/preflight/m17link_preflight.py" --firmware "$TREE/build/m17link-$p" --release-only --rxtx \
		--json "$LOGS/preflight-$p.json" > "$LOGS/preflight-$p.txt" 2>&1 || { cat "$LOGS/preflight-$p.txt"; die "preflight NO-GO for $p"; }
	tail -n 3 "$LOGS/preflight-$p.txt" | sed "s/^/$p: /"
done

if [ "$RELINK" = 1 ]; then
	step "8. LGPL relink kit (m17link-daily)"
	"$HERE/scripts/make_relink_kit.sh" m17link-daily "$LOGS/relink-m17link-daily" 2>&1 | tail -n 5
fi

step "9. export"
if [ -z "$EXPORT" ]; then
	if [ -d /mnt/c ]; then EXPORT=/mnt/c/m17link/build-$SHORT; else EXPORT=$HOME/m17link-build-$SHORT; fi
fi
mkdir -p "$EXPORT"
for p in $PROFILES; do
	mkdir -p "$EXPORT/$p"
	cp "$TREE/build/m17link-$p/rfoundry_dm32.bin" "$TREE/build/m17link-$p/rfoundry_dm32.map" "$EXPORT/$p/"
done
cp "$LOGS"/*.txt "$LOGS"/*.json "$LOGS/build.log" "$EXPORT/"
[ -d "$LOGS/relink-m17link-daily" ] && cp -r "$LOGS/relink-m17link-daily" "$EXPORT/"
cat > "$EXPORT/BUILD_INFO.txt" <<EOF
DM32-M17-Link local build
commit:   $HEAD
branch:   $BRANCH
built:    $(date -u +%Y-%m-%dT%H:%M:%SZ) on $(uname -sr)
profiles: $PROFILES

These images were built and checked on this PC only (static checks, offline preflight). They have NOT been
verified on a radio. Before any install: the NRF-049 backups (docs/hardware/RECOVERY.md), the operator test plan
(docs/release/RXTX_OPERATOR_TEST_PLAN.md) and its approval gates. TX stays inhibited for the first receive-only and
codec (C1a) steps. Physical transmission needs separate authorization and an isolated lab.

The images link c2fx (Codec 2 tables, licence unresolved): for your own radio only. Do not publish or share them.
EOF
rm -rf "$LOGS"
echo "exported to $EXPORT"
echo
echo "Done. Nothing was flashed or transmitted. Next: docs/release/RXTX_OPERATOR_TEST_PLAN.md (backups, then C1a)."
