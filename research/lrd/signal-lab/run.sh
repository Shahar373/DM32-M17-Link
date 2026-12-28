#!/usr/bin/env bash
# SPDX-License-Identifier: MIT
# LRD-S2 signal laboratory. Usage: ./run.sh setup | test | smoke | reference | reference-s5 | full | summary | plots
# Everything is simulation on this computer: no radio, no SDR, nothing outside this directory is written. LRD_CPUS=n limits the processes.
set -euo pipefail
cd "$(dirname "$0")"
V=_work/venv
py() { "${LRD_PYTHON:-$V/bin/python}" "$@"; }
export OMP_NUM_THREADS=1 OPENBLAS_NUM_THREADS=1
case "${1:-help}" in
  setup) mkdir -p _work; python3 -m venv $V; $V/bin/pip -q install -r requirements.txt; cc --version | head -1 ;;     # a C compiler builds src/lrd/fec.c at first use
  test) py -m pytest -q tests ;;                                                                                     # about 1 min
  smoke) py experiments/smoke.py ;;                                                                                  # about 20 s: one message each way of the study
  reference) py experiments/e0_reference.py; py experiments/e7_fp31_curves.py ;;                                    # 2 min: FP3.1's frame against its published curve
  reference-s5) # 3 min: the earlier study's end-to-end table, byte for byte, from its own commit (read-only copy)
    rm -rf _work/s5; mkdir -p _work/s5
    S5=da3c59d9d2179edde82d4de3aa16fb86934d3a16  # not on this branch: fetched if missing, never merged
    git cat-file -e "$S5^{commit}" 2>/dev/null || git fetch -q --no-tags origin "$S5"
    git -C "$(git rev-parse --show-toplevel)" archive "$S5" research/fp31-adaptive-link research/m17link-hd-voice-data core | tar x -C _work/s5
    (cd _work/s5/research/fp31-adaptive-link && cp results/blind_messages.csv ../want.csv && "$OLDPWD/$V/bin/python" bench/blind.py messages && diff ../want.csv results/blind_messages.csv && echo "identical") ;;
  full) # about 90 min on 4 cores
    for e in e0_reference e1_waveforms e2_orders e3_payload e4_codes e5_dm32_path e6_bursts e7_fp31_curves e8_exchange e9_false e10_stress e11_yardstick e12_final e15_click_limit e16_fallback_width e13_analysis e14_summary plots; do echo "== $e"; py experiments/$e.py; done ;;
  summary) py experiments/e13_analysis.py; py experiments/e14_summary.py ;;
  plots) py experiments/plots.py ;;
  *) sed -n 3,4p "$0" ;;
esac
