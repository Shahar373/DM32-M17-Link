#!/bin/sh
# SPDX-License-Identifier: MIT
# M17Link Alpha 0.1 package for operator-assisted hardware validation. It only COLLECTS and HASHES files: nothing is
# flashed, no radio or SDR is opened, nothing is sent anywhere. docs/release/ALPHA_0.1.md describes the contents.
#
#   tools/scripts/package_alpha.sh
#
# Needs: firmware images from firmware/scripts/build_profiles.sh (BUILD_LOG=<its output> for print-config), the host
# build in build/ (cmake), MinGW-w64 for the Windows package. Environment as for build_profiles.sh
# (M17LINK_FW_WORK, M17LINK_FW_TREE).
#
# Output: build/alpha-0.1/ and build/M17Link-alpha-0.1.zip (+ .sha256):
#   firmware/<profile>/rfoundry_dm32.bin (+ .map, print-config.txt)   images; the DMR codec slot is NOT merged
#   windows/M17Link-<ver>-windows-x64.zip                              CLI, DLL, Python SDK, Studio, analyzer, tools
#   onair/m17link-m17-<ver>.onairplugin                                OnAir plugin (Linux + Windows), NOT verified in OnAir
#   python/m17link-sdk-<ver>.zip                                       Python SDK source (pure Python + ctypes)
#   recordings/                                                        synthetic SigMF captures (never to be transmitted)
#   gallery/                                                           firmware (uiSim) and Studio screenshots
#   evidence/                                                          soak, UI responsiveness, cross-check reports
#   docs/                                                              release notes, readiness matrix, operator kit
#   manifest.json                                                      every artifact: path, SHA-256, status labels
#   SHA256SUMS.txt
set -eu
ROOT=$(cd "$(dirname "$0")/../.." && pwd)
OUT=${OUT_DIR:-$ROOT/build/alpha-0.1}
ver=$(sed -n 's/^project(M17Link VERSION \([0-9.]*\).*/\1/p' "$ROOT/CMakeLists.txt")
PROFILES=${ALPHA_PROFILES:-"daily-rx-only-novoice daily-rx-only daily"}

rm -rf "$OUT"
mkdir -p "$OUT/firmware" "$OUT/windows" "$OUT/onair" "$OUT/python" "$OUT/recordings" "$OUT/gallery/firmware" \
	"$OUT/gallery/studio" "$OUT/gallery/design" "$OUT/evidence" "$OUT/docs"

# firmware images through the readiness kit script (same checks, same REVISIONS.txt)
OUT_DIR="$OUT/.kit" "$ROOT/firmware/scripts/make_readiness_kit.sh" $PROFILES > /dev/null
for p in $PROFILES; do
	[ -d "$OUT/.kit/images/$p" ] || { echo "firmware profile $p not built: run firmware/scripts/build_profiles.sh $p" >&2; exit 1; }
	cp -r "$OUT/.kit/images/$p" "$OUT/firmware/"
done
cp "$OUT/.kit/REVISIONS.txt" "$OUT/firmware/"
rm -rf "$OUT/.kit" "$OUT/.kit.zip"

# Windows package and the OnAir plugin (package_windows.sh builds both)
OUT_DIR="$OUT/.win" "$ROOT/tools/scripts/package_windows.sh" > /dev/null
cp "$OUT"/.win/M17Link-"$ver"-windows-x64.zip "$OUT/windows/"
cp "$OUT"/.win/*.onairplugin "$OUT/onair/"
rm -rf "$OUT/.win"

# Python SDK source
(cd "$ROOT/host/sdk/python" && python3 - "$OUT/python/m17link-sdk-$ver.zip" <<'PY'
import os, sys, zipfile
z = zipfile.ZipFile(sys.argv[1], "w", zipfile.ZIP_DEFLATED)
for d, _, fs in sorted(os.walk(".")):
    if "__pycache__" in d:
        continue
    for f in sorted(fs):
        if f.endswith((".py", ".toml", ".md", ".txt")):
            p = os.path.join(d, f)
            i = zipfile.ZipInfo("m17link-sdk/" + os.path.normpath(p).replace(os.sep, "/"), (2026, 1, 1, 0, 0, 0))
            i.compress_type = zipfile.ZIP_DEFLATED
            i.external_attr = 0o644 << 16
            z.writestr(i, open(p, "rb").read())
PY
)

cp "$ROOT"/captures/synthetic/* "$OUT/recordings/"
cp "$ROOT"/docs/ui-ux/firmware/*.png "$OUT/gallery/firmware/"
cp "$ROOT"/docs/ui-ux/studio/*.png "$OUT/gallery/studio/"
cp "$ROOT"/docs/ui-ux/screens/*.png "$OUT/gallery/design/"
for f in docs/development/evidence/*.json; do [ -f "$ROOT/$f" ] && cp "$ROOT/$f" "$OUT/evidence/"; done
for f in docs/release/ALPHA_0.1.md docs/release/READINESS_MATRIX.md docs/release/OPERATOR_VALIDATION.md \
	docs/release/HARDWARE_COMPATIBILITY.md docs/hardware/READINESS_KIT.md docs/install/WINDOWS.md docs/install/ONAIR.md \
	docs/LICENSES.md THIRD_PARTY_NOTICES.md firmware/profiles.md firmware/RESOURCE_REPORT.md \
	docs/development/TEST_REPORT.md docs/development/CROSSCHECK.md docs/network/NETWORK_SERVICES.md \
	docs/architecture/HOSTLINK_MODES.md docs/ui-ux/FIRMWARE_UI.md; do
	[ -f "$ROOT/$f" ] && cp "$ROOT/$f" "$OUT/docs/"
done
cp "$ROOT/LICENSE" "$OUT/LICENSE.txt"

# manifest: status labels come from docs/release/READINESS_MATRIX.md; nothing here is install-ready
python3 - "$OUT" "$ver" "$(git -C "$ROOT" rev-parse HEAD)" <<'PY'
import hashlib, json, os, sys
out, ver, commit = sys.argv[1:4]
def sha(p):
    h = hashlib.sha256()
    with open(p, "rb") as f:
        for b in iter(lambda: f.read(1 << 20), b""):
            h.update(b)
    return h.hexdigest()
status = {
    "firmware/daily-rx-only-novoice": ["BUILD_VERIFIED", "HOST_VERIFIED", "HARDWARE_UNVERIFIED",
                                       "license: no c2fx linked (no on-radio M17 voice)"],
    "firmware/daily-rx-only": ["BUILD_VERIFIED", "HOST_VERIFIED", "HARDWARE_UNVERIFIED",
                               "license: c2fx tables, MIT grant unanswered"],
    "firmware/daily": ["BUILD_VERIFIED", "HOST_VERIFIED", "HARDWARE_UNVERIFIED", "TX-capable: TX gates H1 and H2 first",
                       "license: c2fx tables, MIT grant unanswered"],
    "windows": ["BUILD_VERIFIED", "cross-built with MinGW; not yet executed on Windows (gate HW8)"],
    "onair": ["HOST_VERIFIED (stand-in host)", "NOT verified in a real OnAir installation"],
    "python": ["HOST_VERIFIED"],
    "recordings": ["SYNTHETIC", "never to be transmitted"],
    "gallery": ["SIMULATION (uiSim and offscreen Qt), not photographs of a radio"],
    "evidence": ["SIMULATION / host measurements, not hardware"],
    "docs": [],
}
items = []
for d, _, fs in sorted(os.walk(out)):
    for f in sorted(fs):
        p = os.path.join(d, f)
        rel = os.path.relpath(p, out).replace(os.sep, "/")
        if rel in ("manifest.json", "SHA256SUMS.txt"):
            continue
        key = next((k for k in sorted(status, key=len, reverse=True) if rel.startswith(k)), None)
        items.append({"path": rel, "bytes": os.path.getsize(p), "sha256": sha(p), "status": status.get(key, [])})
m = {"name": "M17Link Alpha 0.1", "version": ver, "commit": commit,
     "purpose": "operator-assisted hardware validation (docs/release/OPERATOR_VALIDATION.md)",
     "install_ready": False,
     "not_install_ready_because": [
         "no image has run on a DM-32UV yet (hardware gates HW0-HW8 open)",
         "c2fx quantizer tables (Codec 2, LGPL-2.1): the MIT grant requested upstream is unanswered; affects every "
         "image with on-radio M17 voice (daily, daily-rx-only); daily-rx-only-novoice does not contain c2fx",
         "the DMR codec slot must be merged from the operator's own stock firmware at install time",
         "the OnAir plugin has not been loaded in a real OnAir installation",
         "the Windows binaries are cross-built; no Windows run yet (gate HW8)"],
     "transmit": "no artifact transmits on its own; RX-only images cannot key; daily keys only after the operator "
                 "arms host TX on the radio, and only after TX gates H1 and H2",
     "artifacts": items}
json.dump(m, open(os.path.join(out, "manifest.json"), "w"), indent=1)
PY
(cd "$OUT" && find . -type f ! -name SHA256SUMS.txt | sed 's|^\./||' | LC_ALL=C sort | while read -r f; do sha256sum "$f"; done \
	> SHA256SUMS.txt)
zip=$(dirname "$OUT")/M17Link-alpha-0.1.zip
rm -f "$zip"
(cd "$(dirname "$OUT")" && python3 - "$zip" "$(basename "$OUT")" <<'PY'
import os, sys, zipfile
z = zipfile.ZipFile(sys.argv[1], "w", zipfile.ZIP_DEFLATED)
for d, _, fs in sorted(os.walk(sys.argv[2])):
    for f in sorted(fs):
        p = os.path.join(d, f)
        i = zipfile.ZipInfo(p.replace(os.sep, "/"), (2026, 1, 1, 0, 0, 0))
        i.compress_type = zipfile.ZIP_DEFLATED
        i.external_attr = 0o644 << 16
        z.writestr(i, open(p, "rb").read())
PY
)
(cd "$(dirname "$zip")" && sha256sum "$(basename "$zip")" > "$(basename "$zip").sha256")
echo "alpha package: $zip (NOT install-ready: see manifest.json)"
cat "$zip.sha256"
