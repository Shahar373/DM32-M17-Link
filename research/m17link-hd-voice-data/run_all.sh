#!/bin/sh
# SPDX-License-Identifier: MIT
# Everything in results/, docs/, vectors/ and listening/ again. Computer only: no radio, no SDR. About 25 minutes on 4 cores without the recogniser.
#   run_all.sh           all simulations, plots and tests
#   run_all.sh --asr     also the speech recogniser (about 1 hour, downloads its model)
# Needs: numpy scipy matplotlib pystoi pytest soundfile; for codecs tools/audio-lab/fp21/build.sh; build/core/libm17link.so;
# for cost.py the C-SKY toolchain (firmware/scripts/fetch_toolchain.sh), gcc-arm-linux-gnueabi and qemu-user; for --asr faster-whisper.
set -eu
cd "$(dirname "$0")"
export OPENBLAS_NUM_THREADS=1
python3 bench/fetch_corpus.py
sh bench/build_codecs.sh
python3 bench/sync_search.py
python3 bench/make_vectors.py
sh native/build.sh        # Phase 2: the C port; with firmware/scripts/build_profiles.sh --prepare also the radio's receive chain
python3 -m pytest -q tests
python3 bench/voice_fer.py
python3 bench/hd_live_sweep.py
python3 bench/data_fer.py
python3 bench/wave_grid.py
python3 bench/wave_grid.py --stress
python3 bench/link_budget.py
python3 bench/coexist.py
python3 bench/airtime.py
python3 bench/standard_m17_arq.py
python3 bench/adaptive_sim.py
python3 bench/voice_channel.py
python3 bench/cost.py
python3 bench/codec_eval.py $([ "${1:-}" = --asr ] || echo --no-asr)
python3 bench/listening.py
python3 bench/plots.py
