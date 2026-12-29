#!/usr/bin/env bash
# SPDX-License-Identifier: MIT
# LRD-S2 phase 4A. ./run.sh setup | test | check | disabled | receive | remove | trial3 OUT | stacks OUT | cost | schedule | transactions | fading | package [--check]
# Simulation, host tests and compilation: no radio, no SDR, no transmission, no flashing. README.md names the variables most steps need.
set -euo pipefail
cd "$(dirname "$0")"
V=../_work/venv
py() { "${LRD_PYTHON:-$V/bin/python}" "$@"; }
export OMP_NUM_THREADS=1 OPENBLAS_NUM_THREADS=1
x() { echo "== $*"; py "experiments/$1.py" "${@:2}"; }
case "${1:-help}" in
  setup) (cd .. && ./run.sh setup) ;;
  test) for t in air port times package; do py -m pytest -q -rs -p no:cacheprovider tests/test_$t.py & done; e=0; for j in $(jobs -p); do wait "$j" || e=1; done; exit $e ;;
  check|disabled|receive|remove) py integration/trial4.py "$1" ;;                          # disabled and receive leave the overlay in; then: remove
  trial3) mkdir -p "$2"; py ../phase3/integration/trial.py --log "$M17LINK_FW_WORK/dedicated.log" --out "$2"; cp "$2/trial.json" results/trial_phase3_on_candidate4.json ;;
  stacks) py integration/stack4.py "$2" ;;                                                 # OUT of trial3
  cost) x y5_anchor; x y5_cost 4 ;;
  schedule) x y5_beside tune; x y5_beside sense; x y5_beside beside ;;
  transactions) x y7_transactions budget; x y7_transactions options; for f in 0 1 10 36; do x y7_transactions run free $f 100; done
    for f in 0 36; do x y7_transactions run access $f 100; x y7_transactions run access_window2s $f 100; done; x y7_transactions run strong 0,36 40 ;;
  fading) x y8_fading fades 300; x y8_fading cut 150; x y8_fading behind 60; x y8_fading traffic; x y7_transactions run free_two_constants 1 100 two ;;
  package) py windows-lab/make_package.py "${@:2}" ;;
  *) sed -n 3,4p "$0" ;;
esac
