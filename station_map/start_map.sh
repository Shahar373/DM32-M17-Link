#!/bin/sh
# M17Link Station Map on Linux / macOS (Python 3.11+). Usage:
#   ./start_map.sh            real data only
#   ./start_map.sh demo       simulated demo network (add --scenario hundred, ...)
#   ./start_map.sh test       run the tests
set -e
cd "$(dirname "$0")"
PY=${PYTHON:-python3}
if [ ! -x .venv/bin/python ]; then
  "$PY" -m venv .venv
  .venv/bin/python -m pip install --disable-pip-version-check -q -r requirements.txt
fi
case "${1:-serve}" in
  demo) shift; exec .venv/bin/python -m m17link_station_map demo "$@" ;;
  test) .venv/bin/python -m pip install -q "pytest>=7" "httpx>=0.27"
        exec .venv/bin/python -m pytest ../tests/station_map -q ;;
  serve) [ $# -gt 0 ] && shift; exec .venv/bin/python -m m17link_station_map serve --open "$@" ;;
  *) exec .venv/bin/python -m m17link_station_map "$@" ;;
esac
