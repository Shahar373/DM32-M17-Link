#!/bin/sh
# SPDX-License-Identifier: MIT
# Build the OnAir SDR plugin package <id>-<version>.onairplugin (zip: manifest.json + libraries + licences).
# Libraries for other platforms can be added with LIB_WINDOWS=/path/m17link-m17.dll LIB_MACOS=/path/m17link-m17.dylib.
set -eu
ROOT=$(cd "$(dirname "$0")/../.." && pwd)
B=${BUILD_DIR:-$ROOT/build}
OUT=${OUT_DIR:-$B/packages}
ver=$(python3 -c "import json;print(json.load(open('$ROOT/plugins/onair/manifest.json'))['version'])")
id=$(python3 -c "import json;print(json.load(open('$ROOT/plugins/onair/manifest.json'))['id'])")
st=$(mktemp -d)
cp "$ROOT/plugins/onair/manifest.json" "$st/"
cp "$ROOT/LICENSE" "$st/LICENSE.txt"
cp "$ROOT/plugins/onair/THIRD_PARTY.txt" "$st/"
for f in "$B/plugins/onair/m17link-m17.so" "${LIB_WINDOWS:-}" "${LIB_MACOS:-}"; do
	[ -n "$f" ] && [ -f "$f" ] && cp "$f" "$st/"
done
# EXTRA_FILES: libcodec2.dll and its COPYING (LGPL-2.1; the plugin finds the DLL next to itself)
for f in ${EXTRA_FILES:-}; do
	case "$f" in */COPYING) cp "$f" "$st/CODEC2_COPYING.txt" ;; *) cp "$f" "$st/" ;; esac
done
mkdir -p "$OUT"
rm -f "$OUT/$id-$ver.onairplugin"
# fixed time stamps and modes: the same inputs give the same package (and SHA-256)
(cd "$st" && python3 -c "
import zipfile, os, sys
z = zipfile.ZipFile(sys.argv[1], 'w', zipfile.ZIP_DEFLATED)
for f in sorted(os.listdir('.')):
    i = zipfile.ZipInfo(f, (2026, 1, 1, 0, 0, 0)); i.compress_type = zipfile.ZIP_DEFLATED; i.external_attr = 0o644 << 16
    z.writestr(i, open(f, 'rb').read())
" "$OUT/$id-$ver.onairplugin")
rm -rf "$st"
echo "$OUT/$id-$ver.onairplugin"
