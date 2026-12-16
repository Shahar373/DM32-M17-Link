#!/bin/sh
# SPDX-License-Identifier: MIT
# Copyright (c) 2026 The DM32-M17-Link Authors
#
# M17Link Preview 1 RC1: build the final RC1 firmware privately and verify it against the final-build evidence.
# Linux or Windows WSL 2 (Ubuntu 24.04). One command:
#
#   sh build_rc1.sh [--evidence FINAL_BUILD_EVIDENCE.json] [--work DIR] [--export DIR] [--install-deps]
#
# What it does, in order. Every step stops the script on failure; nothing is skipped silently:
#   1. reads the commit, the expected image SHA-256 and sizes from FINAL_BUILD_EVIDENCE.json (next to this script)
#   2. checks the tools it needs (with --install-deps: apt-get installs them, asking sudo)
#   3. clones https://github.com/Shahar373/DM32-M17-Link (public) into WORK/src, checks out the RC1 commit detached,
#      and refuses to go on unless HEAD is exactly that commit and the tree is clean
#   4. fetches RadioFoundry and the C-SKY toolchain at the pins of that commit's firmware/upstream.lock
#      (the toolchain layer's SHA-256 is checked by fetch_toolchain.sh)
#   5. builds the m17link-preview profile (firmware/scripts/build_profiles.sh) and measures it with
#      tools/phase27a/rc1_matrix.py --only D (sizes, linked features, static stack check, stack gate, warnings)
#   6. compares: image SHA-256 (both builds), byte size, flash/RAM, stack gate, every task's static stack figure,
#      warnings. Any difference: FAIL, and no image is exported
#   7. exports the image as M17Link-Preview-1-RC1-<commit12>.bin with LOCAL_BUILD_EVIDENCE.json and SHA256SUMS.txt to
#      EXPORT (default /mnt/c/M17Link/RC1-<commit12> under WSL, else ~/M17Link/RC1-<commit12>)
#
# It never flashes, never opens a serial port, never talks to a radio and never transmits. The expected values come
# only from the evidence file: there is no option to accept a different hash.
#
# The image links c2fx, whose Codec 2 table licence is unresolved (docs/phase27a/LICENSING_STATUS.md): it is for your
# own radio and your own evaluation. Do not publish or share it.
set -eu

HERE=$(cd "$(dirname "$0")" && pwd)
EVID=$HERE/FINAL_BUILD_EVIDENCE.json
WORK=
EXPORT=
INSTALL_DEPS=0
REPO_URL=https://github.com/Shahar373/DM32-M17-Link.git

die() { echo "build_rc1: FAIL: $*" >&2; exit 1; }
step() { echo; echo "==== $*"; }

while [ $# -gt 0 ]; do
	case $1 in
	--evidence) EVID=$2; shift 2 ;;
	--work) WORK=$2; shift 2 ;;
	--export) EXPORT=$2; shift 2 ;;
	--install-deps) INSTALL_DEPS=1; shift ;;
	-h|--help) sed -n '2,26p' "$0"; exit 0 ;;
	*) die "unknown argument $1" ;;
	esac
done

step "1. evidence"
[ -f "$EVID" ] || die "no evidence file at $EVID"
ev() { python3 -c 'import json,sys; d=json.load(open(sys.argv[1]));
for k in sys.argv[2].split("."): d=d[k]
print(d)' "$EVID" "$1"; }
COMMIT=$(ev source.commit)
WANT_SHA=$(ev image.sha256)
WANT_BYTES=$(ev image.bytes)
NAME=$(ev image.file_name)
C12=$(echo "$COMMIT" | cut -c1-12)
echo "RC1 source commit  $COMMIT"
echo "expected image     $NAME, $WANT_BYTES bytes, SHA-256 $WANT_SHA"
case $COMMIT in *[!0-9a-f]*|"") die "bad commit in the evidence" ;; esac
[ ${#COMMIT} -eq 40 ] || die "the evidence must name a full 40-character commit"
[ ${#WANT_SHA} -eq 64 ] || die "the evidence must name a full SHA-256"

step "2. tools"
NEED="git python3 make curl tar gzip sha256sum awk sed"
missing=
for t in $NEED; do command -v "$t" >/dev/null 2>&1 || missing="$missing $t"; done
if [ -n "$missing" ]; then
	if [ $INSTALL_DEPS = 1 ]; then
		sudo apt-get update && sudo apt-get install -y git python3 make curl ca-certificates tar gzip coreutils gawk sed
	else
		die "missing:$missing (run again with --install-deps, or: sudo apt-get install -y git python3 make curl ca-certificates)"
	fi
fi
python3 -c 'import sys; assert sys.version_info >= (3, 9), sys.version' || die "Python 3.9 or newer is needed"
echo "ok: $(git --version), $(python3 --version), $(make --version | head -1)"

if [ -z "$WORK" ]; then WORK=$HOME/m17link-rc1-$C12; fi
if [ -z "$EXPORT" ]; then
	if [ -d /mnt/c ]; then EXPORT=/mnt/c/M17Link/RC1-$C12; else EXPORT=$HOME/M17Link/RC1-$C12; fi
fi
case $WORK in /mnt/*) die "build inside the Linux file system (e.g. ~/m17link-rc1), not under /mnt (Windows drives are slow and lose file modes)" ;; esac
mkdir -p "$WORK"
SRC=$WORK/src
FW=$WORK/fw

step "3. source at $COMMIT"
if [ ! -d "$SRC/.git" ]; then
	git clone -q "$REPO_URL" "$SRC"
fi
git -C "$SRC" fetch -q origin develop || true
git -C "$SRC" cat-file -e "$COMMIT^{commit}" 2>/dev/null || git -C "$SRC" fetch -q origin "$COMMIT" || die "commit $COMMIT not found in $REPO_URL"
[ -z "$(git -C "$SRC" status --porcelain --untracked-files=no)" ] || die "$SRC has local changes: use a new --work directory"
git -C "$SRC" checkout -q --detach "$COMMIT"
[ "$(git -C "$SRC" rev-parse HEAD)" = "$COMMIT" ] || die "HEAD is not $COMMIT"
if git -C "$SRC" merge-base --is-ancestor "$COMMIT" origin/develop 2>/dev/null; then
	echo "ok: $COMMIT is on develop"
else
	echo "note: $COMMIT is not (or no longer) found on origin/develop; the build continues from the commit itself"
fi
echo "commit time $(git -C "$SRC" log -1 --format='%ct %cI') (part of the image's build identity)"

step "4. RadioFoundry and toolchain at the pins of firmware/upstream.lock"
export M17LINK_FW_WORK="$FW"
sh "$SRC/firmware/scripts/fetch_radiofoundry.sh"
sh "$SRC/firmware/scripts/fetch_toolchain.sh"

step "5. build m17link-preview and measure it"
LOG=$WORK/build.log
sh "$SRC/firmware/scripts/build_profiles.sh" m17link-preview > "$LOG" 2>&1 || { tail -30 "$LOG"; die "build failed (log: $LOG)"; }
grep -E "FLASH:|RAM:|sha256|OK|warning" "$LOG" | tail -12 || true
BIN=$FW/pr/build/m17link-m17link-preview/rfoundry_dm32.bin
[ -f "$BIN" ] || die "no image at $BIN"
(cd "$SRC" && python3 tools/phase27a/rc1_matrix.py --only D --out "$WORK/rc1_D.json" > "$WORK/measure.log" 2>&1) \
	|| { tail -30 "$WORK/measure.log"; die "measurement failed (log: $WORK/measure.log)"; }

step "6. compare with the final-build evidence"
if ! python3 - "$EVID" "$WORK/rc1_D.json" "$BIN" "$WORK/LOCAL_BUILD_EVIDENCE.json" "$SRC" <<'EOF'
import datetime, hashlib, json, os, pathlib, platform, subprocess, sys
evid_p, meas_p, bin_p, out_p, src = sys.argv[1:]
want = json.load(open(evid_p, encoding="utf-8"))
m = json.load(open(meas_p, encoding="utf-8"))
d = m["configs"][0]
img = pathlib.Path(bin_p).read_bytes()
got = {
    "source_commit": subprocess.run(["git", "-C", src, "rev-parse", "HEAD"], capture_output=True, text=True).stdout.strip(),
    "image_sha256": hashlib.sha256(img).hexdigest(),
    "image_bytes": len(img),
    "measured_image_sha256": d["image_sha256"],
    "make_vars": d["make_vars"],
    "toolchain": d["toolchain"],
    "flash_used": d["flash_used"], "ram_used": d["ram_used"], "data": d["data"], "bss": d["bss"],
    "stack_gate": d["stack_gate"], "stack_every_task_fits": d["stack_check_every_task_fits"],
    "stack_tasks": d["tasks"], "warnings": d["warnings"],
    "audio_test_level": d["audio_test_level"], "diagnostics_level": d["diag_level"],
    "built_at_utc": datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
    "host": platform.platform(), "python": platform.python_version(),
}
checks = [
    ("source commit", got["source_commit"], want["source"]["commit"]),
    ("image SHA-256 (build_profiles.sh)", got["image_sha256"], want["image"]["sha256"]),
    ("image SHA-256 (rc1_matrix.py)", got["measured_image_sha256"], want["image"]["sha256"]),
    ("image bytes", got["image_bytes"], want["image"]["bytes"]),
    ("make variables (build identity and flags)", got["make_vars"], want["build"]["make_vars"]),
    ("toolchain", got["toolchain"], want["toolchain"]["gcc"]),
    ("flash used", got["flash_used"], want["linked"]["flash_used"]),
    ("RAM used", got["ram_used"], want["linked"]["ram_used"]),
    ("stack gate", got["stack_gate"], want["stack"]["gate"]),
    ("every task fits (static)", got["stack_every_task_fits"], want["stack"]["every_task_fits"]),
    ("static stack per task", got["stack_tasks"], want["stack"]["tasks"]),
    ("warnings", got["warnings"], want["warnings"]),
    ("Audio Test level", got["audio_test_level"], want["features"]["audio_test_level"]),
    ("diagnostics level", got["diagnostics_level"], want["features"]["diagnostics_level"]),
]
bad = 0
for name, g, w in checks:
    ok = g == w
    bad += not ok
    print(f"  [{'PASS' if ok else 'FAIL'}] {name}" + ("" if ok else f": got {g!r}, evidence {w!r}"))
got["result"] = "MATCH" if not bad else "MISMATCH"
got["evidence_file_sha256"] = hashlib.sha256(pathlib.Path(evid_p).read_bytes()).hexdigest()
got["evidence"] = "BUILD (local; no hardware test)"
pathlib.Path(out_p).write_text(json.dumps(got, indent=1) + "\n", encoding="utf-8")
sys.exit(1 if bad else 0)
EOF
then
	die "this build does not match the final-build evidence: do not use it (details above; $WORK/LOCAL_BUILD_EVIDENCE.json)"
fi

step "7. export"
mkdir -p "$EXPORT"
cp "$BIN" "$EXPORT/$NAME"
cp "$WORK/LOCAL_BUILD_EVIDENCE.json" "$EXPORT/"
cp "$EVID" "$EXPORT/FINAL_BUILD_EVIDENCE.json"
[ -f "$HERE/VERIFY_RC1_IMAGE.bat" ] && cp "$HERE/VERIFY_RC1_IMAGE.bat" "$EXPORT/"
(cd "$EXPORT" && sha256sum "$NAME" LOCAL_BUILD_EVIDENCE.json FINAL_BUILD_EVIDENCE.json > SHA256SUMS.txt)
got=$(sha256sum "$EXPORT/$NAME" | cut -d' ' -f1)
[ "$got" = "$WANT_SHA" ] || die "the exported copy differs ($got)"
echo
echo "PASS: $NAME"
echo "  bytes    $WANT_BYTES"
echo "  SHA-256  $got"
echo "  folder   $EXPORT"
echo "Nothing was flashed or sent anywhere. Installing is a separate decision (PRE_INSTALL_CHECKLIST_HE.md)."
