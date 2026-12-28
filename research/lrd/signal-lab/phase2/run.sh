#!/usr/bin/env bash
# SPDX-License-Identifier: MIT
# LRD-S2 phase 2, every number again. ./run.sh setup | test | example | quick | full | model
# Simulation on this computer: no radio, no SDR, no transmission. For the laboratory itself use start_lab.sh or START_LAB.bat.
set -euo pipefail
cd "$(dirname "$0")"
V=_work/venv
py() { "${LRD_PYTHON:-$V/bin/python}" "$@"; }
export OMP_NUM_THREADS=1 OPENBLAS_NUM_THREADS=1
x() { echo "== $*"; py "experiments/$1.py" "${@:2}"; }
case "${1:-help}" in
  setup) mkdir -p _work; python3 -m venv $V; $V/bin/pip -q install -r ../requirements.txt; cc --version | head -1 ;;
  test) # about 1.5 min; the contract test reads LRD-S1's files from its commit
    for t in capture iq analysis report native; do py -m pytest -q -p no:cacheprovider tests/test_$t.py & done; e=0; for j in $(jobs -p); do wait "$j" || e=1; done; exit $e ;;
  example) py -m lrdlab demo --out _work/example --report _work/demo.html; py examples/make.py ;;           # the committed example report, byte for byte
  quick) x x1_phase; x x2_carrier; x x4_pair refuse ;;                                                       # some minutes
  full) # about 3 hours on 4 cores
    x x1_phase; x x2_carrier faults level length; x x2_carrier short; x x3_noise_only; x x4_pair level faults refuse; x x5_noise_corner; x x6_deadline text position linear; x x7_compare steady parts fading fast; x x8_strong strong changing before; x x9_native sense; x x10_stop; x x11_options; py experiments/model.py; py experiments/tables.py ;;
  model) py experiments/model.py; py experiments/tables.py ;;                                                                          # results/*.csv -> lrdlab/model.json, what the report shows as SIMULATION
  *) sed -n 3,4p "$0" ;;
esac
