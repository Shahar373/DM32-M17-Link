#!/bin/sh
# SPDX-License-Identifier: MIT
# Phase 9 Windows validation kit (Windows 11, Python 3.12 x64, CH340 cable on COM4). It only COPIES and HASHES files:
# nothing is flashed, no radio is opened, nothing is sent anywhere, and no firmware image goes into the kit (the
# images stay local builds while the c2fx licence question is open; docs/integration/WINDOWS_VALIDATION.md).
#
#   tools/scripts/make_phase9_kit.sh [BUILD_LOG]
#
# BUILD_LOG: the output of firmware/scripts/build_profiles.sh; its "<profile>: sha256 <hex>" lines go into
# MANIFEST.json as the images the kit expects. Output: build/phase9-kit/ and build/phase9-kit.zip (+ .sha256).
#   windows/        A_identify.bat, B_fef59f1_diagnostic.bat, C_candidate.bat, check_kit.bat, collect_diagnostics.bat,
#                   run_studio.bat, kit_check.py
#   tools/          diagnostics (fw_identify, hw_collect, tnc_status, c1a_report, known_images.json), preflight,
#                   quick_replies.py, rfoundry/rfoundry_debug.py (RadioFoundry's debug client, MIT, from the tree the
#                   images are built from)
#   sdk/python/     the m17link SDK with its Windows C core (libm17link.dll, when build-win/ has it); studio/ the
#                   Studio sources (py -3.12 -m m17link_studio, run from studio\ with sdk\python on PYTHONPATH)
#   docs/           the operator documents
#   MANIFEST.json   commits, profiles, image hashes, dependencies; SHA256SUMS.txt of every file
set -eu
ROOT=$(cd "$(dirname "$0")/../.." && pwd)
RF="$ROOT/firmware/_work/pr"
OUT="$ROOT/build/phase9-kit"
LOG=${1:-}
rm -rf "$OUT" "$OUT.zip" "$OUT.zip.sha256"
mkdir -p "$OUT/windows" "$OUT/tools/diagnostics" "$OUT/tools/preflight" "$OUT/tools/rfoundry" "$OUT/sdk/python" \
	"$OUT/studio" "$OUT/docs" "$OUT/results"

cp "$ROOT"/tools/windows/phase9/*.bat "$ROOT"/tools/windows/phase9/kit_check.py "$OUT/windows/"
for f in fw_identify.py hw_collect.py tnc_status.py c1a_report.py m17kiss.py port_lock.py known_images.json; do
	cp "$ROOT/tools/diagnostics/$f" "$OUT/tools/diagnostics/"
done
cp "$ROOT"/tools/preflight/*.py "$ROOT"/tools/preflight/*.bat "$OUT/tools/preflight/"
cp "$ROOT/tools/quick_replies.py" "$OUT/tools/"
[ -f "$RF/tools/rfoundry_debug.py" ] || { echo "no RadioFoundry tree at $RF (firmware/scripts/build_profiles.sh makes it)" >&2; exit 1; }
cp "$RF/tools/rfoundry_debug.py" "$OUT/tools/rfoundry/"
cp "$RF/LICENSE" "$OUT/tools/rfoundry/LICENSE.RadioFoundry"
(cd "$ROOT/host/sdk/python" && find m17link -name '*.py' | while read -r f; do mkdir -p "$OUT/sdk/python/$(dirname "$f")"; cp "$f" "$OUT/sdk/python/$f"; done)
cp "$ROOT/host/sdk/python/pyproject.toml" "$OUT/sdk/python/"
# The SDK's C core for Studio on Windows (tools/scripts/package_windows.sh builds it with MinGW-w64): beside core.py,
# where the SDK looks first. Without it Studio and the SDK's codec functions do not load; kit_check.py says so.
WB=${WIN_BUILD:-$ROOT/build-win}
for d in core/libm17link.dll core/Release/m17link.dll; do
	[ -f "$WB/$d" ] && { cp "$WB/$d" "$OUT/sdk/python/m17link/"; break; }
done
(cd "$ROOT/studio" && find m17link_studio -name '*.py' | while read -r f; do mkdir -p "$OUT/studio/$(dirname "$f")"; cp "$f" "$OUT/studio/$f"; done)
for d in docs/integration/WINDOWS_VALIDATION.md docs/integration/HARDWARE_READINESS.md docs/integration/KNOWN_ISSUES.md \
	docs/hardware/RECOVERY.md docs/hardware/READINESS_KIT.md docs/development/NEXT_HARDWARE_TEST.md; do
	[ -f "$ROOT/$d" ] && cp "$ROOT/$d" "$OUT/docs/"
done
cp "$ROOT/LICENSE" "$OUT/" 2>/dev/null || true

python3 - "$ROOT" "$RF" "$OUT" "$LOG" <<'EOF'
import hashlib, json, pathlib, re, subprocess, sys
root, rf, out, log = (pathlib.Path(sys.argv[1]), pathlib.Path(sys.argv[2]), pathlib.Path(sys.argv[3]), sys.argv[4])
def git(*a, cwd=root):
    return subprocess.run(["git", *a], cwd=cwd, capture_output=True, text=True).stdout.strip()
images = {}
if log:
    for line in pathlib.Path(log).read_text(errors="replace").splitlines():
        m = re.match(r"^([\w.-]+): sha256 ([0-9a-f]{64})\b", line.strip())
        if m:
            images[m.group(1)] = m.group(2)
ov = sorted((root / "firmware/overlays").glob("*.patch"))
man = {
    "kit": "DM32-M17-Link Phase 9 Windows validation kit (Alpha 0.3 integration candidate)",
    "repo_branch": git("rev-parse", "--abbrev-ref", "HEAD"),
    "repo_commit": git("rev-parse", "HEAD"),
    "repo_commit_time": git("log", "-1", "--format=%cI"),
    "radiofoundry_base": git("rev-parse", "HEAD", cwd=rf),
    "overlays": {p.name: hashlib.sha256(p.read_bytes()).hexdigest() for p in ov},
    "toolchain": "csky-elf-gcc 14.2.0",
    "profiles_expected": images,
    "fef59f1_diagnostic": {"m17link-c1a": "c03fd29a6761bf9e351bdc2fa01f7558cf1f3a1d9a439b5e80ea0d99294f976e",
                            "m17link-c1a-ramfft": "2dc9f39742944781ca94d240e24b5296ea4ea5f1905eb07e47f0089bafe8f0b1"},
    "firmware_images_included": False,
    "rfoundry_debug_sha256": hashlib.sha256((out / "tools/rfoundry/rfoundry_debug.py").read_bytes()).hexdigest(),
    "windows_package": {z.name: hashlib.sha256(z.read_bytes()).hexdigest()
                        for z in sorted((root / "build/packages").glob("M17Link-*-windows-x64.zip"))},
    "sdk_windows_dll": next((p.name for p in (out / "sdk/python/m17link").glob("*.dll")), None),
    "sdk_version": re.search(r'version = "([^"]+)"', (root / "host/sdk/python/pyproject.toml").read_text()).group(1),
    "python": "3.12 x64 (py -3.12)",
    "dependencies": {"pyserial": ">=3.5 (radio port)", "PySide6": ">=6.5 (Studio)", "numpy": "(Studio)"},
    "port": "COM4 (CH340)",
    "rules": ["read-only scripts only", "no flashing", "no RF transmission", "no setting writes"],
}
(out / "MANIFEST.json").write_text(json.dumps(man, indent=1) + "\n", encoding="utf-8")
files = sorted(p for p in out.rglob("*") if p.is_file() and p.name != "SHA256SUMS.txt")
(out / "SHA256SUMS.txt").write_text("".join(f"{hashlib.sha256(p.read_bytes()).hexdigest()}  {p.relative_to(out).as_posix()}\n"
                                            for p in files), encoding="utf-8")
print(f"{len(files)} files; {len(images)} expected image hashes")
EOF
(cd "$OUT/.." && rm -f phase9-kit.zip && python3 -c "import shutil; shutil.make_archive('phase9-kit', 'zip', '.', 'phase9-kit')")
sha256sum "$OUT.zip" | sed "s|$ROOT/build/||" > "$OUT.zip.sha256"
echo "kit: $OUT.zip ($(cut -d' ' -f1 "$OUT.zip.sha256"))"
