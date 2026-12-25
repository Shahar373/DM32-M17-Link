#!/bin/sh
# SPDX-License-Identifier: MIT
# Windows x64 release package, cross-built with MinGW-w64 (gcc-mingw-w64-x86-64) or from an existing MSVC/MinGW
# build directory (WIN_BUILD=...). Output in build/packages:
#   M17Link-<ver>-windows-x64.zip       bin/ (CLI), sdk/ (C headers, DLL, import library; Python SDK), studio/, tools/,
#                                       onair/ (the OnAir plugin package), docs, licences, SHA256SUMS.txt
#   m17link-m17-<ver>.onairplugin       the OnAir plugin package with the Windows DLL
#   M17Link-<ver>-windows-x64.zip.sha256
# Codec 2 (LGPL-2.1) for voice: tools/scripts/build_codec2_windows.sh builds libcodec2.dll; it is put next to every
# module that loads it (bin\, sdk\python\m17link\, sdk\c\lib\, the OnAir package) with COPYING and its exact source.
# CODEC2_WIN=<dir> uses an existing build; without one the package has no voice decoding and says so.
# Nothing here runs the binaries: a Linux host can only check that they are PE32+ x86-64 images that import nothing
# but KERNEL32 and the C runtime. Running them is the Windows CI job's (ctest) and the operator's job.
set -eu
ROOT=$(cd "$(dirname "$0")/../.." && pwd)
OUT=${OUT_DIR:-$ROOT/build/packages}
WB=${WIN_BUILD:-$ROOT/build-win}
ver=$(sed -n 's/^project(M17Link VERSION \([0-9.]*\).*/\1/p' "$ROOT/CMakeLists.txt")

if [ -z "${WIN_BUILD:-}" ]; then
	tc=$(mktemp)
	printf 'set(CMAKE_SYSTEM_NAME Windows)\nset(CMAKE_C_COMPILER x86_64-w64-mingw32-gcc)\n' > "$tc"
	cmake -S "$ROOT" -B "$WB" -DCMAKE_TOOLCHAIN_FILE="$tc" -DCMAKE_BUILD_TYPE=Release > /dev/null
	cmake --build "$WB" -j > /dev/null
	rm -f "$tc"
fi

find_one() {	# a build product, MinGW or MSVC layout
	for p in "$@"; do [ -f "$WB/$p" ] && { echo "$WB/$p"; return; }; done
	echo "missing in $WB: $*" >&2; exit 1
}
CLI=$(find_one tools/cli/m17link.exe tools/cli/Release/m17link.exe)
DLL=$(find_one core/libm17link.dll core/Release/m17link.dll)
PLUG=$(find_one plugins/onair/m17link-m17.dll plugins/onair/Release/m17link-m17.dll)

# PE checks: x86-64, and no runtime DLL beyond the system's (MinGW: msvcrt; MSVC: the UCRT / VC runtime)
if command -v x86_64-w64-mingw32-objdump > /dev/null; then
	for f in "$CLI" "$DLL" "$PLUG"; do
		x86_64-w64-mingw32-objdump -f "$f" | grep -q 'pei-x86-64' || { echo "$f: not PE32+ x86-64" >&2; exit 1; }
		bad=$(x86_64-w64-mingw32-objdump -p "$f" | sed -n 's/.*DLL Name: //p' | grep -viE \
			'^(kernel32|msvcrt|ws2_32|advapi32|api-ms-win-.*|ucrtbase|vcruntime140)\.dll$' || true)
		[ -z "$bad" ] || { echo "$f imports $bad" >&2; exit 1; }
	done
fi

C2=${CODEC2_WIN:-$ROOT/build/codec2/win}
[ -f "$C2/libcodec2.dll" ] || "$ROOT/tools/scripts/build_codec2_windows.sh" > /dev/null || true
st=$(mktemp -d)
P="$st/M17Link-$ver-windows-x64"
mkdir -p "$P/bin" "$P/sdk/c/include" "$P/sdk/c/lib" "$P/sdk/python" "$P/studio" "$P/tools" "$P/onair" "$P/docs"
cp "$CLI" "$P/bin/"
cp "$DLL" "$P/sdk/c/lib/"
for f in core/libm17link.dll.a core/m17link.lib core/Release/m17link.lib; do
	[ -f "$WB/$f" ] && cp "$WB/$f" "$P/sdk/c/lib/"
done
cp -r "$ROOT/core/include/m17link" "$P/sdk/c/include/"
cp -r "$ROOT/host/sdk/python/m17link" "$P/sdk/python/"
cp "$ROOT/host/sdk/python/pyproject.toml" "$P/sdk/python/"
cp "$DLL" "$P/sdk/python/m17link/"	# core.py looks beside itself first
cp -r "$ROOT/studio/m17link_studio" "$P/studio/"
# The receive-only SDR receiver (Phase 12): Python package, requirements and the operator's launchers
mkdir -p "$P/sdr"
cp -r "$ROOT/sdr/m17link_sdr" "$P/sdr/"
find "$P/sdr" -name __pycache__ -type d -prune -exec rm -rf {} +
cp "$ROOT/sdr/requirements.txt" "$P/requirements-sdr.txt"
cp "$ROOT"/sdr/windows/*.bat "$P/"
cp "$ROOT/tools/diagnostics/m17kiss.py" "$ROOT/tools/diagnostics/port_lock.py" "$P/tools/"
# the recording analyzer (Studio's SDR research tab and a CLI of its own) and the replay adapter it reads with
mkdir -p "$P/tools/analyzer" "$P/adapters/replay"
cp "$ROOT/tools/analyzer/m17analyze.py" "$P/tools/analyzer/"
cp "$ROOT/adapters/replay/m17_replay.py" "$P/adapters/replay/"
# the Windows validation kit: host self-test, OnAir package checker, synthetic recordings (generated and checked
# by tools/recordings/make_recordings.py with the Linux build when not already in build/recordings)
mkdir -p "$P/tools/selftest" "$P/tools/onair" "$P/recordings"
cp "$ROOT/tools/selftest/m17link_selftest.py" "$P/tools/selftest/"
cp "$ROOT/tools/onair/check_onairplugin.py" "$P/tools/onair/"
REC=${RECORDINGS_DIR:-$ROOT/build/recordings}
if [ ! -f "$REC/m17_voice_data_1600_48k.sigmf-meta" ] && [ -x "$ROOT/build/tools/cli/m17link" ]; then
	python3 "$ROOT/tools/recordings/make_recordings.py" --out "$REC" > /dev/null
fi
if ls "$REC"/*.sigmf-meta > /dev/null 2>&1; then
	cp "$REC"/*.sigmf-meta "$REC"/*.sigmf-data "$P/recordings/"
	cp "$ROOT/captures/synthetic/MANIFEST.md" "$P/recordings/"
else
	echo "warning: no synthetic recordings in $REC: the package has none" >&2
fi
cp "$ROOT/docs/release/WINDOWS_VALIDATION.md" "$P/docs/"
find "$P" -name __pycache__ -prune -exec rm -rf {} +
if [ -f "$C2/libcodec2.dll" ]; then
	for d in "$P/bin" "$P/sdk/python/m17link" "$P/sdk/c/lib"; do cp "$C2/libcodec2.dll" "$d/"; done
	mkdir -p "$P/third_party/codec2"
	cp "$C2/COPYING" "$P/third_party/codec2/COPYING.txt"
	cp "$C2"/codec2-*-source.tar.gz "$P/third_party/codec2/"
	c2note="libcodec2.dll           Codec 2 (LGPL-2.1, loaded at run time, replaceable): licence and exact source in third_party\\codec2"
else
	echo "warning: no Windows Codec 2 build: the package will not decode voice" >&2
	c2note="Codec 2 is NOT included in this build: voice is not decoded (set M17LINK_CODEC2 to a libcodec2.dll)"
fi

EXTRA_FILES="$( [ -f "$C2/libcodec2.dll" ] && echo "$C2/libcodec2.dll $C2/COPYING" )" LIB_WINDOWS="$PLUG" OUT_DIR="$OUT" BUILD_DIR="${BUILD_DIR:-$ROOT/build}" "$ROOT/tools/scripts/package_onair.sh" > /dev/null
plugin=$(ls "$OUT"/*-"$ver".onairplugin)
cp "$plugin" "$P/onair/"

cp "$ROOT/LICENSE" "$P/LICENSE.txt"
cp "$ROOT/THIRD_PARTY_NOTICES.md" "$P/"
cp "$ROOT/docs/install/WINDOWS.md" "$P/docs/" 2>/dev/null || true
cp "$ROOT/docs/install/ONAIR.md" "$P/docs/" 2>/dev/null || true
for f in FIELD_TEST_TODAY_HE.md SDRPLAY_WINDOWS_SETUP.md TELEGRAM_SETUP_WINDOWS.md PLUTO_WINDOWS_SETUP.md \
	DECODER_VALIDATION.md KNOWN_ISSUES.md; do
	[ -f "$ROOT/docs/phase12/$f" ] && cp "$ROOT/docs/phase12/$f" "$P/docs/"
done
cat > "$P/run_studio.bat" <<'BAT'
@echo off
rem M17Link Studio needs Python 3.9+ and PySide6 (py -3 -m pip install PySide6 numpy)
set PYTHONPATH=%~dp0sdk\python;%~dp0studio;%PYTHONPATH%
py -3 -m m17link_studio %*
BAT
cat > "$P/m17kiss.bat" <<'BAT'
@echo off
rem Read-only M17 KISS diagnostics: m17kiss.bat --serial COM5 info   (no --allow-tx: sends nothing to the air)
set PYTHONPATH=%~dp0sdk\python;%PYTHONPATH%
py -3 "%~dp0tools\m17kiss.py" %*
BAT
cat > "$P/m17analyze.bat" <<'BAT'
@echo off
rem Recording analyzer (receive and decode only): m17analyze.bat capture.sigmf-meta --csv tx.csv --jsonl events.jsonl
set PYTHONPATH=%~dp0sdk\python;%PYTHONPATH%
py -3 "%~dp0tools\analyzer\m17analyze.py" %*
BAT
cat > "$P/selftest.bat" <<'BAT'
@echo off
rem Host self-test (SYNTHETIC signals; no radio, no SDR, nothing transmitted). Add --onair-installed after installing the plugin in OnAir.
set PYTHONPATH=%~dp0sdk\python;%~dp0studio;%PYTHONPATH%
py -3 "%~dp0tools\selftest\m17link_selftest.py" --json "%~dp0selftest_report.json" %*
BAT
cat > "$P/README.txt" <<EOF
M17Link $ver for Windows x64 (C core built with MinGW-w64 or MSVC; tested with synthetic signals only).

bin\\m17link.exe          CLI: generate synthetic M17 signals, decode recordings, KISS tools
sdk\\c                     C headers, libm17link.dll and its import library
sdk\\python                Python SDK (ctypes; libm17link.dll is bundled inside sdk\\python\\m17link)
studio\\ + run_studio.bat  M17Link Studio (Python 3.9+, PySide6)
m17kiss.bat               read-only diagnostics against a TNC on a COM port
selftest.bat              host self-test: every check PASS/FAIL with what was expected (docs\\WINDOWS_VALIDATION.md)
recordings\\               synthetic SigMF recordings (labelled SYNTHETIC; never to be transmitted)
m17analyze.bat            recording analyzer: SigMF / raw IQ -> per-transmission JSONL, CSV, payloads (receive only)
INSTALL_SDR.bat           SDR receiver: create .venv-sdr with numpy (once; Python 3.12 x64)
TEST_OFFLINE.bat          SDR receiver: offline end-to-end test on SYNTHETIC IQ (no SDR, no Telegram)
CHECK_SDR.bat             SDR receiver: checks Python, core, SDRplay service, SDRconnect, config (read only)
SETUP_TELEGRAM.bat        SDR receiver: setup wizard (channel, SDR, allowed callsigns, private Telegram chat)
TEST_TELEGRAM.bat         SDR receiver: one labelled test notification to your private chat
START_SDRPLAY_RX.bat      SDR receiver: SDRplay RSP1A or RSP1B through SDRconnect (the active one), receive only
                          (docs\\FIELD_TEST_TODAY_HE.md); START_RSP1B_RX.bat is the same, kept for older notes
START_PLUTO_RX.bat        SDR receiver: ADALM-Pluto through SoapySDR, receive only
onair\\*.onairplugin       OnAir SDR plugin package: NOT yet verified in a real OnAir install
docs\\                     install guides
$c2note

None of this transmits on its own. Host TX through a radio needs the operator's OK on the radio itself.
Verify the download: SHA256SUMS.txt (inside) and the .sha256 file next to the zip.
EOF
(cd "$P" && find . -type f ! -name SHA256SUMS.txt | sed 's|^\./||' | LC_ALL=C sort | while read -r f; do
	sha256sum "$f"; done > SHA256SUMS.txt)
mkdir -p "$OUT"
zip=$OUT/M17Link-$ver-windows-x64.zip
rm -f "$zip"
(cd "$st" && python3 - "$zip" "M17Link-$ver-windows-x64" <<'PY'
import os, sys, zipfile
z = zipfile.ZipFile(sys.argv[1], "w", zipfile.ZIP_DEFLATED)
for d, _, fs in sorted(os.walk(sys.argv[2])):
    for f in sorted(fs):
        p = os.path.join(d, f)
        i = zipfile.ZipInfo(p.replace(os.sep, "/"), (2026, 1, 1, 0, 0, 0))  # fixed time: reproducible zip
        i.compress_type = zipfile.ZIP_DEFLATED
        i.external_attr = 0o644 << 16
        z.writestr(i, open(p, "rb").read())
PY
)
(cd "$OUT" && sha256sum "$(basename "$zip")" > "$(basename "$zip").sha256")
rm -rf "$st"
cat "$zip.sha256"
