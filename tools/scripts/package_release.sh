#!/bin/sh
# SPDX-License-Identifier: MIT
# M17Link Alpha 0.2 hardware-validation candidate. It only COLLECTS and HASHES files: nothing is flashed, no radio or
# SDR is opened, nothing is sent anywhere. docs/release/ALPHA_0.2.md describes the contents.
#
#   WIN_DIR=<dir with M17Link-*-windows-x64.zip and *.onairplugin> FW_DIR=<firmware build dir of daily-rx-only-novoice> \
#   EVIDENCE_DIR=<optional dir of test reports> tools/scripts/package_release.sh
#
# Only the daily-rx-only-novoice image is released: it links no c2fx (whose Codec 2 tables' licence grant is
# unanswered) and no stock codec bytes. The DMR codec slot is merged on the operator's PC from their own stock file.
# Output: build/M17Link-alpha-0.2/ and build/M17Link-alpha-0.2.zip (+ .sha256). install_ready stays false.
set -eu
ROOT=$(cd "$(dirname "$0")/../.." && pwd)
NAME=M17Link-alpha-0.2
OUT=${OUT_DIR:-$ROOT/build/$NAME}
PROFILE=daily-rx-only-novoice
: "${WIN_DIR:?set WIN_DIR}" "${FW_DIR:?set FW_DIR}"
ver=$(sed -n 's/^project(M17Link VERSION \([0-9.]*\).*/\1/p' "$ROOT/CMakeLists.txt")
commit=${GITHUB_SHA:-$(git -C "$ROOT" rev-parse HEAD)}

rm -rf "$OUT"
mkdir -p "$OUT/windows" "$OUT/onair" "$OUT/firmware/$PROFILE" "$OUT/tools" "$OUT/evidence" "$OUT/docs/release" \
	"$OUT/docs/hardware" "$OUT/docs/install" "$OUT/docs/development"
cp "$WIN_DIR"/M17Link-*-windows-x64.zip "$OUT/windows/"
cp "$WIN_DIR"/*.onairplugin "$OUT/onair/"
for f in rfoundry_dm32.bin rfoundry_dm32.map flags version; do
	[ -f "$FW_DIR/$f" ] || { echo "missing $FW_DIR/$f (build with firmware/scripts/build_profiles.sh $PROFILE)" >&2; exit 1; }
	cp "$FW_DIR/$f" "$OUT/firmware/$PROFILE/"
done
[ -f "$FW_DIR/build-checks.txt" ] && cp "$FW_DIR/build-checks.txt" "$OUT/firmware/$PROFILE/"
cp "$ROOT/firmware/upstream.lock" "$OUT/firmware/REVISIONS.lock"
cp "$ROOT/tools/preflight/m17link_preflight.py" "$ROOT/tools/preflight/preflight.bat" "$OUT/tools/"
cp "$ROOT/tools/onair/check_onairplugin.py" "$ROOT/tools/selftest/m17link_selftest.py" "$ROOT/tools/diagnostics/c1a_report.py" "$OUT/tools/"
[ -n "${EVIDENCE_DIR:-}" ] && [ -d "$EVIDENCE_DIR" ] && cp -r "$EVIDENCE_DIR"/. "$OUT/evidence/"
for f in docs/release/ALPHA_0.2.md docs/release/OPERATOR_VALIDATION.md docs/release/WINDOWS_VALIDATION.md \
	docs/release/READINESS_MATRIX.md docs/release/HARDWARE_COMPATIBILITY.md docs/hardware/RECOVERY.md \
	docs/hardware/DM32_TRUNKING_KNOWLEDGE_TRANSFER.md docs/hardware/dm32_identity.json docs/hardware/READINESS_KIT.md \
	docs/install/WINDOWS.md docs/install/ONAIR.md docs/development/CODEC2_FIRMWARE_STUDY.md docs/LICENSES.md; do
	[ -f "$ROOT/$f" ] || { echo "missing $f" >&2; exit 1; }
	cp "$ROOT/$f" "$OUT/$f"
done
cp "$ROOT/THIRD_PARTY_NOTICES.md" "$OUT/docs/"
cp "$ROOT/LICENSE" "$OUT/LICENSE.txt"
cat > "$OUT/README.txt" <<EOF
M17Link Alpha 0.2 - hardware-validation candidate (NOT install-ready)
Commit $commit

1. Check the download:   py tools\\m17link_preflight.py --release . --release-only
2. Windows, no radio:    docs\\release\\WINDOWS_VALIDATION.md (unzip windows\\*.zip, run selftest.bat)
3. Before any radio step: docs\\release\\OPERATOR_VALIDATION.md, then the full preflight:
                         tools\\preflight.bat   (reads C:\\dm32\\backup and C:\\dm32\\stock; writes nothing to the radio)

The firmware image is RX-only and has no on-radio M17 voice: the PC decodes voice (Codec 2) from the KISS stream.
Never transmit the synthetic recordings. Nothing in this folder flashes or keys a radio by itself.
EOF

python3 - "$OUT" "$ver" "$commit" "$PROFILE" <<'PY'
import hashlib, json, os, sys
out, ver, commit, profile = sys.argv[1:5]
def sha(p):
    h = hashlib.sha256()
    with open(p, "rb") as f:
        for b in iter(lambda: f.read(1 << 20), b""):
            h.update(b)
    return h.hexdigest()
fw = os.path.join(out, "firmware", profile, "rfoundry_dm32.bin")
labels = {
    "windows/": ["IMPLEMENTED", "BUILD_VERIFIED", "HOST_VERIFIED on a Windows CI runner when evidence/selftest_report.json says PASS"],
    "onair/": ["BUILD_VERIFIED", "package checked against OnAir 4.3.0 install rules", "NOT verified in a real OnAir installation"],
    "firmware/": ["IMPLEMENTED", "BUILD_VERIFIED", "SIMULATION_VERIFIED (RadioFoundry host tests)", "M17LINK_HARDWARE_UNVERIFIED",
                  "RX-only: TX entry is a 4-byte stub", "no c2fx, no stock codec bytes"],
    "evidence/": ["CI and host results; not hardware measurements"],
    "tools/": ["HOST_VERIFIED"],
}
items = []
for d, _, fs in sorted(os.walk(out)):
    for f in sorted(fs):
        p = os.path.join(d, f)
        rel = os.path.relpath(p, out).replace(os.sep, "/")
        if rel in ("RELEASE_MANIFEST.json", "SHA256SUMS.txt"):
            continue
        key = next((k for k in labels if rel.startswith(k)), None)
        items.append({"path": rel, "bytes": os.path.getsize(p), "sha256": sha(p), "labels": labels.get(key, [])})
m = {"release": "M17Link Alpha 0.2 (hardware-validation candidate)", "version": ver, "commit": commit,
     "install_ready": False,
     "not_install_ready_because": [
         "no M17Link image has run on the DM-32UV yet (gates HW2 onward open)",
         "the firmware now on the radio is unknown until the operator confirms it (read-only)",
         "the DMR codec slot is merged on the operator's PC from DM32_NRF_049_20251017.bin; never shipped",
         "the OnAir plugin has not been loaded in a real OnAir installation",
         "on-radio M17 voice (c2fx) stays out until its licence grant is answered; the PC decodes voice"],
     "firmware": {"profile": profile, "file": "firmware/%s/rfoundry_dm32.bin" % profile, "sha256": sha(fw),
                  "bytes": os.path.getsize(fw), "board": "dm32", "radiofoundry": "PR 1593 head 56417e3e + M17Link overlays",
                  "transmit": "none: RX-only build"},
     "historical_hardware_evidence": "DM32-Trunking research/18 and 23 (other RadioFoundry firmware on this radio); "
                                     "it does not verify M17Link (docs/hardware/DM32_TRUNKING_KNOWLEDGE_TRANSFER.md)",
     "artifacts": items}
json.dump(m, open(os.path.join(out, "RELEASE_MANIFEST.json"), "w"), indent=1)
PY
(cd "$OUT" && find . -type f ! -name SHA256SUMS.txt | sed 's|^\./||' | LC_ALL=C sort | while read -r f; do sha256sum "$f"; done \
	> SHA256SUMS.txt)
python3 "$ROOT/tools/preflight/m17link_preflight.py" --release "$OUT" --release-only --json "$(dirname "$OUT")/release_preflight.json"
zip=$(dirname "$OUT")/$NAME.zip
rm -f "$zip"
(cd "$(dirname "$OUT")" && python3 - "$zip" "$NAME" <<'PY'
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
echo "release: $zip (install_ready=false)"
cat "$zip.sha256"
