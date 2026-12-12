#!/bin/sh
# SPDX-License-Identifier: MIT
# Download RadioFoundry's C-SKY toolchain (csky-elf-gcc 14.2.0) from its public container image without Docker:
# the anonymous registry API gives the image manifest, the toolchain layer is downloaded, its sha256 is checked
# against firmware/upstream.lock, and opt/csky-elf is extracted to firmware/_work/toolchain.
set -eu
HERE=$(cd "$(dirname "$0")/.." && pwd)
. "$HERE/upstream.lock"
W=${M17LINK_FW_WORK:-$HERE/_work}
OUT=$W/toolchain
[ -x "$OUT/opt/csky-elf/bin/csky-elf-gcc" ] && { echo "toolchain present: $OUT/opt/csky-elf"; exit 0; }
mkdir -p "$OUT" "$W/dl"
ref=${CSKY_IMAGE#ghcr.io/}; repo=${ref%:*}; tag=${ref##*:}
tok=$(curl -fsS "https://ghcr.io/token?scope=repository:$repo:pull" | python3 -c 'import json,sys; print(json.load(sys.stdin)["token"])')
blob="$W/dl/csky-layer.tgz"
if [ ! -f "$blob" ] || [ "$(sha256sum "$blob" | cut -d' ' -f1)" != "$CSKY_LAYER_SHA256" ]; then
	curl -fsSL -H "Authorization: Bearer $tok" -o "$blob" "https://ghcr.io/v2/$repo/blobs/sha256:$CSKY_LAYER_SHA256"
fi
got=$(sha256sum "$blob" | cut -d' ' -f1)
[ "$got" = "$CSKY_LAYER_SHA256" ] || { echo "toolchain layer digest mismatch: $got" >&2; exit 1; }
tar -xzf "$blob" -C "$OUT" opt/csky-elf
"$OUT/opt/csky-elf/bin/csky-elf-gcc" --version | head -1
