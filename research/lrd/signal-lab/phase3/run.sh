#!/usr/bin/env bash
# SPDX-License-Identifier: MIT
# LRD-S2 phase 3. ./run.sh setup | test | quick | full | review | cost | ordinary | trial | stacks | tables | package
# Simulation, host tests and compilation: no radio, no SDR, no transmission, no flashing. See README.md for what cost, ordinary and trial need.
set -euo pipefail
cd "$(dirname "$0")"
V=../_work/venv
py() { "${LRD_PYTHON:-$V/bin/python}" "$@"; }
export OMP_NUM_THREADS=1 OPENBLAS_NUM_THREADS=1
x() { echo "== $*"; py "experiments/$1.py" "${@:2}"; }
case "${1:-help}" in
  setup) (cd .. && ./run.sh setup) ;;
  test) # about a minute. With CSKY_BIN also: the code compiled for the radio's processor against the host's
    for t in parts service rx package capture; do py -m pytest -q -p no:cacheprovider tests/test_$t.py & done; e=0; for j in $(jobs -p); do wait "$j" || e=1; done; exit $e ;;
  quick) py native/build.py; x x9_parity 10; x x5_transactions strong 5 ;;                 # writes over results/: git checkout results/ afterwards
  full) # about an hour and a half on 4 cores
    x x9_parity; x x10_codes 4000; x x1_sense steady 200; x x1_sense fading 100; x x2_answer; x x2_answer false; x x3_channel strong 60; x x3_channel hardware 40
    for p in "text 150" "short 150" "pauses 150" "strong 60" "fading 100"; do x x5_transactions $p; done; x x7_gaps 100; x x6_false 30 ;;
  review) # the seven questions, about an hour and a half more
    x x12_saturation tones; x x12_saturation messages; x x13_detector sense 200; x x13_detector false 10; x x14_statistics words 200; x x14_statistics answers 160000
    x x6_false 300; x x5_transactions fading_more 100; x x12_saturation paired 300; x x15_fades 200; x x16_occupancy share; x x16_occupancy collide 100; x x17_tight bursts 200; x x17_tight exchanges 150; x x14_statistics slow; x x14_statistics summary ;;
  cost) x x8_cost; x x13_detector cost ;;                                                                       # needs CSKY_BIN
  ordinary) x x11_ordinary 120 ;;                                                          # needs M17LINK_FW_TREE and M17LINK_FP31
  stacks) py integration/stack_paths.py "${@:2}"; py integration/hd_memory.py "${@:2:2}" ;;                 # --trial OUT of trial
  trial) py integration/trial.py "${@:2}" ;;                                               # needs M17LINK_FW_WORK; --log and --out, then: cp OUT/trial.json results/
  tables) py experiments/tables.py "${@:2}" ;;
  package) py windows-lab/make_package.py "${@:2}" ;;
  *) sed -n 3,4p "$0" ;;
esac
