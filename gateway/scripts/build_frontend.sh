#!/usr/bin/env bash
# SPDX-License-Identifier: MIT
# Build the gateway web application into gateway/frontend/dist (served by the gateway at /).
# Needs Node 20+ and npm. Offline at runtime: every asset is bundled, nothing is loaded from a CDN.
set -euo pipefail
cd "$(dirname "$0")/../frontend"
if [ -f package-lock.json ]; then npm ci --no-audit --no-fund; else npm install --no-audit --no-fund; fi
npm run typecheck
npm run build
echo "built: $(pwd)/dist"
