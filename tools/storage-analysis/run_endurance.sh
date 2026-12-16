#!/bin/sh
# SPDX-License-Identifier: MIT
# Phase 25.1: the full Phase 18B storage endurance campaign (SIMULATION, synthetic flash in RAM). See run_endurance.py.
set -eu
exec python3 "$(cd "$(dirname "$0")" && pwd)/run_endurance.py" "$@"
