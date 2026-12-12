#!/usr/bin/env bash
# SPDX-License-Identifier: MIT
# Run the M17 Project conformance suite (pinned submodule) against M17Link Core.
# Requires: Go >= 1.24 (harness), a built libm17link (cmake --build build), Python 3.
set -euo pipefail
ROOT="$(cd "$(dirname "$0")/../.." && pwd)"
CONF="$ROOT/upstream/m17-conformance"
[ -x "$CONF/bin/m17harness" ] || make -C "$CONF" harness
OUT="${1:-$ROOT/build/conformance.json}"
case "$OUT" in /*) ;; *) OUT="$PWD/$OUT" ;; esac   # the harness runs from the submodule
mkdir -p "$(dirname "$OUT")"
cd "$CONF"
./bin/m17harness run -adapter "$ROOT/tests/conformance/adapter.py" -json "$OUT" "${@:2}"
