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
mkdir -p "$OUT"
rm -f "$OUT/$id-$ver.onairplugin"
(cd "$st" && python3 -c "import zipfile,os,sys; z=zipfile.ZipFile(sys.argv[1],'w',zipfile.ZIP_DEFLATED); [z.write(f) for f in sorted(os.listdir('.'))]" "$OUT/$id-$ver.onairplugin")
rm -rf "$st"
echo "$OUT/$id-$ver.onairplugin"
